#!/bin/bash
# Scope cleanup to the container ID recorded by this invocation, never all containers.
set -Eeuo pipefail
umask 077
[[ $# -ge 4 ]] || { printf 'Usage: run-container.sh docker|container CACHE_DIR RUNTIME run ...\n' >&2; exit 2; }
runtime=$1
cache=$2
shift 2
[[ "$runtime" == docker || "$runtime" == container ]] || { printf 'Unsupported runtime\n' >&2; exit 2; }
[[ "$1" == "$runtime" && "$2" == run ]] || { printf 'Expected the selected runtime run command\n' >&2; exit 2; }
args=("$@")
state=$(mktemp -d "$cache/.launch-XXXXXXXX")
cidfile="$state/container.id"
cleanup() {
    local status=$? id='' cleanup_failed=false
    trap - EXIT INT TERM
    if ((status != 0)); then
        printf '[SYNC_FAILED] runtime=%s exit_code=%s; see the preceding failure reason.\n' "$runtime" "$status" >&2
    fi
    if [[ -s "$cidfile" ]]; then
        id=$(<"$cidfile")
        if [[ ! "$id" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]]; then
            printf '[CONTAINER_CLEANUP_FAILED] Invalid recorded container ID; inspect %s.\n' "$cidfile" >&2
            cleanup_failed=true
        elif "$runtime" inspect "$id" > "$state/inspect.json" 2> "$state/inspect.log"; then
            if "$runtime" rm --force "$id" > "$state/remove.log" 2>&1; then
                printf '[CONTAINER_REMOVED] Removed this run\047s container: %s\n' "$id" >&2
            elif LC_ALL=C grep -Eiq 'no such (container|object)|not.?found|does not exist|doesn.t exist' "$state/remove.log"; then
                printf '[CONTAINER_REMOVED] Container %s was already removed during cleanup.\n' "$id" >&2
            else
                printf '[CONTAINER_CLEANUP_FAILED] Could not remove %s; details: %s/remove.log\n' "$id" "$state" >&2
                cat "$state/remove.log" >&2
                cleanup_failed=true
            fi
        elif LC_ALL=C grep -Eiq 'no such (container|object)|not.?found|does not exist|doesn.t exist' "$state/inspect.log"; then
            printf '[CONTAINER_REMOVED] Container %s was already removed by the runtime.\n' "$id" >&2
        else
            printf '[CONTAINER_CLEANUP_FAILED] Could not verify/remove %s; runtime may be unavailable. Details: %s/inspect.log\n' "$id" "$state" >&2
            cat "$state/inspect.log" >&2
            cleanup_failed=true
        fi
    else
        printf '[CONTAINER_NOT_CREATED] No creation ID was recorded; no other container will be removed.\n' >&2
        if ((status == 0)); then
            printf '[SYNC_FAILED] Runtime returned success without a creation ID; synchronization is not verified.\n' >&2
            status=1
        fi
    fi
    if "$cleanup_failed"; then
        ((status != 0)) || status=1
    else
        rm -rf -- "$state"
    fi
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
if "${args[@]:0:2}" --cidfile "$cidfile" "${args[@]:2}"; then
    exit 0
else
    exit "$?"
fi
