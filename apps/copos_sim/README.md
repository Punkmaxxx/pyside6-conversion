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
# Ran 26 tests ... OK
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
  Esc / `go_back()` parent navigation.  Receivables (2), Special Orders (5),
  Membership (7), Units of Sale (4.7), Inactivate Items (6.10), Disk Usage
  (9.8.3), Item Count (9.10.6) and Department List (10.9) open explanatory
  scope pages.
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
  3.12 Top Items, 6.5 Valuation, 8.10.7 Missing Cost, 8.10.2 On Sale, optional
  From/Thru date entries, monospace report text.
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
| `tests/test_copos_sim_port.py` | 26 offscreen Qt tests (navigation/dispatch, source switch + read-only refusals, register parity, item/category CRUD + merge parity, inventory counts, locations, pricing, replace text, reports, constants/backup/scope, calculator, import/export, help, CLI, sorting helpers) |
| `.gitignore` | ignores `data/`, `__pycache__/`, `*.pyc` |

## Known gaps / stubs / deliberate deviations

- **Dialogs not covered offscreen:** interactive `QFileDialog` flows
  (10.6.1/10.6.2/8.9 import/export buttons, 9.8.1 backup button) open native
  dialogs; tests exercise the testable methods (`do_import_file`,
  `do_export`, `backup_database`) instead.
- **Keyboard shortcuts:** Esc/Back and Enter in the command/scan fields work;
  upstream Tk F-key hints (F5 record, F6 search, F10 help) are labels only
  (buttons exist).
- **Main menus clear the `You Can:` bar** (upstream Tk left the previous
  screen's bar visible); scope pages show `BACK` / `MAIN MENU`.
- **Report Generate buttons pass the From/Thru entries** to `generate_report`
  (the Tk buttons ignored those fields; initial `show_reports` behaviour is
  unchanged).
- **4.7 Units of Sale** is reachable by numeric command from the Database menu
  (Tk only exposed it as a clickable line).
- **Model rows are copied to dicts** before feeding SuiteQt's
  `ListTableModel` (its `index_of_key` expects dicts); sqlite3 rows are still
  returned by refresh/service methods and used for parity checks.
- **Out of scope (unchanged from upstream):** 2 Receivables/IOU, 5 Special
  Orders, 7 Membership, CoSAT, timekeeping, hotlists, lending library, EBT,
  security, labels/tags; sale register does not decrement QOH (upstream
  behaviour).
- **Item form** layout is a two-column QGridLayout with the same 25 labelled
  fields; widths/alignment approximate the Tk grid rather than pixel-matching.
