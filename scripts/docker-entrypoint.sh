#!/bin/sh
set -eu
serve() {
    exec "$@" gunicorn --workers 1 --threads 8 --timeout 150 --bind "0.0.0.0:${PORT:-8000}" 'reviewer:create_review_app()'
}
if [ "$(id -u)" = "0" ]; then
    # A new mounted volume may be root-owned. Fix just the known data path
    # and then drop privileges before starting the network-facing process.
    chown pilot:pilot /app/data
    for file in /app/data/pilot.sqlite3 /app/data/pilot.sqlite3-wal /app/data/pilot.sqlite3-shm; do
        if [ -f "$file" ] && [ ! -L "$file" ]; then chown pilot:pilot "$file"; fi
    done
    serve gosu pilot:pilot
else
    serve
fi
