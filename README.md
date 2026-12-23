# Grocery Suite — PySide6 Conversion

Staging repo for porting the Grocery Suite desktop apps from Tkinter to
**PySide6 (Qt 6 Widgets)**. The four original desktop apps are rebuilt as Qt
UIs in `apps/` while **reusing the untouched upstream data/logic modules
read-only** — no existing repo is modified, forked, or synced from here.

> New repo: `github.com/Punkmaxxx/pyside6-conversion` (private staging).
> License: AGPL-3.0-or-later (same as the suite).

## Current status (verified December 22, 2026)

| App | Port | Upstream data layer (read-only) | Tests |
|---|---|---|---|
| Spoilage Tracker | `apps/spoilage/` | `../spoilage-tracker` (`spoilage_db`, `inventory_parity`, `spoilage_mail`, `spoilage_sync`) | **21/21** |
| Barcode Inventory scanner | `apps/inventory/` | `../barcode-inventory` (`inventory_db`, `data_quality`, `spoilage_bridge`) | **28/28** |
| CoPOS terminal simulator | `apps/copos_sim/` | `../copos-sim` (`copos_sim_db`, `copos_sources`) | **26/26** |
| CoPOS file bridge | `apps/copos_bridge/` | `../copos-bridge` (`translator`, `normalize`, `copos_formats`, `store`, `backups`, optional `copos_amend`) | **26/26** |
| Shared framework | `suiteqt/` | — | **18/18** |
| Cross-app integration | `tests/test_integration.py` | all four ports chained end-to-end | **4/4** |
| **Total** | | | **123/123 passing** |

Every suite runs headless with `QT_QPA_PLATFORM=offscreen` against synthetic
temp SQLite fixtures (no real store data, no network). The upstream repos were
left unchanged; `barcode-inventory`, `spoilage-tracker`, `copos-sim` and
`copos-bridge` show no changes from this work.

## Quick start

```bash
cd pyside6-conversion

./run.sh spoilage               # first run copies safe demo data into apps/spoilage/data/
./run.sh inventory              # auto-seeds a synthetic demo registry in apps/inventory/data/
./run.sh copos-sim              # blue-screen terminal simulator (use --demo to seed)
./run.sh copos-bridge           # Export → CoPOS / Import ← CoPOS / Amend CoPOS DB tabs

./scripts/run_tests.sh          # all suites offscreen (123 tests)
```

Each app also accepts `--help` for explicit DB/path flags. The shared venv
`.venv/` (Python 3.14 + PySide6 6.12) is gitignored; `run.sh` bootstraps it if
missing (via `uv` or `venv` + pip).

Upstream repos are found as siblings of this folder (`../barcode-inventory`,
`../spoilage-tracker`, `../copos-sim`, `../copos-bridge`); override with env
`INVENTORY_REPO`, `SPOILAGE_REPO`, `COPOS_SIM_REPO`, `COPOS_BRIDGE_REPO`, or set
`SUITE_ROOT`.

## What exists

- **`suiteqt/`** — shared PySide6 layer:
  `theme.py` (light macOS-inspired `PAL`/QSS + `apply_theme`), `models.py`
  (generic `Column`/`ListTableModel`, sort/table helpers), `widgets.py`
  (`ActivityLog`, `KpiCard`, `StatusPillDelegate`, label/button factories),
  `scan.py` (`ScannerBurstFilter` for HID barcode wedges), `dialogs.py`
  (`BaseDialog`, `PromptDialog`, `TextReportDialog`), `workers.py`
  (`FunctionWorker`/`start_worker` QThread helper), `upstream.py` (locates +
  imports sibling upstream repos and locates their paths).
- **`apps/spoilage/`** — full staging / inventory-check / throw-away /
  audit-stock / details-notes / undo / expiring-report workflow, parity mirror
  onto Barcode Inventory DBs, report-email recipients dialog + send worker,
  cloud/GitHub sync worker. Workflow roles/inbox and the automatic background
  tick are the remaining gaps (see app README).
