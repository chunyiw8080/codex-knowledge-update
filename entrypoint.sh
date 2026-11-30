#!/bin/bash
# 连接指定 VPN，验证 Git SSH，导出仓库快照，然后退出并关闭 VPN。
set -Eeuo pipefail
umask 077

usage() {
    cat <<'EOF'
Usage: vpn-git-sync --profile cn|jp [--repo-url URL --branch main | --repos-file /run/config/repositories.txt]
Runtime mounts:
  /run/secrets/openvpn.conf  selected OpenVPN profile (read-only)
  /run/secrets/vpn.auth      two-line username/password file (read-only)
  /run/secrets/id_ed25519    Git SSH key (read-only)
  /run/secrets/known_hosts   verified Git host keys (read-only)
  /cache                    persistent bare repository cache
  /out                      host export directory
  /repos                    host checkout root (repository-list mode)
Optional environment: VPN_TIMEOUT=90, GIT_TIMEOUT=1800, VPN_DNS="IP [IP ...]"
EOF
}
log() { printf '[%s] %s\n' "$(date -u +%FT%TZ)" "$*" >&2; }
fail() { log "ERROR: $*"; exit 1; }

profile=''
branch=main
repos_file=''
repo_url=''
repo_host=''
while (($#)); do
    case "$1" in
        --help|-h) usage; exit 0 ;;
        --profile|--branch|--repos-file|--repo-url)
            (($# >= 2)) || fail "Missing value for $1"
            case "$1" in --profile) profile=$2 ;; --branch) branch=$2 ;; --repos-file) repos_file=$2 ;; --repo-url) repo_url=$2 ;; esac
            shift 2 ;;
        *) fail "Unknown argument: $1" ;;
    esac
done
[[ "$profile" == cn || "$profile" == jp ]] || fail 'Choose --profile cn or --profile jp'
git check-ref-format "refs/heads/$branch" >/dev/null || fail 'Invalid branch name'
vpn_timeout=${VPN_TIMEOUT:-90}
git_timeout=${GIT_TIMEOUT:-1800}
[[ "$vpn_timeout" =~ ^[1-9][0-9]*$ && "$git_timeout" =~ ^[1-9][0-9]*$ ]] || fail 'Timeouts must be positive integers'
[[ -c /dev/net/tun ]] || fail '/dev/net/tun is unavailable'
[[ -w /cache && -w /out ]] || fail 'Mount writable /cache and /out directories'
for file in openvpn.conf vpn.auth id_ed25519 known_hosts; do
    [[ -s "/run/secrets/$file" ]] || fail "Missing /run/secrets/$file"
done
if [[ -n "$repos_file" ]]; then
    [[ -s "$repos_file" && -d /repos && -w /repos ]] || fail 'Mount the repository list and writable /repos'
    python3 /usr/local/libexec/sync_repos.py --list "$repos_file" --validate-only
