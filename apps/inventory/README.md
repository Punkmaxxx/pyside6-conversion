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
--copos-db PATH        optional CoPOS sim SQLite store for Populate from CoPOS
                       (default: local copos-sim.db copy/read-only fallback)
--offline              force offline mode (no network lookups); online lookup
                       is the default matching the legacy Tk app
--online               use the upstream online lookup chain (default; kept
                       for compatibility)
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

- **Main window** (modern-minimal Graphite + Teal `suiteqt` theme): header with database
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
  interface (`lookup_provider(code) -> info, hits`). The CLI uses the online
  lookup chain by default (`--offline` disables network; tests inject an offline
  stub / provider). Existing `found` rows increment quantity (`record_scan`);
  unknown codes are saved immediately as `not_found` and queued for the
  background lookup worker (see **Lookup queue** below).
- **Product table**: columns `UPC/EAN, Product, Brand, Category, Size, SRP,
  Cost, Qty, Database` with upstream sort semantics (case-insensitive text,
  numeric qty/srp/cost); all dropdown controls (QComboBox pickers + menu
  buttons) show one congruent bundled arrow image (native menu indicator hidden,
  literal `▾` stripped, `hasMenu` padding); amber not-found tint unless `manually_populated=1`;
  unknown (not found + not manually populated) rows are **hidden by default**
  and isolated via **Product ▾ → Show not found products (N)** or the
  **Not found (N)** quick-filter chip (in-flight scans and Audit catalog mode
  stay visible); unknown rows always sort after identified/manual rows so blank
  titles never top the sort; `DISCONTINUED · ` title prefix; discontinued rows
  stay in the database; Audit catalog green (new) / orange (unscanned)
  highlights; search filter; double-click opens details.
- **Product details dialog** (DetailPopover equivalent): all upstream editable
  fields (title, brand, vendor, category preset combo, size, GPC category,
  image URL, SRP, cost, shelf stock, back stock, quantity on hand, discontinued,
  manually_populated, description, allergens, ingredients, nutrition JSON);
  live **Shelf + Back must equal quantity** stock warning; numeric/negative/JSON
  validation; save sends only changed fields with CAS `base_fields` through
  `InventoryDB.update_fields`; delete with confirm callback. Buttons **GS1
  lookup ↗** (always) and **Open product image** (only for valid http/https
  URLs with a host) call an injectable `open_url` callback (default
  `QDesktopServices`; app passes `open_url_callback`/legacy
  `open_link_callback`). Optional thumbnail (180 px `QPixmap`, no Pillow) only
  when `fetch_image` is supplied (`dialogs.default_fetch_image` is the opt-in
  urllib User-Agent fetcher, wired when online mode is active; tests inject
  fake bytes/QPixmap or leave `fetch_image=None` so no network is touched).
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
- **Data quality dialog** (`dq_ui.py`, full PySide6 port of the upstream
  report/enrichment UI using upstream `data_quality`): Duplicates / Missing
  fields / GS1 validation tabs; keeper selection, fill-from-keeper, move
  duplicate to another aisle, explicit confirmed duplicate removal, cross-aisle
  and external enrichment previews (injectable `external_lookup`), GS1 Verified
  open, jump-to-product, filter/reload; applies only still-empty fields via
  `recheck_proposal` and never overwrites existing values. The app opens it
  through `open_data_quality_dialog` with guards (all-databases / Live Mode /
  workflow write access) and injects its URL opener.
- **All databases read-only view**: the Database combobox starts with **All
  databases**; selecting it combines every workflow-allowed registry DB into
  one non-editable table (`_db_label` / `_db_slug` / unique
  `slug::upc` row keys), shows the **Database** column, filters across
  UPC/product/brand/category/GPC/database label+slug, sorts, aggregates stats,
  exports all rows (CSV/JSON), and disables/guards every mutating control with
  `All databases is a read-only view — choose one database to <action>.`
  Selecting a database label (or calling `_switch_db`) exits the view and
  restores editing controls; Live Mode refuses the combined view.
