# Handoff — PySide6 conversion repo

State as of 2026-12-24 (parity gaps closed; 319 tests green; port-back pending).

## What is done

- `suiteqt/` shared PySide6 framework: theme, models, widgets, scan burst
  filter, dialogs, QThread workers, full workflow UI (login/inbox/tasks/
  activity/users/access log), upstream repo loader.
- Four ports under `apps/` reuse upstream data modules read-only (never modify
  `../barcode-inventory`, `../spoilage-tracker`, `../copos-sim`,
  `../copos-bridge`):
  - `apps/spoilage/` — 42 tests; parity complete (workflow perms/UI, recipients
    cloud schedule, email/sync workers, scheduler, final sync, stock parity).
  - `apps/inventory/` — 174 tests; registry, All databases view, background
    lookup queue + resume/status, details with image/GS1, undo, audit catalog +
    inventory override, Move to: bulk move to another aisle DB, inline Category
    cell editor + multi-select category combo, price batches, category changes,
    CoPOS populate, manage categories, full data-quality UI (+ cloud edit
    enqueue), workflow, Sync Data, Live Mode, local-mode CloudAgent event/status/
    refresh wiring + exit merge.
  - `apps/copos_sim/` — 33 tests; parity audit complete (blue terminal UI).
  - `apps/copos_bridge/` — 34 tests; parity audit complete incl. XLSX test.
- `tests/` — 36 tests: suite framework (18), shared workflow UI (14),
  cross-app integration (4 via `tests/_helpers/port_ops.py`).
- Docs: `README.md`, `docs/PORTING.md` (merge-back/packaging plan),
  `docs/PARITY.md` (matrix + gaps), `docs/GUI_FEATURE_IDEAS.md`.

## Verify

```bash
cd pyside6-conversion
./scripts/run_tests.sh        # 319 tests, offscreen, no network
# GUI smoke:
./run.sh spoilage   # or inventory / copos-sim / copos-bridge
```

Venv: `.venv/bin/python` (Python 3.14, PySide6 6.12.1). Upstream repos are
siblings; override with `INVENTORY_REPO` / `SPOILAGE_REPO` / `COPOS_SIM_REPO` /
`COPOS_BRIDGE_REPO` / `SUITE_ROOT`.

## Remaining for finalization / merge

1. Optional polish: online lookup/image fetch stay opt-in by design; add
   packaging/screenshots if desired.
2. Port UI files back into upstream repos and sync `grocerystack` /
   `groceryslim`, rebuild `.deb`, set Windows CI (follow `docs/PORTING.md`).

## Rules

- Never modify upstream repos or monorepo generated `apps/*.py`; never commit
  `*.db`, `**/data/`, runtime configs, secrets, real store data/domains/emails/
  local paths. Tests use synthetic 999-prefixed GTINs, `example.invalid`, temp
  DBs, and injectable fakes.
- Public GitHub repo: `https://github.com/Punkmaxxx/pyside6-conversion`
  (branch `main`).
