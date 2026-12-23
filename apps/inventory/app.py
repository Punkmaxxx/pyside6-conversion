#!/usr/bin/env python3
"""PySide6 port of the Barcode Inventory scanner desktop app.

Reuses the upstream data layer from ``barcode-inventory`` (``inventory_db``,
``data_quality``, ``spoilage_bridge``) through :mod:`suiteqt.upstream` and the
shared :mod:`suiteqt` UI kit.  No Tk UI modules are imported and the default
lookup provider is an offline stub, so normal use and tests never touch the
network.

Implemented: labeled database registry dropdown + New/Edit databases, live
stats, scan row (keyboard-wedge via suiteqt.scan.ScannerBurstFilter) with a
pluggable lookup provider, search, sortable product table with lookup/manual/
discontinued/stock warnings, activity log, selection-dependent actions,
product details dialog (validation, stock mismatch warning, flags, CAS
base_fields save, delete with confirm), manual add, undo history, export
CSV/JSON, Audit catalog marks + Anomalies popup, Audit inventory 3-stage
override dialog with spoilage dated stock + deep link, and a minimal data
quality dialog.  Price batches / category changes / workflow / cloud sync /
CoPOS populate are clearly-labelled stubs (logged, no network).
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]

for _path in (str(HERE), str(REPO)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QAction, QKeySequence  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from suiteqt.models import (  # noqa: E402
    ListTableModel,
    autosize_columns,
    configure_table_view,
    set_sort_indicator,
)
from suiteqt.scan import ScannerBurstFilter  # noqa: E402
from suiteqt.theme import PAL, apply_theme  # noqa: E402
from suiteqt.widgets import (  # noqa: E402
    ActivityLog,
    button,
    hline,
    label,
    table_card,
)

from bridge import dq, idb, spoilage_bridge  # noqa: E402
from dialogs import (  # noqa: E402
    AuditAnomaliesDialog,
    DataQualityDialog,
    EditDatabasesDialog,
    InventoryAuditDialog,
    ManualAddDialog,
    ProductDetailsDialog,
    UndoHistoryDialog,
)
from models import (  # noqa: E402
    DEFAULT_SPOILAGE_BASE_URL,
    build_spoilage_check_link,
    decorate_row,
    needs_lookup_highlight,
    sort_rows,
    spoilage_check_args,
    table_columns,
)

STUB_TOOLS = (
    ("price_batches", "Price batches…"),
    ("category_changes", "Category changes…"),
    ("workflow", "Workflow…"),
    ("sync_data", "Sync Data…"),
    ("copos_populate", "Populate from CoPOS…"),
    ("manage_categories", "Manage categories…"),
)


def offline_lookup_provider(code: str):
    """Default offline lookup stub: never touches the network."""
    return {"lookup_status": "not_found"}, []


def online_lookup_provider(code: str):
    """Optional upstream online lookup chain (only used with --online)."""
    info, hits, had_error = idb.lookup_chain(code)
    return info, hits, had_error


def ensure_demo_databases(databases_dir: Path) -> bool:
    """Seed a safe synthetic demo when the databases folder has no labels."""
    registry = idb.DatabaseRegistry(base_dir=databases_dir)
    if registry.list_labels():
        return False
    registry.base_dir.mkdir(parents=True, exist_ok=True)
    demo = registry.open("Default")
    try:
        demo.record_scan("000000000017", {
            "title": "Demo Sparkling Water 1 L", "brand": "Demo Brand",
            "vendor": "Demo Vendor", "category": "Beverages", "size": "1 L",
            "srp": 1.49, "cost": 0.75, "lookup_status": "found",
        }, ["demo"], 3)
        demo.record_scan("000000000024", {"lookup_status": "not_found"}, [], 1)
    finally:
        demo.close()
    aisle = registry.open("Demo Aisle")
    try:
        aisle.record_scan("000000000031", {
            "title": "Demo Oat Crackers", "brand": "Demo Brand",
            "vendor": "Demo Vendor", "category": "Crackers", "size": "8 oz",
            "srp": 3.99, "cost": 2.10, "lookup_status": "found",
        }, ["demo"], 2)
    finally:
        aisle.close()
    registry.set_order(["Default", "Demo Aisle"])
    return True


class InventoryMainWindow(QMainWindow):
    """Barcode Inventory main window — PySide6 implementation."""

    def __init__(self, db_path=None, databases_dir=None, label=None,
                 spoilage_db_path=None, lookup_provider=None, offline: bool = True,
                 spoilage_base_url=None, open_link_callback=None):
        super().__init__()
        self.offline = bool(offline)
        self.lookup_provider = lookup_provider or offline_lookup_provider
        self.spoilage_db_path = spoilage_db_path
        self.spoilage_base_url = spoilage_base_url or DEFAULT_SPOILAGE_BASE_URL
        self.open_link_callback = open_link_callback
        self._db_closed = False

        base_dir = Path(databases_dir) if databases_dir else HERE / "data" / "databases"
        self.registry = idb.DatabaseRegistry(base_dir=base_dir)
        self.category_reg = idb.CategoryRegistry(base_dir=base_dir)

        if db_path is not None:
            self.label = idb.DatabaseRegistry.label_for_path(db_path)
            self.db = self.registry.open_path(db_path)
        else:
            if label:
                self.label = idb.display_label(idb.slugify(label))
            else:
                labels = self.registry.list_labels()
                self.label = "Default" if "Default" in labels else (
                    labels[0] if labels else "Default")
            self.db = self._open_label_db(self.label)
        self.db_path = self.db.path

        self._buf: list[str] = []
        self._times: list[float] = []
        self._last_scan = (None, 0.0)
        self.audit_mode = False
        self.inventory_audit_mode = False
        self._audit_marks: dict[str, dict[str, set[str]]] = {}
        self._inventory_audit_popup = None
        self._edit_dialog = None
        self._anomalies_dialog = None
        self._undo_dialog = None
        self._data_quality_dialog = None
        self._manual_add_dialog = None
        self._sort_col: str | None = None
        self._sort_desc = False
        self._rows: list[dict] = []
        self.stub_log: list[str] = []
        self._last_spoilage_link = None

        self._build_ui()
        self._refresh_db_choices()
        self.refresh_list()
        self._update_window_title()

        self.scan_filter = ScannerBurstFilter(
            self._on_burst_scan,
            is_blocked=lambda: QApplication.activeModalWidget() is not None,
            parent=self)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self.scan_filter)

        self._log(f"Ready. Database '{self.label}': {self.db_path}")
        self._log("Scan with the barcode reader, or type/paste a UPC and press Enter.")
        self.scan_entry.setFocus()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.setWindowTitle("Barcode Inventory")
        self.resize(1120, 780)
        self.setMinimumSize(860, 600)

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(20, 16, 20, 14)
        layout.setSpacing(8)

        # ── Header ──
        header = QHBoxLayout()
        header.addWidget(label("Barcode Inventory", "title"))
        self.header_db_label = label(self.label, "subtitle")
        header.addWidget(self.header_db_label)
        header.addStretch(1)
        self.audit_status_label = label("", "muted")
        header.addWidget(self.audit_status_label)
        self.stats_label = label("0 products", "muted")
        self.stats_label.setStyleSheet(
            f"background: {PAL['sidebar']}; color: {PAL['secondary']}; "
            "padding: 4px 10px; border-radius: 8px; font-size: 11px;")
        header.addWidget(self.stats_label)
        layout.addLayout(header)

        # ── Row 1: database controls + export/details ──
        row1 = QHBoxLayout()
        row1.addWidget(label("Database:", "muted"))
        self.db_combo = QComboBox()
        self.db_combo.setMinimumWidth(200)
        self.db_combo.currentTextChanged.connect(self._on_db_combo_changed)
        row1.addWidget(self.db_combo)
        self.new_db_btn = button("+ New database…", self._new_database_ui,
                                 tooltip="Create a new labeled database and switch to it")
        row1.addWidget(self.new_db_btn)
        self.edit_db_btn = button("Edit databases…", self._edit_databases_ui,
                                  tooltip="Reorder, copy, rename, clear or delete labeled databases")
        row1.addWidget(self.edit_db_btn)
        row1.addStretch(1)
        self.details_btn = button("Details…", self.show_selected_details,
                                  tooltip="Edit the selected product (or double-click a row)")
        row1.addWidget(self.details_btn)
        self.manual_add_btn = button("+ Add product…", self._open_manual_add,
                                     tooltip="Add a product by hand")
        row1.addWidget(self.manual_add_btn)
        self.export_btn = button("Export ▾")
        export_menu = QMenu(self.export_btn)
        self.export_csv_action = export_menu.addAction(
            "Export as CSV…", lambda: self._export_ui("csv"))
        self.export_json_action = export_menu.addAction(
            "Export as JSON…", lambda: self._export_ui("json"))
        self.export_btn.setMenu(export_menu)
        row1.addWidget(self.export_btn)
        layout.addLayout(row1)

        # ── Row 2: audit modes + tools ──
        row2 = QHBoxLayout()
        row2.addWidget(label("Audit modes:", "muted"))
        self.audit_btn = button("Audit catalog", self.toggle_audit_mode,
                                tooltip="Audit catalog: existing UPCs ignored; new UPCs highlighted green")
        self.audit_btn.setCheckable(True)
        row2.addWidget(self.audit_btn)
        self.inventory_audit_btn = button("Audit inventory", self.toggle_inventory_audit_mode,
                                          tooltip="Audit inventory: open Override stock count for scanned items")
        self.inventory_audit_btn.setCheckable(True)
        row2.addWidget(self.inventory_audit_btn)
        self.anomalies_btn = button("Anomalies", self.show_audit_anomalies)
        row2.addWidget(self.anomalies_btn)
        self.undo_btn = button("Undo changes…", self._show_undo_history)
        row2.addWidget(self.undo_btn)
        self.dq_btn = button("Data quality…", self._show_data_quality)
        row2.addWidget(self.dq_btn)
        self.tools_btn = button("Tools ▾")
        tools_menu = QMenu(self.tools_btn)
        self.stub_actions: dict[str, QAction] = {}
        tools_menu.addAction(self.undo_btn.text(), self._show_undo_history)
        tools_menu.addAction(self.dq_btn.text(), self._show_data_quality)
        tools_menu.addSeparator()
        for key, title in STUB_TOOLS:
            act = tools_menu.addAction(
                title, lambda k=key, t=title: self._stub(k, t))
            act.setToolTip("not wired in PySide6 port yet — no network calls.")
            self.stub_actions[key] = act
        self.tools_btn.setMenu(tools_menu)
        row2.addWidget(self.tools_btn)
        row2.addWidget(label("Green = new · orange = unscanned", "muted"))
        row2.addStretch(1)
        layout.addLayout(row2)

        layout.addWidget(hline())

        # ── Scan row ──
        scan_row = QHBoxLayout()
        scan_row.addWidget(label("Scan or enter UPC/EAN:"))
        self.scan_entry = QLineEdit()
        self.scan_entry.setPlaceholderText("Scan or type UPC/EAN and press Enter")
        self.scan_entry.setMinimumWidth(300)
        self.scan_entry.setStyleSheet("font-size: 14px; padding: 6px 8px;")
        self.scan_entry.returnPressed.connect(self._manual_add)
        scan_row.addWidget(self.scan_entry)
        self.add_btn = button("Add", self._manual_add, "primary")
        scan_row.addWidget(self.add_btn)
        scan_row.addWidget(label("(Scanner bursts detected anywhere in the window)", "muted"))
        scan_row.addStretch(1)
        layout.addLayout(scan_row)

        # ── Search row ──
        search_row = QHBoxLayout()
        search_row.addWidget(label("Search:", "muted"))
        self.search_entry = QLineEdit()
        self.search_entry.setPlaceholderText("UPC, product, brand, category")
        self.search_entry.setMinimumWidth(320)
        self.search_entry.textChanged.connect(lambda _t: self.refresh_list())
        search_row.addWidget(self.search_entry)
        search_row.addWidget(label("(UPC, product, brand, category)", "muted"))
        search_row.addStretch(1)
        self.add_cat_btn = button("＋ Add category", self._add_category_ui)
        search_row.addWidget(self.add_cat_btn)
        layout.addLayout(search_row)

        # ── Quick edit / selected-row actions ──
        sel_row = QHBoxLayout()
        sel_row.addWidget(label("Category for selected product:", "muted"))
        self.table_cat_combo = QComboBox()
        self.table_cat_combo.setMinimumWidth(220)
        self.table_cat_combo.setEnabled(False)
        self.table_cat_combo.activated.connect(
            lambda _i: self._apply_category_from_selection())
        sel_row.addWidget(self.table_cat_combo)
        self.discontinued_check = QCheckBox("Discontinued / no longer available")
        self.discontinued_check.setEnabled(False)
        self.discontinued_check.toggled.connect(self._toggle_discontinued_selected)
        sel_row.addWidget(self.discontinued_check)
        sel_row.addStretch(1)
        self.relookup_btn = button("↻ Re-lookup", self._refresh_selected)
        self.plus1_btn = button("+1 Qty", lambda: self._adjust_qty(1))
        self.minus1_btn = button("−1 Qty", lambda: self._adjust_qty(-1))
        self.delete_btn = button("⌫ Delete", self._delete_selected, "danger")
        self.action_buttons = [
            self.details_btn, self.relookup_btn, self.plus1_btn,
            self.minus1_btn, self.delete_btn,
        ]
        for btn in (self.relookup_btn, self.plus1_btn, self.minus1_btn, self.delete_btn):
            sel_row.addWidget(btn)
        layout.addLayout(sel_row)

        # ── Product table ──
        self.columns = table_columns()
        self.model = ListTableModel(self.columns, [], row_key="upc")
        self.table = QTableView()
        configure_table_view(self.table, self.model, select_rows=True, single=False)
        self.table.setAlternatingRowColors(False)
        self.table.horizontalHeader().setSectionsClickable(True)
        self.table.horizontalHeader().sectionClicked.connect(self._on_header_clicked)
        self.table.doubleClicked.connect(self._on_row_double_clicked)
        self.table.selectionModel().selectionChanged.connect(self._on_selection_changed)
        autosize_columns(self.table, self.columns, caps={
            "upc": 175, "title": 420, "brand": 160, "category": 180,
            "size": 110, "srp": 80, "cost": 80, "qty": 60, "database": 140,
        }, stretch_key="title")
        layout.addWidget(table_card(self.table), 1)

        # ── Activity log ──
        self.activity_log = ActivityLog("Activity Log", height=110)
        layout.addWidget(self.activity_log)

        # ── Menu bar ──
        menu_bar = self.menuBar()
        file_menu = menu_bar.addMenu("File")
        file_menu.addAction("New database…", self._new_database_ui)
        file_menu.addAction("Edit databases…", self._edit_databases_ui)
        file_menu.addAction("Add product…", self._open_manual_add)
        file_menu.addSeparator()
        file_menu.addAction("Export CSV…", lambda: self._export_ui("csv"))
        file_menu.addAction("Export JSON…", lambda: self._export_ui("json"))
        file_menu.addSeparator()
        quit_act = file_menu.addAction("Quit", self.close)
        quit_act.setShortcut(QKeySequence.StandardKey.Quit)

        audit_menu = menu_bar.addMenu("Audit")
        audit_menu.addAction("Audit catalog", self.toggle_audit_mode)
        audit_menu.addAction("Audit inventory", self.toggle_inventory_audit_mode)
        audit_menu.addAction("Anomalies", self.show_audit_anomalies)
        audit_menu.addAction("Reset audit marks", self._reset_audit_marks)

        tools_bar = menu_bar.addMenu("Tools")
        tools_bar.addAction("Undo changes…", self._show_undo_history)
        tools_bar.addAction("Data quality…", self._show_data_quality)
        tools_bar.addSeparator()
        for key, title in STUB_TOOLS:
            act = tools_bar.addAction(
                title, lambda k=key, t=title: self._stub(k, t))
            act.setToolTip("not wired in PySide6 port yet — no network calls.")

        self._refresh_category_choices()
        self._update_action_buttons()

    # ------------------------------------------------------------------
    # Logging / stats
    # ------------------------------------------------------------------
    def _log(self, msg: str) -> None:
        self.activity_log.log(msg)

    def clear_log(self) -> None:
        self.activity_log.clear()

    def log_text(self) -> str:
        return self.activity_log.text()

    def update_stats(self) -> None:
        s = self.db.stats()
        self.stats_label.setText(
            f"{s['products']} products  ·  {s['identified']} identified  ·  "
            f"{s['units']} units on hand")

    # ------------------------------------------------------------------
    # Labeled databases
    # ------------------------------------------------------------------
    def _open_label_db(self, label: str):
        return self.registry.open(label)

    def _current_slug(self) -> str:
        return idb.slugify(self.label)

    def _refresh_db_choices(self) -> None:
        labels = self.registry.list_labels()
        if self.label not in labels:
            labels = [self.label, *labels]
        self.db_combo.blockSignals(True)
        self.db_combo.clear()
        self.db_combo.addItems(labels)
        idx = self.db_combo.findText(self.label)
        if idx >= 0:
            self.db_combo.setCurrentIndex(idx)
        self.db_combo.blockSignals(False)

    def refresh_db_choices(self) -> None:
        """Public alias used by dialogs (mirrors upstream name)."""
        self._refresh_db_choices()

    def _on_db_combo_changed(self, text: str) -> None:
        if not text or idb.slugify(text) == idb.slugify(self.label):
            return
        self._switch_db(text)

    def _update_window_title(self) -> None:
        title = f"Barcode Inventory — {self.label}"
        if self.audit_mode:
            title += " · Audit catalog"
        elif self.inventory_audit_mode:
            title += " · Audit inventory"
        self.setWindowTitle(title)
        status = ""
        if self.audit_mode:
            status = "AUDIT CATALOG"
        elif self.inventory_audit_mode:
            status = "AUDIT INVENTORY"
        if hasattr(self, "audit_status_label"):
            self.audit_status_label.setText(status)

    def _switch_db(self, label: str) -> None:
        new_label = idb.display_label(idb.slugify(label))
        if idb.slugify(new_label) == idb.slugify(self.label):
            if hasattr(self, "db_combo"):
                self._refresh_db_choices()
            return False
        popup = self._inventory_audit_popup
        if popup is not None:
            try:
                popup.close_for_new_scan()
            except Exception:
                pass
        old_label = self.label
        try:
            self.db.close()
        except Exception:
            pass
        self.db = self._open_label_db(new_label)
        self.label = new_label
        self.db_path = self.db.path
        self._refresh_db_choices()
        if hasattr(self, "header_db_label"):
            self.header_db_label.setText(self.label)
        self.search_entry.blockSignals(True)
        self.search_entry.clear()
        self.search_entry.blockSignals(False)
        self._sort_col = None
        self._sort_desc = False
        self._update_heading_indicators()
        self.refresh_list()
        self._update_window_title()
        self._log(f"Switched from '{old_label}' to '{self.label}': {self.db_path}")
        return True

    def create_database(self, label: str):
        raw = (label or "").strip()
        if not raw:
            return False, "Enter a label first."
        new_label = idb.display_label(idb.slugify(raw))
        if idb.slugify(new_label) == idb.slugify(self.label):
            return True, new_label
        self._switch_db(new_label)
        return True, new_label

    def _new_database_ui(self) -> None:
        from suiteqt.dialogs import PromptDialog

        def _require(value):
            if not value.strip():
                raise ValueError("Enter a label first.")
            return value.strip()

        dlg = PromptDialog(self, "New database", "New database label (e.g. an aisle):",
                           ok_text="Create & switch", validate=_require)
        if dlg.exec() and dlg.result:
            self.create_database(dlg.result)

    def _edit_databases_ui(self):
        dlg = EditDatabasesDialog(self, self)
        self._edit_dialog = dlg
        dlg.setModal(True)
        dlg.show()
        return dlg

    def database_stats(self, label: str) -> dict:
        if idb.slugify(label) == slugify(self.label):
            return self.db.stats()
        db = self.registry.open(label)
        try:
            return db.stats()
        finally:
            db.close()

    def delete_database(self, label: str):
        db_slug = idb.slugify(label)
        if db_slug == self._current_slug():
            self._switch_db(idb.DEFAULT_DATABASE_LABEL)
        ok, message = self.registry.delete(label)
        self._refresh_db_choices()
        self._log(message)
        return ok, message

    def rename_database(self, old_label: str, new_label: str):
        old_slug = idb.slugify(old_label)
        new_slug = idb.slugify(new_label)
        was_current = old_slug == self._current_slug()
        if was_current:
            self.db.close()
        ok, message = self.registry.rename(old_label, new_label)
        if not ok:
            if was_current:
                self.db = self._open_label_db(old_label)
            self._log(message)
            return False, message
        if was_current:
            self.label = idb.display_label(new_slug)
            self.db = self._open_label_db(self.label)
            self.db_path = self.db.path
            if hasattr(self, "header_db_label"):
                self.header_db_label.setText(self.label)
            self._refresh_db_choices()
            self.search_entry.blockSignals(True)
            self.search_entry.clear()
            self.search_entry.blockSignals(False)
            self.refresh_list()
            self._update_window_title()
        else:
            self._refresh_db_choices()
        self._log(message)
        return True, message

    def copy_database(self, label: str):
        ok, message = self.registry.copy(label)
        self._refresh_db_choices()
        self._log(message)
        return ok, message

    def clear_database(self, label: str):
        if not self.registry.exists(label):
            return False, 0
        db_slug = idb.slugify(label)
        if db_slug == self._current_slug():
            removed = self.db.clear_all()
            self.refresh_list()
        else:
            db = self.registry.open(label)
            try:
                removed = db.clear_all()
            finally:
                db.close()
        self._refresh_db_choices()
        self._log(f"Cleared entries in '{idb.display_label(idb.slugify(label))}' "
                  f"({removed} products removed).")
        return True, removed

    # ------------------------------------------------------------------
    # Categories
    # ------------------------------------------------------------------
    def _refresh_category_choices(self) -> list[str]:
        cats = self.category_reg.list_categories()
        self.table_cat_combo.blockSignals(True)
        self.table_cat_combo.clear()
        self.table_cat_combo.addItem("")
        self.table_cat_combo.addItems(cats)
        self.table_cat_combo.blockSignals(False)
        return cats

    def add_category(self, name: str):
        ok, message = self.category_reg.add(name)
        if ok:
            self._refresh_category_choices()
            self._log(f"Added category '{message}' to the category dropdown")
        return ok, message

    def _add_category_ui(self) -> None:
        from suiteqt.dialogs import PromptDialog

        dlg = PromptDialog(self, "Add category",
                           "New product category (added to the shared dropdown):",
                           ok_text="Add category")
        if dlg.exec() and dlg.result:
            ok, message = self.add_category(dlg.result)
            if not ok:
                self._log(message)

    # ------------------------------------------------------------------
    # Table refresh / sort / selection
    # ------------------------------------------------------------------
    def refresh_list(self, prefer_code: str | None = None,
                     keep_codes: list[str] | None = None) -> list[dict]:
        query = self.search_entry.text() if hasattr(self, "search_entry") else ""
        rows = self.db.search(query, limit=1000)
        if self._sort_col:
            rows = sort_rows(rows, self._sort_col, self._sort_desc)
        marks = self._audit_marks_for()
        scanned, new_set = marks["scanned"], marks["new"]
        decorated = []
        for idx, r in enumerate(rows):
            decorated.append(decorate_row(
                r, idx, audit_mode=self.audit_mode, scanned=scanned,
                new_set=new_set, db_label=self.label))
        self._rows = decorated
        self.model.set_rows(decorated)
        if prefer_code and not keep_codes:
            keep_codes = [prefer_code]
        if keep_codes:
            self._select_codes(keep_codes, prefer=prefer_code)
        self.update_stats()
        self._update_action_buttons()
        return decorated

    def _select_codes(self, codes: list[str], prefer: str | None = None) -> None:
        wanted = set(codes)
        sel = self.table.selectionModel()
        if sel is None:
            return
        sel.clearSelection()
        from PySide6.QtCore import QItemSelectionModel
        flags = (QItemSelectionModel.SelectionFlag.Select
                 | QItemSelectionModel.SelectionFlag.Rows)
        target_row = None
        for r_idx, row in enumerate(self.model.rows):
            if row.get("upc") in wanted:
                idx = self.model.index(r_idx, 0)
                sel.select(idx, flags)
                if (prefer and row.get("upc") == prefer) or target_row is None:
                    target_row = r_idx
        if target_row is not None:
            first_idx = self.model.index(target_row, 0)
            sel.setCurrentIndex(first_idx, QItemSelectionModel.SelectionFlag.NoUpdate)
            self.table.scrollTo(first_idx)

    def select_row(self, code: str) -> bool:
        for r_idx, row in enumerate(self.model.rows):
            if row.get("upc") == code:
                self.table.selectRow(r_idx)
                self.table.scrollTo(self.model.index(r_idx, 0))
                self._on_selection_changed()
                return True
        return False

    def selected_codes(self) -> list[str]:
        sel = self.table.selectionModel()
        if sel is None:
            return []
        rows = sorted({idx.row() for idx in sel.selectedRows()})
        codes: list[str] = []
        for r_idx in rows:
            row = self.model.row_at(r_idx)
            if row and row.get("upc") and row["upc"] not in codes:
                codes.append(row["upc"])
        return codes

    def selected_code(self) -> str | None:
        codes = self.selected_codes()
        return codes[0] if codes else None

    def _on_selection_changed(self, *_args) -> None:
        self._update_action_buttons()
        self._sync_selected_controls()

    def _update_action_buttons(self) -> None:
        codes = self.selected_codes() if hasattr(self, "table") else []
        for btn in getattr(self, "action_buttons", []):
            btn.setEnabled(bool(codes))
        if hasattr(self, "table_cat_combo"):
            self.table_cat_combo.setEnabled(len(codes) == 1 or bool(codes))
            if hasattr(self, "discontinued_check"):
                self.discontinued_check.setEnabled(bool(codes))

    def _sync_selected_controls(self) -> None:
        codes = self.selected_codes()
        if not codes:
            self.table_cat_combo.blockSignals(True)
            self.table_cat_combo.setCurrentIndex(0)
            self.table_cat_combo.blockSignals(False)
            self.discontinued_check.blockSignals(True)
            self.discontinued_check.setChecked(False)
            self.discontinued_check.blockSignals(False)
            return
        rows = [self.db.get(c) for c in codes]
        rows = [r for r in rows if r]
        if len(rows) == 1:
            self.table_cat_combo.blockSignals(True)
            cat = rows[0].get("category") or ""
            idx = self.table_cat_combo.findText(cat)
            self.table_cat_combo.setCurrentIndex(idx if idx >= 0 else 0)
            self.table_cat_combo.blockSignals(False)
        self.discontinued_check.blockSignals(True)
        self.discontinued_check.setChecked(
            bool(rows) and all(idb.coerce_flag_safe(r.get("discontinued")) for r in rows))
        self.discontinued_check.blockSignals(False)

    def _on_header_clicked(self, section: int) -> None:
        if 0 <= section < len(self.columns):
            self._sort_by(self.columns[section].key)

    def _sort_by(self, column: str) -> None:
        if self._sort_col == column:
            self._sort_desc = not self._sort_desc
        else:
            self._sort_col = column
            self._sort_desc = False
        self._update_heading_indicators()
        selected = self.selected_code()
        self.refresh_list(prefer_code=selected)
        if not selected:
            self.table.scrollToTop()

    def _update_heading_indicators(self) -> None:
        base_labels = {
            "upc": "UPC/EAN", "title": "Product", "brand": "Brand",
            "category": "Category", "size": "Size", "srp": "SRP",
            "cost": "Cost", "qty": "Qty", "database": "Database",
        }
        for col in self.columns:
            base = base_labels.get(col.key, col.label)
            arrow = ""
            if col.key == self._sort_col:
                arrow = "  ▼" if self._sort_desc else "  ▲"
            col.label = base + arrow
        set_sort_indicator(self.table, self.columns, self._sort_col or "",
                           self._sort_desc)
        self.model.headerDataChanged.emit(Qt.Orientation.Horizontal, 0,
                                          max(0, len(self.columns) - 1))

    def _on_row_double_clicked(self, index) -> None:
        if index is not None and index.isValid():
            row = self.model.row_at(index.row())
            if row and row.get("upc"):
                self.show_details(row["upc"])

    # ------------------------------------------------------------------
    # Scan handling / lookup provider
    # ------------------------------------------------------------------
    def _already_handled(self, code: str) -> bool:
        last_code, last_t = self._last_scan
        return code == last_code and (time.monotonic() - last_t) < 0.5

    def _handle_code(self, code: str) -> None:
        self._last_scan = (code, time.monotonic())
        self.process_scan(code)

    def _manual_add(self) -> None:
        code = idb.normalize_code(self.scan_entry.text())
        if not code:
            return
        self.scan_entry.clear()
        if not self._already_handled(code):
            self._handle_code(code)

    def _on_burst_scan(self, code: str) -> None:
        code = idb.normalize_code(code)
        if not code:
            return
        self.scan_entry.clear()
        if not self._already_handled(code):
            self._handle_code(code)

    def _call_lookup_provider(self, code: str):
        """Call the pluggable provider -> (info, hits, had_error, error_text)."""
        try:
            result = self.lookup_provider(code)
        except Exception as exc:
            return {"lookup_status": "not_found"}, [], True, str(exc)
        info: dict = {}
        hits: list[str] = []
        had_error = False
        if isinstance(result, tuple):
            if len(result) >= 1 and isinstance(result[0], dict):
                info = dict(result[0])
            if len(result) >= 2 and result[1]:
                hits = list(result[1])
            if len(result) >= 3:
                had_error = bool(result[2])
        elif isinstance(result, dict):
            info = dict(result)
        if info.pop("_had_error", False):
            had_error = True
        if not info.get("lookup_status"):
            info["lookup_status"] = "not_found"
        return info, hits, had_error, ""

    def _run_lookup_for_scan(self, code: str) -> dict:
        try:
            self.db.queue_lookup(code)
        except Exception:
            pass
        info, hits, had_error, err = self._call_lookup_provider(code)
        try:
            self.db.dequeue_lookup(code)
            self.db.mark_lookup_attempted(code)
        except Exception:
            pass
        if info.get("lookup_status") == "found":
            rec = self.db.record_scan(code, info, hits or [], 0, history=False)
            bits = [rec["title"] or "(no title)"]
            if rec.get("brand"):
                bits.append(f"brand: {rec['brand']}")
            if rec.get("size"):
                bits.append(f"size: {rec['size']}")
            if rec.get("category"):
                bits.append(f"category: {rec['category']}")
            if hits:
                bits.append(f"via {hits[0]}")
            self._log(f"{code}  " + " · ".join(bits)
                      + f"  [qty {rec['quantity_on_hand']}]")
            return rec
        row = self.db.get(code) or {}
        extra = ""
        if had_error:
            extra = f" ({err or 'lookup failed'})"
        elif self.lookup_provider is offline_lookup_provider:
            extra = " (offline lookup stub)"
        self._log(f"{code}: no online match{extra} — saved as unknown "
                  f"[qty {row.get('quantity_on_hand', 0)}] (re-scan later to retry)")
        return row

    def process_scan(self, code: str) -> None:
        """Record one scanned/entered code (GUI thread)."""
        code = idb.normalize_code(code)
        if not code:
            return
        if not code.isdigit():
            self._log(f"Ignored non-numeric input: {code!r}")
            return
        if not idb.is_valid_gtin(code):
            self._log(f"{code}: warning — GTIN check digit failed "
                      f"(possible mis-scan); recording anyway")
        existing = self.db.get(code)
        if self.inventory_audit_mode:
            if existing is None:
                self._log(f"{code}: not in {self.label} — audit inventory "
                          f"skipped (add it with Audit catalog mode first)")
                return
            self._open_inventory_audit_popup(code, existing)
            return
        audit_new = False
        if self.audit_mode:
            if existing is not None:
                self._mark_audit_scan(code, False)
                self._log(f"{code}: already in {self.label} — audit catalog "
                          f"ignored (qty unchanged: {existing['quantity_on_hand']})")
                self.refresh_list(prefer_code=code)
                return
            audit_new = True
        if existing and existing.get("lookup_status") == "found":
            rec = self.db.record_scan(code, None, [], 1)
            self._log(f"{code}  {rec['title'] or '(no title)'}  "
                      f"[+1 → qty {rec['quantity_on_hand']}] already in database")
            self.refresh_list(prefer_code=code)
            return
        rec = self.db.record_scan(code, {"lookup_status": "not_found"}, [], 1)
        if audit_new:
            self._mark_audit_scan(code, True)
            self._log(f"{code}: audit catalog — new UPC added to {self.label} "
                      f"(qty {rec['quantity_on_hand']}) — looking up")
        else:
            self._log(f"{code}: scan recorded as unknown in {self.label} "
                      f"(qty {rec['quantity_on_hand']}) — looking up")
        self._run_lookup_for_scan(code)
        self.refresh_list(prefer_code=code)

    # ------------------------------------------------------------------
    # Selected-row actions
    # ------------------------------------------------------------------
    def _adjust_qty(self, delta: int) -> int:
        codes = self.selected_codes()
        if not codes:
            self._log("Select a product row first.")
            return 0
        if len(codes) == 1:
            code = codes[0]
            row = self.db.get(code)
            new_qty = max(0, int((row or {}).get("quantity_on_hand") or 0) + delta)
            self.db.set_quantity(code, new_qty)
            self._log(f"{code}: quantity set to {new_qty}")
            self.refresh_list(prefer_code=code)
            return new_qty
        updated = 0
        skipped = 0
        failures: list[tuple[str, str]] = []
        for code in codes:
            row = self.db.get(code)
            if not row:
                continue
            old_qty = int(row.get("quantity_on_hand") or 0)
            new_qty = max(0, old_qty + delta)
            if new_qty == old_qty:
                skipped += 1
                continue
            try:
                self.db.set_quantity(code, new_qty)
                updated += 1
            except Exception as exc:
                failures.append((code, str(exc)))
        label_txt = "+1" if delta > 0 else "−1"
        if updated:
            noun = "product" if updated == 1 else "products"
            extra = f" ({skipped} already at 0)" if skipped else ""
            self._log(f"Adjusted quantity ({label_txt}) for {updated} selected {noun}{extra}.")
        elif skipped:
            self._log(f"No quantity changes — {skipped} selected product(s) already at 0.")
        if failures:
            detail = ", ".join(f"{c} ({r})" for c, r in failures[:6])
            self._log(f"Quantity update failed for {len(failures)} product(s): {detail}")
        self.refresh_list(prefer_code=codes[0], keep_codes=codes)
        return updated

    def ask_confirm(self, title: str, text: str) -> bool:
        """Overridable confirmation hook (tests replace this, no modal)."""
        res = QMessageBox.question(
            self, title, text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        return res == QMessageBox.StandardButton.Yes

    def delete_codes(self, codes: list[str]) -> int:
        deleted = 0
        failures: list[tuple[str, str]] = []
        for code in codes:
            try:
                ok = self.db.delete(code)
            except Exception as exc:
                failures.append((code, str(exc)))
                continue
            if ok:
                deleted += 1
                self._log(f"{code}: deleted")
            else:
                failures.append((code, "not found"))
        if len(codes) > 1 and deleted:
            self._log(f"Deleted {deleted} of {len(codes)} selected "
                      f"products from {self.label}.")
        if failures:
            detail = ", ".join(f"{code} ({reason})" for code, reason in failures[:6])
            self._log(f"Delete failed for {len(failures)} product(s): {detail}")
        self.refresh_list()
        return deleted

    def _delete_selected(self) -> int:
        codes = self.selected_codes()
        if not codes:
            self._log("Select a product row first.")
            return 0
        if len(codes) == 1:
            title = "Delete product"
            prompt = f"Delete {codes[0]} from the inventory database?"
        else:
            title = "Delete products"
            preview = ", ".join(codes[:6]) + (" …" if len(codes) > 6 else "")
            prompt = (f"Delete {len(codes)} selected products from "
                      f"'{self.label}'?\n\n{preview}\n\n"
                      "Recent deletions can still be restored from Undo changes.")
        if not self.ask_confirm(title, prompt):
            return 0
        return self.delete_codes(codes)

    def _delete_product_from_dialog(self, upc: str):
        deleted = self.delete_codes([upc])
        if deleted:
            return True, "Deleted"
        return False, "This product is no longer in the database."

    def _refresh_selected(self) -> int:
        codes = self.selected_codes()
        if not codes:
            self._log("Select at least one product row first.")
            return 0
        refreshed = 0
        for code in codes:
            row = self.refresh_code(code, log=False, refresh=False)
            if row:
                refreshed += 1
        noun = "product" if refreshed == 1 else "products"
        self._log(f"Re-looked up {refreshed} selected {noun}.")
        self.refresh_list(prefer_code=codes[0], keep_codes=codes)
        return refreshed

    def refresh_code(self, code: str, log: bool = True, refresh: bool = True):
        before = self.db.get(code)
        if before is None:
            if log:
                self._log(f"{code}: product is no longer in the database.")
            return None
        try:
            self.db.queue_lookup(code)
        except Exception:
            pass
        info, hits, had_error, err = self._call_lookup_provider(code)
        try:
            self.db.dequeue_lookup(code)
            self.db.mark_lookup_attempted(code)
        except Exception:
            pass
        if info.get("lookup_status") == "found":
            rec = self.db.record_scan(code, info, hits or [], 0, history=False)
            if log:
                self._log(f"{code}: refreshed — {rec.get('title') or '(no title)'}"
                          + (f" · via {hits[0]}" if hits else ""))
            if refresh:
                self.refresh_list(prefer_code=code)
            return rec
        if log:
            extra = f" ({err})" if had_error and err else ""
            self._log(f"{code}: no online match{extra} — product info unchanged")
        if refresh:
            self.refresh_list(prefer_code=code)
        return before

    def set_category_for_code(self, code: str, category: str) -> bool:
        category = (category or "").strip()
        cats = self.category_reg.list_categories()
        if category and category not in cats:
            self._log(f"{code}: choose a category from the preset list.")
            return False
        try:
            row = self.db.update_fields(code, {"category": category})
        except ValueError as exc:
            self._log(f"{code}: {exc}")
            return False
        if row is None:
            return False
        self._log(f"{code}: category set to '{category or '(none)'}'")
        self.refresh_list(prefer_code=code)
        return True

    def _apply_category_from_selection(self) -> None:
        code = self.selected_code()
        if not code:
            return
        category = self.table_cat_combo.currentText().strip()
        if category:
            self.set_category_for_code(code, category)

    def set_discontinued(self, codes: list[str], value) -> int:
        flag = idb.coerce_flag_safe(value, "discontinued") if not isinstance(value, bool) \
            else (1 if value else 0)
        updated = 0
        for code in codes:
            try:
                row = self.db.update_fields(code, {"discontinued": flag})
            except ValueError:
                continue
            if row is not None:
                updated += 1
                self._log(f"{code}: discontinued {'yes' if flag else 'no'}")
        if codes:
            self.refresh_list(prefer_code=codes[0], keep_codes=codes)
        return updated

    def _toggle_discontinued_selected(self, checked: bool) -> None:
        codes = self.selected_codes()
        if not codes:
            return
        self.set_discontinued(codes, 1 if checked else 0)

    # ------------------------------------------------------------------
    # Audit catalog mode
    # ------------------------------------------------------------------
    def _audit_marks_for(self, db_slug: str | None = None) -> dict[str, set[str]]:
        slug = db_slug or self._current_slug()
        return self._audit_marks.setdefault(
            slug, {"scanned": set(), "new": set()})

    def _mark_audit_scan(self, code: str, is_new: bool = False,
                         db_slug: str | None = None) -> None:
        marks = self._audit_marks_for(db_slug)
        marks["scanned"].add(code)
        if is_new:
            marks["new"].add(code)

    def _audit_rows(self, db_slug: str | None = None) -> tuple[list[dict], list[dict]]:
        slug = db_slug or self._current_slug()
        marks = self._audit_marks_for(slug)
        scanned, new_set = marks["scanned"], marks["new"]
        rows = self.db.search("", limit=100000)
        new_rows = sorted(
            [r for r in rows if r["upc"] in new_set],
            key=lambda r: ((r.get("title") or r["upc"]).lower(), r["upc"]))
        missing_rows = sorted(
            [r for r in rows
             if scanned and r["upc"] not in scanned and r["upc"] not in new_set],
            key=lambda r: ((r.get("title") or r["upc"]).lower(), r["upc"]))
        return new_rows, missing_rows

    def _reset_audit_marks(self, popup=None) -> None:
        slug = self._current_slug()
        self._audit_marks.pop(slug, None)
        selected = self.selected_code()
        self.refresh_list(prefer_code=selected)
        self._log(f"Audit marks cleared for {self.label}.")
        if popup is not None:
            try:
                popup.close()
            except Exception:
                pass

    def toggle_audit_mode(self) -> None:
        self.audit_mode = not self.audit_mode
        if self.audit_mode:
            self.inventory_audit_mode = False
            popup = self._inventory_audit_popup
            if popup is not None:
                try:
                    popup.close_for_new_scan()
                except Exception:
                    pass
        self.audit_btn.setChecked(self.audit_mode)
        self.inventory_audit_btn.setChecked(self.inventory_audit_mode)
        self._update_window_title()
        self.refresh_list(prefer_code=self.selected_code())
        if self.audit_mode:
            self._log("Audit catalog mode ON — UPCs already in the current "
                      "database are ignored (quantity unchanged); new UPCs are "
                      "added and looked up. Green = new audit item; "
                      "orange = existing item not scanned yet.")
        else:
            self._log("Audit catalog mode OFF — normal scanning "
                      "(existing quantities increment).")

    def toggle_inventory_audit_mode(self) -> None:
        self.inventory_audit_mode = not self.inventory_audit_mode
        if self.inventory_audit_mode:
            self.audit_mode = False
        else:
            popup = self._inventory_audit_popup
            if popup is not None:
                try:
                    popup.close_for_new_scan()
                except Exception:
                    pass
        self.audit_btn.setChecked(self.audit_mode)
        self.inventory_audit_btn.setChecked(self.inventory_audit_mode)
        self._update_window_title()
        self.refresh_list(prefer_code=self.selected_code())
        if self.inventory_audit_mode:
            self._log("Audit inventory mode ON — scanning an item in the "
                      "current database opens the Override stock count "
                      "dialog; review the counted total and Confirm override "
                      "(nothing saves on Enter alone or automatically). If the "
                      "total conflicts with Spoilage Tracker dated stock, "
                      "you'll be asked to open a Spoilage check for this item.")
        else:
            self._log("Audit inventory mode OFF — normal scanning.")

    def show_audit_anomalies(self):
        new_rows, missing_rows = self._audit_rows()
        dlg = AuditAnomaliesDialog(self, self, new_rows, missing_rows)
        self._anomalies_dialog = dlg
        dlg.setModal(True)
        dlg.show()
        return dlg

    # ------------------------------------------------------------------
    # Audit inventory: spoilage dated stock + override dialog
    # ------------------------------------------------------------------
    def _spoilage_stock_for(self, code: str) -> dict:
        out = {"ok": False, "available": False, "upc": str(code or ""),
               "shelf": 0, "backstock": 0, "total": 0, "lots": 0,
               "error": "spoilage database not configured"}
        if not self.spoilage_db_path:
            return out
        try:
            return spoilage_bridge.spoilage_stock_for(code, self.spoilage_db_path)
        except Exception as exc:
            out["error"] = str(exc)
            return out

    def open_spoilage_check(self, code: str, shelf: int, backstock: int,
                            total: int):
        """Build the deep link/args and hand them to the pluggable callback."""
        args = spoilage_check_args(code, shelf, backstock, total)
        link = build_spoilage_check_link(
            self.spoilage_base_url, code, shelf, backstock, total)
        info = {"code": str(code), "shelf": int(shelf), "backstock": int(backstock),
                "total": int(total), "link": link, "args": args}
        if self.open_link_callback is not None:
            try:
                result = self.open_link_callback(link, info)
            except Exception as exc:
                ok, msg = False, str(exc)
            else:
                if isinstance(result, tuple) and len(result) == 2:
                    ok, msg = bool(result[0]), str(result[1])
                elif result is False:
                    ok, msg = False, "Spoilage check was cancelled."
                else:
                    ok, msg = True, f"opened Spoilage check for {code}"
        else:
            ok, msg = True, f"opened Spoilage check for {code} ({link})"
        if ok:
            self._log(f"{code}: opened Spoilage Tracker inventory check "
                      f"(Shelf {shelf} · Backstock {backstock} · Total {total}) "
                      f"— {link}")
        else:
            self._log(f"{code}: could not open Spoilage Tracker check: {msg}")
        self._last_spoilage_link = {"link": link, "info": info, "ok": ok, "message": msg}
        return ok, msg

    def _open_inventory_audit_popup(self, code: str, existing: dict):
        popup = self._inventory_audit_popup
        if popup is not None:
            try:
                popup.close_for_new_scan()
            except Exception:
                pass
            existing = self.db.get(code) or existing
        try:
            spoilage = self._spoilage_stock_for(code)
            dlg = InventoryAuditDialog(self, code, existing, spoilage=spoilage)
            self._inventory_audit_popup = dlg
            dlg.setModal(True)
            dlg.show()
            return dlg
        except Exception as exc:
            self._inventory_audit_popup = None
            self._log(f"{code}: could not open audit inventory popup: {exc}")
            return None

    # ------------------------------------------------------------------
    # Product details / manual add
    # ------------------------------------------------------------------
    def _save_product(self, upc: str, fields: dict, base_fields: dict | None = None):
        before = self.db.get(upc)
        if before is None:
            return False, "This product is no longer in the database."
        category = fields.get("category", "")
        if category and category not in self.category_reg.list_categories():
            return False, "Choose a category from the preset list."
        try:
            row = self.db.update_fields(upc, fields, base_fields=base_fields)
        except ValueError as exc:
            return False, str(exc)
        if row is None:
            return False, "This product is no longer in the database."
        changed = [key for key in fields if before.get(key) != row.get(key)]
        if changed:
            self._log(f"Updated product {upc}: {', '.join(changed)}")
        else:
            self._log(f"Saved product {upc} (no changes)")
        self.refresh_list(prefer_code=upc)
        return True, row

    def build_details_dialog(self, code: str):
        row = self.db.get(code)
        if not row:
            return None
        return ProductDetailsDialog(
            self, row, on_refresh=self.refresh_code, on_save=self._save_product,
            on_delete=self._delete_product_from_dialog,
            categories=self.category_reg.list_categories())

    def show_details(self, code: str):
        dlg = self.build_details_dialog(code)
        if dlg is None:
            return None
        dlg.exec()
        return dlg

    def show_selected_details(self) -> None:
        code = self.selected_code()
        if code:
            self.show_details(code)

    def manual_add_product(self, rec: dict):
        upc = idb.normalize_code(str((rec or {}).get("upc") or ""))
        if not upc:
            return False, "Enter a UPC/EAN first."
        if not upc.isdigit():
            return False, "UPC/EAN must be digits."
        if not idb.is_valid_gtin(upc):
            self._log(f"{upc}: warning — GTIN check digit failed "
                      f"(possible mis-scan); recording anyway")
        if self.db.get(upc) is not None:
            return False, f"UPC {upc} is already in '{self.label}'."
        title = str(rec.get("title") or "").strip()
        info: dict = {"lookup_status": "found" if title else "not_found"}
        for key in ("title", "brand", "vendor", "description", "category", "size"):
            val = str(rec.get(key) or "").strip()
            if val:
                info[key] = val
        for key in ("srp", "cost"):
            val = rec.get(key)
            if val not in (None, ""):
                info[key] = float(val)
        qty = int(rec.get("quantity_on_hand") or 0)
        rec_row = self.db.record_scan(upc, info, [], qty)
        fields: dict = {
            "quantity_on_hand": qty,
            "shelf_stock": qty if rec.get("shelf_stock") is None else int(rec["shelf_stock"]),
            "back_stock": 0 if rec.get("back_stock") is None else int(rec["back_stock"]),
            "discontinued": rec.get("discontinued", 0),
            "manually_populated": rec.get("manually_populated", 0),
        }
        for key in ("vendor", "srp", "cost", "description"):
            if rec.get(key) is not None:
                fields[key] = rec[key]
        try:
            row = self.db.update_fields(upc, fields) or rec_row
        except ValueError as exc:
            return False, str(exc)
        self._log(f"Added product {upc} manually in {self.label} (qty {qty})")
        self.refresh_list(prefer_code=upc)
        return True, row

    def _open_manual_add(self):
        dlg = ManualAddDialog(
            self, categories=self.category_reg.list_categories(),
            initial_upc=idb.normalize_code(self.scan_entry.text()),
            on_submit=self.manual_add_product)
        self._manual_add_dialog = dlg
        dlg.setModal(True)
        dlg.show()
        return dlg

    # ------------------------------------------------------------------
    # Undo history
    # ------------------------------------------------------------------
    def _show_undo_history(self):
        dlg = UndoHistoryDialog(self, self.db, on_undone=self._after_undo_history)
        self._undo_dialog = dlg
        dlg.setModal(True)
        dlg.show()
        return dlg

    def _after_undo_history(self, ok: bool, message: str) -> None:
        self._log(message)
        if ok:
            self.refresh_list()

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------
    def _export_ui(self, kind: str) -> None:
        rows = self.db.all_products()
        if not rows:
            self._log("Nothing to export - database is empty.")
            return
        stem = idb.slugify(self.label) or "inventory"
        initial = str(Path(self.db_path).parent / f"{stem}.{kind}")
        path, _filter = QFileDialog.getSaveFileName(
            self, f"Export inventory as {kind.upper()}", initial,
            f"{kind.upper()} file (*.{kind})")
        if not path:
            return
        self.export_to(path, kind)

    def export_to(self, path, kind: str) -> int:
        kind = (kind or "").lower()
        rows = self.db.all_products()
        if not rows:
            self._log("Nothing to export - database is empty.")
            return 0
        path = Path(path)
        if kind == "csv":
            with open(path, "w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=list(idb.ALL_FIELDS),
                                        extrasaction="ignore")
                writer.writeheader()
                writer.writerows({k: idb.csv_safe(v) for k, v in row.items()}
                                 for row in rows)
        elif kind == "json":
            path.write_text(json.dumps(rows, indent=2, ensure_ascii=False),
                            encoding="utf-8")
        else:
            raise ValueError(f"unknown export kind: {kind}")
        self._log(f"Exported {len(rows)} products to {path}")
        return len(rows)

    # ------------------------------------------------------------------
    # Data quality (minimal functional subset)
    # ------------------------------------------------------------------
    def collect_all_database_rows(self) -> list[dict]:
        rows: list[dict] = []
        labels = {idb.slugify(lbl): lbl for lbl in self.registry.list_labels()}
        labels.setdefault(self._current_slug(), self.label)
        for label in self.registry.list_labels():
            slug = idb.slugify(label)
            if slug == self._current_slug():
                db = self.db
                close_after = False
            else:
                db = self.registry.open(label)
                close_after = True
            try:
                for raw in db.all_products():
                    row = dict(raw)
                    row["_db_slug"] = slug
                    row["_db_label"] = label
                    row["db_slug"] = slug
                    row["db_label"] = label
                    rows.append(row)
            finally:
                if close_after:
                    db.close()
        return rows

    def data_quality_report(self) -> dict:
        rows = self.collect_all_database_rows()
        labels = {idb.slugify(lbl): lbl for lbl in self.registry.list_labels()}
        labels.setdefault(self._current_slug(), self.label)
        return dq.analyze_products(rows, labels)

    def data_quality_cross_aisle_proposals(self) -> list[dict]:
        rows = self.collect_all_database_rows()
        labels = {idb.slugify(lbl): lbl for lbl in self.registry.list_labels()}
        labels.setdefault(self._current_slug(), self.label)
        return dq.build_cross_aisle_preview(
            rows, labels=labels,
            allowed_categories=self.category_reg.list_categories())

    def apply_data_quality_proposals(self, proposals, allowed_categories=None) -> dict:
        """Fill only still-empty fields on each target row; never overwrites."""
        applied_rows = 0
        applied_fields = 0
        skipped = 0
        errors: list[str] = []
        handles: dict[str, tuple] = {}
        current_slug = self._current_slug()
        current_dirty = False
        try:
            for prop in proposals or []:
                slug = str(prop.get("db_slug") or prop.get("_db_slug") or "").strip()
                upc = str(prop.get("upc") or "").strip()
                if not slug or not upc:
                    skipped += 1
                    continue
                if slug in handles:
                    db, is_current = handles[slug]
                else:
                    if slug == current_slug:
                        db, is_current = self.db, True
                    else:
                        label_txt = next(
                            (lbl for lbl in self.registry.list_labels()
                             if idb.slugify(lbl) == slug),
                            idb.display_label(slug))
                        if not self.registry.exists(label_txt):
                            errors.append(f"{slug}: database not found")
                            skipped += 1
                            continue
                        db, is_current = self.registry.open(label_txt), False
                    handles[slug] = (db, is_current)
                row = db.get(upc)
                if row is None:
                    skipped += 1
                    continue
                fields = dq.recheck_proposal(
                    row, prop.get("fields") or prop.get("fields_to_fill") or {},
                    allowed_categories)
                if not fields:
                    skipped += 1
                    continue
                try:
                    updated = db.update_fields(upc, fields)
                    if updated is None:
                        skipped += 1
                        continue
                    applied_rows += 1
                    applied_fields += len(fields)
                    if is_current:
                        current_dirty = True
                except Exception as exc:
                    errors.append(f"{upc}: {exc}")
        finally:
            for _slug, (db, is_current) in handles.items():
                if not is_current:
                    try:
                        db.close()
                    except Exception:
                        pass
        if applied_rows:
            self._log(
                f"Data quality enrichment: filled {applied_fields} empty field(s) on "
                f"{applied_rows} product(s); skipped {skipped} existing/stale row(s).")
        if current_dirty:
            self.refresh_list()
        return {"applied_rows": applied_rows, "applied_fields": applied_fields,
                "skipped": skipped, "errors": errors}

    def open_data_quality_product(self, db_slug: str, upc: str):
        target_label = next(
            (lbl for lbl in self.registry.list_labels()
             if idb.slugify(lbl) == db_slug),
            idb.display_label(db_slug))
        if idb.slugify(self.label) != db_slug and self.registry.exists(target_label):
            self._switch_db(target_label)
        self.refresh_list(prefer_code=upc)
        row = self.db.get(upc)
        if row is not None:
            self._log(f"Opened product {upc} in '{self.label}'.")
        return row

    def _show_data_quality(self):
        dlg = DataQualityDialog(self, self)
        self._data_quality_dialog = dlg
        dlg.setModal(True)
        dlg.show()
        return dlg

    # ------------------------------------------------------------------
    # Clearly-labelled stubs (no network calls)
    # ------------------------------------------------------------------
    def _stub(self, key: str, title: str) -> str:
        message = f"{title}: not wired in PySide6 port yet (no network calls)."
        self.stub_log.append(key)
        self._log(message)
        return message

    def stub_price_batches(self) -> str:
        return self._stub("price_batches", "Price batches…")

    def stub_category_changes(self) -> str:
        return self._stub("category_changes", "Category changes…")

    def stub_workflow(self) -> str:
        return self._stub("workflow", "Workflow…")

    def stub_sync_data(self) -> str:
        return self._stub("sync_data", "Sync Data…")

    def stub_copos_populate(self) -> str:
        return self._stub("copos_populate", "Populate from CoPOS…")

    def stub_manage_categories(self) -> str:
        return self._stub("manage_categories", "Manage categories…")

    # ------------------------------------------------------------------
    # Close hooks
    # ------------------------------------------------------------------
    def prepare_close(self) -> None:
        if self._db_closed:
            return
        self._db_closed = True
        try:
            self.db.close()
        except Exception:
            pass

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        app = QApplication.instance()
        if app is not None and hasattr(self, "scan_filter"):
            try:
                app.removeEventFilter(self.scan_filter)
            except Exception:
                pass
        self.prepare_close()
        super().closeEvent(event)


# slugify is used in database_stats; alias imported upstream helper
slugify = idb.slugify


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Barcode Inventory scanner (PySide6 port)")
    parser.add_argument("--db", default=None,
                        help="single aisle SQLite database file path")
    parser.add_argument("--databases-dir", default=None,
                        help="labeled database registry directory "
                             "(default: apps/inventory/data/databases, gitignored)")
    parser.add_argument("--label", default=None,
                        help="labeled database to open (e.g. an aisle)")
    parser.add_argument("--spoilage-db", default=None,
                        help="optional local Spoilage Tracker SQLite store for "
                             "audit inventory dated-stock comparison")
    parser.add_argument("--offline", dest="offline", action="store_true",
                        default=True,
                        help="offline mode (default; no network lookups)")
    parser.add_argument("--online", dest="online", action="store_true",
                        default=False,
                        help="opt-in: use the upstream online lookup chain "
                             "(network calls)")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    apply_theme(app)

    offline = bool(args.offline) and not args.online
    provider = offline_lookup_provider if offline else online_lookup_provider

    default_dir = HERE / "data" / "databases"
    if args.db:
        databases_dir = Path(args.databases_dir) if args.databases_dir else default_dir
    else:
        databases_dir = Path(args.databases_dir) if args.databases_dir else default_dir
        if args.databases_dir is None:
            ensure_demo_databases(databases_dir)

    window = InventoryMainWindow(
        db_path=args.db,
        databases_dir=databases_dir,
        label=args.label,
        spoilage_db_path=args.spoilage_db,
        lookup_provider=provider,
        offline=offline,
    )
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
