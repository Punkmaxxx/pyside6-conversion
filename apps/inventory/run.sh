#!/usr/bin/env bash
# Launch the PySide6 Barcode Inventory port from the pyside6-conversion repo.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
exec "$ROOT/.venv/bin/python" "$ROOT/apps/inventory/app.py" "$@"
