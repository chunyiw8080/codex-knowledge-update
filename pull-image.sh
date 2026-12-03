#!/bin/bash
# Pull an existing CI image. This does not build, connect VPN or start a container.
set -Eeuo pipefail
repository=${IMAGE_REPOSITORY:-ghcr.io/chunyiw8080/codex-knowledge-update}
case "${1:-}" in
    --help|-h)
        printf 'Usage: ./pull-image.sh 8_HEX_TAG-arm64|sha256:FULL_DIGEST\n'
        printf 'Optional: IMAGE_REPOSITORY=ghcr.io/owner/image\n'
        exit 0 ;;
esac
[[ $# == 1 ]] || { printf 'Provide one tag or digest\n' >&2; exit 2; }
version=$1
arch=arm64

if [[ "$version" =~ ^sha256:[0-9a-f]{64}$ ]]; then
    image="$repository@$version"
elif [[ "$version" =~ ^[0-9a-f]{8}-arm64$ ]]; then
    image="$repository:$version"
else
    printf 'Use 8 lowercase hex characters followed by the -arm64 architecture, or a full sha256 digest\n' >&2
    exit 2
fi
command -v container >/dev/null || { printf 'Apple Container is not installed or not in PATH\n' >&2; exit 1; }
container image pull --platform "linux/$arch" "$image"
printf '\nPulled %s\nNo container was started.\n' "$image"
printf 'Use: IMAGE_TAG=%q ./run-repos.sh --work-dir /absolute/workspace --profile cn\n' "$image"
