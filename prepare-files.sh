#!/bin/bash
# Create the chosen workspace or check its inputs. Never starts VPN or Container.
set -Eeuo pipefail
base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
exec python3 "$base/scripts/prepare_files.py" "$@"
