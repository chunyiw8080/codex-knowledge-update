#!/bin/bash
# 挂载 TXT 清单和本机仓库目录，连接一次 VPN 后更新全部仓库。
set -Eeuo pipefail
umask 077
base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
profile=''
work_dir=''
config_dir=''
list=''
repos_root=''
dry_run=false
usage() {
    cat <<'EOF'
Usage: ./run-repos.sh --profile cn|jp [--work-dir ABSOLUTE_PATH] [--repos-file FILE] [--repos-dir DIRECTORY] [--dry-run]
VPN TCP reachability is checked before a real launch; --dry-run stays offline.
TXT format: URL [branch] [directory-name], one repository per line.
With --work-dir: configuration and repo.txt in that directory; checkouts in its repos/.
Legacy defaults: ./.local/repositories.txt and ./repositories/.
repo.txt takes precedence over repositories.txt; explicit file/directory flags override defaults.
Missing checkout: clone; existing clean checkout: pull --ff-only.
VPN_CONFIG_DIR, SSH_KEY_PATH, KNOWN_HOSTS_PATH, IMAGE_TAG, VPN_DNS, VPN_TIMEOUT and GIT_TIMEOUT
use the same defaults as run-sync.sh. No existing knowledge library is installed.
EOF
}
while (($#)); do
    case "$1" in
        --help|-h) usage; exit 0 ;;
        --dry-run) dry_run=true; shift ;;
        --profile|--work-dir|--repos-file|--repos-dir)
            (($# >= 2)) || { printf 'Missing value for %s\n' "$1" >&2; exit 2; }
            case "$1" in
                --profile) profile=$2 ;;
                --work-dir) work_dir=$2 ;;
                --repos-file) list=$2 ;;
                --repos-dir) repos_root=$2 ;;
            esac
            if [[ "$1" == --work-dir && -z "$2" ]]; then
                printf 'Provide a nonempty absolute --work-dir path\n' >&2; exit 2
            fi
            shift 2 ;;
        *) printf 'Unknown argument: %s\n' "$1" >&2; exit 2 ;;
    esac
done
[[ "$profile" == cn || "$profile" == jp ]] || { usage >&2; exit 2; }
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
if [[ -z "$list" ]]; then
    list="$config_dir/repo.txt"
    [[ -e "$list" || ! -e "$config_dir/repositories.txt" ]] || list="$config_dir/repositories.txt"
fi
if [[ -z "$repos_root" ]]; then
    if [[ -n "$work_dir" ]]; then repos_root="$work_dir/repos"; else repos_root="$base/repositories"; fi
fi
list=$(abs_path "$list")
repos_root=$(abs_path "$repos_root")
preflight=(--check)
if ! "$dry_run"; then
    preflight+=(--check-network --network-timeout "${VPN_PREFLIGHT_TIMEOUT:-30}")
fi
if python3 "$base/scripts/prepare_files.py" "${preflight[@]}" --profile "$profile" \
    --config-dir "$config_dir" --repos-file "$list" --known-hosts "$known_hosts" --ssh-key "$key"; then
    :
else
    status=$?
    printf '[SYNC_ABORTED] Preflight failed (exit %s). Container not created; VPN and Git were not started.\n' "$status" >&2
    exit "$status"
fi
name="vpn-git-repos-$profile-$(date -u +%Y%m%dT%H%M%SZ)-$$"
args=(docker run --rm --name "$name" --cap-add NET_ADMIN --device /dev/net/tun:/dev/net/tun --cpus 1 --memory 512M
    --volume "$config_dir/openvpn-$profile.conf:/run/secrets/openvpn.conf:ro"
    --volume "$config_dir/vpn.auth:/run/secrets/vpn.auth:ro"
    --volume "$key:/run/secrets/id_ed25519:ro"
    --volume "$known_hosts:/run/secrets/known_hosts:ro"
    --volume "$list:/run/config/repositories.txt:ro"
    --volume "$repos_root:/repos"
    --volume "$data_root/cache:/cache"
    --volume "$data_root/output:/out"
    --env "VPN_TIMEOUT=${VPN_TIMEOUT:-90}"
    --env "GIT_TIMEOUT=${GIT_TIMEOUT:-1800}"
    --env "VPN_DNS=${VPN_DNS:-}"
    "${IMAGE_TAG:-codex-knowledge-update:debian13}" --profile "$profile"
    --repos-file /run/config/repositories.txt)
if "$dry_run"; then
    printf 'DRY RUN: no container will be created or started.\n'
    printf '%q ' "${args[@]}"
    printf '\n'
    exit 0
fi
command -v docker >/dev/null || { printf 'Docker CLI is missing\n' >&2; exit 1; }
mkdir -p "$repos_root" "$data_root/cache" "$data_root/output"
exec "$base/scripts/run-container.sh" docker "$data_root/cache" "${args[@]}"
