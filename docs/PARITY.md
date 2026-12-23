# Parity report — PySide6 ports vs original Tk apps

Verification run: 2026-12-22, offscreen (`QT_QPA_PLATFORM=offscreen`), Python
3.14, PySide6 6.12.1, upstream repos untouched.

## Method

1. **Reuse, don't rewrite.** Each port imports the original pure-Python data /
   business-logic modules from its sibling upstream repo (see
   `docs/PORTING.md`) and replaces only the Tk UI. Logic regression coverage
   therefore remains the existing upstream suites (inventory 171, spoilage 47,
   copos-sim 42, copos-bridge 50+1 at the time of porting).
2. **UI-outcome parity tests.** Port tests drive the real window/dialog methods
   and compare results against direct upstream API calls: generated CoPOS files
   byte-for-byte from `translator.export_files` (when no port-level overrides
   are used), database rows after scan/tender/import/amend, CAS/rev fields,
   stock-parity mirror fields, sort orders, validation messages, undo history.
3. **Cross-app integration tests.** `tests/test_integration.py` runs isolated
   subprocess scenarios (`tests/_helpers/port_ops.py`) chaining ports through
   shared DB/files (inventory → bridge → CoPOS DB → simulator; inventory ⇄
   spoilage stock parity + audit override + deep link), plus CLI `--help` and
   upstream import checks.
4. **No network, synthetic data only.** Temp SQLite fixtures with private
   999-prefixed synthetic GTINs; placeholder invalid domains only; zero network
   calls (inventory default offline; `--online` opt-in).

## Test totals

| Suite | Command (from repo root) | Result |
|---|---|---|
| `suiteqt` framework | `.venv/bin/python -m unittest discover -s tests -p 'test_suiteqt.py'` | 18/18 OK |
| Integration | `.venv/bin/python -m unittest discover -s tests -p 'test_integration.py'` | 4/4 OK |
| Spoilage port | `... discover -s apps/spoilage/tests` | 21/21 OK |
| Inventory port | `... discover -s apps/inventory/tests` | 28/28 OK |
| CoPOS simulator port | `... discover -s apps/copos_sim/tests` | 26/26 OK |
| CoPOS bridge port | `... discover -s apps/copos_bridge/tests` | 26/26 OK |
| **Total** | `./scripts/run_tests.sh` | **123/123 OK** |

All four upstream repos showed a clean/unchanged `git status` after test and
integration runs (no modifications, no commits made there).

## Spoilage Tracker (`apps/spoilage`, 21 tests)

**Implemented (parity verified):** 11-column merged listing model (shelf +
backstock lots grouped by `(upc, expiration_date)`, `S n · B n`, remaining
units, expiry tints, thrown-away strikeouts), live stats/red-flag banner,
search/sort/reference-DB filter, delivery check-in + edit dialog (date/units/
location/stock hint validation), throw-away dialog with bounds, admin audit
stock dialog, inventory-check wizard (location → total → date lots → confirm
dialog; zero-count; back/cancel; deep-link prefill; error paths), entry details
(lots, per-lot edit/throw/delete, shared group note), undo history (multi-select
undo against real store), expiring report + copy, CSV/JSON export, delete
confirmation, keyboard-wedge scan burst handling (`suiteqt.ScannerBurstFilter`),
stock parity mirror onto Barcode Inventory DBs via upstream `inventory_parity`
on every change, deep-link CLI (`--inventory-check`), report-email recipients &
schedule dialog persisting to an injectable local `spoilage-mail.json`, Send
email worker (`spoilage_mail.send_report_email` via `suiteqt.workers`,
injected sender in tests; clear log when SMTP config incomplete), Sync now
worker (`spoilage_sync.cloud_sync_now` + `sync_now`, injected fakes in tests;
clear log when unconfigured; no network in tests).

**Gaps (documented in app README):** Workflow client/roles/inbox/permissions
(stubbed button), automatic background tick for scheduled email + periodic
auto-sync (manual triggers implemented), cloud-schedule sync inside the
recipients dialog. Desktop data layer remains upstream's.

## Barcode Inventory (`apps/inventory`, 28 tests)

**Implemented (parity verified):** labeled database registry + database
dropdown/New database/Edit databases dialog (reorder, copy, rename, clear,
delete; Default protected), scanning + `ScannerBurstFilter`, injectable lookup
provider (offline `not_found` default; `--online` opt-in upstream chain),
existing-product increment, not-found tag/highlight semantics, manual add,
9-column sortable/filterable table (amber `.level-notfound` tint hidden when
`manually_populated=1`, discontinued prefix/flag retention), selection actions
(category quick edit, discontinued toggle, undo history with selective undo),
product details dialog (full fields, stock split warning, JSON/numeric
validation, changed-only save with CAS `base_fields`, delete confirm), export
CSV (`csv_safe`)/JSON, Audit catalog (green new/orange missing marks +
anomalies popup/reset), Audit inventory 3-stage override dialog (entry →
confirm → spoilage prompt) reading spoilage dated stock from
`spoilage_bridge` against a configured temp `spoilage.db`, writing override
stock + parity fields, Spoilage-check deep-link/args builder (placeholder
base, pluggable open callback, no external launch in tests), Data quality
dialog (`analyze_products`, cross-aisle non-overwriting fill, jump to product),
CLI flags, parity round-trip with upstream `InventoryDB`.

