# GUI feature ideas for the PySide6 ports (pragmatic, ranked)

These are capabilities that become cheap or newly possible once the apps are on
Qt 6 — proposed for **after** the initial parity ports are integrated. Ranked by
effort vs payoff; all are pure-Python/PySide6 with no new service dependencies.

**Implemented (2026-12-24):** 1 status pills, 2 window/search/sort/quick-filter/
recent persistence via QSettings, 3 Ctrl+F/F5/Esc + visible match counts, 4
Columns menu/reorder/sticky column, 5 copy cell/row/selection, 6 toasts, 9
drag-drop CoPOS files onto Bridge Import, 10 unsaved-changes guard + Enter/Esc,
12 quick-filter chips on inventory/spoilage, 13 keyboard-first shortcuts
(F2/Delete/Ctrl+Z/Ctrl+E), 19 Recent databases menu, 25 Health & diagnostics
dialog. **Next wave (2026-12-24):** 11 multi-select bulk actions (inventory
Mark/Clear discontinued + Export selected CSV/JSON + bulk Set category + Move
to; spoilage Throw away selected / Export selected / Delete selected; CoPOS Sim
item list multi-select delete/export), 14 expiry dashboard cards (QPainter
7-day unit bars, red flags, waste trend; click bars/red-flag card to filter),
16 inline cell editing (`InlineEditDelegate`: double-click SRP/Cost/Qty in
inventory), 16a compact toolbar dropdown button sets (inventory Databases ▾ /
Sync ▾ / Product ▾ / Tools ▾ / Categories ▾ / Audit ▾ / Columns ▾ + Bulk ▾;
spoilage Entries ▾ / Email ▾ / Data ▾ / Columns ▾), 20 shared Settings dialog
(`suiteqt/preferences.py`: theme light/dark/system, table font size, default
aisle, auto-refresh interval, confirm-before-delete, auto-sync and scheduled
email toggles; Help → Settings…, Ctrl+,). **Readability/space polish:**
brighter dark-mode secondary/disabled text, theme-registered pill/row-tint
colors swapping live, compact spoilage two-row header, and collapsible
Activity Logs (**Hide log / Show log**, persisted in QSettings) in inventory,
spoilage and bridge. Remaining ideas below are available for later waves.

## Quick wins (hours each, high payoff)

1. ✅ **Per-cell status pills / delegates everywhere** (already built in
   `suiteqt.widgets.StatusPillDelegate` and the spoilage/expiry table). Tk's
   Treeview can only color whole rows; Qt lets us render proper chips for
   `OK / LOW / OUT`, `Expired / Today / Tomorrow`, lookup states, audit marks,
   and sync status. Roll out to inventory + CoPOS screens.
2. ✅ **Remember window state & column layout** with `QSettings`: window size,
   splitter positions, hidden/visible columns, sort column/order, selected aisle,
   last search. Small hit that makes the apps feel professional; per-user
   settings on Windows/Linux automatically.
3. ✅ **Live search with visible match counts + `Ctrl+F` focus shortcut**, plus
   `F5` refresh, `Esc` clear. A shortcut cheat-sheet footer or first-run tip
   could list the keyboard-first flow (scanners are keyboard devices).
4. ✅ **Column show/hide + drag reorder + sticky left column** via
   `QHeaderView.setSectionsMovable` + a small "Columns" menu (persisted with
   QSettings). Long product tables benefit immediately.
5. ✅ **Copy cell / copy row / copy selection** (`Ctrl+C` with
   `QTableView` selection model; context menu "Copy UPC", "Copy row as TSV")
   — warehouse staff paste numbers into notes/tickets all day.
6. ✅ **Non-blocking toast/snackbar notifications** (a small `QStatusBar` message
   helper or frameless `QLabel` overlay) for "Saved 3 units", "Synced",
   "Invalid GTIN" instead of only the activity log; keeps the log for audit
   detail while the screen gives instant feedback.
7. ✅ **Native dark mode toggle** (follow OS `QStyleHints.colorScheme()` or a
   manual switch persisted in QSettings). Both palettes already exist in Tk;
   re-expressing the suite QSS as light/dark variants is mechanical. Good for
   back-room/evening use. (Implemented via the shared Settings dialog theme
   field `light/dark/system`; palettes, status pills, row tints and inline
   labels swap live; dark secondary/disabled text contrast tuned for
   readability.)
8. **High-DPI ready** (Qt 6 automatic). Just ensure icons/screenshots use SVG
   or `@2x` assets; helps the Windows port immediately (no manual scaling hacks
   as in Tk).
9. ✅ **CSV drag-and-drop import/export targets** (`setAcceptDrops(True)` on the
   table/cards): drop a CoPOS file or exported CSV to open the relevant Import/
   preview flow. Very natural for the CoPOS bridge (Import tab) and inventory
   data-quality fixes.
10. ✅ **Unsaved-changes guard** in dialogs (`QMessageBox` on reject when fields
    changed) + `Enter` submits, `Escape` cancels consistently across all
    dialogs.

## Medium effort (a day or two each, strong workflow wins)

11. ✅ **Multi-select bulk actions in list tables**: `ExtendedSelection` rows →
    "Throw away selected", "Export selected", "Set category", "Archive
    discontinued" actions; inventory + spoilage + CoPOS items all benefit.
    Qt's selection model gives us ranges/Ctrl-click for free. (Inventory:
    Bulk ▾ menu + Product/context actions for Set category / Mark-Clear
    discontinued / Export selected / Move to; spoilage: Entries/Data/context
    actions for Throw away selected / Delete selected / Export selected; CoPOS
    Sim items: ExtendedSelection + Delete selected / Export selected CSV.)
