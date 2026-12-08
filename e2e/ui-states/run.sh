#!/bin/sh
# Captures the UI states of the flows named in $1 (comma separated; empty = all).
# The session id comes from `bench browse` and lives only in this process's
# environment. A no-op `open` on PATH keeps browse from opening a browser tab.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
BENCH=${BENCH:-$(cd "$HERE/../../../.." && pwd)}
SITE=${SITE:-quickbooks-demo.localhost}
NOOP=$(mktemp -d); printf '#!/bin/sh\nexit 0\n' > "$NOOP/open"; chmod +x "$NOOP/open"
SID=$(cd "$BENCH" && PATH="$NOOP:$PATH" bench --site "$SITE" browse --user Administrator 2>&1 | grep -o 'sid=[A-Za-z0-9]*' | cut -d= -f2)
rm -rf "$NOOP"
[ -n "$SID" ] || { echo "no session id from bench browse" >&2; exit 1; }
cd "$HERE/.."
[ -n "$1" ] && export UI_STATES_FLOWS="$1"
DESK_SID="$SID" npx playwright test -c ui-states/playwright.config.ts