**Clearly-labelled stubs (logged, tooltip "not wired in PySide6 port yet",
zero network):** Price batches…, Category changes…, Workflow…, Sync Data…,
Populate from CoPOS…, Manage categories… rename/remove (Add category is
functional). **Other gaps:** no background lookup-queue worker, no
image/GS1 links, no all-databases combined view, no cloud/live workflow,
data-quality online enrichment and duplicate removal not ported. See
`apps/inventory/README.md`.

## CoPOS Simulator (`apps/copos_sim`, 26 tests)

**Implemented (parity verified):** blue terminal look (palette/QSS,
header/menu/command prompt/choice bar, store label), source bar switching
`copos` read/write ⇄ `app` read-only (writes refused across every path, tested),
numbered menus + numeric command dispatch/aliases + clickable lines + Back/Esc
navigation + scope pages for out-of-scope menu areas, register (qty, optional
price override, preview/totals with upstream tax/member/discount/sale-window
behaviour, ring, clear, cash/card tender, return, void last, price check),
items list/search/heading sort + 25-field editor (create/update/PLU/Save &
Continue) + delete/merge, categories CRUD/merge, locations, inventory counts/
export, pricing 8.1/8.2 calculations/save, reports (8 kinds + dates),
import/export/counts/replace-text/constants/backup/calculator/help flows.
DB parity asserted against direct `CoPOSSim` calls.

**Gaps (documented):** interactive `QFileDialog`/`QMessageBox` flows are
covered via testable service methods rather than native dialogs; Tk F-key hints
are labels/buttons only; upstream out-of-scope areas remain out of scope
(2 Receivables/IOU, 5 Special Orders, 7 Membership, CoSAT, timekeeping, EBT,
security, labels/tags; register does not decrement QOH — upstream behaviour).
Main menus clear the previous `You Can:` bar; report Generate buttons honor
From/Thru entries; 4.7 Units of Sale reachable by command.

## CoPOS Bridge (`apps/copos_bridge`, 26 tests)

**Implemented (parity verified):** three-tab UI; Export → CoPOS with DB-file/
folder/sim-DB source + reload, scope checkboxes synced across tabs, summary,
category mapping table + dialog + auto-map/reset, optional vendor/cost/price
override layer (upstream byte-identical when unused), converted preview,
prefix/output folder, ITMCAT/ITEMS###/IPTMP### + manifest generation and ZIP,
add files to import; Import ← CoPOS with add/remove/clear + kind detection and
rejection, field presets (all/vendors/costs/prices), preview plan (matched/new/
conflicts/dupes) + apply with `BridgeStore`/`BackupLedger` backups + overwrite/
qty/create-new guards + counts compare/apply; Amend CoPOS DB with target/file
pickers, field groups (stock off by default), allow-new, ack gate, preview
parity, apply with automatic backup + ledger audit, Backups dialog (list/
restore by selection or id/delete/prune keep-20); graceful degradation when
optional upstream local-WIP `copos_amend.py` is absent; CLI flags + safe demo
copies via SQLite backup; zero network calls; preview no-write guards.

**Gaps (documented):** no cloud/Worker web path (desktop-local), no screenshot/
Tk-theme parity work, optional amend module disables its tab if missing, XLSX
import wired via upstream parser but not exercised by a synthetic workbook test.

## Integration tests (`tests/test_integration.py`, 4 tests)

- **`InventoryToCoPOSChainTests`**: inventory port `create_database` +
  `manual_add_product` → bridge export (mapping edit, manifest, files exist,
  product present, summary counts) → bridge amend preview/apply (new item,
  backup, DB row has description + SRP 3.49 from inventory) → simulator port
  shows item, rings it, tenders cash, sale total equals SRP.
- **`SpoilageInventoryParityTests`**: inventory product → spoilage port logs
  shelf 5 + backstock 2 lots and calls the same parity mirror as delivery
  dialogs → inventory DB shows shelf 5/back 2/total 7 → inventory port reads
  dated spoilage stock (5/2/7, 2 lots) → Audit inventory override to 9 (shelf 7
  / back 2) → "Spoilage check needed" prompt + deep-link URL & desktop args.
- **`UpstreamSourceTests`**: all four upstream data layers resolve/import via
  `suiteqt.upstream`; each port's `app.py --help` exits 0 with usage.

## How to re-run

```bash
cd pyside6-conversion
./scripts/run_tests.sh          # all 123 tests, offscreen
```

Manual spot checks (synthetic data only):

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python tests/_helpers/port_ops.py inventory_setup /tmp/chain
# then bridge_export_amend, copos_sim_check / spoil_inventory_setup, inventory_verify_and_override
```
