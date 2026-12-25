# CoPOS Bridge — PySide6 port

Desktop port of the upstream `copos-bridge` Tk application on the shared
`suiteqt` modern-minimal Graphite + Teal theme.  All data conversion, SQLite access, backups and
CoPOS file codecs come from the **unchanged upstream `copos-bridge` modules**
(imported read-only through `suiteqt.upstream.add_repo("copos_bridge")`); this
package only provides the PySide6 windows, tabs, dialogs and thin glue.

The app has three tabs, matching the Tk app:

1. **Export → CoPOS** — choose a barcode-inventory databases folder or a
   single `.db` file; toggle which databases are in scope; inspect/edit the
   category mapping (code, description, department, random weight, margin plus
   optional per-category **vendor / cost / price overrides**); auto-map new
   categories; reset auto codes; preview converted items; generate
   `ITMCAT.TXT`, `ITEMS###.TXT`, `IPTMP###.TXT` (+ `manifest.json`) with a
   chosen prefix; save a ZIP of the generated files; or push them into the
   Import tab with **Add files to import**.
2. **Import ← CoPOS** — stage CoPOS files (items/`.xlsx`, categories, pricing,
   sale files, movement reports, counts, TLOG), manage the file list, select
   field scope (All fields / Vendors only / Costs only / Prices only, or
   individual Title/Brand/Vendor/Category/Size/Price/Cost/Qty checkboxes),
   preview the merge plan (matched / new / conflicts / duplicate CoPOS rows),
   apply merges with automatic backups, plus **Compare counts** / **Apply
   counts** for `INYYYYMM.TXT` inventory counts.
3. **Amend CoPOS DB** — choose a local CoPOS SQLite `items` database and a
   CoPOS export file (items/XLSX, `IPTMP###.TXT`, movement, sale file), pick
   field groups (product / pricing / movement / stock, with stock off by
   default), preview the permanent update plan, tick the acknowledgement box,
   confirm the dialog, apply with an automatic `BackupLedger` snapshot; open
   **Backups…** to list, restore, delete or prune snapshots.  If the optional
   local `copos_amend.py` upstream WIP module is missing the tab is disabled
   with an explanatory message and the rest of the app keeps working.

No network calls are made anywhere.  All writes go to user-chosen paths or to
the git-ignored `apps/copos_bridge/data/` directory.

## Run

```bash
cd pyside6-conversion
QT_QPA_PLATFORM=offscreen .venv/bin/python apps/copos_bridge/app.py --help

# normal desktop run (sibling upstream repos resolve automatically)
.venv/bin/python apps/copos_bridge/app.py

# explicit paths / writable data dir (defaults to apps/copos_bridge/data/)
.venv/bin/python apps/copos_bridge/app.py \
  --barcode-dir /path/to/databases \
  --mapping-path /path/to/mapping.json \
  --store-path /path/to/copos-bridge.db \
  --copos-db /path/to/copos-items.db \
  --data-dir /path/to/writable/data
```

With no `--barcode-dir` / `--copos-db` the launcher prepares a **demo copy**
under `--data-dir` using SQLite's online backup API from the upstream
barcode-inventory databases and simulator DB (sources opened read-only, never
modified).  The mapping JSON is seeded from the upstream mapping or the
tracked example.  `--data-dir` default is
`pyside6-conversion/apps/copos_bridge/data/` (git-ignored); the app never
defaults writes to the real upstream DBs.

## Implemented features

- Export tab: DB/folder/sim-DB source pickers + Reload, shared database scope
  checkbox grids (Export + Import tabs stay in sync), conversion summary,
  mapping table + `MappingDialog` editor (persisted to mapping JSON), auto-map
  new categories, reset auto codes, converted preview table, prefix field,
  output folder picker, file generation, ZIP export, "Add files to import".
- Mapping overrides: optional per-category `vendor`, `cost`, `price` fields in
  the mapping JSON.  They are applied on top of the upstream
  `translator.build_export_rows`; with no overrides the upstream
  `translator.export_files` runs verbatim (byte-for-byte parity with direct
  upstream output).
- Import tab: source bar synced with Export, file add/remove/clear with
  upstream `detect_kind` (legacy `.xls` rejected, non-files skipped, duplicates
  ignored), target database dropdown that follows the checked sequence/scope,
  field checkboxes + presets, overwrite / overwrite-quantities / create-new
  checkboxes (all off by default; new items require yes/no confirmation showing
  the count), import preview table and status, apply with backup, counts
  compare/apply, plan signature invalidation when files/fields/scope/target
  change.
