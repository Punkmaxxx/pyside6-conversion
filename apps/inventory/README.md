# Barcode Inventory — PySide6 port

PySide6 (Qt 6 Widgets) port of the Barcode Inventory scanner desktop app inside
`pyside6-conversion/apps/inventory`. The data layer is **not** reimplemented:
it imports the unchanged upstream pure-Python modules from the sibling
`barcode-inventory` repo (`inventory_db`, `data_quality`, `spoilage_bridge`,
`workflow_client`, `cloud_sync`) through `suiteqt.upstream`, and only the UI
layer is new. Tk UI modules (`scanner_app.py`, `data_quality_ui.py`,
`price_batches_ui.py`, `category_changes_ui.py`, `workflow_ui.py`,
`copos_populate_ui.py`) are never imported. The workflow window itself is the
shared PySide6 port in `suiteqt/workflow_ui.py`.

No Tk UI, no network by default, no real store data or local paths in this
folder. Nothing in the upstream repos is modified.

## Run it

From the `pyside6-conversion` repo root:

```bash
# normal desktop launch (needs a display)
.venv/bin/python apps/inventory/app.py
# or
./apps/inventory/run.sh
```

On first launch with the default registry the app auto-seeds a clearly-labelled
synthetic demo (`Default` + `Demo aisle`) inside the git-ignored
`apps/inventory/data/databases/` folder. That folder is never committed.

CLI flags:

```
--db PATH              single aisle SQLite database (overrides labeled registry)
--databases-dir DIR    labeled database registry folder
                       (default: apps/inventory/data/databases, git-ignored)
--label NAME           labeled database to open (e.g. an aisle)
--spoilage-db PATH     optional local Spoilage Tracker SQLite store used by
                       Audit inventory dated-stock comparison
--offline              offline mode — default true; no network lookups
--online               opt-in: use the upstream online lookup chain
--workflow-session PATH  workflow session cache file (default:
                       apps/inventory/data/workflow-session.json, git-ignored)
--cloud-config PATH    cloud sync config file (default:
                       apps/inventory/data/cloud-sync.json, git-ignored)
```

Optional demo helper (copies sibling upstream SQLite DBs into ignored `data/`
via the SQLite backup API; upstream files are opened read-only):

```bash
.venv/bin/python apps/inventory/prepare_demo.py [--force] [--spoilage]
```

## Implemented features

- **Main window** (light macOS-inspired `suiteqt` theme): header with database
  label, audit-mode indicator and live stats line
  (`N products · M identified · U units on hand`); database dropdown + New
  database… + Edit databases…; toolbar; scan row; search row; quick category /
  discontinued row; 9-column sortable product table; timestamped activity log
  with Clear; selection-dependent action buttons (Details…, Re-lookup, +1 Qty,
  −1 Qty, Delete).
- **Labeled database registry** via upstream `DatabaseRegistry`: open/switch
  labels, New database prompt, and `Edit databases…` dialog (list, Move up /
  Move down with persisted `order.json`, Copy database to numbered clone, Clear
  entries with confirm, Rename…, Delete… with confirm; **Default protected** from
  rename/delete; deleting the current database switches away first).
- **Scanning** through the scan entry (`Return` / Add) and keyboard-wedge
  bursts via `suiteqt.scan.ScannerBurstFilter`; pluggable lookup provider
  interface (`lookup_provider(code) -> info, hits`). Default provider is an
  offline stub returning `not_found`, so tests and normal use never hit the
  network. Existing `found` rows increment quantity (`record_scan`), unknown
  codes are saved immediately as `not_found` and then looked up.
- **Product table**: columns `UPC/EAN, Product, Brand, Category, Size, SRP,
  Cost, Qty, Database` with upstream sort semantics (case-insensitive text,
  numeric qty/srp/cost); amber not-found tint unless `manually_populated=1`;
  `DISCONTINUED · ` title prefix; discontinued rows stay in the database;
  Audit catalog green (new) / orange (unscanned) highlights; search filter;
  double-click opens details.
