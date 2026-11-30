#!/bin/bash
# 切换 Wi-Fi 后才运行本脚本。--dry-run 只检查文件并打印命令。
set -Eeuo pipefail
umask 077
base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
profile=''
branch=main
repo_url=''
config_dir=${VPN_CONFIG_DIR:-"$base/.local"}
dry_run=false
usage() {
    cat <<'EOF'
Usage: ./run-sync.sh --profile cn|jp --repo-url URL [--branch main] [--dry-run]
  --dry-run validates inputs and prints the command without starting a container.
Optional environment:
  IMAGE_TAG        default codex-knowledge-update:debian13
  SSH_KEY_PATH     default ~/.ssh/id_ed25519 (mounted at runtime, never baked in)
  VPN_CONFIG_DIR   default ./.local
  KNOWN_HOSTS_PATH default ./.local/known_hosts
  VPN_DNS          optional space-separated VPN DNS IP addresses
  VPN_TIMEOUT      default 90 seconds
  GIT_TIMEOUT      default 1800 seconds per Git operation
Exports: ./output/latest/repository and ./output/latest/manifest.json
EOF
}
while (($#)); do
    case "$1" in
        --help|-h) usage; exit 0 ;;
        --dry-run) dry_run=true; shift ;;
        --profile|--branch|--repo-url)
            (($# >= 2)) || { printf 'Missing value for %s\n' "$1" >&2; exit 2; }
            case "$1" in --profile) profile=$2 ;; --branch) branch=$2 ;; --repo-url) repo_url=$2 ;; esac
            shift 2 ;;
        *) printf 'Unknown argument: %s\n' "$1" >&2; exit 2 ;;
    esac
done
[[ "$profile" == cn || "$profile" == jp ]] || { usage >&2; exit 2; }
[[ -n "$repo_url" ]] || { printf 'Provide --repo-url URL\n' >&2; exit 2; }
key=${SSH_KEY_PATH:-"$HOME/.ssh/id_ed25519"}
known_hosts=${KNOWN_HOSTS_PATH:-"$config_dir/known_hosts"}
for file in "$config_dir/openvpn-$profile.conf" "$config_dir/vpn.auth" "$key" "$known_hosts"; do
    [[ -s "$file" ]] || { printf 'Missing file: %s\n' "$file" >&2; exit 1; }
done
image=${IMAGE_TAG:-codex-knowledge-update:debian13}
name="vpn-git-sync-$profile-$(date -u +%Y%m%dT%H%M%SZ)-$$"
args=(container run --rm --name "$name" --cap-add NET_ADMIN --cpus 1 --memory 512M
    --volume "$config_dir/openvpn-$profile.conf:/run/secrets/openvpn.conf:ro"
    --volume "$config_dir/vpn.auth:/run/secrets/vpn.auth:ro"
    --volume "$key:/run/secrets/id_ed25519:ro"
    --volume "$known_hosts:/run/secrets/known_hosts:ro"
    --volume "$base/cache:/cache"
    --volume "$base/output:/out"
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
command -v container >/dev/null || { printf 'Apple Container CLI is missing\n' >&2; exit 1; }
mkdir -p "$base/cache" "$base/output"
chmod 0700 "$base/cache" "$base/output"
exec "${args[@]}"