12. ✅ **Saved filter views / quick chips** above tables: e.g. spoilage chips
    `Expiring ≤3d`, `Expired`, `Backstock only`, `Mine`; inventory chips
    `Missing lookup info`, `Low stock`, `Discontinued`, per-aisle. Stored in
    QSettings; one click instead of typing search strings.
13. ✅ **Keyboard-first power layer**: `F2` edit, `Delete` with confirm,
    `Ctrl+Z` undo (wire to existing `edit_history` / `undo_history_entries`),
    `Ctrl+E` export, `Alt+1..n` switch aisle tabs. A `QShortcut` table is
    little code and scanner workflows become much faster.
14. ✅ **Expiration / spoilage dashboard cards** in the spoilage main window:
    Qt painting (simple `QPainter` bar sparkline or `QtCharts` if
    `PySide6-Addons` is acceptable) showing units expiring per day for the next
    7 days, red-flag concentration, and waste trend from history. Purely local
    data; clicks filter the list. (Painted `SpoilageDashboard` — 7-day unit
    bars, red-flag card, waste trend card; click a bar to filter by date,
    red-flag card to filter flagged UPCs, click again/clear filters to reset.)
15. **System tray alerts** (`QSystemTrayIcon`): when the app is running,
    show a tray badge/notification for `expired`/`today` lots and red-flag
    items, with "Open spoilage list" action. Useful on the store PC; trivial to
    disable via settings.
16. ✅ **Row expanders / inline editing**: double-click edits a single field
    inline with a `QStyledItemDelegate` (e.g. shelf/back counts, price) without
    opening the full dialog; full dialog remains for complex edits.
    (`suiteqt.widgets.InlineEditDelegate`: double-click SRP/Cost/Qty in the
    inventory table commits through the DB validation layer; full Details
    dialog stays for other edits; category keeps its inline dropdown.)
16a. ✅ **Compact dropdown toolbar sets**: grouped menus replace long button
    rows (inventory Databases ▾ / Sync ▾ / Product ▾ / Tools ▾ / Categories ▾ /
    Audit ▾ / Columns ▾ + Bulk ▾; spoilage Entries ▾ / Email ▾ / Data ▾ /
    Columns ▾) keeping every former button action reachable (and compatible
    QAction attributes) while freeing table space.
17. **Split view "table + preview pane"** for inventory: selecting a row shows
    the detail editor docked on the right (`QSplitter`) instead of a modal
    dialog, so scanning/saving many items becomes a two-click rhythm. Reuse
    the same form widget in a dock or a dialog.
18. **Print-to-PDF / report preview**: `QTextDocument` + `QPrinter` (Qt's
    printing works on Windows too) for the expiring report, audit sheets, and
    export summaries — replacing "copy to clipboard and paste elsewhere".
19. ✅ **Recent files / databases menu** for inventory (`QMenu` + QSettings):
    reopen the last aisles/DBs quickly, with missing-path prompts.
20. ✅ **Settings dialog** (shared `suiteqt` Preferences dialog): theme
    light/dark/system, table font size, default aisle, auto-refresh interval,
    confirm-before-delete, cloud sync/email toggles. One place per app instead
    of scattered env vars. (`suiteqt/preferences.py` Preferences +
    SettingsDialog; Help → Settings… / Ctrl+, in inventory, spoilage and
    CoPOS Bridge; theme applies immediately and the dark palette/QSS follows
    `settings/theme`, `settings/table_font_scale`, etc.)

## Later / strategic (bigger, but enabled by Qt)

21. **Unified "Suite Shell" launcher window** (optional): a small home screen
    with cards for Inventory, Spoilage, CoPOS Sim, CoPOS Bridge and shared
    settings/recent activity. Qt makes combining them into one executable/packaged
    app (single installer, shared session/config) far easier than Tk; the four
    apps can also stay standalone. Good for the eventual Windows `.exe` story.
22. **Web-ready components**: if any local view ever needs remote access, Qt
    Quick/QWebEngineView or a local FastAPI + `QWebEngineView` can host the
    existing web UI inside a desktop window — but only consider after parity
    ports are stable.
23. **Accessibility & i18n**: Qt's accessibility bridge (screen readers) is
    better than Tk's; setting object names/accessible names on key widgets is
    cheap now and hard to retrofit. Wrap user strings in `tr()` if
    translations ever matter.
24. **Crash-safe session restore**: `QSettings` + autosave draft state for
    long inventory checks / import previews (e.g. unfinished inventory-check
    lots) so an accidental close doesn't lose counted lots.
25. ✅ **Telemetry-free local diagnostics page**: a "Health" dialog showing DB
    paths, schema revisions, reference DB counts, last sync/email result, and a
    copy button for support (mirrors the Tk apps' log lines) — invaluable for
    store troubleshooting and packaging.

## Recommendation

Start with **1–4 + 6 + 10** (status pills, QSettings persistence, Ctrl+F/quick
actions, column management, toasts, unsaved-guard) — they polish every app with
low risk. Then add **11–13** (multi-select bulk actions, quick filters, shortcut
layer) for store-floor speed, and **14–15** (expiry dashboard + tray alerts) as
the visible "wow" additions once parity is signed off. Defer the unified suite
shell (21) until individual ports are merged upstream.
