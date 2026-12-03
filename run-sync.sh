#!/bin/bash
# 切换 Wi-Fi 后才运行本脚本。--dry-run 只检查文件并打印命令。
set -Eeuo pipefail
umask 077
base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
profile=''
branch=main
repo_url=''
work_dir=''
config_dir=''
dry_run=false
usage() {
    cat <<'EOF'
Usage: ./run-sync.sh --profile cn|jp --repo-url URL [--branch main] [--work-dir ABSOLUTE_PATH] [--dry-run]
  Real launches check VPN TCP reachability first.
  --dry-run validates inputs and prints the command without starting a container.
Optional environment:
  IMAGE_TAG        default codex-knowledge-update:debian13
  SSH_KEY_PATH     default ~/.ssh/id_ed25519 (mounted at runtime, never baked in)
  VPN_CONFIG_DIR   default WORKSPACE, or ./.local in legacy mode
  KNOWN_HOSTS_PATH default CONFIG_DIR/known_hosts
  VPN_DNS          optional space-separated VPN DNS IP addresses
  VPN_TIMEOUT      default 90 seconds
  GIT_TIMEOUT      default 1800 seconds per Git operation
With --work-dir, configuration, cache/ and output/ live in that workspace.
Exports: OUTPUT/latest/repository and OUTPUT/latest/manifest.json
EOF
}
while (($#)); do
    case "$1" in
        --help|-h) usage; exit 0 ;;
        --dry-run) dry_run=true; shift ;;
        --profile|--branch|--repo-url|--work-dir)
            (($# >= 2)) || { printf 'Missing value for %s\n' "$1" >&2; exit 2; }
            case "$1" in --profile) profile=$2 ;; --branch) branch=$2 ;; --repo-url) repo_url=$2 ;; --work-dir) work_dir=$2 ;; esac
            if [[ "$1" == --work-dir && -z "$2" ]]; then
                printf 'Provide a nonempty absolute --work-dir path\n' >&2; exit 2
            fi
            shift 2 ;;
        *) printf 'Unknown argument: %s\n' "$1" >&2; exit 2 ;;
    esac
done
[[ "$profile" == cn || "$profile" == jp ]] || { usage >&2; exit 2; }
[[ -n "$repo_url" ]] || { printf 'Provide --repo-url URL\n' >&2; exit 2; }
# Resolve paths once, after parsing; explicit overrides are independent of argument order.
if [[ -n "$work_dir" ]]; then
    work_dir=$(PYTHONPATH="$base/scripts" python3 -c 'import sys; from prepare_files import absolute_path; print(absolute_path(sys.argv[1]))' "$work_dir")
    data_root=$work_dir
    config_dir=${VPN_CONFIG_DIR:-"$work_dir"}
else
    data_root=$base
    config_dir=${VPN_CONFIG_DIR:-"$base/.local"}
fi
abs_path() { python3 -c 'import pathlib,sys; print(pathlib.Path(sys.argv[1]).expanduser().resolve())' "$1"; }
config_dir=$(abs_path "$config_dir")
key=$(abs_path "${SSH_KEY_PATH:-"$HOME/.ssh/id_ed25519"}")
known_hosts=$(abs_path "${KNOWN_HOSTS_PATH:-"$config_dir/known_hosts"}")
preflight=(--check)
if ! "$dry_run"; then
    preflight+=(--check-network --network-timeout "${VPN_PREFLIGHT_TIMEOUT:-30}")
fi
if python3 "$base/scripts/prepare_files.py" "${preflight[@]}" --profile "$profile" \
    --config-dir "$config_dir" --snapshot-url "$repo_url" --known-hosts "$known_hosts" --ssh-key "$key"; then
    :
else
    status=$?
    printf '[SYNC_ABORTED] Preflight failed (exit %s). Container not created; VPN and Git were not started.\n' "$status" >&2
    exit "$status"
fi
image=${IMAGE_TAG:-codex-knowledge-update:debian13}
name="vpn-git-sync-$profile-$(date -u +%Y%m%dT%H%M%SZ)-$$"
args=(docker run --rm --name "$name" --cap-add NET_ADMIN --device /dev/net/tun:/dev/net/tun --cpus 1 --memory 512M
    --volume "$config_dir/openvpn-$profile.conf:/run/secrets/openvpn.conf:ro"
    --volume "$config_dir/vpn.auth:/run/secrets/vpn.auth:ro"
    --volume "$key:/run/secrets/id_ed25519:ro"
    --volume "$known_hosts:/run/secrets/known_hosts:ro"
    --volume "$data_root/cache:/cache"
    --volume "$data_root/output:/out"
    --env "VPN_TIMEOUT=${VPN_TIMEOUT:-90}"
    --env "GIT_TIMEOUT=${GIT_TIMEOUT:-1800}"
    --env "VPN_DNS=${VPN_DNS:-}"
    "$image" --profile "$profile" --branch "$branch" --repo-url "$repo_url")
if "$dry_run"; then
    printf 'DRY RUN: no container will be created or started.\n'
    printf '%q ' "${args[@]}"
    printf '\n'
    exit 0
fi
command -v docker >/dev/null || { printf 'Docker CLI is missing\n' >&2; exit 1; }
mkdir -p "$data_root/cache" "$data_root/output"
chmod 0700 "$data_root/cache" "$data_root/output"
exec "$base/scripts/run-container.sh" docker "$data_root/cache" "${args[@]}"