- **Product details dialog** (DetailPopover equivalent): all upstream editable
  fields (title, brand, vendor, category preset combo, size, GPC category,
  image URL, SRP, cost, shelf stock, back stock, quantity on hand, discontinued,
  manually_populated, description, allergens, ingredients, nutrition JSON);
  live **Shelf + Back must equal quantity** stock warning; numeric/negative/JSON
  validation; save sends only changed fields with CAS `base_fields` through
  `InventoryDB.update_fields`; delete with confirm callback.
- **Manual add product dialog**: create a row by hand with stock split defaults
  (blank shelf/back derives shelf=quantity, back=0); duplicate UPC refused.
- **Undo history dialog**: last 10 edits for the desktop user from
  `edit_history`, multi-select, undo via `InventoryDB.undo_history_entries`,
  conflict messages surfaced; verified parity by reopening with upstream
  `InventoryDB`.
- **Export CSV / JSON** (`export_to(path, kind)` testable + file dialog UI):
  CSV uses `ALL_FIELDS` + `csv_safe` formula neutralization; JSON writes
  `all_products()`.
- **Audit catalog mode**: toggle, `_audit_marks_for` / `_mark_audit_scan` /
  `_audit_rows` semantics against the current DB; existing UPCs ignored with
  quantity unchanged and marked scanned; new UPCs added and marked new;
  **Anomalies** dialog listing New / Missing with Reset audit marks.
- **Audit inventory mode**: scanning an existing item opens the 3-stage
  **Override stock count** dialog — entry → confirm (old→new split + spoilage
  dated stock) → **Spoilage check needed** when the new total conflicts with
  dated stock or spoilage could not be checked. Nothing saves until Confirm
  override; Cancel/Escape/close discard; Back returns to entry; a scanner burst
  queues the next UPC after confirmation. Spoilage dated stock is read from an
  optional temp/local store path via upstream `spoilage_bridge.spoilage_stock_for`
  (unavailable when `--spoilage-db` is not configured; never defaults to a real
  store DB). **Open Spoilage check ↗** builds the web deep link
  (`/spoilage/?inventory_check=…&shelf=…&backstock=…&total=…`) and desktop CLI
  args (`--inventory-check … --shelf … --backstock … --total …`) and hands them
  to a pluggable callback; default logs the link with a placeholder base URL
  (`https://spoilage.example.invalid`, configurable via `spoilage_base_url`).
  No external app is launched.
- **Data quality dialog** (minimal functional subset using upstream
  `data_quality`): cross-database report of duplicates, missing vendor/cost/
  category, invalid GTINs; **Fill empty fields from other aisles** uses
  `build_cross_aisle_preview` + `recheck_proposal` and never overwrites a filled
  field; **Open selected product** jumps to that database row.
- **Category presets**: upstream `CategoryRegistry` (`categories.json` in the
  registry folder) with Add category prompt; details dialog uses the preset
  combo.
- **Stock parity**: every stock change goes through upstream `InventoryDB`
  (`record_scan`, `set_quantity`, `update_fields`), so shelf/back/quantity
  splits and the edit history stay compatible with the Tk app and the web/D1
  side; re-opening the database file with upstream `InventoryDB` returns the
  same rows/fields.
- **Workflow window + permissions (wave 1)**: header **Workflow…** button opens
  the shared non-modal PySide6 `suiteqt.workflow_ui` window (sign-in/session
  panel, Inbox, Tasks + notes/@mentions, Activity, Users/aisles, Access log)
  with `open_workflow_window(parent, client, on_identity, app_name,
  on_open_price_batches, on_open_category_changes)`. The app owns an upstream
  `WorkflowClient` (injectable via `workflow_client=`) with a temp/CLI session
  path; the cached identity is restored offline at startup and switches to the
  first allowed aisle. Header badge shows `Workflow: <name> (<role>)` (+
  `· offline identity`). Per-aisle access (`none/read/write/manage`) and the
  upstream permission keys/defaults (`canWriteInventory`,
  `canAmendInventory`, `canDeleteInventory`, `canEditProductMetadata`,
  `canManageDatabases`, `canAddCategory`, `canSyncWrite`, `canAuditCatalog`,
  `canAuditInventory`, `canRelookup`, `canExport`, `canManageUsers`, …) gate
  buttons (scan/Add, New/Edit databases, Add category, Sync Data, Live Mode,
  audit modes, Undo, export, action buttons, category combo, discontinued
  checkbox, details) and every service action with the same read-only /
  no-access / permission-denied log messages. Price batches… / Categories…
  hooks call the app's remaining stubs for now. `_on_workflow_identity`
  updates identity, badge, controls and refresh; `_open_workflow_ui` reuses and
  refreshes an existing visible window.
