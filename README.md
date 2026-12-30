# Grocery Suite — PySide6 Conversion

Staging repo for porting the Grocery Suite desktop apps from Tkinter to
**PySide6 (Qt 6 Widgets)**. The four original desktop apps were rebuilt as Qt
UIs in `apps/` while **reusing the untouched upstream data/logic modules
read-only**, then ported back into their upstream repos and synced into both
monorepos (2026-12-24). Staging remains the reference/regression baseline.

> Repo: `github.com/Punkmaxxx/pyside6-conversion` (public). License:
> AGPL-3.0-or-later.

## Override cloud sync staging parity (2026-12-30 — latest)

- Staging `apps/inventory/cloud_ui.py` mirrors the upstream Sync Data **Override cloud with local (push deletes & moves)** mode (confirmation + `override_cloud_catalog` dispatch); staging inventory tests **195/195** (new sync override test; upstream Qt **199/199**, Tk **185/185**, web **168/168**). Upstream `cloud_sync.py`/`cloud_agent.py` changes are consumed read-only as usual; staging inventory UI tests now import the flat staging `app`/`models` rather than resolving the upstream `inventory_qt` package.

## Shared UserEditor permission toggles (2026-12-30)

- `suiteqt/workflow_ui.py` UserEditor now shows the full grouped per-user permission catalog (27 toggles from `workflow_client.PERMISSION_CATALOG`), role-default presets for Admin/Manager/Staff/Read-only, reset-to-role-defaults on role change (+ button), and submits `permissions` overrides in create/update payloads. Synced into barcode-inventory, spoilage-tracker, copos-bridge, copos-sim. Tested by barcode-inventory `suiteqt` **55/55** and app Qt suites (barcode inventory **198/198**, spoilage **59/59**, bridge **42/42**, sim **39/39**).

## Local↔web parity wave (2026-12-28)

- Staging `apps/inventory/app.py` mirrors upstream desktop Product ▾ **+1 Qty / −1 Qty** actions; staging inventory tests **194/194**. Web parity changes live in upstream `spoilage-tracker/web`.

## Current status (verified December 24, 2026)

| App | Port | Upstream data layer (read-only) | Tests |
|---|---|---|---|
| Spoilage Tracker | `apps/spoilage/` | `../spoilage-tracker` (`spoilage_db`, `inventory_parity`, `spoilage_mail`, `spoilage_sync`, `workflow_client`) | **59/59** |
| Barcode Inventory scanner | `apps/inventory/` | `../barcode-inventory` (`inventory_db`, `data_quality`, `spoilage_bridge`, `workflow_client`, `cloud_sync`, `cloud_agent`) | **195/195** |
| CoPOS terminal simulator | `apps/copos_sim/` | `../copos-sim` (`copos_sim_db`, `copos_sources`) | **39/39** |
| CoPOS file bridge | `apps/copos_bridge/` | `../copos-bridge` (`translator`, `normalize`, `copos_formats`, `store`, `backups`, optional `copos_amend`) | **42/42** |
| Shared framework + workflow UI | `suiteqt/` → `tests/` | — | **50/50** (36 framework + 14 workflow UI) |
| Cross-app integration | `tests/test_integration.py` | all four ports chained end-to-end | **4/4** |
| **Total** | | | **389/389 passing** |

Every suite runs headless (`QT_QPA_PLATFORM=offscreen`) against synthetic temp
SQLite fixtures — no real store data, no network calls, no secrets. The
upstream data modules remain unchanged.

**Port-back landed (2026-12-24).** Each port now lives in its upstream repo as
a sibling package with a vendored byte-identical `suiteqt/` copy, and the app
launchers (`scanner_app.py`, `spoilage_app.py`, `sim_app.py`, `bridge_app.py`)
default to Qt while keeping `--legacy-tk` / `GROCERY_UI=tk` for one release:

| Repo | Port package | Commit | Suites (data/Tk + Qt + suiteqt) |
|---|---|---|---|
| `barcode-inventory` | `inventory_qt/` | `7d21599` + GUI wave | 179 + 193 + 54 |
| `spoilage-tracker` | `spoilage_qt/` | `8569774` + GUI wave | 60 + 53 + 54 |
| `copos-sim` | `copos_sim_qt/` | `bd41f11` + GUI wave | 42 + 39 + 54 |
| `copos-bridge` | `copos_bridge_qt/` | `9fea023` + GUI wave | 56 + 40 + 54 |