- **Lookup queue (background, per database)**: unknown scans and manual
  re-lookups queue FIFO jobs keyed by DB slug (`_pending_jobs`,
  `queue.Queue`, daemon worker thread, 120 ms Qt timer polling results),
  persist `pending_lookups` markers in each SQLite file, dedupe already-pending
  codes, retry failed (`had_error`) lookups up to 3 attempts with injectable
  backoff (`lookup_retry_delay` / `lookup_sleep`, set 0 in tests), apply results
  to the job's database even after switching away/non-current (`[Label] `
  prefix, current list refresh only when current), dequeue + mark
  `lookup_attempted_at`, forward to `cloud_agent.enqueue_lookup` when present,
  cancel on product delete / DB clear+delete, move on DB rename, and resume
  persisted queues at startup (`Resumed N pending product lookups from saved
  queues.`, orphan markers cleaned). Found results log title/brand/size/
  category/`via source`/qty; misses log error note + qty + re-scan hint + GS1
  Verified URL. Header status label shows single/multi per-DB pending queues
  (current first), Live Mode statuses, or `All databases — view only`; close
  cancels/stops the worker + timer and joins the thread.
- **Wired tools**: Tools dropdown and menu bar expose **Price batches…**,
  **Category changes…** (real `workflow_tools` windows with manager/admin access
  and window reuse/refresh), **Populate from CoPOS…** (button in the audit/tools
  row; `copos_populate_qt` dialog with guards all-databases/Live Mode/workflow
  write; `--copos-db` / `copos_db_path`), and **Manage categories…** (button
  next to Add category; `category_manage` dialog + app `rename_category` /
  `delete_category` / `local_category_usage_counts` / cloud queue forwarding;
  guards all-databases/Live Mode/canAddCategory). The Workflow window hooks now
  open the real price-batch / category-change windows. No tool advertises or
  logs “not wired” anymore.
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
  no-access / permission-denied log messages. `_on_workflow_identity`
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
| Price batches / category changes windows | `price_batches_ui.py`, `category_changes_ui.py` | `apps/inventory/workflow_tools.py` + app tool handlers/hooks |
| CoPOS populate dialog | `copos_populate_ui.py` | `apps/inventory/copos_populate_qt.py` + `--copos-db` |
| Manage categories dialog/actions | `scanner_app.py` category stack | `apps/inventory/category_manage.py` + app delegates |
| Rich data quality & enrichment dialog | `data_quality_ui.py` | `apps/inventory/dq_ui.py` + `open_data_quality_dialog` |
| All databases read-only view + guards | `scanner_app.py` all-databases section | `apps/inventory/app.py` `_is_all_databases` / `_collect_all_database_rows` / controls |
| Background per-DB lookup queue + resume/status | `scanner_app.py` `_queue_worker` / `_resume_pending_lookups` | `apps/inventory/app.py` queue worker/QTimer/status |
| Product details GS1 + image + thumbnail | `scanner_app.py` `DetailPopover` | `apps/inventory/dialogs.py` `ProductDetailsDialog` |
| **Move to:** bulk move to another aisle DB | `scanner_app.py` `_move_selected_database` / `move_selected_to_database` | `apps/inventory/app.py` + `dialogs.MoveToDatabaseDialog` (Live Mode + `enqueue_move`) |
| Inline category cell editor + multi-select category combo | `scanner_app.py` `_open_inline_category_editor` / `_set_category_for_codes` | `apps/inventory/app.py` `InlineCategoryCombo` overlay + `set_category_for_codes` |
| Local-mode CloudAgent + exit merge + DQ cloud enqueue | `scanner_app.py` `_init_cloud_agent` / `_handle_cloud_event` / `prepare_close` | `apps/inventory/app.py` `_init_cloud_agent`/`_poll_cloud_events`/`_exit_cloud_merge` |

## Remaining deliberate gaps

- Online lookups are the CLI default (`--offline` forces no-network mode;
  `--online` remains accepted); tests inject `lookup_provider` / `fetch_image`
  and stay network-free. The lookup provider is a single pluggable callable
  over upstream `lookup_chain` when online.
- No `--shot` screenshot helper and no packaging (handled by the slim/stack
  monorepos).

