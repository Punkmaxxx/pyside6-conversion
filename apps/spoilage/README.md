# Spoilage Tracker — PySide6 port

PySide6 (Qt 6 Widgets) port of the Spoilage Tracker desktop app. The real data
layer is imported unchanged from `../spoilage-tracker` (`spoilage_db`,
`inventory_parity`); only the UI layer is new. Graphite + Teal minimal theme is
shared via `suiteqt.theme`.

## Run

From the repo root (`pyside6-conversion/`):

```bash
./run.sh spoilage                 # prepares safe demo data on first run, launches the app
```

or directly:

```bash
.venv/bin/python apps/spoilage/prepare_demo.py    # SQLite-backup copies -> apps/spoilage/data/ (gitignored)
.venv/bin/python apps/spoilage/app.py [flags]
```

Flags: `--store PATH`, `--reference-dir PATH`, `--no-parity`,
`--inventory-check UPC [--shelf N --backstock N --total N]`, `--shot PATH`,
`--mail-config PATH` (default `apps/spoilage/data/spoilage-mail.json`),
`--sync-config PATH` (default `apps/spoilage/data/spoilage-sync.json`),
`--workflow-session PATH` (default `apps/spoilage/data/workflow-session.json`).

Upstream repos are located via `suiteqt.upstream` (siblings of this repo by
default; override with `SPOILAGE_REPO`, `INVENTORY_REPO`, or `SUITE_ROOT`).

