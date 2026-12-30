# Handoff — PySide6 conversion repo

- **2026-12-30 audit:** staging inventory UI tests fixed to import flat staging `app`/`models` instead of accidentally importing upstream `inventory_qt` via `sys.path`; full staging suite **389/389** offscreen (inventory 195/195, spoilage 59/59, bridge 42/42, sim 39/39, framework/workflow/integration 54/54). Latest upstream quick-add handoff and alphabetical dropdown work remain in upstream/monorepos; staging remains the port-back reference baseline.
- **2026-12-30 override cloud sync staging parity:** `apps/inventory/cloud_ui.py` mirrors upstream Sync Data override mode (confirmation + `override_cloud_catalog` dispatch) and `tests/test_inventory_port.py` covers it (staging inventory **195/195**); upstream ships `cloud_sync.override_cloud_catalog` + `POST /api/sync/inventory/override`, move/delete outbox fixes (barcode Tk 185/185, Qt 199/199, web 168/168; Worker `9346c6f7-9e51-4dd9-8c2d-8ede5f01fe31`).

State as of 2026-12-28 (parity gaps closed; **388 tests green**; port-back and
monorepo sync landed; Linux `.deb` 0.2.1 packaging landed; Windows deferred;
desktop typography now follows GNOME font family/point size/text-scaling;
latest wave adds the **PLU reference prefix cross-check** (`000000800235 → 80023`,
`000000506670 → 50667`) across Populate from CoPOS and every CoPOS import path
(desktop/web lookup note **Matched via PLU cross-check (CoPOS PLU N)**, bulk
import, counts compare, daily movement, Amend CoPOS DB, simulator), with staged
`copos_populate_qt.py` mirroring the new note; plus the Spoilage Tracker **Trash can** (14-day soft-delete
restore + automatic purge) and hidden **Thrown away (N)** filter (full
thrown-away entries hidden by default like Barcode Inventory's Not found
filter), plus short-dated delivery warnings (red all-CAPS dialog), a
separate short-date red-flag section, and an urgent admin task with aisle; plus
previous dual shelf/backstock delivery, negative stock exposure and CoPOS
Bridge top-10 movement preview
port-back: inventory Qt accepts signed stock inputs, adds **Negative (N)**
quick filter / `NEGATIVE` status, and the bridge Import tab shows the movement
top-10 preview card; latest GUI waves add inventory override → Spoilage Tracker stock parity
(automatic dated-lot reconciliation + background D1 sync), bulk actions,
expiry dashboard, inline edits, compact dropdown toolbars, shared Settings
dialog with dark/light/system theme, tuned dark-mode contrast, compact
spoilage header, collapsible activity logs, modern-minimal Graphite + Teal
palette/QSS, wrapping dialog action rows, grouped Product Details actions, and
regular-weight compact button typography). Latest parity wave:
`InventoryMainWindow` now calls `spoilage_bridge.apply_inventory_override(s)`
from every stock change (scans, qty +/−, inline/product edits, bulk/multi qty,
Audit inventory override); the shared audit override updates local Spoilage
Tracker lots immediately (dates/notes kept, FIFO decrease, latest-lot
increase, placeholder lots dated `9999-12-31` only for untracked overrides)
and falls back to the Spoilage check prompt only when the local store is
unavailable/unwritable. New Qt test `test_audit_inventory_override_updates_
spoilage_store`; integration scenario asserts no extra prompt and matching
shelf 7/back 2/total 9 spoilage stock after override. Staging tests: inventory **194/194** after the 2026-12-28 +1/−1 Qty parity port (full suite previously 388/388); upstream Tk inventory **179/179**, spoilage
**72/72**, upstream web **151/151** (PLU reference prefix cross-check tests added). Latest inventory change splits the catalog
audit toggle into **Audit lost tags** (known items marked seen; amber missing
tags) and **Audit product catalog** (existing UPCs ignored; new UPCs added
green), with the **Anomalies** dialog split into **Missing tags** and **New
items** sections across Qt, Tk and web `/inventory/`. Follow-up: local Qt
startup now clears saved quick filters when the restored filter set matches
zero rows (previously a persisted **Not found** filter could open Bread or
another aisle as an empty table); covered in
`test_window_state_search_and_sort_persist_with_settings`.
Audit update: ported upstream spoilage UTC waste-trend fix (evening
throw-aways count on the local calendar day) and the shared
ScannerBurstFilter duplicate-input regression test; suites now **376/376**.
Latest polish: shared button QSS compacted (`0.84×` base font, weight 400,
primary 500, 4×9px padding) so dialog labels fit; Product Details renders
`Save & close` literally; staged details/GS1 fixes synced; suites now
**376/376** (inventory 190, spoilage 53, copos_sim 39, copos_bridge 40,
shared+integration 54). Staged `copos_populate_qt.py` mirrors the PLU suffix
cross-check note; sibling upstream web tests are now **122/122** (zero-padded
PLU lookup/plan/amend fallback). Inventory CLI now defaults to online lookup
(matching Tk; `--offline` opt-out) and the header lookup queue renders as a teal
pill (`Lookup queue: <Database> — N pending`) with aisle breakdown tooltip.
Latest: **Product ▾ → Edit quantity in bulk…** (`BulkQuantityDialog` spin box
0–100,000,000, prefilled when rows match, extra `ask_bulk_quantity_confirm`
dialog default No, `set_quantity` per row preserving shelf/back + undo/log),
now delegating to `SyncedInventoryDB.set_many_quantities` on linked databases
(one outbox save, unchanged quantities skipped) with desktop `CloudAgent`
batch-flushing up to 40 `qty` ops per `POST /api/inventory/products/quantity-batch`
request and yielding between batches when Sync Data pauses for manual sync;
upstream Tk **179/179**, Qt **192/192**, staging **378/378**, web **126/126**;
consistent QSpinBox up/down arrow assets (`arrow-up-{light,dark}.png`) and
spin-button QSS; matching web modal/number input/window.confirm (web
**123/123**, shell v58). Staging tests now **378/378** (inventory 192).
Latest: manually populated rows (`manually_populated` truthy) count as
identified even when `lookup_status` is `not_found`, aligned with the Not found
classification across desktop SQL/all-databases stats, Missing info filter, and
web `/inventory/` server + client stats (web **123/123**, shell v58); staging
tests now **378/378** (inventory 192).
Latest: unknown/not-found products are hidden from the normal inventory view
and isolated via Product ▾ **Show not found products (N)** or the **Not found
(N)** quick-filter chip (same toggle in web `/inventory/`), with unknown rows
sorted after identified rows; tests now **377/377** (inventory 191).
Dropdown indicators: shared `suiteqt.theme` paints one congruent triangular arrow
for every `QComboBox::down-arrow` and `menu_button`/Columns `::menu-indicator`
using bundled `suiteqt/assets/arrow-down-{light,dark}.png` images (native
indicator hidden; literal `▾` stripped by `menu_button()`); tests suiteqt
**54/54**, inventory Qt **190/190**, staging **376/376**.

