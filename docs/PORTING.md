# Porting & integration guide — PySide6 conversion

This repo (`pyside6-conversion`) is the staging ground for moving the Grocery
Suite desktop apps from Tkinter to **PySide6 (Qt 6 Widgets)**. The four original
repos stay untouched while the Qt ports are built, tested and proven at parity;
this repo is then the blueprint that flows back into each upstream app.

## Layout

```
pyside6-conversion/
├── suiteqt/                  shared UI framework (theme, models, widgets, scan, dialogs, workers, upstream)
├── apps/
│   ├── spoilage/             Spoilage Tracker port + prepare_demo + tests
│   ├── inventory/            Barcode Inventory scanner port + tests
│   ├── copos_sim/            CoPOS terminal simulator port + tests
│   └── copos_bridge/         CoPOS file bridge port + tests
├── tests/                    shared framework + cross-app integration tests (+ _helpers/port_ops.py)
├── scripts/run_tests.sh      all suites headless (QT_QPA_PLATFORM=offscreen)
├── run.sh                    launcher: ./run.sh <spoilage|inventory|copos-sim|copos-bridge>
├── docs/                     this guide, parity report, GUI feature ideas
└── .venv/                    local PySide6 6.12.x / Python 3.14 environment (gitignored)
```

## How a port reuses upstream (no changes to original repos)

Each app imports the **real data/logic modules** from its sibling upstream repo
and only rebuilds the UI layer:

| Port | Upstream repo (env override) | Modules reused |
|---|---|---|
| `apps/spoilage` | `../spoilage-tracker` (`SPOILAGE_REPO`) | `spoilage_db`, `inventory_parity` (+ `spoilage_sync`/`spoilage_mail` for future sync/email wiring) |
| `apps/inventory` | `../barcode-inventory` (`INVENTORY_REPO`) | `inventory_db`, `data_quality`, `spoilage_bridge`, `workflow_client`/`cloud_sync` (pure modules only) |
| `apps/copos_sim` | `../copos-sim` (`COPOS_SIM_REPO`) | `copos_sim_db`, `copos_sources` (+ `copos_codec`/`copos_xlsx` if needed) |
| `apps/copos_bridge` | `../copos-bridge` (`COPOS_BRIDGE_REPO`) | `translator`, `normalize`, `copos_formats`, `store`, `backups`, `copos_amend` (optional) |

`suiteqt/upstream.py` resolves sibling repos relative to `SUITE_ROOT` (the
parent of `pyside6-conversion`, i.e. the sandbox) or env vars, and prepends them
to `sys.path`. Nothing in the originals is modified; all parity tests use temp
DBs + synthetic fixtures. Demo data helpers use SQLite's backup API to copy local
data into ignored `apps/<app>/data/` — those copies never go into git.

Why reuse upstream modules now instead of copying code: the existing test
suites (inventory 171, spoilage 57, copos-sim 42, copos-bridge 55+1 = 56) continue to
guard the shared logic on every run, and the ports can demonstrate the future
integration contract (UI package + data package) without fork drift.

## Port-back status (2026-12-24 — done)

The plan below has been executed for all four apps: `inventory_qt/`,
`spoilage_qt/`, `copos_sim_qt/` and `copos_bridge_qt/` live in their upstream
repos next to the untouched data modules, each with a byte-identical vendored
`suiteqt/` (including `suiteqt/tests/`), and the launchers (`scanner_app.py`,
`spoilage_app.py`, `sim_app.py`, `bridge_app.py`) default to Qt with the
`--legacy-tk` / `GROCERY_UI=tk` escape hatch for one release. Upstream commits:
`barcode-inventory` `a5abe55` (port `69294bb` + env overrides),
`spoilage-tracker` `ca21c4c` (port `82aa5cc` + env overrides), `copos-sim`
`c76f830`, `copos-bridge` `0b8e231`. Monorepos synced/audited: `grocerystack`
`0af6a4e`; `groceryslim` `49257b1` (POS-free: CoPOS populate dialog/test
excluded by name, POS-free overrides in `slim-overrides/`, refreshed CoPOS-free
README resolutions, `.deb` 0.2.0 packaging). Upstream test totals: inventory
172 data/Tk + 174 Qt + 36 suiteqt, spoilage 58 + 42 + 36, copos-sim 42 + 33 +
36, copos-bridge 56 + 34 + 36; stack web 112/112; slim inventory 169 + 154 +
35, spoilage 58 + 42 + 35, slim web 86/86; packaging 13 + 10. Remaining:
retire Tk after field sign-off; optional screenshots refresh; Windows
port/packaging deferred until feature work is complete.

