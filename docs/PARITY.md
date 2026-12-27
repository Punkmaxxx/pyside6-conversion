# Parity report — PySide6 ports vs original Tk apps

Last verified: 2026-12-23, offscreen (`QT_QPA_PLATFORM=offscreen`), Python 3.14,
PySide6 6.12.1, upstream repos clean/untouched.

## Method

1. **Reuse, don't rewrite.** Each port imports the original pure-Python data /
   logic modules from its sibling upstream repo and replaces only the Tk UI, so
   the upstream suites (inventory 171, spoilage 57, copos-sim 42, copos-bridge
   55+1 = 56) remain the logic regression guard.
2. **UI-outcome parity tests.** Port tests drive real window/dialog methods and
   compare against direct upstream API calls: generated CoPOS files byte-for-byte
   (when no port-level overrides), DB rows after scans/tenders/imports/amends,
   CAS/rev, stock-parity fields, sort orders, validation/undo history, workflow
   payloads via fake `WorkflowClient`/cloud functions.
3. **Cross-app integration.** `tests/test_integration.py` runs isolated
   subprocess scenarios (`tests/_helpers/port_ops.py`): inventory → bridge
   export/amend → CoPOS DB → simulator ring/tender; inventory ⇄ spoilage stock
   parity → dated stock → audit override → deep link; CLI `--help`; upstream
   imports.
4. **No network, synthetic data only.** Temp SQLite fixtures with 999-prefixed
   synthetic GTINs; placeholder invalid domains; injectable providers/fetchers/
   clients in tests; default app mode is offline.

## Test totals

| Suite | Discover target | Result |
|---|---|---|
| SuiteQt framework | `tests -p test_suiteqt.py` | 18/18 OK |
| Shared workflow UI | `tests -p test_workflow_ui.py` | 14/14 OK |
| Integration | `tests -p test_integration.py` | 4/4 OK |
| Spoilage port | `apps/spoilage/tests` | 42/42 OK |
| Inventory port | `apps/inventory/tests` | 174/174 OK |
| CoPOS simulator port | `apps/copos_sim/tests` | 33/33 OK |
| CoPOS bridge port | `apps/copos_bridge/tests` | 34/34 OK |
| **Total** | `./scripts/run_tests.sh` | **319/319 OK** |

Inventory test breakdown: 49 core app + 20 workflow_tools + 18
copos_populate_qt + 16 category_manage + 20 dq_ui + 38 parity_wave + 13
port_gaps (Move to: bulk move, inline category cell editor, CloudAgent wiring/
exit merge, DQ cloud edit enqueue).

## Spoilage Tracker (`apps/spoilage`, 42 tests) — parity complete

Implemented & verified: merged shelf/backstock listing model/expiry colours/
stats/red flags/search/sort/reference filter; delivery check-in/edit dialog;
throw-away dialog/bounds; admin audit stock; inventory-check wizard (locations/
totals/date lots/confirm, zero-count, prefill, back/cancel); entry details
(lots/per-lot actions/shared note); undo history; expiring report/copy; CSV/
JSON export; delete confirms; keyboard-wedge scan burst handling; stock parity
mirror on every change; deep-link CLI (`--inventory-check`) with role guard;
recipients dialog with local config + cloud schedule prefill/save/failure; send
email worker (cloud effective recipients, mark-sent, meta, incomplete-SMTP log);
Sync now worker (cloud/github/pull/auto triggers, dirty handling, conflict
detail, failure suppression, final shutdown sync); workflow client/identity
restore/permissions/role defaults/badge/source filtering/guards on every write
entry point; shared Workflow window hook/refresh; 15s background tick scheduled
email + auto/pull sync; config-state startup logs; closeEvent shutdown sync.
Residual: none functional beyond the port's injectable/local config defaults
(documented in `apps/spoilage/README.md`).

## Barcode Inventory (`apps/inventory`, 174 tests)

