#!/usr/bin/env python3
"""PySide6 prototype of the Spoilage Tracker desktop app.

Reuses the real data layer from ``../spoilage-tracker`` (``spoilage_db``,
``inventory_parity``) and the same dialogs/workflows as the shipping Tk app:

    • Delivery check-in (scan UPC → date + units + location → save)
    • Inventory check wizard (location → total → date lots → confirm)
    • Throw away, edit, delete, details (merged shelf/backstock lots + note)
    • Quick admin stock audit, undo history (last edits), expiring report
    • Export CSV / JSON, reference database filter, search, sortable table
    • Absolute stock parity mirror onto the reference Barcode Inventory DB

Cloud sync, scheduled email and multi-user workflow stay in the Tk app for
now (buttons are present as clearly-labelled stubs — no network calls).
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from datetime import date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
for _p in (str(HERE), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from tracker_bridge import ip, sd, sm, ss

from dialogs import (
    EntryDetailsDialog,
    ExpiryDialog,
    InventoryCheckDialog,
    RecipientsDialog,
    ReportDialog,
    StockAuditDialog,
    ThrowawayDialog,
    UndoHistoryDialog,
)
from suiteqt.workers import start_worker
from models import (
    COL_INDEX,
    COLUMNS,
    ExpiryTableModel,
    format_logged,
    shelfback_text,
    sort_rows,
)
from suiteqt.scan import ScannerBurstFilter
from suiteqt.theme import PAL, apply_theme


class SpoilageMainWindow(QMainWindow):
    """Expiration-date & incoming-stock log — PySide6 implementation."""

    def __init__(self, store_path=None, reference_dir=None, parity: bool = True,
                 deeplink: dict | None = None, mail_config_path=None,
                 sync_config_path=None):
        super().__init__()
        self.store = sd.SpoilageStore(store_path)
        self.catalog = sd.ReferenceCatalog(reference_dir)
        self.parity_enabled = bool(parity)
        self.mail_config_path = (Path(mail_config_path) if mail_config_path
                                 else HERE / "data" / "spoilage-mail.json")
        self.sync_config_path = (Path(sync_config_path) if sync_config_path
                                 else HERE / "data" / "spoilage-sync.json")
        self._workers: list = []
        self._email_busy = False
        self._sync_busy = False
        # injectable for tests (real upstream helpers by default)
        self._email_send = sm.send_report_email
        self._cloud_sync_fn = ss.cloud_sync_now
        self._github_sync_fn = ss.sync_now
        self._load_mail_config = lambda: sm.load_mail_config(path=self.mail_config_path)
        self._load_sync_config = lambda: ss.load_sync_config(path=self.sync_config_path)

        self._buf: list[str] = []
        self._times: list[float] = []
        self._last_scan = ("", 0.0)
        self.modal_open = False
        self.scan_mode = "delivery"
        self._sort_col = "expires"
        self._sort_desc = False
        self.display_rows: list[dict] = []
        self.current_group: dict | None = None
        self._columns_sized = False

        self.setWindowTitle(f"{sd.APP_NAME} — Expiration log (PySide6 prototype)")
        self.resize(1200, 860)
        self.setMinimumSize(1020, 700)

        self._build_ui()
        self._refresh_source_choices()
        self.refresh_list()

        self.key_filter = ScannerBurstFilter(
            on_scan=lambda code: (self._handle_code(code)
                                  if not self._already_handled(code) else None),
            is_blocked=lambda: self.modal_open,
            parent=self,
        )
        QApplication.instance().installEventFilter(self.key_filter)
        self._buf, self._times = [], []  # legacy attrs referenced by dialog cleanup blocks

        labels = ", ".join(self.catalog.labels) or "none"
        self._log(
            f"Reference: {self.catalog.product_count} products in "
            f"{len(self.catalog.labels)} database(s) [{labels}] — "
            f"{self.catalog.reference_dir}")
        for err in self.catalog.errors:
            self._log(f"Reference warning: {err}")
        self._log(f"Store: {self.store.path}")
        self._log("Scan a UPC/EAN to log an expiration date and incoming stock.")
        self._log(
            "PySide6 port: data layer + stock parity reuse the shipping "
            "spoilage_db / inventory_parity / spoilage_mail / spoilage_sync modules; "
            "email + sync use the local config paths above; workflow stays Tk-only.")
        self._log(f"Mail config: {self.mail_config_path}  ·  Sync config: {self.sync_config_path}")

        if deeplink:
            QTimer.singleShot(250, lambda: self.open_inventory_check_deeplink(
                deeplink.get("upc", ""),
                shelf=deeplink.get("shelf"),
                backstock=deeplink.get("backstock"),
                total=deeplink.get("total"),
            ))

    # ── UI construction ──────────────────────────────────────────────
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(20, 14, 20, 10)
        outer.setSpacing(8)

        # Header
        header = QWidget()
        hl = QHBoxLayout(header)
        hl.setContentsMargins(0, 0, 0, 0)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel(sd.APP_NAME)
        title.setObjectName("title")
        subtitle = QLabel("Expiration-date & incoming-stock log")
        subtitle.setObjectName("subtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        hl.addLayout(titles)
        hl.addStretch(1)

        right = QVBoxLayout()
        right.setSpacing(2)
        self.stats_label = QLabel("")
        self.stats_label.setObjectName("muted")
        self.stats_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.red_flag_label = QLabel("")
        self.red_flag_label.setObjectName("redFlag")
        self.red_flag_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.workflow_btn = QPushButton("Workflow…")
        self.workflow_btn.setToolTip("Workflow client is not part of this prototype")
        self.workflow_btn.setEnabled(False)
        self.workflow_btn.setFixedWidth(120)
        right.addWidget(self.stats_label, alignment=Qt.AlignmentFlag.AlignRight)
        right.addWidget(self.red_flag_label, alignment=Qt.AlignmentFlag.AlignRight)
        right.addWidget(self.workflow_btn, alignment=Qt.AlignmentFlag.AlignRight)
        hl.addLayout(right)
        outer.addWidget(header)

        # Toolbar row 1
        bar1 = QWidget()
        b1 = QHBoxLayout(bar1)
        b1.setContentsMargins(0, 0, 0, 0)
        b1.setSpacing(6)
        ref_label = QLabel("Reference database:")
        ref_label.setObjectName("muted")
        self.source_combo = QComboBox()
        self.source_combo.setFixedWidth(190)
        self.source_combo.addItem("All databases")
        self.source_combo.currentTextChanged.connect(self._on_source_changed)
        self.edit_btn = QPushButton("Edit entry…")
        self.edit_btn.clicked.connect(self._edit_selected)
        self.details_btn = QPushButton("Details…")
        self.details_btn.clicked.connect(self._show_details_selected)
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.setObjectName("danger")
        self.delete_btn.clicked.connect(self._delete_selected)
        self.report_btn = QPushButton("Expiring report…")
        self.report_btn.clicked.connect(self._show_report)
        self.email_btn = QPushButton("Send email")
        self.email_btn.setToolTip("Send the coming-week spoilage report by email")
        self.email_btn.clicked.connect(self._send_email_now)
        self.export_btn = QPushButton("Export")
        export_menu = QMenu(self)
        act_csv = export_menu.addAction("Export CSV…")
        act_csv.triggered.connect(lambda: self._export("csv"))
        act_json = export_menu.addAction("Export JSON…")
        act_json.triggered.connect(lambda: self._export("json"))
        self.export_btn.setMenu(export_menu)
        for w in (ref_label, self.source_combo, self.edit_btn, self.details_btn, self.delete_btn,
                  self.report_btn, self.email_btn):
            b1.addWidget(w)
        b1.addStretch(1)
        b1.addWidget(self.export_btn)
        outer.addWidget(bar1)

        # Toolbar row 2
        bar2 = QWidget()
        b2 = QHBoxLayout(bar2)
        b2.setContentsMargins(0, 0, 0, 0)
        b2.setSpacing(6)
        self.recipients_btn = QPushButton("Email recipients…")
        self.recipients_btn.setToolTip("Edit report email recipients + schedule")
        self.recipients_btn.clicked.connect(self._edit_recipients)
        self.sync_btn = QPushButton("Sync now")
        self.sync_btn.setToolTip("Push/pull via configured cloud or GitHub backup sync")
        self.sync_btn.clicked.connect(self._sync_now)
        self.reload_btn = QPushButton("↻ Reload")
        self.reload_btn.clicked.connect(self._reload_reference)
        self.throw_btn = QPushButton("Thrown away…")
        self.throw_btn.clicked.connect(self._throw_away_selected)
        self.undo_btn = QPushButton("Undo changes…")
        self.undo_btn.clicked.connect(self._show_undo_history)
        self.audit_btn = QPushButton("Audit stock…")
        self.audit_btn.clicked.connect(self._audit_stock_selected)
        for w in (self.recipients_btn, self.sync_btn, self.reload_btn, self.throw_btn,
                  self.undo_btn, self.audit_btn):
            b2.addWidget(w)
        b2.addStretch(1)
        outer.addWidget(bar2)

        line = QFrame()
        line.setObjectName("hline")
        line.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(line)

        # Scan row
        scan_row = QWidget()
        sr = QHBoxLayout(scan_row)
        sr.setContentsMargins(0, 0, 0, 0)
        sr.setSpacing(8)
        mode_label = QLabel("Mode:")
        mode_label.setObjectName("muted")
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Delivery check-in", "Inventory check"])
        self.mode_combo.setFixedWidth(180)
        self.mode_combo.currentTextChanged.connect(self._on_mode_change)
        scan_label = QLabel("Scan or enter UPC/EAN:")
        self.scan_edit = QLineEdit()
        self.scan_edit.setFixedWidth(230)
        self.scan_edit.returnPressed.connect(self._manual_add)
        self.enter_btn = QPushButton("Enter")
        self.enter_btn.setObjectName("primary")
        self.enter_btn.clicked.connect(self._manual_add)
        self.scan_hint = QLabel("Delivery: date + units (adds to stock)")
        self.scan_hint.setObjectName("hint")
        for w in (mode_label, self.mode_combo, scan_label, self.scan_edit, self.enter_btn, self.scan_hint):
            sr.addWidget(w)
        sr.addStretch(1)
        outer.addWidget(scan_row)

        # Search row
        search_row = QWidget()
        shr = QHBoxLayout(search_row)
        shr.setContentsMargins(0, 0, 0, 0)
        shr.setSpacing(8)
        search_label = QLabel("Search:")
        self.search_edit = QLineEdit()
        self.search_edit.setFixedWidth(380)
        self.search_edit.textChanged.connect(lambda _t: self.refresh_list())
        search_hint = QLabel("product, brand, UPC, category, source")
        search_hint.setObjectName("hint")
        shr.addWidget(search_label)
        shr.addWidget(self.search_edit)
        shr.addWidget(search_hint)
        shr.addStretch(1)
        outer.addWidget(search_row)

        # Expiration table card
        table_card = QFrame()
        table_card.setObjectName("tableCard")
        tl = QVBoxLayout(table_card)
        tl.setContentsMargins(1, 1, 1, 1)
        tl.setSpacing(0)
        self.table = QTableView()
        self.table_model = ExpiryTableModel([])
        self.table.setModel(self.table_model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(False)
        self.table.setShowGrid(False)
        self.table.setSortingEnabled(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        header_view = self.table.horizontalHeader()
        header_view.setHighlightSections(False)
        header_view.setSortIndicatorShown(True)
        header_view.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for i, (_key, _label, width) in enumerate(COLUMNS):
            self.table.setColumnWidth(i, width)
        header_view.setSortIndicator(COL_INDEX[self._sort_col], Qt.SortOrder.AscendingOrder)
        header_view.sectionClicked.connect(self._on_header_click)
        self.table.doubleClicked.connect(lambda _idx: self._edit_selected())
        self.table.selectionModel().currentRowChanged.connect(self._on_selection_changed)
        tl.addWidget(self.table)
        outer.addWidget(table_card, 1)

        # Activity log
        log_wrap = QWidget()
        lw = QVBoxLayout(log_wrap)
        lw.setContentsMargins(0, 0, 0, 0)
        lw.setSpacing(4)
        log_head = QHBoxLayout()
        log_title = QLabel("Activity Log")
        log_title.setObjectName("sectionTitle")
        clear_btn = QPushButton("Clear")
        clear_btn.setObjectName("link")
        clear_btn.clicked.connect(self._clear_log)
        log_head.addWidget(log_title)
        log_head.addStretch(1)
        log_head.addWidget(clear_btn)
        lw.addLayout(log_head)
        self.log_edit = QPlainTextEdit()
        self.log_edit.setObjectName("logBox")
        self.log_edit.setReadOnly(True)
        self.log_edit.setFixedHeight(120)
        lw.addWidget(self.log_edit)
        outer.addWidget(log_wrap)

        self._update_action_buttons()

    # ── logging / stats ──────────────────────────────────────────────
    def _log(self, msg: str) -> None:
        line = f"[{datetime.now().strftime('%H:%M:%S')}] {msg}"
        self.log_edit.appendPlainText(line)

    def _clear_log(self) -> None:
        self.log_edit.clear()

    def update_stats(self) -> None:
        s = self.store.stats(today=date.today(), days_ahead=sd.REPORT_DAYS)
        self.stats_label.setText(
            f"{s['entries']} entries · {s['units']} units · "
            f"{s['expiring']} expiring in next {sd.REPORT_DAYS + 1} days · "
            f"{s['expired']} expired")

    # ── reference databases / filtering / table ──────────────────────
    def _refresh_source_choices(self) -> None:
        labels = list(self.catalog.labels)
        values = ["All databases"] + labels
        current = self.source_combo.currentText() or "All databases"
        self.source_combo.blockSignals(True)
        self.source_combo.clear()
        self.source_combo.addItems(values)
        if current in values:
            self.source_combo.setCurrentText(current)
        else:
            self.source_combo.setCurrentIndex(0)
        self.source_combo.blockSignals(False)

    def _on_source_changed(self, _text: str) -> None:
        self.refresh_list()

    def _filtered_rows(self, sorted_for_display: bool = True) -> list[dict]:
        source = self.source_combo.currentText() if hasattr(self, "source_combo") else ""
        source_filter = None if source in ("", "All databases") else source
        rows = sd.build_entries(self.store, self.catalog, today=date.today(),
                                source_db=source_filter)
        query = self.search_edit.text() if hasattr(self, "search_edit") else ""
        rows = sd.filter_entries(rows, query)
        rows = sd.group_entries(rows)
        if sorted_for_display:
            rows = sort_rows(rows, self._sort_col, self._sort_desc)
        return rows

    def _key_for_prefer(self, rows, prefer_id):
        if prefer_id is None:
            return None
        if isinstance(prefer_id, str) and any(r.get("key") == prefer_id for r in rows):
            return prefer_id
        try:
            wanted = int(prefer_id)
        except (TypeError, ValueError):
            return None
        for row in rows:
            if wanted in (row.get("ids") or []) or wanted == row.get("id"):
                return row.get("key")
        return None

    def _selected_id(self):
        group = self.current_group
        if group is None:
            return None
        try:
            return int(group.get("id") or 0)
        except (TypeError, ValueError):
            return None

    def refresh_list(self, prefer_id=None, prefer_key=None) -> None:
        keep_key = prefer_key
        if keep_key is None and prefer_id is None and self.current_group is not None:
            keep_key = self.current_group.get("key")
        rows = self._filtered_rows()
        self.display_rows = rows
        self.table_model.set_rows(rows)
        header = self.table.horizontalHeader()
        header.setSortIndicator(
            COL_INDEX[self._sort_col],
            Qt.SortOrder.DescendingOrder if self._sort_desc else Qt.SortOrder.AscendingOrder,
        )
        if rows and not self._columns_sized:
            self._autosize_columns()

        select_key = self._key_for_prefer(rows, prefer_id) if prefer_id is not None else keep_key
        selected_group = None
        if select_key is not None:
            for i, r in enumerate(rows):
                if r.get("key") == select_key:
                    selected_group = r
                    self.table.selectRow(i)
                    self.table.scrollTo(self.table_model.index(i, 0),
                                        QAbstractItemView.ScrollHint.PositionAtCenter)
                    break
        if selected_group is None:
            self.table.clearSelection()
        self.current_group = selected_group
        self._update_action_buttons()

        flags = sd.red_flag_items(rows, today=date.today())
        if flags:
            top = flags[0]
            more = f" (+{len(flags) - 1} more)" if len(flags) > 1 else ""
            self.red_flag_label.setText(
                f"🚩 RED FLAG: {top['title'] or top['upc']} — "
                f"{top['units']} units expiring in 3–4 days{more}")
        else:
            self.red_flag_label.setText("")
        self.update_stats()

    def _autosize_columns(self) -> None:
        """Fit columns to content once (keeps dates/UPCs readable), Title stretches."""
        header = self.table.horizontalHeader()
        header.setResizeContentsPrecision(250)
        self.table.resizeColumnsToContents()
        caps = {
            "status": 112, "expires": 98, "upc": 118, "brand": 190, "category": 150,
            "stock": 92, "shelfback": 112, "note": 200, "source": 100, "logged": 100,
        }
        for i, (key, _label, base_width) in enumerate(COLUMNS):
            if key == "title":
                continue
            width = max(self.table.columnWidth(i) + 6, base_width)
            width = min(width, caps.get(key, width))
            self.table.setColumnWidth(i, width)
        header.setSectionResizeMode(COL_INDEX["title"], QHeaderView.ResizeMode.Stretch)
        self._columns_sized = True

    def _on_header_click(self, column: int) -> None:
        if column < 0 or column >= len(COLUMNS):
            return
        key = COLUMNS[column][0]
        if key == self._sort_col:
            self._sort_desc = not self._sort_desc
        else:
            self._sort_col = key
            self._sort_desc = False
        self.refresh_list(prefer_key=self.current_group.get("key") if self.current_group else None)

    def _on_selection_changed(self, current, _previous) -> None:
        if current.isValid():
            self.current_group = self.table_model.group_at(current.row())
        else:
            self.current_group = None
        self._update_action_buttons()

    def _update_action_buttons(self) -> None:
        has_group = self.current_group is not None
        for btn in (self.edit_btn, self.details_btn, self.delete_btn,
                    self.throw_btn, self.audit_btn):
            btn.setEnabled(has_group)

    # ── scanning ─────────────────────────────────────────────────────
    def _already_handled(self, code: str) -> bool:
        last_code, last_t = self._last_scan
        return code == last_code and (time.monotonic() - last_t) < 0.5

    def _handle_code(self, code: str) -> None:
        self._last_scan = (code, time.monotonic())
        self.process_scan(code)

    def _manual_add(self) -> None:
        code = sd.normalize_code(self.scan_edit.text())
        if not code:
            return
        self.scan_edit.clear()
        if not self._already_handled(code):
            self._handle_code(code)

    def process_scan(self, code: str) -> None:
        code = sd.normalize_code(code)
        if not code:
            return
        if not code.isdigit():
            self._log(f"Ignored non-numeric input: {code!r}")
            return
        if not sd.is_valid_gtin(code):
            self._log(f"{code}: warning — GTIN check digit failed "
                      f"(possible mis-scan); matching against reference anyway")
        try:
            self.catalog.reload()
            self._refresh_source_choices()
        except Exception as exc:
            self._log(f"Reference reload skipped: {exc}")
        product = self.catalog.lookup(code)
        if not product:
            self._log(f"{code}: not found in reference databases "
                      f"({self.catalog.reference_dir.name}) — no expiration logged")
            QApplication.beep()
            return
        self._log(f"{code}  {product.get('title') or '(no title)'}  "
                  f"[{product.get('source', '')}] — "
                  + ("inventory check" if self.scan_mode == "inventory"
                     else "enter date + stock"))
        if self.scan_mode == "inventory":
            self._open_inventory_check_dialog(product)
        else:
            self._open_entry_dialog(product)

    def _on_mode_change(self, text: str) -> None:
        if text.startswith("Inventory"):
            self.scan_mode = "inventory"
            self.scan_hint.setText("Inventory check: shelf/backstock → total → date lots")
            self._log("Mode: Inventory check — scan UPC, choose shelf/backstock, "
                      "enter total units, then add date + unit lots.")
        else:
            self.scan_mode = "delivery"
            self.scan_hint.setText("Delivery: date + units (adds to stock)")
            self._log("Mode: Delivery check-in — scan UPC, enter expiration date "
                      "+ units; stock is added automatically.")

    # ── service operations (shared by dialogs + tests) ───────────────
    def _product_for_row(self, row: dict) -> dict:
        product = self.catalog.lookup(row["upc"])
        if product:
            return product
        return {"upc": row["upc"], "title": "", "brand": "", "category": "",
                "size": "", "source": row.get("source_db") or ""}

    def save_entry(self, product: dict, entry: dict | None, date_iso: str,
                   qty: int, location: str):
        try:
            if entry is None:
                rec = self.store.add_entry(
                    product["upc"], date_iso, qty, product.get("source", ""),
                    location=location)
            else:
                rec = self.store.update_entry(
                    entry["id"], date_iso, qty, location=location)
                if rec is None:
                    return False, "This entry no longer exists."
        except ValueError as exc:
            return False, str(exc)
        return True, rec

    def apply_throwaway(self, entry_id: int, units: int):
        try:
            rec = self.store.update_entry(entry_id, thrown_away=units)
        except ValueError as exc:
            return False, str(exc)
        if rec is None:
            return False, "This entry no longer exists."
        return True, rec

    def apply_stock_audit(self, upc: str, exp: str, shelf: int, back: int,
                          source_label: str):
        try:
            rows = self.store.audit_stock(upc, exp, shelf, back,
                                          source_db=source_label)
        except ValueError as exc:
            return False, str(exc)
        parity = self._sync_inventory_stock(upc, source_label, log=False)
        return True, {"rows": rows, "shelf": shelf, "backstock": back,
                      "inventory": parity or {}}

    def complete_inventory_check(self, product: dict, location: str, lots,
                                 parity_box: dict):
        upc = product["upc"]
        try:
            rows = self.store.replace_count_lots(
                upc, location, lots, product.get("source", ""))
        except ValueError as exc:
            return False, str(exc)
        res = self._sync_inventory_stock(upc, product.get("source", ""), log=False)
        parity_box.clear()
        parity_box.update(res or {})
        return True, rows

    def save_note(self, upc: str, exp: str, note: str):
        try:
            rows = self.store.set_entry_note(upc, exp, note)
        except ValueError as exc:
            return False, str(exc)
        if not rows:
            return False, "This entry no longer exists."
        return True, sd.normalize_note(note)

    def _sync_inventory_stock(self, upc: str, source_label: str = "",
                              log: bool = False) -> dict:
        if not self.parity_enabled:
            res = {"updated": False, "skipped": True}
        else:
            try:
                stock = self.store.stock_by_location(upc)
                res = ip.sync_catalog_stock(
                    self.catalog, upc, source_label or "", stock,
                    actor="Spoilage Tracker")
            except Exception as exc:
                res = {"updated": False, "error": str(exc)}
        if log and res.get("updated"):
            where = res.get("source_db") or ""
            self._log(
                "Barcode Inventory stock synced"
                + (f" [{where}]" if where else "")
                + f": Shelf {res.get('shelf_stock', 0)} · "
                f"Backstock {res.get('back_stock', 0)} · "
                f"Total {res.get('quantity_on_hand', 0)}")
        elif log and res.get("error"):
            self._log(f"Barcode Inventory stock sync warning: {res['error']}")
        return res

    def _sync_changed_inventory_stocks(self, upcs, log: bool = False) -> None:
        seen = []
        for upc in upcs or []:
            code = str(upc or "").strip()
            if code and code not in seen:
                seen.append(code)
        for code in seen:
            product = self.catalog.lookup(code) or {}
            self._sync_inventory_stock(code, product.get("source") or "", log=log)

    # ── entry dialog (delivery / edit) ───────────────────────────────
    def _open_entry_dialog(self, product: dict, entry: dict | None = None):
        stock = self.store.stock_by_location(product["upc"])

        def on_save(date_iso: str, qty: int, location: str):
            return self.save_entry(product, entry, date_iso, qty, location)

        self.modal_open = True
        try:
            dlg = ExpiryDialog(self, product, on_save, entry=entry, stock=stock)
            code = dlg.exec()
        finally:
            self.modal_open = False
            self._buf, self._times = [], []
        saved = dlg.result
        if code == QDialog.DialogCode.Accepted and saved:
            sync_upc = saved.get("upc") or product.get("upc") or ""
            sync_source = product.get("source") or saved.get("source_db") or ""
            if entry is None:
                self._log(
                    f"Logged: {product.get('title') or product['upc']} — "
                    f"expires {saved['expiration_date']} · stock {saved['quantity']} · "
                    f"{saved.get('location', 'backstock')} "
                    f"[{saved.get('source_db', '')}]")
                self._log(
                    f"Current stock for {product.get('title') or product['upc']}: "
                    f"{self.store.current_stock(product['upc'])} units")
            else:
                self._log(
                    f"Updated entry #{entry['id']}: "
                    f"{product.get('upc', saved['upc'])} — "
                    f"expires {saved['expiration_date']} · stock {saved['quantity']} · "
                    f"{saved.get('location', 'backstock')}")
            self._sync_inventory_stock(sync_upc, sync_source, log=True)
            self.refresh_list(prefer_id=saved["id"])
        else:
            self._log("Expiration entry cancelled — nothing logged.")
        self.scan_edit.setFocus()

    # ── edit / throw away / details / delete / audit ─────────────────
    def _edit_selected(self, event=None):
        group = self.current_group
        if group is None:
            self._log("Select an expiration entry first (or double-click a row).")
            return
        lots = group.get("lots") or []
        if len(lots) > 1:
            self._log("This merged entry has multiple shelf/backstock lots — "
                      "opening Details… to choose a lot.")
            self._show_details_group(group)
            return
        entry_id = int(group.get("id") or 0)
        row = self.store.get_entry(entry_id)
        if not row:
            self._log(f"Entry #{entry_id} no longer exists.")
            self.refresh_list()
            return
        self._open_entry_dialog(self._product_for_row(row), entry=row)

    def _throw_away_row(self, row: dict) -> None:
        entry_id = int(row["id"])
        product = self._product_for_row(row)

        def on_save(units: int):
            return self.apply_throwaway(entry_id, units)

        self.modal_open = True
        try:
            dlg = ThrowawayDialog(self, product, row, on_save)
            code = dlg.exec()
        finally:
            self.modal_open = False
            self._buf, self._times = [], []
        saved = dlg.result
        if code == QDialog.DialogCode.Accepted and saved is not None:
            title = product.get("title") or row["upc"]
            thrown = int(saved.get("thrown_away") or 0)
            if thrown > 0:
                self._log(
                    f"Marked thrown away: entry #{entry_id} {title} — "
                    f"{thrown} of {int(saved.get('quantity') or 0)} unit(s) "
                    f"thrown away ({max(0, int(saved.get('quantity') or 0) - thrown)} remaining)")
            else:
                self._log(f"Cleared thrown-away mark for entry #{entry_id} {title}.")
            self._sync_inventory_stock(
                saved.get("upc") or row.get("upc") or "",
                product.get("source") or saved.get("source_db") or row.get("source_db") or "",
                log=True)
            self.refresh_list(prefer_id=entry_id)
        else:
            self._log("Thrown away cancelled — nothing changed.")
        self.scan_edit.setFocus()

    def _throw_away_selected(self):
        group = self.current_group
        if group is None:
            self._log("Select an expiration entry first, then mark it thrown away.")
            return
        lots = group.get("lots") or []
        if len(lots) > 1:
            self._log("This merged entry has multiple shelf/backstock lots — "
                      "open Details… and choose the lot to mark thrown away.")
            self._show_details_group(group)
            return
        entry_id = int(group.get("id") or 0)
        row = self.store.get_entry(entry_id)
        if not row:
            self._log(f"Entry #{entry_id} no longer exists.")
            self.refresh_list()
            return
        self._throw_away_row(row)

    def _show_details_selected(self):
        group = self.current_group
        if group is None:
            self._log("Select an expiration entry first to see its details.")
            return
        self._show_details_group(group)

    def _show_details_group(self, group: dict) -> None:
        key = str(group.get("key") or "")
        upc = str(group.get("upc") or "")
        exp = str(group.get("expiration_date") or "")
        product = self.catalog.lookup(upc) or {
            "upc": upc, "title": group.get("title") or "",
            "brand": group.get("brand") or "", "category": group.get("category") or "",
            "size": group.get("size") or "", "source": group.get("source_db") or "",
        }
        title = product.get("title") or upc

        def on_save_note(note: str):
            ok, payload = self.save_note(upc, exp, note)
            if ok:
                self._log(f"Note saved: {title} — expires {exp} · UPC {upc}")
            return ok, payload

        self.modal_open = True
        try:
            dlg = EntryDetailsDialog(self, group, product=product,
                                     on_save_note=on_save_note,
                                     can_write=True, can_delete=True)
            dlg.exec()
        finally:
            self.modal_open = False
            self._buf, self._times = [], []
        action = dlg.action
        note_dirty = dlg.note_dirty
        if action:
            kind, lot_id = action
            row = self.store.get_entry(int(lot_id))
            if not row:
                self._log(f"Entry #{lot_id} no longer exists.")
                self.refresh_list()
            elif kind == "edit":
                self._open_entry_dialog(self._product_for_row(row), entry=row)
            elif kind == "throw":
                self._throw_away_row(row)
            elif kind == "delete":
                if self._delete_single_row(row):
                    self.refresh_list(prefer_id=key)
        elif note_dirty:
            self.refresh_list(prefer_id=key)
        self.scan_edit.setFocus()

    def _delete_single_row(self, row: dict) -> bool:
        entry_id = int(row["id"])
        prod = self.catalog.lookup(row["upc"]) or {}
        title = prod.get("title") or "(unknown product)"
        res = QMessageBox.question(
            self, "Delete expiration entry",
            f"Delete this entry?\n\n{title}\n"
            f"Expires {row['expiration_date']} · stock {row['quantity']} · "
            f"{row.get('location') or 'backstock'}\nUPC {row['upc']}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if res != QMessageBox.StandardButton.Yes:
            return False
        if self.store.delete_entry(entry_id):
            self._log(f"Deleted entry #{entry_id}: {title} — "
                      f"expires {row['expiration_date']} · stock {row['quantity']}")
            self._sync_inventory_stock(
                row.get("upc") or "", prod.get("source") or row.get("source_db") or "",
                log=True)
            return True
        self.refresh_list()
        return False

    def _delete_selected(self):
        group = self.current_group
        if group is None:
            self._log("Select an expiration entry to delete.")
            return
        lots = group.get("lots") or []
        if len(lots) == 1:
            row = self.store.get_entry(int(group.get("id") or 0))
            if not row:
                self.refresh_list()
                return
            self._delete_single_row(row)
            return
        title = group.get("title") or "(unknown product)"
        shelf = int(group.get("shelf_remaining") or 0)
        back = int(group.get("backstock_remaining") or 0)
        res = QMessageBox.question(
            self, "Delete expiration entry",
            f"Delete this entry?\n\n{title}\n"
            f"Expires {group.get('expiration_date')} · stock {shelf + back} "
            f"(Shelf {shelf} · Backstock {back})\n{len(lots)} lot(s)\nUPC {group.get('upc')}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if res != QMessageBox.StandardButton.Yes:
            return
        deleted = 0
        for lot in lots:
            if self.store.delete_entry(int(lot.get("id") or 0)):
                deleted += 1
        if deleted:
            self._log(f"Deleted entry: {title} — expires {group.get('expiration_date')} · "
                      f"{deleted} lot(s) removed (Shelf {shelf} · Backstock {back})")
            prod = self.catalog.lookup(group.get("upc")) or {}
            self._sync_inventory_stock(
                group.get("upc") or "",
                prod.get("source") or group.get("source_db") or "", log=True)
        self.refresh_list()

    def _audit_stock_selected(self):
        group = self.current_group
        if group is None:
            self._log("Select an expiration entry first, then use Audit stock.")
            return
        upc = str(group.get("upc") or "")
        exp = str(group.get("expiration_date") or "")
        product = self.catalog.lookup(upc) or {
            "upc": upc, "title": group.get("title") or "",
            "brand": group.get("brand") or "", "category": group.get("category") or "",
            "size": group.get("size") or "", "source": group.get("source_db") or "",
        }
        source_label = product.get("source") or group.get("source_db") or ""

        def on_save(shelf: int, back: int):
            return self.apply_stock_audit(upc, exp, shelf, back, source_label)

        self.modal_open = True
        try:
            dlg = StockAuditDialog(self, product, group, on_save)
            code = dlg.exec()
        finally:
            self.modal_open = False
            self._buf, self._times = [], []
        saved = dlg.result
        if code == QDialog.DialogCode.Accepted and saved is not None:
            title = product.get("title") or upc
            shelf = int(saved.get("shelf") or 0)
            back = int(saved.get("backstock") or 0)
            self._log(
                f"Stock audit saved: {title} — expires {exp} · "
                f"Shelf {shelf} · Backstock {back} · Total {shelf + back} unit(s)")
            inv = saved.get("inventory") or {}
            if inv.get("updated"):
                self._log(
                    f"Barcode Inventory stock updated to match: "
                    f"Shelf {inv.get('shelf_stock', 0)} · "
                    f"Backstock {inv.get('back_stock', 0)} · "
                    f"Total {inv.get('quantity_on_hand', 0)}")
            elif inv.get("error"):
                self._log(f"Barcode Inventory stock update warning: {inv['error']}")
            self.refresh_list(prefer_id=group.get("key"))
        else:
            self._log("Stock audit cancelled — nothing changed.")
        self.scan_edit.setFocus()

    # ── inventory check wizard + audit-override deep link ────────────
    def open_inventory_check_deeplink(self, upc: str, shelf=None,
                                      backstock=None, total=None) -> None:
        code = sd.normalize_code(str(upc or "")) or str(upc or "").strip()
        self.catalog.reload()
        product = self.catalog.lookup(code)
        if not product:
            self._log(f"{code}: inventory check link — not found in reference databases")
            QApplication.beep()
            return
        prefill = None
        if shelf is not None or backstock is not None or total is not None:
            try:
                sh = max(0, int(shelf or 0))
                bk = max(0, int(backstock or 0))
                tt = max(0, int(total if total is not None else sh + bk))
                prefill = {"shelf": sh, "backstock": bk, "total": tt}
            except (TypeError, ValueError):
                prefill = None
        if self.scan_mode != "inventory":
            self.scan_mode = "inventory"
            self.mode_combo.blockSignals(True)
            self.mode_combo.setCurrentText("Inventory check")
            self.mode_combo.blockSignals(False)
            self.scan_hint.setText("Inventory check: shelf/backstock → total → date lots")
        self._log(f"{code}  {product.get('title') or '(no title)'}  "
                  f"[{product.get('source', '')}] — inventory check link")
        self._open_inventory_check_dialog(product, prefill=prefill)

    def _open_inventory_check_dialog(self, product: dict, prefill=None):
        upc = product["upc"]
        stock = self.store.stock_by_location(upc)
        parity: dict = {}

        def on_complete(location: str, lots: list[dict]):
            return self.complete_inventory_check(product, location, lots, parity)

        self.modal_open = True
        try:
            dlg = InventoryCheckDialog(self, product, on_complete,
                                       stock=stock, prefill=prefill)
            code = dlg.exec()
        finally:
            self.modal_open = False
            self._buf, self._times = [], []
        saved = dlg.result
        if code == QDialog.DialogCode.Accepted and saved is not None:
            loc = dlg.location
            rows = self.store.list_entries()
            mine = [r for r in rows if r["upc"] == upc
                    and (r.get("location") or "backstock") == loc]
            units = sum(int(r.get("quantity") or 0) for r in mine)
            self._log(
                f"Inventory check ({loc}): "
                f"{product.get('title') or upc} — stock {units} unit(s) "
                f"across {len(mine)} lot(s) [{product.get('source', '')}]")
            if parity.get("updated"):
                self._log(
                    f"Barcode Inventory stock updated to match: "
                    f"Shelf {parity.get('shelf_stock', 0)} · "
                    f"Backstock {parity.get('back_stock', 0)} · "
                    f"Total {parity.get('quantity_on_hand', 0)}")
            elif parity.get("error"):
                self._log(f"Barcode Inventory stock update warning: {parity['error']}")
            self.refresh_list()
        else:
            self._log("Inventory check cancelled — nothing changed.")
        self.scan_edit.setFocus()

    # ── undo history ─────────────────────────────────────────────────
    def _show_undo_history(self) -> None:
        self.modal_open = True
        try:
            dlg = UndoHistoryDialog(self, self.store, on_undone=self._after_undo_history)
            dlg.exec()
        finally:
            self.modal_open = False
            self._buf, self._times = [], []
        self.scan_edit.setFocus()

    def _after_undo_history(self, ok: bool, message: str) -> None:
        self._log(message)
        if ok:
            upcs = sorted({str(r.get("upc") or "") for r in self.store.list_entries()
                           if r.get("upc")})
            self._sync_changed_inventory_stocks(upcs, log=False)
            self.refresh_list()

    # ── report / export / reload ─────────────────────────────────────
    def _show_report(self) -> None:
        today = date.today()
        entries = sd.expiring_entries(self.store, self.catalog, today=today,
                                      days_ahead=sd.REPORT_DAYS)
        text = sd.daily_report_text(entries, today=today, days_ahead=sd.REPORT_DAYS)
        subtitle = (f"{len(entries)} item(s) expiring in the coming week "
                    f"({sd.REPORT_DAYS + 1} days) — {today.isoformat()}")
        self.modal_open = True
        try:
            dlg = ReportDialog(self, text, subtitle)
            dlg.exec()
        finally:
            self.modal_open = False
            self._buf, self._times = [], []
        self.scan_edit.setFocus()

    def write_export(self, path: str, fmt: str) -> tuple[bool, str]:
        rows = self._filtered_rows(sorted_for_display=False)
        if not rows:
            return False, "Nothing to export — no expiration entries match."
        rows = sorted(rows, key=lambda r: (r["expiration_date"], r["id"]))
        out_rows = sd.export_rows(rows)
        try:
            if fmt == "json":
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(out_rows, fh, indent=2, ensure_ascii=False)
            else:
                with open(path, "w", newline="", encoding="utf-8") as fh:
                    writer = csv.DictWriter(fh, fieldnames=list(sd.EXPORT_FIELDS))
                    writer.writeheader()
                    writer.writerows({k: sd.csv_safe(v) for k, v in row.items()}
                                     for row in out_rows)
        except OSError as exc:
            return False, f"Export failed: {exc}"
        return True, f"Exported {len(rows)} entries to {path}"

    def _export(self, fmt: str) -> None:
        default = f"spoilage-{date.today():%Y%m%d}.{fmt}"
        path, _ = QFileDialog.getSaveFileName(
            self, f"Export spoilage entries as {fmt.upper()}",
            str(Path.home() / default), f"{fmt.upper()} (*.{fmt})")
        if not path:
            return
        ok, message = self.write_export(path, fmt)
        self._log(message)

    def _reload_reference(self) -> None:
        self.catalog.reload()
        self._refresh_source_choices()
        self.refresh_list(prefer_id=self._selected_id())
        labels = ", ".join(self.catalog.labels) or "none"
        self._log(f"Reference reloaded: {self.catalog.product_count} products "
                  f"from {len(self.catalog.labels)} database(s) [{labels}] — "
                  f"{self.catalog.reference_dir}")
        for err in self.catalog.errors:
            self._log(f"Reference warning: {err}")

    # ── report email + sync workers ──────────────────────────────────
    def _sync_summary(self, trigger: str, cloud_res: dict | None) -> str:
        if not cloud_res:
            return ""
        applied = cloud_res.get("applied") or {}
        bits = []
        for key in ("created", "updated", "deleted", "conflicts"):
            n = int(applied.get(key) or 0)
            if n:
                bits.append(f"{key} {n}")
        for key, label in (("inserted_local", "pulled new"),
                           ("updated_local", "pulled changes"),
                           ("removed_local", "removed cloud-deleted")):
            n = int(cloud_res.get(key) or 0)
            if n:
                bits.append(f"{label} {n}")
        if bits:
            return (f"Cloud sync ({trigger}): " + ", ".join(bits) +
                    f" — {cloud_res.get('cloud_entries', 0)} cloud entries")
        return f"Cloud sync ({trigger}): up to date ({cloud_res.get('cloud_entries', 0)} entries)"

    def _edit_recipients(self) -> None:
        try:
            cfg = self._load_mail_config()
            current = list(cfg.to_addrs)
            send_time = cfg.daily_time
            frequency = getattr(cfg, "frequency", sm.DEFAULT_FREQUENCY)
        except Exception:
            current, send_time, frequency = [], sm.DEFAULT_DAILY_TIME, sm.DEFAULT_FREQUENCY

        def on_save(raw: str, new_time: str, new_frequency: str):
            try:
                emails = sm.save_mail_settings(
                    raw, daily_time=new_time, frequency=new_frequency,
                    daily_auto=True, path=str(self.mail_config_path))
            except (OSError, ValueError) as exc:
                return False, f"Could not save recipients: {exc}"
            self._log(
                "Report recipients saved: "
                + (", ".join(emails) if emails else "(none)")
                + f" · {sm.frequency_label(new_frequency)} at {new_time}")
            return True, {"emails": emails, "send_time": new_time,
                          "frequency": new_frequency}

        self.modal_open = True
        try:
            dlg = RecipientsDialog(self, current, on_save,
                                   daily_time=send_time, frequency=frequency)
            dlg.exec()
        finally:
            self.modal_open = False
            self._buf, self._times = [], []
        self.scan_edit.setFocus()

    def _send_email_now(self) -> None:
        trigger = "manual"
        try:
            cfg = self._load_mail_config()
        except Exception as exc:
            self._log(f"Email failed ({trigger}): {exc}")
            return
        problems = cfg.problems()
        if problems:
            self._log("Email not configured: " + "; ".join(problems)
                      + f" — edit Email recipients or create {self.mail_config_path}")
            return
        if self._email_busy:
            self._log("Email is already being sent…")
            return
        self._email_busy = True
        today = date.today()
        entries = sd.expiring_entries(self.store, self.catalog, today=today,
                                      days_ahead=sd.REPORT_DAYS)

        def work():
            return self._email_send(cfg, entries, today=today,
                                    days_ahead=sd.REPORT_DAYS)

        def done(res):
            self._email_busy = False
            try:
                self.store.set_meta("last_daily_email_date", today.isoformat())
                self.store.set_meta(
                    "last_daily_email_at",
                    datetime.now().isoformat(timespec="seconds"))
            except Exception:
                pass
            subject = (res or {}).get("subject", "")
            sent_to = (res or {}).get("sent_to", "")
            self._log(f"Email sent ({trigger}): {subject} → {sent_to}")

        def failed(message: str):
            self._email_busy = False
            self._log(f"Email failed ({trigger}): {message}")

        start_worker(self, work, on_done=done, on_error=failed)

    def _sync_now(self) -> None:
        trigger = "manual"
        try:
            cfg = self._load_sync_config()
        except Exception as exc:
            self._log(f"Cloud sync not configured: {exc}")
            return
        try:
            cloud_on = bool(ss.cloud_configured(cfg))
            github_problems = cfg.problems()
            github_on = bool(getattr(cfg, "configured", False)
                             and getattr(cfg, "enabled", False)
                             and not github_problems)
        except Exception as exc:
            self._log(f"Cloud sync not configured: {exc}")
            return
        if not cloud_on and not github_on:
            self._log("Cloud sync not configured: "
                      + ("; ".join(github_problems) if github_problems
                         else "disabled in the sync config"))
            return
        if self._sync_busy:
            self._log("Cloud sync is already in progress…")
            return
        self._sync_busy = True
        store = self.store
        catalog = self.catalog

        def work():
            out = {"cloud": None, "cloud_err": None, "github": None,
                   "github_err": None, "changed_upcs": []}
            if cloud_on:
                try:
                    out["cloud"] = self._cloud_sync_fn(config=cfg, store=store,
                                                       catalog=catalog)
                except Exception as exc:
                    out["cloud_err"] = str(exc)
            cloud_res = out["cloud"] or {}
            if cloud_res.get("changed_local"):
                out["changed_upcs"] = cloud_res.get("changed_upcs") or []
            if github_on:
                try:
                    out["github"] = self._github_sync_fn(
                        config=cfg, store=store, catalog=catalog)
                except Exception as exc:
                    out["github_err"] = str(exc)
            return out

        def done(res):
            self._sync_busy = False
            res = res or {}
            if res.get("changed_upcs"):
                self._sync_changed_inventory_stocks(res["changed_upcs"], log=False)
            if res.get("cloud_err"):
                self._log(f"Cloud sync ({trigger}) unavailable: {res['cloud_err']}")
            elif res.get("cloud"):
                self._log(self._sync_summary(trigger, res["cloud"]))
            if res.get("github_err"):
                self._log(f"Backup sync ({trigger}) unavailable: {res['github_err']}")
            elif res.get("github"):
                g = res["github"]
                self._log(f"Backup sync ({trigger}): uploaded {len(g.get('files', []))} "
                          f"files to {g.get('repo', '')} at {g.get('uploaded_at', '')}")
            self.refresh_list()

        def failed(message: str):
            self._sync_busy = False
            self._log(f"Cloud sync ({trigger}) unavailable: {message}")

        start_worker(self, work, on_done=done, on_error=failed)

    # ── prototype stubs ──────────────────────────────────────────────
    def _stub(self, name: str) -> None:
        self._log(f"{name} is not wired in the PySide6 prototype "
                  "(cloud sync / email stay in the Tk app for now).")

    def closeEvent(self, event):
        try:
            app = QApplication.instance()
            app.removeEventFilter(self.key_filter)
        except Exception:
            pass
        try:
            self.store.close()
        except Exception:
            pass
        super().closeEvent(event)


# ── CLI entry point ──────────────────────────────────────────────────
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="PySide6 Spoilage Tracker prototype")
    parser.add_argument("--store", default=None,
                        help="spoilage SQLite path (default ./data/spoilage-demo.db)")
    parser.add_argument("--reference-dir", default=None,
                        help="barcode-inventory databases dir (default ./data/reference)")
    parser.add_argument("--no-parity", action="store_true",
                        help="disable writing stock parity to the reference DBs")
    parser.add_argument("--inventory-check", default=None, metavar="UPC",
                        help="deep-link: open the inventory check dialog for this UPC")
    parser.add_argument("--shelf", type=int, default=None)
    parser.add_argument("--backstock", type=int, default=None)
    parser.add_argument("--total", type=int, default=None)
    parser.add_argument("--shot", default=None, metavar="PATH",
                        help="render, save a screenshot of the window to PATH, then exit")
    parser.add_argument("--mail-config", default=None, metavar="PATH",
                        help="local spoilage-mail.json path (default apps/spoilage/data/spoilage-mail.json)")
    parser.add_argument("--sync-config", default=None, metavar="PATH",
                        help="local spoilage-sync.json path (default apps/spoilage/data/spoilage-sync.json)")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    here = Path(__file__).resolve().parent
    store_path = args.store or here / "data" / "spoilage-demo.db"
    ref_dir = args.reference_dir or here / "data" / "reference"
    store_path = Path(store_path)
    ref_dir = Path(ref_dir)
    if not store_path.is_file() or not ref_dir.is_dir():
        print(
            "Prototype demo data missing. Run `python prepare_demo.py` (or `./run.sh`) "
            "to copy the local spoilage.db + barcode-inventory databases into ./data/;\n"
            f"or pass --store/--reference-dir explicitly (looked for {store_path} and {ref_dir}).",
            file=sys.stderr)
        return 2

    app = QApplication(sys.argv if argv is None else [sys.argv[0]])
    apply_theme(app)

    deeplink = None
    if args.inventory_check:
        deeplink = {
            "upc": args.inventory_check,
            "shelf": args.shelf,
            "backstock": args.backstock,
            "total": args.total,
        }
    window = SpoilageMainWindow(
        store_path=store_path, reference_dir=ref_dir,
        parity=not args.no_parity, deeplink=deeplink,
        mail_config_path=args.mail_config, sync_config_path=args.sync_config,
    )
    window.show()
    if args.shot:
        def _shot():
            ok = window.grab().save(args.shot)
            print(f"SHOT {args.shot} {ok}", flush=True)
            app.quit()
        QTimer.singleShot(900, _shot)
    QTimer.singleShot(180_000, app.quit)  # safety exit for unattended runs
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