else
    [[ -n "$repo_url" ]] || fail 'Snapshot mode requires --repo-url URL'
    url_info=$(PYTHONPATH=/usr/local/libexec python3 -c 'import sys; from sync_repos import canonical_url; u,h,_=canonical_url(sys.argv[1]); print(u); print(h)' "$repo_url")
    repo_url=${url_info%%$'\n'*}
    repo_host=${url_info##*$'\n'}
fi

mkdir -p /run/vpn /root/.ssh /out/snapshots
# One writer per cache, even when several scheduled invocations overlap.
exec 9>/cache/.sync.lock
flock -n 9 || fail 'Another sync is using this cache'
vpn_pid=''
stage=''
cleanup() {
    local status=$?
    trap - EXIT INT TERM
    if [[ -n "$vpn_pid" ]]; then
        kill -TERM "$vpn_pid" 2>/dev/null || true
        for ((i=0; i<25; i++)); do
            kill -0 "$vpn_pid" 2>/dev/null || break
            sleep 0.2
        done
        kill -KILL "$vpn_pid" 2>/dev/null || true
        wait "$vpn_pid" 2>/dev/null || true
    fi
    [[ -z "$stage" || ! -d "$stage" ]] || rm -rf -- "$stage"
    rm -f /run/vpn/id_ed25519 /run/vpn/profile.conf /run/vpn/vpn.auth
    if ((status != 0)); then
        # Logs can contain internal endpoints, but never include key/auth files.
        local error_dir
        error_dir=$(mktemp -d /out/failure-XXXXXXXX) || error_dir=''
        if [[ -n "$error_dir" && -f /run/vpn/openvpn.log ]]; then
            cp /run/vpn/openvpn.log "$error_dir/openvpn.log" || true
            log "Failure diagnostics saved under $error_dir"
        fi
    fi
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# Copy mounted secrets to private guest files: don't depend on virtiofs ownership.
install -m 0600 /run/secrets/id_ed25519 /run/vpn/id_ed25519
install -m 0600 /run/secrets/known_hosts /root/.ssh/known_hosts
python3 - <<'PY'
from pathlib import Path
rows = Path('/run/secrets/vpn.auth').read_text().splitlines()
if len(rows) != 2 or not all(rows):
    raise SystemExit('vpn.auth must contain exactly two nonempty lines')
Path('/run/vpn/vpn.auth').write_text('\n'.join(rows) + '\n')
PY
ssh-keygen -y -P '' -f /run/vpn/id_ed25519 >/dev/null 2>&1 || fail 'SSH key requires an agent/passphrase, or is invalid'
if [[ -z "$repos_file" ]]; then
    ssh-keygen -F "$repo_host" -f /root/.ssh/known_hosts >/dev/null || fail 'No pinned Git host key'
fi
python3 /usr/local/libexec/vpn_helpers.py normalize /run/secrets/openvpn.conf /run/vpn/profile.conf
export VPN_DNS=${VPN_DNS:-}
rm -f /run/vpn/routes-ready
log "Connecting VPN profile: $profile"
openvpn --config /run/vpn/profile.conf \
    --auth-user-pass /run/vpn/vpn.auth --auth-nocache --auth-retry none \
    --dev tun0 --resolv-retry 15 --connect-timeout 20 --connect-retry-max 2 \
    --remap-usr1 SIGTERM --script-security 2 --setenv VPN_DNS "$VPN_DNS" \
    --route-up /usr/local/libexec/dns-hook.py \
    --route-pre-down /usr/local/libexec/dns-hook.py \
    --down /usr/local/libexec/dns-hook.py \
    > /run/vpn/openvpn.log 2>&1 &
vpn_pid=$!
deadline=$((SECONDS + vpn_timeout))
while [[ ! -f /run/vpn/routes-ready ]] || ! grep -q 'Initialization Sequence Completed' /run/vpn/openvpn.log; do
    kill -0 "$vpn_pid" 2>/dev/null || fail 'OpenVPN exited before the tunnel became ready'
    ((SECONDS < deadline)) || fail 'Timed out waiting for VPN initialization'
    sleep 1
done
ip link show tun0 >/dev/null || fail 'VPN tunnel interface is missing'

export GIT_TERMINAL_PROMPT=0
export GIT_SSH_COMMAND='ssh -F /dev/null -4 -i /run/vpn/id_ed25519 -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/root/.ssh/known_hosts -o ConnectTimeout=15 -o ServerAliveInterval=10 -o ServerAliveCountMax=2'
if [[ -n "$repos_file" ]]; then
    python3 /usr/local/libexec/sync_repos.py --list "$repos_file" --root /repos \
        --results /out/repos --profile "$profile" --timeout "$git_timeout"
    exit 0
fi

# Require the selected Git host IPv4 route to traverse the VPN before Git traffic.
repo_ip=$(timeout 15 getent ahostsv4 "$repo_host" | awk 'NR==1 {print $1} END {if (NR==0) exit 1}') \
    || fail 'Cannot resolve Git host inside the VPN container; check pushed DNS or VPN_DNS'
route=$(ip -4 route get "$repo_ip")
[[ " $route " == *' dev tun0 '* ]] || fail 'Git traffic is not routed through tun0'
log 'VPN route verified; checking Git SSH access'
timeout --kill-after=10s "$git_timeout" git ls-remote --exit-code "$repo_url" "refs/heads/$branch" >/run/vpn/remote-ref
repo=/cache/repository.git
if [[ ! -d "$repo" ]]; then
    git init --bare "$repo" >/dev/null
    git --git-dir="$repo" remote add origin "$repo_url"
fi
[[ "$(git --git-dir="$repo" remote get-url origin)" == "$repo_url" ]] || fail 'Cache belongs to a different repository'
timeout --kill-after=10s "$git_timeout" git --git-dir="$repo" fetch --progress --no-tags --depth=1 origin "refs/heads/$branch"
kill -0 "$vpn_pid" 2>/dev/null || fail 'VPN disconnected during fetch'
[[ -f /run/vpn/routes-ready ]] || fail 'VPN routes were withdrawn during fetch'
commit=$(git --git-dir="$repo" rev-parse --verify 'FETCH_HEAD^{commit}')
log "Fetched commit: $commit"
stage=$(mktemp -d /out/.staging-XXXXXXXX)
mkdir "$stage/repository"
git --git-dir="$repo" archive --format=tar "$commit" | tar -xf - -C "$stage/repository"
count=$(PYTHONPATH=/usr/local/libexec python3 - "$stage" "$commit" "$branch" "$profile" "$repo_url" <<'PY'
from pathlib import Path
import sys
from vpn_helpers import write_manifest
stage = Path(sys.argv[1])
print(write_manifest(stage / 'repository', stage / 'manifest.json', *sys.argv[2:]))
PY
)
run_id="$(date -u +%Y%m%dT%H%M%SZ)-${commit:0:12}-${stage##*-}"
destination="/out/snapshots/$run_id"
mv -- "$stage" "$destination"
stage=''
python3 - "$run_id" <<'PY'
import os
import sys
from pathlib import Path
link = Path('/out') / ('.latest-' + sys.argv[1])
link.symlink_to('snapshots/' + sys.argv[1])
os.replace(link, '/out/latest')
PY
log "SUCCESS: $count entries exported to $destination/repository"
log 'Existing host knowledge libraries were not modified; see latest/manifest.json'