Implemented & verified: registry/database dropdown/New + Edit databases dialog
(reorder/copy/rename/clear/delete, Default protected); **All databases**
read-only view (combined workflow-allowed rows, Database column, search/sort/
stats/title, blocked mutations + exact log guards, disabled controls, all-row
export, exit/switch); scan flow + `ScannerBurstFilter` + provider injectable
(offline default; `--online` opt-in) + **background per-DB lookup queue**
(persisted `pending_lookups`, startup resume/cleanup, dedupe, FIFO worker +
retry up to 3, cross-DB result apply with `[Label]` prefix, queue status label
single/multi/live/all-view, delete/clear/rename database cancellation);
product details (fields, stock-split warning, CAS base_fields save, **GS1
lookup + valid-image-URL button + optional injectable thumbnail**), manual add,
delete/discontinued, undo history, Audit lost tags / Audit product catalog marks and split missing-tags/new-items anomalies, 3-stage Audit
inventory override (spoilage `spoilage_bridge` dated stock + deep link/args),
price batches window, category changes window, CoPOS populate dialog (+ pure
helper parity), manage categories (usage counts, rename across DBs, delete
guards, dialog), full data-quality UI (duplicates/keeper fill/move/remove,
missing fields, GS1, cross-aisle + injected-external enrichment previews,
recheck never overwrites, cloud edit enqueue for other DBs), export CSV/JSON,
workflow UI/permissions/badge/guards, Sync Data dialog (4 modes/config/worker/
wipe confirm/logs/reopen), Live Mode (`LiveInventoryDB`, conflict dialog
keep/force/retry, mirror registry, polling refresh, exit restore).
**Gap closure:** toolbar **Move to:** bulk move dialog + service
(`move_selected_to_database` local + Live Mode request + `cloud_agent.enqueue_move`
+ destination duplicate/unknown/same refusal + all-databases/workflow guards);
**inline Category cell editor** (single click / double click on Category cell
shows a category dropdown; Escape cancels; selection commits via
`set_category_for_code`) plus multi-select quick category combo
(`set_category_for_codes`, blank clears); local-mode **CloudAgent** wiring
(`_init_cloud_agent` auto-enabled only for the default registry or explicit
`sync_background=True`, `SyncedInventoryDB` wrapper via `_open_label_db`,
200 ms event poll timer for log/status/refresh events + header cloud status,
`_stop_cloud_agent`, additive exit merge `_exit_cloud_merge` under
`cloud_sync.merge_catalogs` when configured/default).

Remaining gaps for handoff:
- Online lookup and image fetching are opt-in (`--online` / injected
  provider/`fetch_image`); offline default.
- No `--shot` screenshot helper in staging (upstream spoilage/inventory Qt
  apps include it). See `apps/inventory/README.md`.

**Ported (2026-12-24):** all parity gaps above (cloud-agent wiring, Move to
bulk/inline category editor, price batches, category changes, DQ cloud enqueue,
etc.) are closed in staging and landed in `barcode-inventory` (`a5abe55`, port
`69294bb` + env path overrides), `spoilage-tracker` (`ca21c4c`, port `82aa5cc` +
env path overrides), `copos-sim` (`c76f830`), `copos-bridge` (`0b8e231`), then
synced to `grocerystack` `0af6a4e` and `groceryslim` `49257b1` (including the
`.deb` 0.2.0 Linux packaging and 23 packaging tests). Remaining: Tk retirement
after field sign-off; Windows port/packaging deferred until feature work is
complete.

## CoPOS Simulator (`apps/copos_sim`, 33 tests) — audit complete

Parity audit vs `sim_app.py` completed: menu/command/alias resolution, register
flows/tenders/returns/void/price check, items CRUD/search/sort/merge (double
click), categories/locations/inventory/pricing/reports/import/export/backup/
counts/replace-text/constants/calculator/help, read-only app source refusal on
all writes; fixed choice-bar persistence, recursive layout disposal, report
From/Thru parity, clickable 4.7 route (removed numeric dispatch), price-editor
state, backup default name, double-click handlers. Deliberate deviations are
documented in `apps/copos_sim/README.md` (native dialogs exercised via methods,
port-only register price-override input, CLI defaults/validation, re-render of
merge categories). Upstream out-of-scope menus remain out of scope; register
does not decrement QOH (upstream behaviour).

## CoPOS Bridge (`apps/copos_bridge`, 34 tests) — audit complete

Parity audit vs `bridge_app.py` completed: Export → CoPOS (source pickers/scope/
mapping table+dialog/auto-map/reset/overrides/preview/prefix/output/ITMCAT/
ITEMS###/IPTMP###/manifest/ZIP/add-to-import), Import ← CoPOS (add/remove/clear,
kind detection + rejections, field presets, preview/apply with
`BridgeStore`/`BackupLedger` backups, overwrite/qty/new guards, counts compare/
apply, **XLSX workbook parse/preview/apply with synthetic workbook test**),
Amend CoPOS DB (preview/ack/apply/backups dialog restore/delete/prune, graceful
disable if `copos_amend` absent), double-click mapping dialog, patched
file-dialog flows, CLI aliases. Residual: no cloud/Worker path (desktop-local),
upstream WIP `copos_amend.py` dependency, port-level mapping vendor/cost/price
overrides (ignored by upstream when unset → byte parity).

## Integration tests (`tests/test_integration.py`, 4 tests)

- **InventoryToCoPOSChainTests**: inventory `create_database` +
  `manual_add_product` → bridge export (mapping edit, manifest/files, product
  present, summary) → bridge amend preview/apply (new item + backup, DB row
  description/SRP 3.49 from inventory) → simulator lists, rings, tenders cash,
  sale total = SRP.
- **SpoilageInventoryParityTests**: inventory product → spoilage logs shelf 5 +
  backstock 2 lots via delivery parity mirror → inventory DB 5/2/7 → inventory
  reads dated spoilage stock (5/2/7, 2 lots) → audit override 9 (shelf 7 /
  back 2) → spoilage prompt + deep link & desktop args.
- **UpstreamSourceTests**: all upstream data layers resolve/import via
  `suiteqt.upstream`; each port `--help` exits 0 with usage.

## How to re-run

```bash
cd pyside6-conversion
./scripts/run_tests.sh          # all 319 tests, offscreen
```
