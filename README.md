# Grocery Suite — PySide6 Conversion

Staging repo for porting the Grocery Suite desktop apps from Tkinter to
**PySide6 (Qt 6 Widgets)**. The four original desktop apps are rebuilt as Qt
UIs in `apps/` while **reusing the untouched upstream data/logic modules
read-only** — no existing repo is modified, forked, or synced from here.

> Repo: `github.com/Punkmaxxx/pyside6-conversion` (public). License:
> AGPL-3.0-or-later.

## Current status (verified December 23, 2026)

| App | Port | Upstream data layer (read-only) | Tests |
|---|---|---|---|
| Spoilage Tracker | `apps/spoilage/` | `../spoilage-tracker` (`spoilage_db`, `inventory_parity`, `spoilage_mail`, `spoilage_sync`, `workflow_client`) | **42/42** |
| Barcode Inventory scanner | `apps/inventory/` | `../barcode-inventory` (`inventory_db`, `data_quality`, `spoilage_bridge`, `workflow_client`, `cloud_sync`, `cloud_agent`) | **174/174** |
| CoPOS terminal simulator | `apps/copos_sim/` | `../copos-sim` (`copos_sim_db`, `copos_sources`) | **33/33** |
| CoPOS file bridge | `apps/copos_bridge/` | `../copos-bridge` (`translator`, `normalize`, `copos_formats`, `store`, `backups`, optional `copos_amend`) | **34/34** |
| Shared framework + workflow UI | `suiteqt/` → `tests/` | — | **32/32** (18 framework + 14 workflow UI) |
| Cross-app integration | `tests/test_integration.py` | all four ports chained end-to-end | **4/4** |
| **Total** | | | **319/319 passing** |

Every suite runs headless (`QT_QPA_PLATFORM=offscreen`) against synthetic temp
SQLite fixtures — no real store data, no network calls, no secrets. All four
upstream repos remain clean/unchanged.

Git history: `ef9352b` initial ports → `442dacb` parity wave 1 → `bca2d39`
wave 2a modules → `b990259` wave 2b (inventory app-core wiring + all-databases
+ lookup queue + image/GS1 details + Move to / inline category editor /
CloudAgent wiring). See `git log`.

## Quick start

```bash
cd pyside6-conversion

./run.sh spoilage               # first run copies safe demo data into apps/spoilage/data/
./run.sh inventory              # auto-seeds a synthetic demo registry in apps/inventory/data/
./run.sh copos-sim              # blue-screen terminal simulator (use --demo to seed)
./run.sh copos-bridge           # Export → CoPOS / Import ← CoPOS / Amend CoPOS DB tabs

./scripts/run_tests.sh          # all 319 tests offscreen
```

Each app accepts `--help` for DB/path flags. The shared venv `.venv/` (Python
3.14 + PySide6 6.12) is gitignored; `run.sh` bootstraps it if missing.

Upstream repos are found as siblings of this folder; override with env
`INVENTORY_REPO`, `SPOILAGE_REPO`, `COPOS_SIM_REPO`, `COPOS_BRIDGE_REPO`, or
`SUITE_ROOT`.

## What exists

- **`suiteqt/`** — shared layer: light macOS `theme`, generic `models`
  (`Column`/`ListTableModel`/sort helpers), `widgets` (`ActivityLog`, KPI cards,
  status-pill delegate), `scan` (`ScannerBurstFilter`), `dialogs`
  (`BaseDialog`, `PromptDialog`, `TextReportDialog`), `workers`
  (`FunctionWorker`), `workflow_ui` (full login/inbox/tasks/activity/users/
  access-log window), `upstream` repo loader.
- **`apps/spoilage/`** — full Spoilage Tracker parity: merged listing, delivery/
  inventory-check/throw-away/audit/details-notes/undo/expiring-report, stock
  parity mirror, workflow identity/roles/permissions/badge/source filtering,
  recipients dialog local + cloud schedule sync, email/sync workers, 15s
  scheduler (scheduled email + auto/pull sync), final shutdown sync, deep links.
- **`apps/inventory/`** — full Barcode Inventory parity: registry + Edit
  databases, All databases read-only view, scan + background persisted lookup
  queue (per-DB FIFO, resume, queue status label, retries), product details with
  image/GS1 actions + optional thumbnail, details/edit/manual add/delete, undo,
  Audit catalog + 3-stage Audit inventory override (spoilage dated stock + deep
  link), **Move to:** bulk move to another aisle DB (dialog + Live Mode +
  cloud move enqueue), **inline Category cell editor** (single/double click
  dropdown, Escape cancels) and multi-select quick category combo, CoPOS
  populate, manage categories rename/delete, price batches, category changes,
  full data-quality & enrichment UI (duplicates/missing/GS1, cross-aisle +
  external previews, cloud edit enqueue), shared workflow UI/permissions,
  Sync Data dialog, Live Mode/LiveInventoryDB, local-mode **CloudAgent**
  background pull/outbox wiring + event status/refresh + exit merge, export
  CSV/JSON.
- **`apps/copos_sim/`** — CoPOS blue-screen terminal simulator parity: source
  switch (read/write CoPOS ⇄ read-only App), menus/command prompt, register
  (ring/qty/price override/tenders/return/void/price check), items CRUD/search/
  sort/merge, categories, inventory, pricing, locations, reports, import/export/
  backup/constants/replace-text/calculator/help.
- **`apps/copos_bridge/`** — three-tab parity: Export → CoPOS (scope, mapping
  editor + overrides, preview, ITMCAT/ITEMS###/IPTMP### + ZIP, add-to-import),
  Import ← CoPOS (files/kind detection/XLSX, field presets, preview/apply with
  backups, counts compare/apply), Amend CoPOS DB (preview/ack/apply/backups
  restore/delete/prune; self-disables if upstream `copos_amend` unavailable).

## Remaining gaps (handoff)

- Online lookup / image fetch are **opt-in** (`--online` or injected
  provider/`fetch_image`); default is offline/safe.
- CoPOS bridge: desktop-local only (no cloud path); depends on local-WIP
  `copos_amend.py` (tab disables if absent). CoPOS sim deliberate deviations are
  documented in `apps/copos_sim/README.md` (native dialogs covered via methods,
  price-override input extra, layout approximations).
- No `--shot` screenshot helper; packaging and porting the ports back into
  upstream repos / monorepos are next (see `docs/PORTING.md`).

## Parity & integration verification

- Per-port suites drive real window/dialog methods and compare against direct
  upstream API calls (export files byte-for-byte, DB rows, CAS/rev, stock parity,
  sort/validation/undo semantics).
- `tests/test_integration.py` chains ports via isolated subprocess workers
  (`tests/_helpers/port_ops.py`): inventory → bridge export/amend → CoPOS DB →
  simulator sale; inventory ⇄ spoilage stock parity → dated stock → audit
  override → deep link; all CLI `--help`; all upstream imports.
- `docs/PARITY.md` has the updated per-app matrix/test totals; `docs/PORTING.md`
  describes merging back into upstream, monorepos, `.deb` and Windows builds;
  `docs/GUI_FEATURE_IDEAS.md` lists ranked PySide6 UX follow-ups.

## Repo hygiene / data safety

- Public-safe: synthetic 999-prefixed GTINs, `example.invalid` domains only;
  no real store data, secrets, emails, or absolute local paths.
- Runtime data lives in ignored `apps/*/data/`; `.gitignore` covers `*.db`,
  `**/data/`, `.venv`, `__pycache__`, `**/results/`.
- No tests/app starts hit the network. Upstream repos remain owned by their
  originals; only `suiteqt` + app UI code live here.
