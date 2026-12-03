#!/bin/bash
# Pull an existing CI image. This does not build, connect VPN or start a container.
set -Eeuo pipefail
repository=${IMAGE_REPOSITORY:-ghcr.io/chunyiw8080/codex-knowledge-update}
case "${1:-}" in
    --help|-h)
        printf 'Usage: ./pull-image.sh 8_HEX_TAG-ARCH|sha256:FULL_DIGEST\n'
        printf 'Optional: IMAGE_REPOSITORY=ghcr.io/owner/image IMAGE_ARCH=amd64|arm64\n'
        exit 0 ;;
esac
[[ $# == 1 ]] || { printf 'Provide one tag or digest\n' >&2; exit 2; }
version=$1
case "${IMAGE_ARCH:-$(uname -m)}" in
    x86_64|amd64) arch=amd64 ;;
    aarch64|arm64) arch=arm64 ;;
    *) printf 'Supported architectures: amd64 and arm64\n' >&2; exit 2 ;;
esac
if [[ "$version" =~ ^sha256:[0-9a-f]{64}$ ]]; then
    image="$repository@$version"
elif [[ "$version" =~ ^[0-9a-f]{8}-(amd64|arm64)$ && "$version" == *-"$arch" ]]; then
    image="$repository:$version"
else
    printf 'Use 8 lowercase hex characters followed by the selected -amd64 or -arm64 architecture, or a full sha256 digest\n' >&2
    exit 2
fi
command -v docker >/dev/null || { printf 'Docker is not installed or not in PATH\n' >&2; exit 1; }
docker image pull --platform "linux/$arch" "$image"
printf '\nPulled %s\nNo container was started.\n' "$image"
printf 'Use: IMAGE_TAG=%q ./run-repos.sh --work-dir /absolute/workspace --profile cn\n' "$image"
