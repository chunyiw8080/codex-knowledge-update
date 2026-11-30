#!/bin/bash
# The 8-character tag comes from the actual published image digest, not Git SHA.
set -Eeuo pipefail
[[ $# == 2 ]] || { printf 'Usage: %s IMAGE SHA256_DIGEST\n' "$0" >&2; exit 2; }
image=$1
digest=$2
[[ "$image" =~ ^ghcr\.io/[a-z0-9._/-]+$ ]] || { printf 'Invalid GHCR image name\n' >&2; exit 2; }
[[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]] || { printf 'Expected a full SHA256 image digest\n' >&2; exit 2; }
hash=${digest#sha256:}
tag=${hash:0:8}
# Preserve a single-platform manifest instead of wrapping it in a new index.
docker buildx imagetools create --prefer-index=false \
    --tag "$image:$tag" --tag "$image:latest" "$image@$digest"
for version in "$tag" latest; do
    actual=$(docker buildx imagetools inspect "$image:$version" --format '{{json .Manifest}}' |
        python3 -c 'import json,sys; print(json.load(sys.stdin)["digest"])')
    [[ "$actual" == "$digest" ]] || { printf 'Published tag digest mismatch\n' >&2; exit 1; }
done
if [[ -n "${GITHUB_OUTPUT:-}" ]]; then
    printf 'image=%s\ntag=%s\ndigest=%s\n' "$image" "$tag" "$digest" >> "$GITHUB_OUTPUT"
fi
summary=${GITHUB_STEP_SUMMARY:-/dev/stdout}
cat >> "$summary" <<EOF
## Published ARM64 image

- Image: \`$image:$tag\`
- Digest: \`$digest\`
- Moving alias: \`$image:latest\`
- Tag rule: first 8 hexadecimal characters of the image SHA-256 digest.

\`container image pull --platform linux/arm64 $image:$tag\`

GHCR packages start private. The package owner must make the package Public
once in Package settings before anonymous pulls are available.
EOF
printf 'Published %s:%s (%s)\n' "$image" "$tag" "$digest"
