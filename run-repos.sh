#!/bin/bash
# 挂载 TXT 清单和本机仓库目录，连接一次 VPN 后更新全部仓库。
set -Eeuo pipefail
umask 077
base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
profile=''
config_dir=${VPN_CONFIG_DIR:-"$base/.local"}
list="$config_dir/repositories.txt"
repos_root="$base/repositories"
dry_run=false
usage() {
    cat <<'EOF'
Usage: ./run-repos.sh --profile cn|jp [--repos-file FILE] [--repos-dir DIRECTORY] [--dry-run]
TXT format: URL [branch] [directory-name], one repository per line.
Default list: ./.local/repositories.txt (mounted read-only)
Default checkout root: ./repositories (mounted read-write as /repos)
Missing checkout: clone; existing clean checkout: pull --ff-only.
VPN_CONFIG_DIR, SSH_KEY_PATH, KNOWN_HOSTS_PATH, IMAGE_TAG, VPN_DNS, VPN_TIMEOUT and GIT_TIMEOUT
use the same defaults as run-sync.sh. No existing knowledge library is installed.
EOF
}
while (($#)); do
    case "$1" in
        --help|-h) usage; exit 0 ;;
        --dry-run) dry_run=true; shift ;;
        --profile|--repos-file|--repos-dir)
            (($# >= 2)) || { printf 'Missing value for %s\n' "$1" >&2; exit 2; }
            case "$1" in
                --profile) profile=$2 ;;
                --repos-file) list=$2 ;;
                --repos-dir) repos_root=$2 ;;
            esac
            shift 2 ;;
        *) printf 'Unknown argument: %s\n' "$1" >&2; exit 2 ;;
    esac
done
[[ "$profile" == cn || "$profile" == jp ]] || { usage >&2; exit 2; }
key=${SSH_KEY_PATH:-"$HOME/.ssh/id_ed25519"}
known_hosts=${KNOWN_HOSTS_PATH:-"$config_dir/known_hosts"}
for file in "$list" "$config_dir/openvpn-$profile.conf" "$config_dir/vpn.auth" "$key" "$known_hosts"; do
    [[ -s "$file" ]] || { printf 'Missing file: %s\n' "$file" >&2; exit 1; }
done
# Absolute host paths are required for bind mounts. Validate the list offline.
list=$(python3 -c 'import os,sys; print(os.path.abspath(sys.argv[1]))' "$list")
repos_root=$(python3 -c 'import os,sys; print(os.path.abspath(sys.argv[1]))' "$repos_root")
PYTHONPATH="$base" python3 "$base/sync_repos.py" --list "$list" --validate-only
name="vpn-git-repos-$profile-$(date -u +%Y%m%dT%H%M%SZ)-$$"
args=(container run --rm --name "$name" --cap-add NET_ADMIN --cpus 1 --memory 512M
    --volume "$config_dir/openvpn-$profile.conf:/run/secrets/openvpn.conf:ro"
    --volume "$config_dir/vpn.auth:/run/secrets/vpn.auth:ro"
    --volume "$key:/run/secrets/id_ed25519:ro"
    --volume "$known_hosts:/run/secrets/known_hosts:ro"
    --volume "$list:/run/config/repositories.txt:ro"
    --volume "$repos_root:/repos"
    --volume "$base/cache:/cache"
    --volume "$base/output:/out"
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
command -v container >/dev/null || { printf 'Apple Container CLI is missing\n' >&2; exit 1; }
mkdir -p "$repos_root" "$base/cache" "$base/output"
exec "${args[@]}"