## What is done

- `suiteqt/` shared PySide6 framework: theme (light/dark/system palettes +
  system font/scaling aware: reads GNOME `gsettings` font-name/
  text-scaling-factor, env overrides `SUITEQT_UI_FONT`/`SUITEQT_MONO_FONT`/
  `SUITEQT_FONT_PT`/`SUITEQT_FONT_SCALE`), `preferences.py` (shared
  Preferences + SettingsDialog: theme, table font size, default aisle,
  auto-refresh interval, confirm-before-delete, auto-sync/scheduled-email
  toggles), models, widgets (`InlineEditDelegate`, `menu_button`,
  `add_menu_action`), `tableview.py` (Columns menu + QSettings persistence,
  frozen first column, table copy/context menu, toasts), `layouts.py`
  (`FlowLayout` responsive toolbar wrapping), `prefs.py` (QSettings window
  state/search/sort/quick-filter persistence), `shortcuts.py` (Ctrl+F/F5/Esc
  search shortcuts + keyboard power layer + cheat sheet), dialogs (BaseDialog
  unsaved-change guard + DiagnosticsDialog), scan burst filter, QThread
  workers, full workflow UI (login/inbox/tasks/activity/users/access log),
  upstream repo loader. Inventory toolbar is now compact grouped dropdowns
  (Databases/Sync/Product/Tools/Categories/Audit/Columns + Bulk); spoilage
  toolbar is Entries/Email/Data/Columns; tables use per-cell Status pills,
  Columns ▾ menus, sticky first column, Ctrl+C/copy menu and non-blocking
  toasts. All headings use consistent Interactive resizing (no Stretch
  columns).
