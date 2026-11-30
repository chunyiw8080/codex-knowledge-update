#!/bin/bash
# 只构建镜像，不启动 VPN 同步容器，不读取或上传 VPN/SSH 凭据。
set -Eeuo pipefail
umask 077
base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
image=${IMAGE_TAG:-codex-knowledge-update:debian13}
case "${1:-}" in
    --help|-h)
        printf 'Usage: ./build.sh\nOptional: IMAGE_TAG=codex-knowledge-update:debian13\n'
        exit 0 ;;
    '') ;;
    *) printf 'Unknown argument: %s\n' "$1" >&2; exit 2 ;;
esac
for tool in container curl python3; do
    command -v "$tool" >/dev/null || { printf 'Missing tool: %s\n' "$tool" >&2; exit 1; }
done
# Allowlist a fresh build context. Existing VPN profiles/auth files never enter it.
context=$(mktemp -d "${TMPDIR:-/tmp}/vpn-git-sync-context.XXXXXXXX")
trap 'rm -rf -- "$context"' EXIT
mkdir -p "$context/tests" "$base/logs"
for file in Dockerfile .dockerignore entrypoint.sh vpn_helpers.py dns-hook.py sync_repos.py; do
    cp "$base/$file" "$context/$file"
done
cp "$base"/tests/test_*.py "$context/tests/"
# Bootstrap apt HTTPS with a public Mozilla CA bundle, not host credentials.
curl --proto '=https' --tlsv1.2 --fail --location --retry 2 \
    --connect-timeout 15 --max-time 120 \
    https://curl.se/ca/cacert.pem -o "$context/bootstrap-ca.pem"
python3 - "$context/bootstrap-ca.pem" <<'PY'
from pathlib import Path
import hashlib
import sys
p = Path(sys.argv[1])
data = p.read_bytes()
if b'-----BEGIN CERTIFICATE-----' not in data or b'PRIVATE KEY' in data:
    raise SystemExit('Invalid public CA bootstrap bundle')
print('Public CA bundle SHA256:', hashlib.sha256(data).hexdigest())
PY
PYTHONPATH="$base" python3 -m unittest discover -s "$base/tests" -v
bash -n "$base/entrypoint.sh" "$base/run-sync.sh" "$base/run-repos.sh" "$base/build.sh"
log_file="$base/logs/build-$(date -u +%Y%m%dT%H%M%SZ).log"
printf 'Building %s for linux/arm64; no VPN container will be started.\n' "$image"
container build --platform linux/arm64 --progress plain \
    --tag "$image" "$context" 2>&1 | tee "$log_file"
printf 'Built image: %s\nBuild log: %s\n' "$image" "$log_file"