- **Sync Data dialog (wave 1)**: toolbar **Sync Data** opens the exact upstream
  four modes (Merge both ways / Add local new items to cloud only / Bring
  cloud new items into local only / Wipe local & refresh from cloud) with
  Cloud URL + Sync token fields prefilled from `cloud_sync.load_cloud_config`
  (override via `cloud_config_path=` / `--cloud-config`, never the real
  upstream config in tests), helper note, Run Sync validation, confirm before
  wipe, `save_cloud_config` to the configured path, `suiteqt.workers`
  background run with progress→status polling, logs
  `Sync Data — <summary>` / `Sync Data (<mode>) failed: …`, hooks
  `_cloud_sync_before_wipe` / `_cloud_pause_for_manual` /
  `_cloud_resume_after_manual`, reopen DB after success/wipe failure, and
  disables while Live Mode is on. Cloud functions come from injectable
  `cloud_api` (default upstream `cloud_sync`; fakes in tests).
- **Live Mode / LiveInventoryDB (wave 1)**: toolbar **Live Mode** requires
  configured cloud URL/token (`load_cloud_config`), exports the cloud catalog,
  builds a temp `live-mirror` registry and switches the app to it; mutations go
  through `LiveInventoryDB(InventoryDB)` → `_live_update_fields` /
  `_live_set_quantity` / `_live_delete_product` (`live_request` PATCH/DELETE
  with `base_rev`, `base_fields`, `op_id`, conflict prompt
  `LiveConflictDialog` keep/force/safe-field retry, mirror import, exact live
  logs). Scans use `/api/inventory/scan` (audit flags, conflict keep/force,
  audit ignored/new, lookup queued), re-lookup uses `/api/inventory/relookup`,
  and a single-shot `QTimer` polls `live_refresh_mirror` every 30 s (paused
  while resolving/modal, rescheduled on error). The Live Mode button shows
  `Live Mode: ON`, the window title gains `· LIVE MODE`, New/Edit databases /
  Add category / Sync Data are disabled, and toggling off (requires no pending
  scans) restores the local registry/DB, buttons and title. Local databases
  are never modified; close stops timers/agent and leaves local rows intact.

## Wave 1 upstream parity coverage

| Area | Upstream source | PySide6 port |
|---|---|---|
| Workflow window (login/session, Inbox, Tasks + notes/@mentions, Activity, Users/aisles, Access log, TaskEditor, UserEditor, hooks) | `barcode-inventory/workflow_ui.py` (shared module) | `suiteqt/workflow_ui.py` PySide6 port + `tests/test_workflow_ui.py` |
| Workflow identity + per-aisle/permission gating, badge, cached session restore | `scanner_app.py` workflow sections / `workflow_client.py` | `apps/inventory/app.py` + bridge `workflow_client` |
| Sync Data dialog (4 modes, config, worker progress polling, wipe confirm, logs, reopen DB) | `scanner_app.py` `SyncDataDialog` / `cloud_sync.py` | `apps/inventory/cloud_ui.py` `SyncDataDialog` + app hooks |
| Live Mode + mirror DB + conflict dialog + polling refresh | `scanner_app.py` `LiveInventoryDB`, `LiveConflictDialog`, `_live_*` | `apps/inventory/cloud_ui.py` + `app.py` `_live_*` with injectable `cloud_api` |

## Clearly-labelled stubs / gaps (remaining later-wave items)

Menu/Tools actions with tooltip `not wired in PySide6 port yet — no network calls.`;
invoking each logs that message and appends to `stub_log` without touching the
network:

- **Price batches…** — stub (upstream module is Tk UI; workflow hook wired).
- **Category changes…** — stub (upstream module is Tk UI; workflow hook wired).
- **Populate from CoPOS…** — stub (upstream module is Tk UI + CoPOS; not ported).
- **Manage categories…** — stub (add category is functional via the
  `＋ Add category` prompt; rename/remove UI is not ported).

Other deliberate gaps:

