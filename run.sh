#!/usr/bin/env bash
# SuiteQt desktop launcher for the PySide6 ports.
# usage: ./run.sh <spoilage|inventory|copos-sim|copos-bridge> [app args...]
set -euo pipefail
cd "$(dirname "$0")"

APP="${1:-}"
if [ "$#" -gt 0 ]; then shift; fi
case "$APP" in
    spoilage)     TARGET="apps/spoilage/app.py" ;;
    inventory)    TARGET="apps/inventory/app.py" ;;
    copos-sim|sim) TARGET="apps/copos_sim/app.py" ;;
    copos-bridge|bridge) TARGET="apps/copos_bridge/app.py" ;;
    *)
        echo "Usage: ./run.sh <spoilage|inventory|copos-sim|copos-bridge> [app args...]"
        exit 2
        ;;
esac

PY=".venv/bin/python"
if [ ! -x "$PY" ]; then
    echo "Creating .venv with PySide6..."
    if command -v uv >/dev/null 2>&1; then
        uv venv --python 3 .venv
        uv pip install --python "$PY" --quiet PySide6
    else
        python3 -m venv .venv
        "$PY" -m pip install --quiet --upgrade pip
        "$PY" -m pip install --quiet PySide6
    fi
fi

if [ ! -f "$TARGET" ]; then
    echo "App not available yet: $TARGET" >&2
    exit 1
fi

# Apps that offer a safe demo-data copier (SQLite backup copies into ./data).
if [ "$APP" = "spoilage" ] && { [ ! -f "apps/spoilage/data/spoilage-demo.db" ] || [ ! -d "apps/spoilage/data/reference" ]; }; then
    echo "Preparing spoilage demo data (SQLite-backup copies of local upstream data -> apps/spoilage/data/)..."
    "$PY" apps/spoilage/prepare_demo.py
fi

exec "$PY" "$TARGET" "$@"
