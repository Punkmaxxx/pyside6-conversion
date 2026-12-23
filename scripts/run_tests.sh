#!/usr/bin/env bash
# Run every SuiteQt port test suite headless (Qt offscreen).
set -euo pipefail
cd "$(dirname "$0")/.."
export QT_QPA_PLATFORM=offscreen

if [ ! -x ".venv/bin/python" ]; then
    echo "No .venv yet — run ./run.sh once or create .venv with PySide6." >&2
    exit 1
fi

status=0
for tests_dir in apps/*/tests tests; do
    [ -d "$tests_dir" ] || continue
    echo "== $tests_dir =="
    if ! .venv/bin/python -m unittest discover -s "$tests_dir" -q; then
        status=1
    fi
done
exit $status
