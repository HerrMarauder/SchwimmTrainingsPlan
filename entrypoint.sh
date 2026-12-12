#!/bin/sh
set -e

DATA_DIR="${DATA_DIR:-/data}"

if [ "$(id -u)" = "0" ]; then
    mkdir -p "$DATA_DIR"
    chown -R schwimmplaner:schwimmplaner "$DATA_DIR"
    exec gosu schwimmplaner "$@"
fi

exec "$@"