- Four ports under `apps/` reuse upstream data modules read-only (never modify
  `../barcode-inventory`, `../spoilage-tracker`, `../copos-sim`,
  `../copos-bridge`):
  - `apps/spoilage/` — 53 tests; parity complete (workflow perms/UI, recipients
    cloud schedule, email/sync workers, scheduler, final sync, stock parity)
    plus painted expiry dashboard cards, multi-select bulk actions, inline
    settings dialog, compact two-row header, collapsible activity log.
  - `apps/inventory/` — 193 tests; registry, All databases view, background
    lookup queue + resume/status, details with image/GS1, undo, Audit lost tags +
    Audit product catalog + split Anomalies dialog + inventory override, Move to: bulk move to another aisle DB, inline Category
    cell editor + multi-select category combo, inline SRP/Cost/Qty editing,
    bulk discontinued/export-selected/category actions, compact dropdown
    toolbar, settings dialog, collapsible activity log, price batches, category changes,
    CoPOS populate, manage categories, full data-quality UI (+ cloud edit
    enqueue), workflow, Sync Data, Live Mode, local-mode CloudAgent event/status/
    refresh wiring + exit merge.
  - `apps/copos_sim/` — 39 tests; parity audit complete (blue terminal UI) plus
    item-list multi-select delete/CSV export.
  - `apps/copos_bridge/` — 40 tests; parity audit complete incl. XLSX test + click-sort tables + atomic Amend status + drag-drop Import/help + Settings dialog + collapsible activity log + theme-aware Amend banner.
- `tests/` — 54 tests: suite framework (36), shared workflow UI (14),
  cross-app integration (4 via `tests/_helpers/port_ops.py`).
- Docs: `README.md`, `docs/PORTING.md` (merge-back/packaging plan),
  `docs/PARITY.md` (matrix + gaps), `docs/GUI_FEATURE_IDEAS.md`.

## Shared UserEditor permission toggles (2026-12-30 — latest)

- `suiteqt/workflow_ui.py` UserEditor now shows the full grouped per-user permission catalog (27 toggles from `workflow_client.PERMISSION_CATALOG`), role-default presets for Admin/Manager/Staff/Read-only, reset-to-role-defaults on role change (+ button), and submits `permissions` overrides in create/update payloads. Synced into barcode-inventory, spoilage-tracker, copos-bridge, copos-sim. Tested by barcode-inventory `suiteqt` **55/55** and app Qt suites (barcode inventory **198/198**, spoilage **59/59**, bridge **42/42**, sim **39/39**).

## Port-back landed (2026-12-24)

- Sticky/seam + Spoilage UX fixes: `barcode-inventory` `0e3e7b5`,
  `spoilage-tracker` `d0853fc`, `copos-sim` `c7bc593`, `copos-bridge`
  `63ac2e0`; suites **172 + 183 + 45**, **58 + 49 + 45**, **42 + 37 + 45**,
  **56 + 39 + 45**. Monorepos synced: `grocerystack` `cc63e8c`,
  `groceryslim` `8ba3aad`. Fixes: sticky first-column overlay only appears
  after horizontal scrolling (no header/selection seam at offset 0);
  Spoilage right-click row menu adds Details/Edit/Thrown away/Delete and
  selects the clicked row; Send email asks for confirmation with recipients.