## Upstream modules reused

- `inventory_db.InventoryDB`, `DatabaseRegistry`, `CategoryRegistry`,
  `coerce_flag_safe`, `csv_safe`, `is_valid_gtin`, `normalize_code`,
  `slugify`, `display_label`, `lookup_chain` (default online; `--offline` disables),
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
  `live_refresh_mirror`, `live_request`, `local_db_path`
- `cloud_agent.CloudAgent` (background pull/outbox thread, `enqueue_*`
  methods), `cloud_agent.SyncedInventoryDB` (current local-mode DB wrapper)

## Tests

```bash
cd pyside6-conversion
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s apps/inventory/tests -v
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -p 'test_workflow_ui.py' -v
```

Result: **apps/inventory 174 tests — OK** (Qt offscreen, tempfile
databases/config/session paths, fakes for workflow client / cloud ops /
lookup provider / fetchers, no network, no real store data) and **workflow UI
14 tests — OK**. The inventory suite includes 49 app/core tests, 20
workflow tools, 18 CoPOS populate, 16 category management, 20 data quality UI,
38 parity-wave tests covering wired tool actions/guards/window reuse,
All databases view (rows/search/sort/stats/guards/disabled controls/export/
exit/workflow filtering), the background lookup queue (queue status, dedupe,
persisted resume/cleanup, FIFO + retries/backoff, cross-DB prefix apply,
delete/clear/rename cancellation, found/error/GS1 logs, re-lookup/cloud agent
enqueue, clean shutdown), and product details GS1/image/thumbnail actions, plus
13 port-gaps tests covering Move to: bulk move (dialog/service/Live Mode/cloud
enqueue/guards), inline category editor (single/double click, Escape, commit,
all-databases block, multi-select combo), and CloudAgent wiring (agent
init/wrap/start/stop, event log/status/refresh/poll, exit merge, DQ cloud edit
enqueue).

## File map

| File | Purpose |
|---|---|
| `app.py` | `InventoryMainWindow` + CLI (`build_parser`, `main`, demo seed, offline provider), workflow identity/permissions, sync/live handlers, background lookup queue, All databases view, tool wiring |
| `workflow_tools.py` | Price batches + category changes PySide6 windows/openers |
| `copos_populate_qt.py` | Populate from CoPOS dialog (workflow/local copos-sim lookup, apply plans) |
| `category_manage.py` | Category usage counts, rename/delete helpers + Manage categories dialog |
| `dq_ui.py` | Rich Data quality & enrichment dialog + openers/helpers |
| `dialogs.py` | Product details (GS1/image/thumbnail), Edit databases, Audit inventory override, Undo history, Audit anomalies, Manual add, legacy simplified Data quality |
| `cloud_ui.py` | `SyncDataDialog`, `LiveConflictDialog`, `LiveInventoryDB` |
| `models.py` | Table columns, row tints/tags, sort/filter helpers, anomaly/DQ rows, deep-link/args builders |
| `bridge.py` | Loads upstream `inventory_db`, `data_quality`, `spoilage_bridge`, `workflow_client`, `cloud_sync`, `cloud_agent` via `suiteqt.upstream` |
| `prepare_demo.py` | Optional SQLite-backup copy of sibling upstream DBs into git-ignored `data/` |
| `tests/test_inventory_port.py` | 49 offscreen app/core/workflow/sync/live tests |
| `tests/test_workflow_tools.py` | 20 offscreen tests |
| `tests/test_copos_populate_port.py` | 18 offscreen tests |
| `tests/test_category_manage_port.py` | 16 offscreen tests |
| `tests/test_dq_ui.py` | 20 offscreen tests |
| `tests/test_parity_wave.py` | 38 offscreen parity-wave tests (tools/all-view/queue/details) |
| `tests/test_port_gaps.py` | 13 offscreen tests (Move to: move, inline category editor, CloudAgent, DQ cloud enqueue) |
| `../../tests/test_workflow_ui.py` | 14 offscreen tests for `suiteqt.workflow_ui` |
| `run.sh` | Launcher wrapper |
| `.gitignore` | Ignores `data/` and caches |
