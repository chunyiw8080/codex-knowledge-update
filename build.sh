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
for tool in docker curl python3; do
    command -v "$tool" >/dev/null || { printf 'Missing tool: %s\n' "$tool" >&2; exit 1; }
done
# Allowlist a fresh build context. Existing VPN profiles/auth files never enter it.
context=$(mktemp -d "${TMPDIR:-/tmp}/vpn-git-sync-context.XXXXXXXX")
trap 'rm -rf -- "$context"' EXIT
mkdir -p "$base/logs"
"$base/scripts/prepare-build-context.sh" "$context"
PYTHONPATH="$base" python3 -m unittest discover -s "$base/tests" -v
bash -n "$base/prepare-files.sh" "$base/entrypoint.sh" "$base/run-sync.sh" "$base/run-repos.sh" "$base/pull-image.sh" "$base/build.sh" "$base"/scripts/*.sh
log_file="$base/logs/build-$(date -u +%Y%m%dT%H%M%SZ).log"
printf 'Building %s; no VPN container will be started.\n' "$image"
case "${IMAGE_ARCH:-$(uname -m)}" in
    x86_64|amd64) arch=amd64 ;;
    aarch64|arm64) arch=arm64 ;;
    *) printf 'Supported architectures: amd64 and arm64\n' >&2; exit 2 ;;
esac
docker build --platform "linux/$arch" --progress plain \
    --tag "$image" "$context" 2>&1 | tee "$log_file"
printf 'Built image: %s\nBuild log: %s\n' "$image" "$log_file"
