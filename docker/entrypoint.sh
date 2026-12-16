#!/bin/sh
# With a command (docker exec hive hive add …), that command; else hive serve: the page on port 8800 with
# its token, and, with $HIVE_PUBLIC_URL, from outside on 8801 too. The first start makes the hive
# ($HIVE_NAME, default notes) and, with $HIVE_PUBLIC_URL and $HIVE_ADMIN, the first admin's invite, printed here. With $HIVE_DEMO=1, a demo instead.
set -eu
mkdir -p /data/hives /data/config /data/cache /data/home
if [ "$#" -gt 0 ]; then
    exec "$@"
fi
if [ "${HIVE_DEMO:-}" = 1 ]; then  # Hive to try, for anyone: one port, the one the host gives; nothing of it lasts
    exec hive serve --demo --public "${HIVE_PUBLIC_URL:-${RENDER_EXTERNAL_URL:?set HIVE_PUBLIC_URL}}" \
        --public-host 0.0.0.0 --public-port "${PORT:-8801}" --hives-folder /data/hives
fi
if [ ! -d "$HIVE_HOME/.git" ]; then
    hive init
    hive hives add "${HIVE_NAME:-notes}" "$HIVE_HOME"
fi
if [ -z "${HIVE_PUBLIC_URL:-}" ]; then  # this machine only: publish 8800 on 127.0.0.1
    exec hive serve --no-open --port 8800 --host 0.0.0.0
fi
if ! python -c 'from hive.access.store import Access; raise SystemExit(not Access().has_admin())'; then
    if [ -z "${HIVE_ADMIN:-}" ]; then
        echo "No admin yet: set HIVE_ADMIN=you for an invite at the next start, or run: hive access invite you --admin --url $HIVE_PUBLIC_URL" >&2
        exit 1
    fi
    hive access invite "$HIVE_ADMIN" --admin --url "$HIVE_PUBLIC_URL"
fi
exec hive serve --no-open --port 8800 --host 0.0.0.0 --public "$HIVE_PUBLIC_URL" \
    --public-host 0.0.0.0 --public-port 8801 --hives-folder /data/hives
