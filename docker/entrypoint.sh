#!/bin/sh
# With a command (docker compose run hive hive access …), that command; else hive serve, from outside at
# $HIVE_PUBLIC_URL. The first start makes the hive ($HIVE_NAME, default notes) and, with $HIVE_ADMIN, the
# first admin's invite, printed here.
set -eu
mkdir -p /data/hives /data/config /data/cache /data/home
if [ "$#" -gt 0 ]; then
    exec "$@"
fi
: "${HIVE_PUBLIC_URL:?set HIVE_PUBLIC_URL: the address people and agents use, like https://hive.example.com}"
if [ ! -d "$HIVE_HOME/.git" ]; then
    hive init
    hive hives add "${HIVE_NAME:-notes}" "$HIVE_HOME"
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