**GUI feature wave (2026-12-24):** multi-select bulk actions (#11), expiry
dashboard cards (#14), inline price/quantity editing (#16), compact dropdown
toolbar menus (#16a), and the shared Settings dialog with light/dark/system
theme + table font/preferences (#20). `suiteqt/preferences.py` (Preferences +
SettingsDialog) and `suiteqt.widgets.InlineEditDelegate` / `menu_button` /
`add_menu_action` are shared across the four apps; inventory and spoilage
toolbars are now grouped dropdown sets; spoilage adds painted 7-day bars,
red-flag and waste-trend cards with click-to-filter; CoPOS Sim item list
supports multi-select delete/CSV export. **Readability/space polish:** brighter
dark-mode secondary/disabled text, theme-registered pill/row-tint colors that
swap live (`register_theme_variants`), compact spoilage two-row header, and a
collapsible Activity Log (**Hide log / Show log**, persisted in QSettings) in
inventory, spoilage and bridge.

Monorepos synced and audited: `grocerystack` (all four apps, all Qt suites plus
web 122/122); `groceryslim` (POS-free: CoPOS populate excluded, POS-free
overrides under `slim-overrides/`, Qt suites 169 inventory + 53 spoilage + 53
suiteqt, slim web 93/93; packaging 13 + 10 tests). Packaged-install path env
overrides are shared with upstream (`BARCODE_DB_DIR`, `BARCODE_SYNC_CONFIG`,
`WORKFLOW_SESSION_PATH`, `SPOILAGE_MAIL_CONFIG`, `SPOILAGE_SYNC_CONFIG`,
`SPOILAGE_STORE`, `SPOILAGE_REFERENCE_DIR`, `SPOILAGE_CLOUD_CONFIG`).

Git history (staging): `ef9352b` initial ports → `442dacb` parity wave 1 →
`bca2d39` wave 2a modules → `b990259` wave 2b (inventory app-core wiring +
all-databases + lookup queue + image/GS1 details + Move to / inline category
editor / CloudAgent wiring) → final finalization docs commit. See `git log`.

## Quick start

```bash
cd pyside6-conversion

./run.sh spoilage               # first run copies safe demo data into apps/spoilage/data/
./run.sh inventory              # auto-seeds a synthetic demo registry in apps/inventory/data/
./run.sh copos-sim              # blue-screen terminal simulator (use --demo to seed)
./run.sh copos-bridge           # Export → CoPOS / Import ← CoPOS / Amend CoPOS DB tabs

./scripts/run_tests.sh          # all 388 tests offscreen
```

Each app accepts `--help` for DB/path flags. The shared venv `.venv/` (Python
3.14 + PySide6 6.12) is gitignored; `run.sh` bootstraps it if missing.

Upstream repos are found as siblings of this folder; override with env
`INVENTORY_REPO`, `SPOILAGE_REPO`, `COPOS_SIM_REPO`, `COPOS_BRIDGE_REPO`, or
`SUITE_ROOT`.

## What exists

- **`suiteqt/`** — shared layer: modern-minimal Graphite + Teal `theme`
  (light/dark/system; follows GNOME font family + point size +
  `text-scaling-factor` via `gsettings`; env overrides
  `SUITEQT_UI_FONT`, `SUITEQT_MONO_FONT`, `SUITEQT_FONT_PT`,
  `SUITEQT_FONT_SCALE`), generic `models`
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
  Audit lost tags + Audit product catalog + 3-stage Audit inventory override (spoilage dated stock + deep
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

- Online lookup is the **default** for the CLI (matching legacy Tk); `--offline`
  disables network lookups, and injected `lookup_provider` / `fetch_image` keep
  tests network-free. Online product-image fetch is wired when offline is not
  forced. The Qt header renders pending lookups as a teal `Lookup queue:
  <Database> — N pending` pill with per-aisle tooltip counts.
- CoPOS bridge: desktop-local only (no cloud path); depends on local-WIP
  `copos_amend.py` (tab disables if absent). CoPOS sim deliberate deviations are
  documented in `apps/copos_sim/README.md` (native dialogs covered via methods,
  price-override input extra, layout approximations).
- No `--shot` screenshot helper in staging (upstream spoilage/inventory Qt
  apps include it). **Port-back and monorepo sync are done**; remaining work is
  packaging (Ubuntu `.deb` PySide6 runtime/data-root split, first-run wizard,
  Windows PyInstaller onedir + Inno Setup CI) and retiring the Tk escape hatch
  after field sign-off (see `docs/PORTING.md`).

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
- No tests/app starts hit the network. Upstream data modules remain owned by
  their originals; the same Qt UI code now also lives in each upstream repo
  (plus `suiteqt/`) as the port-back result, and this staging repo stays as the
  reference suite.