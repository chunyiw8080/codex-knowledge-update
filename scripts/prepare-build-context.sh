#!/bin/bash
# Prepare the same credential-free build context for Apple Container and CI.
set -Eeuo pipefail
umask 077
base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
[[ $# == 1 ]] || { printf 'Usage: %s EMPTY_CONTEXT_DIRECTORY\n' "$0" >&2; exit 2; }
context=$1
[[ ! -L "$context" ]] || { printf 'Context must not be a symlink\n' >&2; exit 1; }
mkdir -p "$context"
shopt -s nullglob dotglob
entries=("$context"/*)
((${#entries[@]} == 0)) || { printf 'Context directory must be empty\n' >&2; exit 1; }
mkdir "$context/tests"
for file in Dockerfile .dockerignore entrypoint.sh vpn_helpers.py dns-hook.py sync_repos.py; do
    cp "$base/$file" "$context/$file"
done
# Host/CI script tests need host files; only these tests belong inside the image.
for test in test_helpers.py test_sync_repos.py; do
    cp "$base/tests/$test" "$context/tests/$test"
done
curl --proto '=https' --tlsv1.2 --fail --location --retry 2 \
    --connect-timeout 15 --max-time 120 \
    https://curl.se/ca/cacert.pem -o "$context/bootstrap-ca.pem"
chmod 0644 "$context/bootstrap-ca.pem"
python3 - "$context/bootstrap-ca.pem" <<'PY'
from pathlib import Path
import hashlib
import sys
data = Path(sys.argv[1]).read_bytes()
if b'-----BEGIN CERTIFICATE-----' not in data or b'PRIVATE KEY' in data:
    raise SystemExit('Invalid public CA bundle')
print('Public CA bundle SHA256:', hashlib.sha256(data).hexdigest())
PY