- **`apps/inventory/`** — labeled database registry (New/Edit databases with
  reorder/copy/rename/delete, Default protected), scan flow with pluggable
  lookup (offline default, `--online` opt-in), product details/edit/manual
  add/delete, undo history, Audit catalog marks/anomalies, 3-stage Audit
  inventory override reading spoilage dated stock + Spoilage-check deep link,
  data-quality dialog, export CSV/JSON. Price batches, category changes,
  workflow, cloud Sync Data, CoPOS populate and manage-categories
  rename/remove are clearly-labelled stubs (see app README).
- **`apps/copos_sim/`** — CoPOS blue-screen terminal look over `CoPOSSim`:
  source bar (`copos` read/write ⇄ `app` read-only), numbered menus + command
  prompt, register (ring/qty/price override/sale price windows/tenders/return/
  void/price check), items CRUD/search/sort/merge, categories, inventory
  counts, pricing/margin, locations, reports, import/export/backup/counts/
  calculator/help.
- **`apps/copos_bridge/`** — three-tab bridge over upstream translator/store/
  backup logic: Export → CoPOS (source scope, category mapping editor +
  auto-map/reset, preview, ITMCAT/ITEMS###/IPTMP### generation, ZIP, add to
  import), Import ← CoPOS (file kinds, field presets, preview/apply with
  backups, counts compare/apply), Amend CoPOS DB (preview, ack gate, backup,
  backups dialog restore/delete/prune; self-disables if upstream local-WIP
  `copos_amend` is unavailable).

## Parity & integration verification

- Each port's tests compare UI outcomes against direct calls to the same
  upstream APIs (export files byte-for-byte, DB rows, CAS/rev, stock parity
  fields, sort semantics, validation messages).
- `tests/test_integration.py` chains the ports through isolated subprocess
  workers (`tests/_helpers/port_ops.py`):
  1. inventory port creates an aisle DB + product → CoPOS bridge exports
     CoPOS files → amends them into a CoPOS DB (with backup) → simulator port
     lists, rings and tenders the new item.
  2. inventory port product → spoilage port logs shelf+backstock lots → stock
     parity mirrors into the inventory DB → inventory port reads spoilage
     dated stock, performs a 3-stage audit override, and emits the Spoilage
     check deep link + desktop args.
  3. every port's CLI `--help` runs clean; all four upstream data layers
     resolve and import.

See [`docs/PARITY.md`](docs/PARITY.md) for the per-app feature/stub matrix and
[`docs/PORTING.md`](docs/PORTING.md) for the downstream integration plan (how
these ports flow back into `barcode-inventory`, `spoilage-tracker`, `copos-sim`,
`copos-bridge`, `grocerystack`/`groceryslim`, `.deb` packaging and Windows
executables).

## Suggested GUI features for later

[`docs/GUI_FEATURE_IDEAS.md`](docs/GUI_FEATURE_IDEAS.md) lists pragmatic
PySide6 features enabled by the new stack, ranked by effort: status pills
everywhere, QSettings window/column persistence, Ctrl+F / shortcut layer,
column show/hide/reorder, copy cell/row, non-blocking toasts, dark-mode toggle,
CSV/CoPOS drag-and-drop, multi-select bulk actions, saved filter chips,
expiry dashboard/tray alerts, inline cell editing, print-to-PDF, and an
optional unified suite shell. Start with the quick wins; defer the suite shell
until ports are merged upstream.

## Repo hygiene / data safety

- Public-safe: only synthetic products/UPCs and placeholder invalid domains
  (`example.invalid`) appear in code, tests and docs.
- Runtime data goes to ignored `apps/*/data/` (SQLite backups of local data or
  auto-seeded synthetics) — never committed; `*.db`, `**/data/`, `.venv`,
  `__pycache__`, `**/results/` are in `.gitignore`.
- No tests or app starts touch the network. The inventory `--online` flag is
  opt-in for the upstream lookup chain; cloud sync/email are only invoked by
  explicit actions against configured config paths.
- Upstream data/logic modules remain owned by their original repos; `suiteqt`
  and each app's UI files are the only code added here.