## Tests

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s apps/spoilage/tests -q
# Ran 42 tests — OK
```

Covers the table model (columns/values/colours/strikeout/sorting), all dialog
workflows (expiry date/stock/hint validation, throw-away bounds, stock audit,
inventory check wizard: full flow, over-assign rejection, zero-count, back/remove,
prefill + error handling; entry details lots/actions/note; undo against a real
store; report copy) and main-window flows (merged shelf+backstock grouping,
live stats, search/sort/source filter, expiry level tints, selection-driven
buttons, stock parity mirroring on every change, and parity-disabled mode,
inventory-check replacement, audit stock, note collation, throw-away, CSV/JSON
export, undo callback, deep link mode+prefill, scan routing by mode, unknown UPC
handling; report email recipients config round-trip via the dialog, injected
sender worker logging + store meta, sync worker fake cloud/GitHub results & error
paths, and no-network behaviour when configs are missing; cached workflow
identity restore, role/default permission resolution, readonly/staff/manager
controls, badge + source filtering, shared workflow-window callback wiring and
guards across every write entry point; cloud report-schedule prefill/save/failure
and recipient permission guard; config-state startup logs, 15 s background tick
and timer lifecycle, scheduled-email due/skip/backoff, cloud effective recipients
and mark-sent handling, auto dirty/pull throttles, sync dirty clearing, GitHub backup
decisions, failure-log suppression, conflict field detail, pull quiet mode, final
shutdown sync and closeEvent shutdown).

## Feature parity with the Tk app

| Tk app feature | PySide6 port | Status |
|---|---|---|
| Main window: header, live stats, red flag banner, reference DB dropdown, toolbar rows, mode + scan, search, 11-column sortable table, activity log | `app.py` + `models.py` | implemented |
| Expiry levels colours, thrown strikethrough, merged shelf/backstock listing, `S 3 · B 2`, `remaining (-thrown)` | `models.ExpiryTableModel` | implemented |
| Delivery check-in / edit entry dialog (date, units, location, live stock hint) | `dialogs.ExpiryDialog` | implemented |
| Thrown away dialog | `dialogs.ThrowawayDialog` | implemented |
| Admin audit stock dialog | `dialogs.StockAuditDialog` | implemented |
| Inventory check wizard (location → total → date lots → confirm), zero-count, prefill, back/cancel | `dialogs.InventoryCheckDialog` | implemented |
| Entry details: lots, per-lot edit/throw/delete, shared worker note | `dialogs.EntryDetailsDialog` | implemented |
| Undo history (last 10 edits, multi-select undo) | `dialogs.UndoHistoryDialog` | implemented |
| Expiring report + copy | `dialogs.ReportDialog` | implemented |
| Email recipients & schedule dialog (local `spoilage-mail.json` + shared cloud schedule prefill/save when cloud sync configured, `canManageRecipients` guard) | `dialogs.RecipientsDialog` + `app._edit_recipients` (injectable cloud fetch/save, config path injectable) | implemented |
| Send email (coming-week report via `spoilage_mail.send_report_email` in a `QThread` worker, cloud effective recipients + `mark_report_sent_cloud`, logs result, records meta; skipped with clear log when SMTP config incomplete) | `app._send_email_now` / `_start_email_worker` + `suiteqt.workers.start_worker` | implemented (manual + scheduled triggers) |
| Sync now (cloud sync via `spoilage_sync.cloud_sync_now` + GitHub backup via `sync_now` in a worker; dirty handling, pull/auto/manual triggers, failure log suppression, conflict field detail; logs summary; no-op with clear log when unconfigured) | `app._sync_now` / `_start_sync_worker` + `suiteqt.workers.start_worker` | implemented (manual + auto/pull triggers) |
| Export CSV / JSON, delete confirmations, reference reload | `app.py` | implemented |
| Keyboard-wedge scan bursts + scan box + GTIN warning + mode routing | `suiteqt.scan.ScannerBurstFilter` + `app.py` | implemented |
| Inv-check deep link (`--inventory-check …`) | `open_inventory_check_deeplink` + flags | implemented |
| Stock parity mirrored onto Barcode Inventory DBs via `inventory_parity` | `_sync_inventory_stock` (same calls/actor) | implemented |
| Workflow client / roles / permissions / source filtering / badge / inbox window | `tracker_bridge.wc` + `app._workflow_*` + `suiteqt.workflow_ui.open_workflow_window` | implemented |
| Automatic background tick (scheduled daily email + auto/pull sync every 15 s) and final shutdown sync | `QTimer` + `_background_tick`, `_check_scheduled_email`, `_maybe_sync_auto`, `shutdown()` | implemented |

The Tk app's test suite (`spoilage-tracker/test_spoilage.py`, 47 tests) guards
the shared data layer; the port reuses that layer unchanged so those guarantees
carry over.

## Files

| File | Purpose |
|---|---|
| `app.py` | `SpoilageMainWindow`, service methods, CLI / deep link / `--shot` |
| `dialogs.py` | `ExpiryDialog`, `ThrowawayDialog`, `StockAuditDialog`, `InventoryCheckDialog`, `EntryDetailsDialog`, `UndoHistoryDialog`, `ReportDialog`, `RecipientsDialog` |
| `models.py` | columns, sort keys, `format_logged`, `ExpiryTableModel` |
| `tracker_bridge.py` | imports upstream `spoilage_db` + `inventory_parity` + `spoilage_mail` + `spoilage_sync` + `workflow_client` via `suiteqt.upstream` (always set `--workflow-session`/temp path in tests) |
| `prepare_demo.py` | safe SQLite-backup copies of local store + reference DBs into `data/`, demo lot seeding |
| `tests/test_spoilage_port.py` | 42 offscreen Qt tests |

## Behaviour notes (same as Tk app)

- `replace_count_lots()` returns **all** entries for the UPC (new location lots + other location); logs re-read `list_entries()` to compute per-location units.
- `audit_stock()` replaces only that (UPC, date) pair's lots; parity mirrors the full multi-date stock total.
- Dialogs validate with `parse_date_input`, `parse_quantity`, `normalize_location`, `normalize_note` so error text matches the Tk app.

## Data safety

`prepare_demo.py` copies local `spoilage.db` and `barcode-inventory/databases/*.db`
via the SQLite backup API into `apps/spoilage/data/` (gitignored) and seeds
demo lots in the copy only. Real upstream files are opened read-only; all writes
stay inside `data/` or `--store` targets. Never copy `data/` into git.
