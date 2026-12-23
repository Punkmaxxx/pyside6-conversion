# Barcode Inventory — PySide6 port

PySide6 (Qt 6 Widgets) port of the Barcode Inventory scanner desktop app inside
`pyside6-conversion/apps/inventory`. The data layer is **not** reimplemented:
it imports the unchanged upstream pure-Python modules from the sibling
`barcode-inventory` repo (`inventory_db`, `data_quality`, `spoilage_bridge`)
through `suiteqt.upstream`, and only the UI layer is new. Tk UI modules
(`scanner_app.py`, `data_quality_ui.py`, `price_batches_ui.py`,
`category_changes_ui.py`, `workflow_ui.py`, `copos_populate_ui.py`) are never
imported.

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

## Clearly-labelled stubs / gaps (no fake parity, no network)

Menu entries and toolbar **Tools** actions exist with tooltips
`not wired in PySide6 port yet — no network calls.`; invoking each logs that
message and appends to `stub_log` without touching the network:

- **Price batches…** — stub (upstream module is Tk UI; not ported).
- **Category changes…** — stub (upstream module is Tk UI; not ported).
- **Workflow…** — stub (upstream client uses HTTP + local session file; not
  wired, no network calls).
- **Sync Data…** — stub (cloud sync / live mode not wired; no network calls).
- **Populate from CoPOS…** — stub (upstream module is Tk UI + CoPOS; not ported).
- **Manage categories…** — stub (add category is functional via the
  `＋ Add category` prompt; rename/remove UI is not ported).

Other deliberate gaps:

- Lookup is synchronous with a single pluggable provider. There is no
  background lookup queue worker; each scan performs the provider call inline
  and clears the local `pending_lookups` marker (marked `lookup_attempted_at`).
  `--online` opts into upstream `lookup_chain`; default is offline.
- No image thumbnail fetch, no GS1 browser link, no "Move to database…"
  bulk-category UI, no all-databases view, no cloud/live mode. Cloud sync and
  workflow stay local stubs.
- Data quality external online enrichment and duplicate removal are not ported
  (cross-aisle fill + jump-to-product are).
- No `--shot` screenshot helper and no packaging.

## Upstream modules reused

- `inventory_db.InventoryDB`, `DatabaseRegistry`, `CategoryRegistry`,
  `coerce_flag_safe`, `csv_safe`, `is_valid_gtin`, `normalize_code`,
  `slugify`, `display_label`, `lookup_chain` (only opt-in `--online`),
  `ALL_FIELDS`, `EDITABLE_FIELDS`, `MAX_QUANTITY`, `DEFAULT_CATEGORIES`
- `data_quality.analyze_products`, `build_cross_aisle_preview`,
  `recheck_proposal`
- `spoilage_bridge.spoilage_stock_for`

## Tests

```bash
cd pyside6-conversion
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s apps/inventory/tests -v
```

Result: **28 tests — OK** (Qt offscreen, tempfile databases with synthetic
GTINs/products only, no network, no real store data). Coverage includes
registry/EditDatabases parity vs upstream, scan add/increment/not-found logging
via injected provider, manual add, details validation + stock warning +
flags + save with base_fields, delete confirm/discontinued row kept, search/
filter/sort, audit catalog marks/highlights/anomalies/reset, audit inventory
3-stage dialog + deep link + spoilage dated-stock read from a temp DB, undo
history parity, export CSV/JSON, data quality report/cross-aisle fill,
parity round-trip re-opened with upstream `InventoryDB`, CLI parser + demo
seed, and stubs invoked with sockets blocked.

## File map

| File | Purpose |
|---|---|
| `app.py` | `InventoryMainWindow` + CLI (`build_parser`, `main`, demo seed, offline provider) |
| `dialogs.py` | Product details, Edit databases, Audit inventory override, Undo history, Audit anomalies, Manual add, Data quality |
| `models.py` | Table columns, row tints/tags, sort/filter helpers, anomaly/DQ rows, deep-link/args builders |
| `bridge.py` | Loads upstream `inventory_db`, `data_quality`, `spoilage_bridge` via `suiteqt.upstream` |
| `prepare_demo.py` | Optional SQLite-backup copy of sibling upstream DBs into git-ignored `data/` |
| `tests/test_inventory_port.py` | 28 offscreen tests |
| `run.sh` | Launcher wrapper |
| `.gitignore` | Ignores `data/` and caches |