- Amend tab: target DB / file pickers, parsed-file info line, field-group
  checkboxes, allow-new-items checkbox, acknowledgement gate, preview table
  with old → new changes, confirmation dialog, apply with BackupLedger snapshot
  and store audit, backups dialog (list import/pre-restore/amend snapshots,
  restore by id or selection, delete, prune keep-20, refresh), graceful
  degradation when `copos_amend` is unavailable.
- Header `Backups…` button opens the ledger for the current barcode databases
  folder; Amend tab's `Backups…` opens the ledger beside the targeted CoPOS DB.
- Activity log (timestamped, clearable) mirrors the upstream Tk log messages.
- CLI: `--barcode-dir`, `--mapping-path` (alias `--mapping`), `--store-path`
  (alias `--store`), `--copos-db`, `--data-dir` (see `app.build_parser()` /
  `app.resolve_paths()`).

## Parity audit vs upstream `copos-bridge/bridge_app.py`

Systematic tab/control/button/method audit against the Tk `BridgeApp` and
`BackupsDialog` (2026-12-23).  Every upstream tab control, button, checkbox,
column and action exists in the Qt port (labels verified by the feature-map
test), with these results:

- **Export tab** — DB file / Folder / Sim DB / Reload source pickers, mapping
  file Browse + JSON reload, database scope checkboxes shared with Import,
  mapping table + double-click `MappingDialog` (code/description/department/
  random weight/margin, persisted), Auto-map new, Reset auto codes, converted
  preview (400-row cap), Preview conversion, Generate (prefix + output folder),
  Save ZIP; Add files to import is a port-level convenience.  With no override
  keys the upstream `translator.export_files` runs verbatim.
- **Import tab** — source pickers Folder / DB file / Barcode DBs / Reload;
  Add files / Remove selected / Clear with upstream `.xls` rejection, missing
  file skip and duplicate suppression; `.xlsx`/`.xlsm` are labelled and parsed
  as `items`; target database dropdown (mirrors upstream reload rules, and
  switches to disabled `copos-sim` for a CoPOS-backend catalog); overwrite /
  overwrite-quantities / create-new checkboxes (off by default; new-item
  confirmation on Apply); field checkbox grid + Vendors/Costs/Prices/All
  presets; plan signature invalidation; preview/apply, backups on apply,
  counts compare/apply.  Upstream `build_import_plan`/`apply_import_plan`/
  `compare_counts`/`apply_counts` are called with the same arguments.
- **XLSX import parity fix** — upstream `bridge_app.preview_import` classifies
  every staged file with `copos_formats.detect_kind`, which reads the binary
  workbook as text and returns `"unknown"` for `.xlsx`, so the upstream GUI's
  `parse_copos_items_xlsx_file` branch is unreachable there (its own
  `add_import_files` labels workbooks `items`).  The port forces
  `"items"` for `.xlsx`/`.xlsm` in `preview_import` so workbooks genuinely
  preview/apply; per-file parse errors are logged as
  `ERROR importing <file>: ...` instead of escaping the slot.  All other file
  kinds still go through upstream `detect_kind`/`import_any_file` unchanged.
- **Amend tab** — target DB (DB file / Sim DB / Backups), source file (Choose
  file; parsed-file info line + error log), field-group checkboxes (stock off
  by default), allow-new checkbox, acknowledgement gate + Apply enablement,
  preview (old → new, 600-row cap, upstream counts), confirmation dialog,
  apply with `BackupLedger` snapshot (`amend.apply_copos_amend`), graceful
  disable when `copos_amend` is unavailable; `_choose_amend_file` keeps the
  previous file when the dialog is cancelled.
- **Backups dialog** — lists `import`/`pre-restore` snapshots, restore by id
  or selection (confirmation gate + safety snapshot + `reload_export_preview`),
  delete (snapshot dir removed, history retained), prune keep-20, refresh,
  Close; the header `Backups…` uses the barcode databases folder while Amend's
  `Backups…` uses the target CoPOS DB directory, as upstream.
