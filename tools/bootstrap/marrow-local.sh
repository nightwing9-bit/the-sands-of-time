#!/bin/bash
set -eu
directory="$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
entry=marrow_local.py
case "${1:-}" in
    host-check|host-prepare) exec /bin/bash "$directory/marrow-host.sh" "$@" ;;
    workflow) entry=ghostlap_workflow.py; shift ;;
    revenant-runtime) entry=revenant_runtime.py; shift ;;
esac
if command -v python3 >/dev/null 2>&1 && python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
    exec python3 -B "$directory/$entry" "$@"
fi
operation="${1:-}"
case "$operation" in
    discover|preflight|plan|status|verify|launch|open|stop|restart) ;;
    *) operation=unknown ;;
esac
printf '{"schemaVersion":1,"operation":"%s","ok":false,"code":"MISSING_PREREQUISITE","ownership":null,"path":null,"data":{},"missingPrerequisites":["python>=3.10"],"error":{"message":"Python 3.10 or newer is required."},"recovery":"Run this entry point with host-check APP, then host-prepare APP python for the supported preparation path."}\n' "$operation"
exit 3