## Integration path (when originals convert to PySide6)

1. **Retire the Tk UI in small steps.** Move a port's UI files into its upstream
   repo (e.g. `spoilage_qt/` or `spoilage_app_qt.py`) leaving the data modules
   untouched; keep `suiteqt` as a shared package installed or vendored into both
   monorepos (one copy: `shared/suiteqt/`). Add a launcher flag for a release or
   two (`--legacy-tk` / env `GROCERY_UI=tk`) while the tests compare both UIs.
2. **Swap launchers.** `scanner_app.py` / `spoilage_app.py` / `sim_app.py` /
   `bridge_app.py` become thin shims importing the Qt app (`main()`), so the
   existing `.deb` wrappers, desktop entries and `grocerystack`/`groceryslim`
   sync rules keep working unchanged. `.desktop` files stay the same.
3. **Keep the headless test suites.** Upstream `test_inventory.py`,
   `test_spoilage.py`, `test_copos_sim.py`, `test_copos_bridge.py` keep testing
   the data layer; the Qt tests from `apps/*/tests/` move alongside them and
   require `QT_QPA_PLATFORM=offscreen` (or `xvfb-run -a`).
4. **Sync monorepos & packaging.** After upstream commits, run the existing
   sync (`python3 scripts/sync_from_upstream.py` + `audit_clean.py`) in
   `grocerystack` / `groceryslim`; update `packaging/` (PySide6 depends on Qt
   shared libs on Linux — add `PySide6-Essentials` + libEGL/xkbcommon to the
   `.deb` deps or bundle with PyInstaller). For Windows, PyInstaller one-file
   (measured in the framework testbed: PySide6 essentials-only exe ≈ 68 MB,
   start ≈ 1.6 s; PySide6 venv is big but PyInstaller only bundles imported Qt
   modules). Build the Windows `.exe`/installer on a `windows-latest` CI runner —
   PyInstaller cannot cross-compile.
5. **Deprecate Tk.** Remove the old UI modules once the Qt ports have passed
   real-world use; keep the Tk `setup_mac_style`/palette constants only as
   reference until monorepo docs are updated.

## Port conventions (used by all apps)

- Entry point: `apps/<name>/app.py` with `argparse`, `QApplication`, theme, and
  a `MainWindow`-style class (`SpoilageMainWindow`, etc.). `./run.sh <name>`
  bootstraps `.venv` + app.
- Tests: `apps/<name>/tests/test_<name>_port.py`, headless offscreen unittest;
  pure logic is tested by calling methods directly (no `exec()` modal loops),
  plus real store/DB parity comparisons against direct upstream API calls.
- Dialogs: `QDialog` with `result` attr, `_submit()`-style handlers callable in
  tests; modern-minimal Graphite + Teal QSS from `suiteqt.theme` (CoPOS sim keeps its own
  blue terminal QSS).
- Data safety: defaults never write to real local databases; demo data comes
  from `prepare_demo.py` (SQLite backup copies, gitignored) or CLI `--db` /
  `--databases-dir` paths; tests use `tempfile` DBs with synthetic products.
- No network in tests or on app start. Cloud sync / email / workflow actions are
  either wired to pure upstream functions behind injectable config paths or
  clearly-labelled stubs (documented in each app README).

## Known cross-app notes

- Module name collisions: `spoilage-tracker` and `barcode-inventory` both ship
  `workflow_client.py`, `workflow_ui.py`, etc. Never put both repos on
  `sys.path` before importing shared names in one process unless intended; each
  app adds its own repo at index 0 and imports its data modules at module import
  time (tests import one app per process discovery).
- Do not import Tk modules (`*_ui.py`) from Qt code — they import `tkinter` at
  top; reuse the pure logic modules or port the dialogs.
- The `inventory` app's spoilage bridge needs a `spoilage.db` path; point it at
  a temp/demo file (`--spoilage-db`) rather than the real one in tests.