- Lookup is synchronous with a single pluggable provider. There is no
  background lookup queue worker; each scan performs the provider call inline
  and clears the local `pending_lookups` marker (marked `lookup_attempted_at`).
  `--online` opts into upstream `lookup_chain`; default is offline.
- No image thumbnail fetch, no GS1 browser link, no "Move to database…"
  bulk-category UI, no all-databases view.
- Data quality external online enrichment and duplicate removal are not ported
  (cross-aisle fill + jump-to-product are).
- Background `cloud_agent` auto-pull and exit-time merge are not ported; Sync
  Data runs manually and Live Mode is synchronous (cloud calls are injectable;
  `_cloud_pause_for_manual` / `_cloud_resume_after_manual` / `_stop_cloud_agent`
  hooks are in place for a future agent).
- No `--shot` screenshot helper and no packaging.

## Upstream modules reused

- `inventory_db.InventoryDB`, `DatabaseRegistry`, `CategoryRegistry`,
  `coerce_flag_safe`, `csv_safe`, `is_valid_gtin`, `normalize_code`,
  `slugify`, `display_label`, `lookup_chain` (only opt-in `--online`),
  `ALL_FIELDS`, `EDITABLE_FIELDS`, `MAX_QUANTITY`, `DEFAULT_CATEGORIES`
- `data_quality.analyze_products`, `build_cross_aisle_preview`,
  `recheck_proposal`
- `spoilage_bridge.spoilage_stock_for`
- `workflow_client.WorkflowClient`, `WorkflowError`, `ROLE_LABELS`,
  `TASK_TYPES`/`TASK_STATUSES`/`TASK_PRIORITIES`/`ACCESS_LEVELS`,
  `access_for_slug`, `access_for_label`, `display_name_from_identity`,
  `username_from_identity` (workflow UI lazily imports it via `suiteqt.workflow_ui`)
- `cloud_sync.CloudConfig`, `CloudSyncError`, `CloudConflictError`,
  `DEFAULT_CLOUD_URL`, `load_cloud_config`, `save_cloud_config`,
  `push_local_additions`, `pull_cloud_additions`, `merge_catalogs`,
  `wipe_local_refresh`, `summarize_result`, `export_cloud_inventory`,
  `live_refresh_mirror`, `live_request`

## Tests

```bash
cd pyside6-conversion
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s apps/inventory/tests -v
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -p 'test_workflow_ui.py' -v
```

Result: **apps/inventory 49 tests — OK** and **workflow UI 14 tests — OK**
(Qt offscreen, tempfile databases/config/session paths, fakes for workflow
client and cloud ops, no network, no real store data). Coverage includes the
original 28 behaviors (registry, scanning, details, manual add, delete,
search/sort/audit modes, undo, export, data quality, CLI/demo, parity
round-trip, remaining stubs with sockets blocked) plus workflow permission
keys/defaults, badge/identity callbacks, cached session restore, blocked
actions/logs, allowed actions, workflow window opener contract + reuse, Sync
Data modes/config/validation/worker/confirm/error/reopen, and Live Mode
toggle/mirror/scan/edit/delete/conflict/relookup/polling/close with fake cloud
operations.

## File map

| File | Purpose |
|---|---|
| `app.py` | `InventoryMainWindow` + CLI (`build_parser`, `main`, demo seed, offline provider), workflow identity/permissions + sync/live handlers |
| `dialogs.py` | Product details, Edit databases, Audit inventory override, Undo history, Audit anomalies, Manual add, Data quality |
| `cloud_ui.py` | `SyncDataDialog`, `LiveConflictDialog`, `LiveInventoryDB` |
| `models.py` | Table columns, row tints/tags, sort/filter helpers, anomaly/DQ rows, deep-link/args builders |
| `bridge.py` | Loads upstream `inventory_db`, `data_quality`, `spoilage_bridge`, `workflow_client`, `cloud_sync` via `suiteqt.upstream` |
| `prepare_demo.py` | Optional SQLite-backup copy of sibling upstream DBs into git-ignored `data/` |
| `tests/test_inventory_port.py` | 49 offscreen tests |
| `../../tests/test_workflow_ui.py` | 14 offscreen tests for `suiteqt.workflow_ui` |
| `run.sh` | Launcher wrapper |
| `.gitignore` | Ignores `data/` and caches |