- Earlier workflow polish commits: `barcode-inventory` `ec1d479`,
  `spoilage-tracker` `f23b200`, `copos-sim` `9815094`, `copos-bridge`
  `6ae3e3c`; suites **172 + 183 + 45**, **58 + 48 + 45**, **42 + 37 + 45**,
  **56 + 39 + 45**. Monorepos synced: `grocerystack` `9a0c96a`,
  `groceryslim` `abbc28b`.
- Earlier UI parity wave commits: `barcode-inventory` `0d661f1`,
  `spoilage-tracker` `9440a94`, `copos-sim` `dfb4d34`, `copos-bridge`
  `ec88fea`; suites **172 + 179 + 40**, **58 + 45 + 40**, **42 + 35 + 40**,
  **56 + 37 + 40**. Monorepos synced: `grocerystack` `bc79d73`,
  `groceryslim` `ee2e215`.
- Earlier port-back commits: `barcode-inventory` `a5abe55` (`inventory_qt/`) +
  `suiteqt/` + path env overrides, suites **172 data/Tk + 174 Qt + 36 suiteqt**;
  `spoilage-tracker` `ca21c4c` (`spoilage_qt/`) + `suiteqt/` + path env
  overrides, **58 + 42 + 36**; `copos-sim` `c76f830` (`copos_sim_qt/`) +
  `suiteqt/`, **42 + 33 + 36**; `copos-bridge` `0b8e231` (`copos_bridge_qt/`) +
  `suiteqt/`, **56 + 34 + 36**.
- Launchers `scanner_app.py` / `spoilage_app.py` / `sim_app.py` /
  `bridge_app.py` dispatch to the Qt `main()` by default, keep every existing
  CLI flag/default, and retain the Tk UI via `--legacy-tk` or
  `GROCERY_UI=tk` / `tkinter` (PySide6 import failure warns and falls back).
  Repo defaults point at each repo's own `databases/`, config JSONs, `data/`
  and sibling repos (via `suiteqt.upstream`).
- Upstream data/logic modules are untouched.
- Monorepos synced and audited: `grocerystack` `0af6a4e` (all apps + web
  112/112); `groceryslim` `49257b1` (POS-free: desktop CoPOS populate dialog +
  test excluded by name, POS-free overrides under `slim-overrides/` and
  refreshed CoPOS-free README resolutions; inventory 169 + 154 + 35, spoilage
  58 + 42 + 35, slim web 86/86).
- Linux packaging landed in `groceryslim` `49257b1` (`.deb` 0.2.0):
  read-only app code under `/opt/groceryslim/apps`, per-user data root
  (`databases/`, `data/`, `config/`, `backups/`, `logs/`) with backed-up Tk-era
  migration, PySide6 `python3-pyside6.qtwidgets` dependency + xcb/EGL libs,
  `groceryslim-setup --wizard/--diagnostics/--non-interactive --answers FILE`;
  packaging tests **13 launcher/setup + 10 wizard**. Built `.deb` extracted and
  smoke-tested (wrappers, Qt `--help`, spoilage offscreen shot, non-interactive
  fresh + demo setup, diagnostics). Windows packaging intentionally deferred
  until after feature development.

## Remaining for finalization / merge

1. Retire the Tk escape hatch and Tk UI modules after field sign-off.
2. Optional polish: online lookup/image fetch stay opt-in by design; update
   packaging screenshots (capture script still captures legacy Tk windows).
3. Windows port/packaging deferred until the suite's feature work is finished.

## Rules

- Never modify upstream repos or monorepo generated `apps/*.py`; never commit
  `*.db`, `**/data/`, runtime configs, secrets, real store data/domains/emails/
  local paths. Tests use synthetic 999-prefixed GTINs, `example.invalid`, temp
  DBs, and injectable fakes.
- Public GitHub repo: `https://github.com/Punkmaxxx/pyside6-conversion`
  (branch `main`).
