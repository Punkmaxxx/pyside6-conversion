# CoPOS Simulator — PySide6 port

Working **PySide6 (Qt 6 Widgets)** port of the clean-room CoPOS simulator desktop
app (`copos-sim/sim_app.py`).  The data layer is **not** reimplemented: every
read/write goes through the unchanged upstream `copos_sim_db.CoPOSSim` /
`copos_sources.AppCatalogSource` modules, so database parity with the Tk
simulator holds.  Only the UI layer + app-local CoPOS blue terminal styling are
new.  Nothing in `../copos-sim` or `../barcode-inventory` is modified.

## Run it

From the `pyside6-conversion` repo root:

```bash
.venv/bin/python apps/copos_sim/app.py
.venv/bin/python apps/copos_sim/app.py --demo --today 2026-12-15
.venv/bin/python apps/copos_sim/app.py --db /tmp/sim.db --source copos
.venv/bin/python apps/copos_sim/app.py --app-db /path/to/databases --source app
```

CLI flags:

| Flag | Meaning |
|---|---|
| `--db PATH` | simulator SQLite file (default `apps/copos_sim/data/copos-sim.db`, auto-created by `CoPOSSim`; `data/` is gitignored) |
| `--demo` | (re)seed dirty demo data on start; an empty DB is also seeded (upstream behaviour) |
| `--today YYYY-MM-DD` | deterministic sale / demo date (also accepts `MM/DD/YYYY`, normalised) |
| `--app-db DIR` | barcode-inventory databases folder for the read-only `app` source (default: sibling inventory repo's `databases/` resolved via `suiteqt.upstream.repo_dir("inventory")`, else `$BARCODE_DB_DIR`) |
| `--source copos\|app` | start in the CoPOS database (default, read/write) or App database (READ-ONLY) mode |

Upstream repo lookup uses `suiteqt.upstream.add_repo("copos_sim")` /
`repo_dir("inventory")` (`COPOS_SIM_REPO`, `INVENTORY_REPO` or `SUITE_ROOT` env
overrides work).  No local absolute paths are stored in this app.

Tests (Qt offscreen; synthetic temp SQLite DBs only):

```bash
cd pyside6-conversion
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s apps/copos_sim/tests -v
# Ran 33 tests ... OK
```

## Look & feel

App-local terminal theme in `copos_style.py` (the shared SuiteQt light theme is
not used — the simulator needs its own CoPOS look): deep royal-blue background
(`#0000A8`), white monospaced DejaVu Sans Mono text, cyan active input fields
(`#00AAAA`, black text), light `You Can:` choice bar with gray `[Button]`s and
red selected buttons, `[4.1]` / `>>> Title <<<` / `>>> <<<< CoPOS - Main Menu >>>>`
headers, dashed `[I T E M S]` rule, green receipt line, yellow warnings, and the
bottom numeric `Select the desired Option By Number:` command prompt.

## Implemented features

- **Shell & navigation** — SOURCE bar (`CoPOS database` ⇄ `App database
  (READ-ONLY)`), store/database status label, main menu numbering (1 Register,
  3 Reports, 4 Database, 6 Inventory, 8 Pricing/Margin, 9 System, 10 Other,
  11 Help, 12 Log Out), numeric command prompt `execute_menu_command` with
  upstream aliases (`0`, `1`, `4`, `6`, `8`, `9`, `10`), clickable menu lines,
  Esc / `go_back()` parent navigation, and the Tk `You Can:` choice-bar
  persistence rule (a menu keeps the previous screen's bar).  Receivables (2),
  Special Orders (5), Membership (7), Units of Sale (4.7, clickable option
  line only), Inactivate Items (6.10), Disk Usage (9.8.3), Item Count (9.10.6)
  and Department List (10.9) open explanatory scope pages.
- **Source switch & read-only guard** — `switch_source("app")` loads/reloads
  `AppCatalogSource` (read-only view of barcode-inventory DBs), re-renders the
  current screen, resets the cart, reports missing app dirs cleanly and keeps
  CoPOS mode.  Every write path (ring/tender/return, item/category edits,
  merges, deletes, counts, locations, pricing save, constants, backup, import,
  replace text) refuses with the upstream "APP DATABASE MODE IS READ-ONLY"
  status; price check/read/list and exports (except TLOG, which errors) work.
- **Register (1.1)** — member/cashier/date line, item code (scan/PLU/alt) +
  qty + optional price override, line preview, gross/discount/tax/total
  recomputed with upstream member-discount + tax rules and sale-price windows,
  ring item, clear sale, tender cash/card, tender return (1.3), void last
  (1.2), price check (1.10).  All via `CoPOSSim.register_sale`,
  `register_return`, `void_sale`, `active_sale_price`, `find_item`.
- **Items (4.1)** — search/query, sortable table (click headings or
  `_sort_items_by_heading`, upstream `_sort_rows` semantics: numeric parse,
  case-fold, blanks last), 4.1.1 add/edit item form with all 25 upstream
  fields (`.PLU` next-PLU, US dates, numeric formatting, Save & Continue),
  delete with confirmation callback, merge items (4.1.1) moving sales/counts.
- **Categories (4.2)** — sortable table, add/edit form (5 upstream fields),
  delete, merge categories moving items.
- **Locations (4.6)** — location form, delete selected row, sortable table.
- **Inventory (6.1.1/6.1.2/6.1.3)** — counts summary line, single count entry
  (item code, month, qty → `record_count` updates QOH + snapshot), sortable
  inventory table with red non-positive QOH, Export Count (`do_export`).
- **Pricing/Margin (8.1/8.2/8.9)** — load item (cost/margin/SRP/sale price/US
  sale window), Calc SRP from Cost+Margin, Calc Margin from Cost+SRP, Save
  Pricing (`update_item_fields`), 8.9 price/sale file import screen/log.
- **Reports (3)** — 3.1 Recap, 3.2 by Dept, 3.4 Movement, 3.7 Returns,
  3.12 Top Items, 6.5 Valuation, 8.10.7 Missing Cost, 8.10.2 On Sale,
  mono-space report text, and initial `date_from`/`date_to` seeding.  Like
  upstream Tk, both Generate controls ignore the From/Thru entries (they pass
  only the report kind).
- **System (9)** — 9.1.1 constants (store name, tax %, member discount %),
  9.8.1 backup (`backup_database`, SQLite backup API), 9.8.3 disk usage,
  9.10.6 item count.
- **Other (10)** — 10.6.1 import (file dialog → `do_import_file`, import log),
  10.6.2 export (all 6 kinds → `do_export`, export log, default names),
  10.8.1 margin/markup calculator, 10.9 department list.
- **Replace text (6.9)** — case-insensitive replace over description/pack
  size/receipt description checkboxes.
- **Help (11)** — upstream help/menu-map text.
- **Toolbar-visible log/status flows** — `_last_receipt`,
  `_last_import_result`, `_last_export_path`, `status_text` mirror the Tk
  attributes for testing.

## Upstream modules reused

| Module | Used for |
|---|---|
| `copos-sim/copos_sim_db.py` | `CoPOSSim` (all CRUD/sales/counts/pricing/imports/exports/reports/backup), `parse_number`, `today_iso`, `parse_date_iso`, `us_date`, `make_gtin` |
| `copos-sim/copos_sources.py` | `AppCatalogSource`, `SourceUnavailable`, `default_app_db_dir` fallback |
| `copos-sim/copos_codec.py` | loaded by `copos_sources` / exports |
| `suiteqt.upstream` | `add_repo("copos_sim")`, `repo_dir("inventory")` |
| `suiteqt.models` | `Column`, `ListTableModel`, `configure_table_view`, `autosize_columns`, `set_sort_indicator` |

## Files

| File | Purpose |
|---|---|
| `app.py` | `CoposMainWindow` (shell, menus, all screens, service methods), CLI (`--db/--app-db/--source/--today/--demo`) |
| `copos_style.py` | CoPOS palette constants, QSS, Fusion palette/theme apply, widget factories (`label`, `entry`, `bar_button`, `menu_button`, `text_view`, `set_selected`) |
| `copos_models.py` | `row_val`/`fmt_money`/`fmt_num`, upstream-compatible sorting helpers (`sort_cell_value`, `sort_rows_for`, `toggle_sort`), per-table sort key maps and `Column` specs with inactive/negative foreground colours |
| `copos_bridge.py` | Adds app dir/repo root to `sys.path`, imports upstream modules via `suiteqt.upstream`, resolves default app-db dir |
| `tests/test_copos_sim_port.py` | 33 offscreen Qt tests (navigation/dispatch, upstream menu/alias/option/bar feature map, source switch + read-only refusals, register parity, item/category CRUD + merge parity, inventory counts, locations, pricing, replace text, reports, constants/backup/scope, calculator, import/export, help, CLI, sorting helpers) |
| `.gitignore` | ignores `data/`, `__pycache__/`, `*.pyc` |

## Parity audit vs upstream `copos-sim/sim_app.py`

Systematic method/member + menu + button-label audit against the Tk `SimApp`
(2026-12-23).  Every upstream method has a Qt counterpart (theme/widget helper
methods aside), and every menu number/alias, option-line label, choice-bar
label and button action matches:

- **Menus & dispatch** — all upstream `show_main_menu` keys resolve (`0` alias
  to `1`, `1`, `1.1`, `2`, `2`..`11`, `3.x`, `4.x`, `6.x`, `8.x`, `9.x`, `10.x`,
  `11`, and close aliases `12`/`logout`/`exit`/`quit`), all submenu dispatch
  tables (Database/Inventory/Pricing/System/Other) resolve, and option-line
  labels equal upstream.  **4.7 Units of Sale** is the upstream clickable option
  line only — numeric `4.7` is invalid, as in Tk.
- **`You Can:` bar** — upstream `_render_options` never clears the bar, so a
  menu keeps the previous screen's bar; the port now matches (initial main menu
  has an empty bar; Register -> Main Menu keeps the Register bar; scope pages
  leave `BACK`/`MAIN MENU`).  Qt-specific safety: a retained button whose screen
  widgets were destroyed reports `[X] belongs to a previous screen` instead of
  raising on a deleted C++ object (Tk's `StringVar`s stayed alive).
- **Screen clearing** — `_clear()` now recursively detaches/deletes widgets
  nested in `QHBoxLayout`/`QGridLayout` blocks; before the fix only top-level
  widgets were removed, leaving stale labels/buttons parented to the content
  frame after a screen switch.
- **Register (1.1)** — member/cashier/date line, ring/tender(cash/card)/return/
  void/clear/price-check, sale-price windows, receipt attributes and read-only
  disabling match.  Port-only extension: the **Price Override** field (upstream
  `_line_preview(price_override=...)` and `register_sale(price=...)` support it,
  but Tk exposes no input field; leaving it blank is identical to Tk).
- **Reports (3)** — all 8 report texts and initial `show_reports(report,
  date_from, date_to)` seeding match.  Both Generate controls (date-row
  `[Generate]` and the choice-bar `Generate`) ignore From/Thru entries and pass
  only the report kind, matching upstream Tk's `generate_report(self._report_kind)`.
- **Pricing (8.1/8.2)** — Save without a prior Load uses the typed Item Code and
  leaves `_price_code` unset, so editing the code entry retargets the next Save
  (upstream behaviour); an explicit Load pins `_price_code` until the next Load.
- **Backup (9.8.1)** — dialog default filename is upstream's
  `ITEMS001-backup.db`; `backup_database(path)` behaviour unchanged.
- **Trees double-click** — items and categories tables open their editors on
  double-click (`<Double-1>` upstream); no other Tk tree has a double-click
  binding, and none is added here.  Edit/delete/merge flows (selection helpers,
  confirm callback, upstream error statuses) match.
- **Keyboard** — upstream binds only `<Escape>` (global), `<Return>`/`<KP_Enter>`
  on entries, `<Button-1>` on menu lines and `<Double-1>` on the item/category
  trees.  There is **no F5/F6/F10 binding upstream** (header/F-key texts are
  labels only); the port likewise leaves F-keys unbound.
- **Inventory/pricing/locations/reports/import/export/backup screens** — all
  bars, labels, log widgets (`_log_to`), status strings and button actions match;
  `do_import_file`, `do_export`, `export_text`, `default_export_name` and
  `backup_database` have the same signatures/results as upstream.

## Known gaps / stubs / deliberate deviations

- **Dialogs not covered offscreen:** interactive `QFileDialog` flows
  (10.6.1/10.6.2/8.9 import/export buttons, 9.8.1 backup button) open native
  dialogs; tests exercise the testable methods (`do_import_file`,
  `do_export`, `backup_database`, plus a patched `backup_clicked` default-name
  check) instead.
- **Register Price Override** is a deliberate port-only input (see audit); the
  Tk price-override plumbing exists upstream (`_line_preview`) but has no field.
- **Source switch re-render of merge-categories:** the port's `_rerender_current`
  also re-renders an open Merge Categories page (Tk falls back to the main menu).
  All other screens match `SimApp._rerender_current`.
- **CLI `--today` validation:** the port normalises `MM/DD/YYYY` and rejects
  invalid dates via argparse; Tk forwards the raw string.  `--db` defaults to
  `apps/copos_sim/data/copos-sim.db` (git-ignored) instead of next to the script.
- **Model rows are copied to dicts** before feeding SuiteQt's
  `ListTableModel` (its `index_of_key` expects dicts); sqlite3 rows are still
  returned by refresh/service methods and used for parity checks.
- **Out of scope (unchanged from upstream):** 2 Receivables/IOU, 5 Special
  Orders, 7 Membership, CoSAT, timekeeping, hotlists, lending library, EBT,
  security, labels/tags; sale register does not decrement QOH (upstream
  behaviour).
- **Item form** layout is a two-column QGridLayout with the same 25 labelled
  fields; widths/alignment approximate the Tk grid rather than pixel-matching.