- **Dialogs & pickers** — double-clicking the mapping table opens the editor;
  all browse/choose/cancel paths are exercised through patched `QFileDialog`
  methods, and the CLI accepts the upstream `--mapping` / `--store` flag names
  alongside the port's `--mapping-path` / `--store-path`.

## Upstream modules reused (read-only)

| Module | Used for |
| --- | --- |
| `translator.py` | catalog loading, export row building/file writing, import planning/apply, counts compare/apply, field specs/presets, mapping config, default paths, item parsing (TXT + XLSX) |
| `store.py` (`BridgeStore`) | staging store for imported CoPOS items/categories/sales/movement/counts + audit log |
| `backups.py` (`BackupLedger`) | snapshot creation/finalize, ledger listing, restore, delete, prune |
| `copos_formats.py` | file-kind detection, table codecs/preambles, counts/movement/pricing/sale parsing |
| `normalize.py` | UPC/GTIN canonicalisation, number/date/Y-N parsing, category code helpers |
| `copos_amend.py` (optional) | amend file parsing, target item loading, amend plan building, apply |
| `copos_xlsx.py` (optional, via translator/copos_amend) | CoPOS 4.1 item workbook parsing |

Local support modules: `qt_logic.py` (imports + overrides + demo-copy helpers),
`qt_widgets.py` (panel factory, shared scope checkbox grid), `qt_models.py`
(column specs, table setup, row builders), `qt_dialogs.py` (`MappingDialog`,
`BackupsDialog`), `export_tab.py`, `import_tab.py`, `amend_tab.py`, `app.py`
(main window + CLI).

## Gaps / stubs / deliberate deviations

- No cloud/Worker path (the upstream Tk app's web counterpart is out of scope;
  this port is desktop-local only, with zero network calls).
- No Tk theme/screenshot parity work; visual style follows the shared
  `suiteqt` light theme.
- `copos_amend.py` is local untracked WIP upstream; the Amend tab intentionally
  disables itself when that module cannot be imported (covered by a test).
- XLSX import uses the upstream `copos_xlsx` reader and now parses/plans/applies
  workbooks in the GUI (preview/apply parity with a synthetic stdlib-built
  `.xlsx` fixture).  Note: upstream `detect_kind` still reports `.xlsx` as
  `unknown`; the port works around it only in the import tab (upstream repo
  untouched).  A malformed workbook logs an error and does not abort the rest.
- Port-level extras beyond upstream Tk: category mapping `vendor`/`cost`/`price`
  overrides in the mapping JSON (upstream ignores those keys; unset means
  byte-identical upstream export output), the export-prefix field, output
  folder picker, "Add files to import", per-file staging removal helpers, and
  the shared `data/` demo copy instead of writing to the upstream repo folder.
- No upstream capability was found missing: every `BridgeApp`/`BackupsDialog`
  method, button, checkbox, picker and modal action has a Qt counterpart.

## Tests

```bash
cd pyside6-conversion
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s apps/copos_bridge/tests -v
```

Result: **34 tests, 34 passed, 0 failed / 0 skipped** (offscreen Qt platform).
Tests use temporary directories with synthetic SQLite databases and synthetic
CoPOS files only (999-prefixed synthetic GTINs in new fixtures); no real store
data is read or copied.  Coverage includes: offscreen UI smoke of all tabs/
controls and a button-label feature map vs upstream, export preview + generation
byte-parity against direct `translator.export_files`, prefix/ZIP/
add-files-to-import, mapping entry editing (dialog + double-click + programmatic
+ bounds) and auto-map/reset, database scope changes (preview, generation, plan
invalidation, target dropdown, CoPOS-backend source disabling the target combo),
import file add/remove/kind detection, field selection presets/validation,
import preview/apply parity with direct upstream plan + backups + new-item/
overwrite/overwrite-qty guards, **synthetic stdlib-built `.xlsx` workbook import
(parse → preview → plan parity → apply, plus malformed-workbook error guard)**,
counts compare/apply parity, amend preview/apply parity against direct
`copos_amend` calls (two DBs), acknowledgement/cancel/no-change/new-item guards,
movement + sale files, all patched browse/picker/cancel flows, backups dialog
list/restore/delete/prune/confirm gating (import + amend snapshots), graceful
module-unavailable behavior, CLI defaults/overrides/upstream flag aliases,
SQLite-backup demo helpers, and no-write guards on every preview path.
