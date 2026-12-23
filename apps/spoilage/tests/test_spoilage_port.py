#!/usr/bin/env python3
"""Offline (Qt offscreen) tests for the PySide6 Spoilage Tracker prototype."""
from __future__ import annotations

import csv
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

HERE = Path(__file__).resolve().parent
APP_DIR = HERE.parent
REPO_ROOT = HERE.parents[2]
for _p in (str(APP_DIR), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QDialog

from tracker_bridge import sd, sm, ss
from models import (
    COL_INDEX,
    COLUMNS,
    ExpiryTableModel,
    display_values,
    format_logged,
    sort_rows,
)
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
import app as app_module
from app import SpoilageMainWindow
from suiteqt.theme import apply_theme

APP = QApplication.instance() or QApplication([])
apply_theme(APP)
TODAY = date.today()

MILK_UPC = "036000291452"
CHIPS_UPC = "012000161155"


def make_stock_ref_db(path: Path, rows: list[tuple]) -> None:
    """Minimal barcode-inventory-style products DB with stock split fields."""
    con = sqlite3.connect(str(path))
    con.execute(
        """CREATE TABLE products (
               upc TEXT PRIMARY KEY, title TEXT DEFAULT '', brand TEXT DEFAULT '',
               category TEXT DEFAULT '', size TEXT DEFAULT '',
               lookup_status TEXT DEFAULT 'found',
               shelf_stock INTEGER DEFAULT 0, back_stock INTEGER DEFAULT 0,
               quantity_on_hand INTEGER DEFAULT 0,
               updated_at TEXT DEFAULT '', updated_by TEXT DEFAULT '',
               rev INTEGER DEFAULT 0)"""
    )
    con.executemany(
        "INSERT INTO products (upc, title, brand, category, size, lookup_status,"
        " shelf_stock, back_stock, quantity_on_hand) VALUES (?, ?, ?, ?, ?, 'found', 0, 0, 0)",
        rows,
    )
    con.commit()
    con.close()


def ref_stock(db_path: Path, upc: str):
    con = sqlite3.connect(str(db_path))
    try:
        return con.execute(
            "SELECT shelf_stock, back_stock, quantity_on_hand, updated_by "
            "FROM products WHERE upc = ?", (upc,)).fetchone()
    finally:
        con.close()


def product_for(upc: str, title: str = "Whole Milk", source: str = "Dairy") -> dict:
    return {"upc": upc, "title": title, "brand": "Lactaid", "category": "Milk",
            "size": "1 gal", "source": source}


class TempDirCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="spoilage-qt-test-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def make_env(self):
        ref = self.tmp / "databases"
        ref.mkdir(exist_ok=True)
        make_stock_ref_db(ref / "dairy.db", [
            (MILK_UPC, "Whole Milk", "Lactaid", "Milk", "1 gal"),
            (CHIPS_UPC, "Sea Salt Chips", "Kettle", "Chips & Crisps", "5 oz"),
        ])
        (ref / "order.json").write_text(json.dumps(["Dairy"]), encoding="utf-8")
        store_path = self.tmp / "spoilage.db"
        return ref, store_path


# ── model / helpers ──────────────────────────────────────────────────
class ModelTests(unittest.TestCase):
    def _group(self, **over):
        group = {
            "key": f"{MILK_UPC}|2026-12-22", "id": 1, "ids": [1],
            "upc": MILK_UPC, "expiration_date": "2026-12-22", "title": "Whole Milk",
            "brand": "Lactaid", "category": "Milk", "size": "1 gal", "source_db": "Dairy",
            "status": "Today", "level": "today", "days_until": 0,
            "lots": [], "shelf_remaining": 3, "backstock_remaining": 2,
            "quantity": 6, "thrown_away": 1, "remaining_quantity": 5,
            "note": "rotate  first", "recorded_at": "2026-12-20T14:05:00+00:00",
            "updated_at": "2026-12-20T14:05:00+00:00",
        }
        group.update(over)
        return group

    def test_columns_match_tk_app_shape(self):
        self.assertEqual(len(COLUMNS), 11)
        keys = [c[0] for c in COLUMNS]
        self.assertEqual(keys, ["status", "expires", "upc", "title", "brand",
                                "category", "stock", "shelfback", "note",
                                "source", "logged"])

    def test_display_values(self):
        vals = display_values(self._group())
        self.assertEqual(vals[COL_INDEX["status"]], "Today")
        self.assertEqual(vals[COL_INDEX["expires"]], "2026-12-22")
        self.assertEqual(vals[COL_INDEX["title"]], "Whole Milk")
        self.assertEqual(vals[COL_INDEX["stock"]], "5 (-1)")
        self.assertEqual(vals[COL_INDEX["shelfback"]], "S 3 · B 2")
        self.assertEqual(vals[COL_INDEX["note"]], "rotate first")
        self.assertEqual(vals[COL_INDEX["source"]], "Dairy")

    def test_model_roles_colors_and_strikeout(self):
        expired = self._group(
            key="a|1", id=2, ids=[2], expiration_date="2026-12-19",
            status="Expired", level="expired", days_until=-3, thrown_away=0)
        rows = [self._group(), expired]
        model = ExpiryTableModel(rows)
        self.assertEqual(model.rowCount(), 2)
        self.assertEqual(model.columnCount(), 11)
        st_idx = model.index(0, COL_INDEX["status"])
        self.assertEqual(model.data(st_idx, Qt.ItemDataRole.BackgroundRole), QColor("#FFE0E0"))
        self.assertEqual(model.data(st_idx, Qt.ItemDataRole.ForegroundRole), QColor("#991B1B"))
        font = model.data(st_idx, Qt.ItemDataRole.FontRole)
        self.assertTrue(font.strikeOut())
        self.assertEqual(model.data(model.index(0, 0), Qt.ItemDataRole.DisplayRole), "Today")
        exp_idx = model.index(1, COL_INDEX["stock"])
        self.assertEqual(model.data(exp_idx, Qt.ItemDataRole.BackgroundRole), QColor("#FFD6D6"))
        self.assertEqual(model.data(exp_idx, Qt.ItemDataRole.ForegroundRole), QColor("#8B0000"))
        align = model.data(exp_idx, Qt.ItemDataRole.TextAlignmentRole)
        self.assertTrue(int(align) & int(Qt.AlignmentFlag.AlignRight))
        # thrown-away row -> stock text carries the (-n) marker
        self.assertEqual(model.data(model.index(0, COL_INDEX["stock"]),
                                    Qt.ItemDataRole.DisplayRole), "5 (-1)")
        self.assertEqual(model.headerData(0, Qt.Orientation.Horizontal), "Status")

    def test_sort_rows_matches_tk_semantics(self):
        rows = [
            self._group(key="a", expiration_date="2026-12-25", title="Bread"),
            self._group(key="b", expiration_date="2026-12-20", title="apples"),
            self._group(key="c", expiration_date="2026-12-22", title="Milk"),
        ]
        by_exp = [r["key"] for r in sort_rows(rows, "expires")]
        self.assertEqual(by_exp, ["b", "c", "a"])
        by_title = [r["key"] for r in sort_rows(rows, "title")]
        self.assertEqual(by_title, ["b", "a", "c"])  # case-insensitive
        desc = [r["key"] for r in sort_rows(rows, "expires", descending=True)]
        self.assertEqual(desc, ["a", "c", "b"])
        by_stock = [r["key"] for r in sort_rows(rows, "stock")]
        self.assertEqual(len(by_stock), 3)

    def test_format_logged(self):
        self.assertEqual(format_logged(""), "")
        self.assertRegex(format_logged("2026-12-20T14:05:00+00:00"), r"^\d\d-\d\d \d\d:\d\d$")


# ── dialog tests (no modal exec; call the handlers directly) ─────────
class DialogTests(TempDirCase):
    def test_expiry_dialog_parses_and_submits(self):
        calls = []

        def on_save(d, q, loc):
            calls.append((d, q, loc))
            return True, {"expiration_date": d, "quantity": q, "location": loc,
                          "upc": MILK_UPC}

        dlg = ExpiryDialog(None, product_for(MILK_UPC), on_save,
                           stock={"total": 5, "shelf": 3, "backstock": 2})
        dlg.date_edit.setText("01/15/2027")
        dlg.qty_edit.setText("7")
        dlg.location_combo.setCurrentText("Shelf")
        self.assertIn("after this entry: 12 units", dlg.stock_hint.text())
        dlg._submit()
        self.assertEqual(calls, [("2027-01-15", 7, "shelf")])
        self.assertEqual(dlg.result["quantity"], 7)

    def test_expiry_dialog_validation_and_callback_error(self):
        calls = []
        dlg = ExpiryDialog(None, product_for(MILK_UPC),
                           lambda d, q, loc: (calls.append(1) or (True, {"ok": True})))
        dlg.date_edit.setText("not-a-date")
        dlg.qty_edit.setText("3")
        dlg._submit()
        self.assertEqual(calls, [])
        self.assertTrue(dlg.err_label.text())

        def failing(d, q, loc):
            return False, "You already logged this one."

        dlg2 = ExpiryDialog(None, product_for(MILK_UPC), failing)
        dlg2.date_edit.setText("2027-01-15")
        dlg2.qty_edit.setText("3")
        dlg2._submit()
        self.assertEqual(dlg2.err_label.text(), "You already logged this one.")
        self.assertIsNone(dlg2.result)

    def test_throwaway_dialog(self):
        calls = []
        entry = {"id": 4, "upc": MILK_UPC, "quantity": 5, "thrown_away": 0,
                 "expiration_date": "2027-01-10"}
        dlg = ThrowawayDialog(None, product_for(MILK_UPC), entry,
                              lambda units: (calls.append(units) or (True, {"thrown_away": units})))
        self.assertEqual(dlg.qty_spin.maximum(), 5)
        self.assertEqual(dlg.qty_spin.value(), 5)
        dlg.qty_spin.setValue(2)
        dlg._submit()
        self.assertEqual(calls, [2])
        self.assertEqual(dlg.result["thrown_away"], 2)

    def test_stock_audit_dialog(self):
        calls = []
        group = {"upc": MILK_UPC, "expiration_date": "2027-01-10",
                 "shelf_remaining": 2, "backstock_remaining": 1,
                 "title": "Whole Milk"}
        dlg = StockAuditDialog(None, product_for(MILK_UPC), group,
                               lambda s, b: (calls.append((s, b)) or (True, {"ok": True})))
        dlg.shelf_spin.setValue(4)
        dlg.back_spin.setValue(3)
        self.assertIn("Shelf 4 · Backstock 3 · Total 7 units", dlg.result_label.text())
        dlg._submit()
        self.assertEqual(calls, [(4, 3)])
        self.assertEqual(dlg.result, {"ok": True})

    def test_inventory_check_wizard_full_flow(self):
        calls = []

        def on_complete(location, lots):
            calls.append((location, lots))
            return True, [{"upc": MILK_UPC, "location": location}]

        dlg = InventoryCheckDialog(
            None, product_for(MILK_UPC), on_complete,
            stock={"total": 1, "shelf": 0, "backstock": 1})
        self.assertEqual(dlg.step, "location")
        dlg._choose_location("shelf")
        self.assertEqual(dlg.step, "total")
        dlg.total_edit.setText("5")
        dlg._submit_total()
        self.assertEqual(dlg.step, "lots")
        dlg.date_edit.setText("01/05/2027")
        dlg.lot_qty_edit.setText("3")
        dlg._submit_lot()
        self.assertEqual((dlg.assigned, len(dlg.lots)), (3, 1))
        # over-assigning is rejected
        dlg.date_edit.setText("2027-01-08")
        dlg.lot_qty_edit.setText("3")
        dlg._submit_lot()
        self.assertIn("Only 2 unit(s) remain", dlg.err_label.text())
        self.assertEqual(len(dlg.lots), 1)
        dlg.lot_qty_edit.setText("2")
        dlg._submit_lot()
        self.assertEqual(dlg.step, "confirm")
        summary = dlg.confirm_summary.text()
        self.assertIn("Location: Shelf stock", summary)
        self.assertIn("Counted: 5 unit(s) across 2 lot(s)", summary)
        self.assertIn("2027-01-05 — 3 units", summary)
        self.assertIn("Shelf 5 · Backstock 1 · Total 6 units", summary)
        dlg._finish()
        self.assertEqual(calls[0][0], "shelf")
        self.assertEqual(calls[0][1], [
            {"expiration_date": "2027-01-05", "quantity": 3},
            {"expiration_date": "2027-01-08", "quantity": 2},
        ])
        self.assertEqual(dlg.result, [{"upc": MILK_UPC, "location": "shelf"}])

    def test_inventory_check_zero_count_and_back_and_remove(self):
        calls = []
        dlg = InventoryCheckDialog(
            None, product_for(MILK_UPC),
            lambda loc, lots: (calls.append((loc, list(lots))) or (True, "zero")))
        dlg._choose_location("backstock")
        dlg.total_edit.setText("abc")
        dlg._submit_total()
        self.assertIn("whole number", dlg.err_label.text())
        self.assertEqual(dlg.step, "total")
        dlg.total_edit.setText("0")
        dlg._submit_total()
        self.assertEqual(dlg.step, "confirm")
        self.assertIn("No lots — 0 units counted", dlg.confirm_summary.text())
        dlg._back_from_confirm()
        self.assertEqual(dlg.step, "total")
        dlg.total_edit.setText("2")
        dlg._submit_total()
        dlg.date_edit.setText("2027-03-01")
        dlg.lot_qty_edit.setText("2")
        dlg._submit_lot()
        self.assertEqual(dlg.step, "confirm")
        dlg._back_from_confirm()
        self.assertEqual(dlg.step, "lots")
        dlg._remove_last()
        self.assertEqual((dlg.assigned, dlg.lots), (0, []))
        self.assertFalse(dlg.remove_btn.isEnabled())
        dlg._finish()
        self.assertEqual(calls, [("backstock", [])])

    def test_inventory_check_prefill_and_error(self):
        captured = {}
        dlg = InventoryCheckDialog(
            None, product_for(MILK_UPC),
            lambda loc, lots: (False, "conflict on stock"),  # always fails
            prefill={"shelf": 7, "backstock": 2, "total": 9})
        dlg._choose_location("shelf")
        self.assertEqual(dlg.total_edit.text(), "7")
        dlg._submit_total()
        dlg.date_edit.setText("2027-04-01")
        dlg.lot_qty_edit.setText("7")
        dlg._submit_lot()
        self.assertEqual(dlg.step, "confirm")
        dlg._finish()
        self.assertEqual(dlg.err_label.text(), "conflict on stock")
        self.assertIsNone(dlg.result)
        captured["ok"] = True

    def test_entry_details_lot_action_and_note(self):
        group = {
            "key": f"{MILK_UPC}|2027-01-10", "upc": MILK_UPC,
            "expiration_date": "2027-01-10", "title": "Whole Milk",
            "status": "OK", "shelf_remaining": 3, "backstock_remaining": 2,
            "remaining_quantity": 5, "thrown_away": 0, "note": "old note",
            "lots": [
                {"id": 101, "location": "shelf", "quantity": 3, "thrown_away": 0,
                 "remaining_quantity": 3, "entry_mode": "delivery",
                 "recorded_at": "2026-12-20T10:00:00+00:00"},
                {"id": 102, "location": "backstock", "quantity": 2, "thrown_away": 0,
                 "remaining_quantity": 2, "entry_mode": "delivery",
                 "recorded_at": "2026-12-20T10:05:00+00:00"},
            ],
        }

        dlg = EntryDetailsDialog(None, group, product=product_for(MILK_UPC),
                                 on_save_note=lambda note: (True, note))
        self.assertEqual(dlg.lots_table.rowCount(), 2)
        self.assertEqual(dlg._selected_lot_id(), 101)
        dlg.lots_table.selectRow(1)
        self.assertEqual(dlg._selected_lot_id(), 102)
        dlg._save_note()
        self.assertEqual(dlg.note_dirty, True)
        self.assertEqual(group["note"], "old note")  # no edit yet -> unchanged
        self.assertEqual(dlg.note_status.text(), "Note saved ✓")

        # note edit path on a fresh dialog
        group2 = dict(group, note="old note")
        dlg2 = EntryDetailsDialog(None, group2, product=product_for(MILK_UPC),
                                  on_save_note=lambda note: (True, note))
        dlg2.note_edit.setPlainText("  Check date — rotate  ")
        dlg2._save_note()
        self.assertEqual(group2["note"], "Check date — rotate")
        self.assertEqual(dlg2.result, {"note": "Check date — rotate"})

        # lot action closes and reports (action, lot_id)
        dlg3 = EntryDetailsDialog(None, dict(group, note=""), product=product_for(MILK_UPC),
                                  on_save_note=lambda note: (True, note))
        dlg3._choose_lot_action("throw")
        self.assertEqual(dlg3.action, ("throw", 101))

        # read-only / no-delete permissions
        dlg4 = EntryDetailsDialog(None, dict(group, note=""), on_save_note=None,
                                  can_write=False, can_delete=False)
        self.assertTrue(dlg4.note_edit.isReadOnly())
        self.assertFalse(dlg4.save_note_btn.isEnabled())
        self.assertFalse(dlg4.delete_lot_btn.isEnabled())

    def test_undo_history_dialog_undoes_selected(self):
        store = sd.SpoilageStore(self.tmp / "undo.db")
        try:
            rec = store.add_entry(MILK_UPC, "2027-01-10", 3, "Dairy",
                                  today=TODAY, location="shelf")
            store.update_entry(rec["id"], thrown_away=1)
            self.assertEqual(store.get_entry(rec["id"])["thrown_away"], 1)
            seen = []
            dlg = UndoHistoryDialog(None, store,
                                    on_undone=lambda ok, msg: seen.append((ok, msg)))
            self.assertGreaterEqual(dlg.tree.rowCount(), 1)
            dlg.tree.selectRow(0)
            self.assertTrue(dlg.undo_btn.isEnabled())
            dlg._undo_selected()
            self.assertTrue(seen and seen[0][0] is True)
            self.assertTrue(seen[0][1])
            self.assertEqual(seen[0][1], dlg.last_message)
            # latest edit (throw away) reverted
            self.assertEqual(store.get_entry(rec["id"])["thrown_away"], 0)
        finally:
            store.close()

    def test_report_dialog_copy(self):
        text = "Spoilage report\n2 items expiring"
        dlg = ReportDialog(None, text, subtitle="2 items")
        self.assertEqual(dlg.report.toPlainText(), text)
        dlg._copy()
        self.assertEqual(QApplication.clipboard().text(), text)
        self.assertEqual(dlg.copy_status.text(), "Copied ✓")


    def test_recipients_dialog_parse_and_validate(self):
        calls = []

        def on_save(raw, send_time, frequency):
            calls.append((raw, send_time, frequency))
            return True, {"emails": ["a@example.com", "b@example.com"],
                          "send_time": send_time, "frequency": frequency}

        dlg = RecipientsDialog(None, ["a@example.com"], on_save,
                               daily_time="07:00", frequency="daily")
        dlg.emails_edit.setPlainText("a@example.com\nb@example.com")
        dlg.time_edit.setText("6:45")
        dlg.freq_combo.setCurrentText("1x week")
        dlg._submit()
        self.assertEqual(calls, [("a@example.com\nb@example.com", "06:45", "weekly")])
        self.assertEqual(dlg.result["send_time"], "06:45")

        dlg2 = RecipientsDialog(None, [], on_save)
        dlg2.time_edit.setText("25:99")
        dlg2._submit()
        self.assertTrue(dlg2.err_label.text())
        self.assertEqual(len(calls), 1)
        self.assertIsNone(dlg2.result)

        dlg3 = RecipientsDialog(None, [], lambda raw, t, f: (False, "disk full"))
        dlg3.time_edit.setText("08:00")
        dlg3.freq_combo.setCurrentText("1x a day")
        dlg3._submit()
        self.assertEqual(dlg3.err_label.text(), "disk full")
        self.assertIsNone(dlg3.result)

# ── main window tests ────────────────────────────────────────────────
class MainWindowTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.ref, self.store_path = self.make_env()
        self.win = SpoilageMainWindow(store_path=self.store_path,
                                      reference_dir=self.ref, parity=True)
        self.prod_milk = self.win.catalog.lookup(MILK_UPC)
        self.prod_chips = self.win.catalog.lookup(CHIPS_UPC)

    def tearDown(self):
        try:
            self.win.close()
        except Exception:
            pass
        super().tearDown()

    def test_initial_window_and_filtering_sorting(self):
        win = self.win
        self.assertEqual(win.table_model.rowCount(), 0)
        self.assertIn("Reference: 2 products", win.log_edit.toPlainText())
        self.assertIn("Store:", win.log_edit.toPlainText())
        self.assertEqual(win.source_combo.currentText(), "All databases")
        self.assertEqual([win.source_combo.itemText(i) for i in range(win.source_combo.count())],
                         ["All databases", "Dairy"])
        self.assertFalse(win.edit_btn.isEnabled())
        self.assertFalse(win.audit_btn.isEnabled())

        # two lots for Milk same date -> one merged group; Chips another date
        ok1, rec1 = win.save_entry(self.prod_milk, None, "2027-01-10", 3, "shelf")
        ok2, rec2 = win.save_entry(self.prod_milk, None, "2027-01-10", 2, "backstock")
        ok3, rec3 = win.save_entry(self.prod_chips, None, "2027-02-01", 1, "shelf")
        self.assertTrue(ok1 and ok2 and ok3)

        win.refresh_list()
        self.assertEqual(win.table_model.rowCount(), 2)
        groups = win.table_model.rows
        milk_group = next(g for g in groups if g["upc"] == MILK_UPC)
        self.assertEqual((milk_group["shelf_remaining"], milk_group["backstock_remaining"]),
                         (3, 2))
        self.assertEqual(milk_group["remaining_quantity"], 5)
        self.assertEqual(len(milk_group["lots"]), 2)
        self.assertIn("3 entries", win.stats_label.text())
        self.assertIn("6 units", win.stats_label.text())

        # search across title / UPC / brand / note
        win.search_edit.setText("Whole Milk")
        self.assertEqual(win.table_model.rowCount(), 1)
        self.assertEqual(win.table_model.rows[0]["upc"], MILK_UPC)
        win.search_edit.setText(CHIPS_UPC)
        self.assertEqual(win.table_model.rowCount(), 1)
        win.search_edit.setText("no-such-thing")
        self.assertEqual(win.table_model.rowCount(), 0)
        win.search_edit.setText("")
        self.assertEqual(win.table_model.rowCount(), 2)

        # sort by header click: Expires ascending by default, click Title toggles
        win._sort_col = "expires"
        win._sort_desc = False
        win.refresh_list()
        self.assertEqual([g["upc"] for g in win.table_model.rows], [MILK_UPC, CHIPS_UPC])
        win._on_header_click(COL_INDEX["title"])
        self.assertEqual(win._sort_col, "title")
        self.assertEqual([g["title"] for g in win.table_model.rows],
                         ["Sea Salt Chips", "Whole Milk"])
        win._on_header_click(COL_INDEX["title"])
        self.assertEqual([g["title"] for g in win.table_model.rows],
                         ["Whole Milk", "Sea Salt Chips"])
        # source filter keeps both (both Dairy), non-existent aisles -> empty
        win.source_combo.setCurrentText("Dairy")
        self.assertEqual(win.table_model.rowCount(), 2)

    def test_row_levels_thrown_marker_and_selection_buttons(self):
        win = self.win
        ok, expired_rec = win.save_entry(self.prod_milk, None,
                                         (TODAY - timedelta(days=2)).isoformat(), 2, "shelf")
        self.assertTrue(ok)
        ok, _ = win.apply_throwaway(expired_rec["id"], 1)
        self.assertTrue(ok)
        ok, today_rec = win.save_entry(self.prod_chips, None, TODAY.isoformat(), 4, "shelf")
        self.assertTrue(ok)
        win.refresh_list()
        self.assertEqual(win.table_model.rowCount(), 2)
        rows = win.table_model.rows
        exp_idx = next(i for i, g in enumerate(rows) if g["upc"] == MILK_UPC)
        exp_group = rows[exp_idx]
        self.assertEqual(exp_group["level"], "expired")
        self.assertEqual(display_values(exp_group)[COL_INDEX["stock"]], "1 (-1)")
        status_idx = win.table_model.index(exp_idx, COL_INDEX["status"])
        self.assertEqual(win.table_model.data(status_idx, Qt.ItemDataRole.BackgroundRole),
                         QColor("#FFD6D6"))
        self.assertTrue(win.table_model.data(status_idx, Qt.ItemDataRole.FontRole).strikeOut())
        today_idx = next(i for i, g in enumerate(rows) if g["upc"] == CHIPS_UPC)
        self.assertEqual(rows[today_idx]["level"], "today")

        win.table.selectRow(exp_idx)
        APP.processEvents()
        self.assertIsNotNone(win.current_group)
        self.assertEqual(win.current_group["key"], exp_group["key"])
        for btn in (win.edit_btn, win.details_btn, win.delete_btn, win.throw_btn, win.audit_btn):
            self.assertTrue(btn.isEnabled())
        # refreshing with a preferred id keeps selection + buttons enabled
        win.refresh_list(prefer_id=expired_rec["id"])
        self.assertIsNotNone(win.current_group)
        self.assertEqual(win.current_group["upc"], MILK_UPC)
        self.assertTrue(win.edit_btn.isEnabled())
        # filtering everything out clears selection and disables actions
        win.search_edit.setText("no-such-thing")
        self.assertEqual(win.table_model.rowCount(), 0)
        self.assertIsNone(win.current_group)
        self.assertFalse(win.edit_btn.isEnabled())

    def test_stock_parity_inventory_check_audit_and_note(self):
        win = self.win
        upc = MILK_UPC
        ok, rec1 = win.save_entry(self.prod_milk, None, "2027-01-10", 3, "shelf")
        ok2, rec2 = win.save_entry(self.prod_milk, None, "2027-01-10", 2, "backstock")
        self.assertTrue(ok and ok2)

        res = win._sync_inventory_stock(upc, "Dairy", log=True)
        self.assertTrue(res["updated"])
        self.assertEqual((res["shelf_stock"], res["back_stock"], res["quantity_on_hand"]),
                         (3, 2, 5))
        self.assertEqual(ref_stock(self.ref / "dairy.db", upc), (3, 2, 5, "Spoilage Tracker"))
        self.assertIn("Barcode Inventory stock synced", win.log_edit.toPlainText())

        # inventory check replaces the shelf lots and mirrors the new totals
        box = {}
        ok, rows = win.complete_inventory_check(
            self.prod_milk, "shelf",
            [{"expiration_date": "2027-01-12", "quantity": 4}], box)
        self.assertTrue(ok)
        # the store returns all entries for the UPC (new shelf lot + remaining backstock lot)
        self.assertEqual(len(rows), 2)
        self.assertEqual(sum(1 for r in rows if (r.get("location") or "") == "shelf"), 1)
        self.assertTrue(box.get("updated"))
        self.assertEqual((box.get("shelf_stock"), box.get("back_stock"), box.get("quantity_on_hand")),
                         (4, 2, 6))
        self.assertEqual(win.store.stock_by_location(upc),
                         {"total": 6, "shelf": 4, "backstock": 2})
        self.assertEqual(ref_stock(self.ref / "dairy.db", upc), (4, 2, 6, "Spoilage Tracker"))

        # quick stock audit replaces the date's shelf/back lots and mirrors too
        ok, payload = win.apply_stock_audit(upc, "2027-01-12", 1, 2, "Dairy")
        self.assertTrue(ok)
        self.assertEqual((payload["shelf"], payload["backstock"]), (1, 2))
        self.assertTrue(payload["inventory"]["updated"])
        # audit replaces only that date's lots: shelf 1 + backstock 2 on 2027-01-12,
        # while the earlier backstock lot (2 units, 2027-01-10) stays on the books
        self.assertEqual(win.store.stock_by_location(upc),
                         {"total": 5, "shelf": 1, "backstock": 4})
        self.assertEqual(ref_stock(self.ref / "dairy.db", upc), (1, 4, 5, "Spoilage Tracker"))

        # note save is collated onto the merged listing row
        ok, note = win.save_note(upc, "2027-01-12", "  Check date — rotate  ")
        self.assertTrue(ok)
        self.assertEqual(note, "Check date — rotate")
        win.refresh_list()
        group = next(g for g in win.table_model.rows
                     if g["upc"] == upc and g["expiration_date"] == "2027-01-12")
        self.assertIn("Check date — rotate", group["note"])

        # thrown away lowers remaining + parity stock
        before_total = win.store.stock_by_location(upc)["total"]
        rec = win.store.list_entries()[0]
        ok, saved = win.apply_throwaway(rec["id"], 1)
        self.assertTrue(ok)
        self.assertEqual(saved["thrown_away"], 1)
        res2 = win._sync_inventory_stock(upc, "Dairy", log=True)
        self.assertTrue(res2["updated"])
        stock_after = win.store.stock_by_location(upc)
        self.assertEqual(stock_after["total"], before_total - 1)
        self.assertEqual(
            ref_stock(self.ref / "dairy.db", upc),
            (stock_after["shelf"], stock_after["backstock"], stock_after["total"],
             "Spoilage Tracker"))

        # parity-disabled window never touches the reference DB
        win2 = SpoilageMainWindow(store_path=self.tmp / "spoilage2.db",
                                  reference_dir=self.ref, parity=False)
        try:
            ok, rec = win2.save_entry(win2.catalog.lookup(CHIPS_UPC), None,
                                      "2027-03-01", 5, "shelf")
            skipped = win2._sync_inventory_stock(CHIPS_UPC, "Dairy", log=True)
            self.assertTrue(skipped.get("skipped"))
            self.assertEqual(ref_stock(self.ref / "dairy.db", CHIPS_UPC), (0, 0, 0, ""))
        finally:
            win2.close()

    def test_export_undo_log_and_deeplink(self):
        win = self.win
        ok, rec = win.save_entry(self.prod_milk, None, "2027-01-10", 4, "shelf")
        self.assertTrue(ok)
        win.refresh_list()

        csv_path = self.tmp / "out.csv"
        ok, msg = win.write_export(str(csv_path), "csv")
        self.assertTrue(ok)
        self.assertIn("Exported 1 entries", msg)
        with open(csv_path, newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["upc"], MILK_UPC)
        json_path = self.tmp / "out.json"
        ok, _ = win.write_export(str(json_path), "json")
        self.assertTrue(ok)
        data = json.loads(json_path.read_text(encoding="utf-8"))
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["upc"], MILK_UPC)

        # undo callback logs + refreshes without network/cloud calls
        win._after_undo_history(True, "Undone 1 change(s) by tester.")
        self.assertIn("Undone 1 change(s) by tester.", win.log_edit.toPlainText())

        # inventory-check deep link sets mode + prefill and delegates to the dialog
        captured = {}
        orig = win._open_inventory_check_dialog

        def fake_open(product, prefill=None):
            captured["product"] = product
            captured["prefill"] = prefill

        win._open_inventory_check_dialog = fake_open
        try:
            win.open_inventory_check_deeplink(MILK_UPC, shelf=2, backstock=1, total=3)
            self.assertEqual(captured["product"]["upc"], MILK_UPC)
            self.assertEqual(captured["prefill"], {"shelf": 2, "backstock": 1, "total": 3})
            self.assertEqual(win.scan_mode, "inventory")
            self.assertEqual(win.mode_combo.currentText(), "Inventory check")
            win.open_inventory_check_deeplink("999999999999")
            self.assertIn("not found in reference databases", win.log_edit.toPlainText())
        finally:
            win._open_inventory_check_dialog = orig

        # process_scan routes to the right dialog by mode (dialogs patched out)
        with patch.object(win, "_open_entry_dialog") as m_entry:
            win.scan_mode = "delivery"
            win.process_scan(MILK_UPC)
            m_entry.assert_called_once()
            self.assertEqual(m_entry.call_args.args[0]["upc"], MILK_UPC)
            self.assertEqual(m_entry.call_args.args[0]["title"], "Whole Milk")
        with patch.object(win, "_open_inventory_check_dialog") as m_inv:
            win.scan_mode = "inventory"
            win.process_scan(CHIPS_UPC)
            m_inv.assert_called_once()
            self.assertEqual(m_inv.call_args.args[0]["upc"], CHIPS_UPC)
        win.process_scan("999999999999")
        self.assertIn("not found in reference databases", win.log_edit.toPlainText())

        # stubs clearly log rather than making network calls
        win._stub("Send email")
        self.assertIn("not wired in the PySide6 prototype", win.log_edit.toPlainText())
        win._clear_log()
        self.assertEqual(win.log_edit.toPlainText(), "")


    def test_email_recipients_send_worker_and_sync_worker(self):
        tmp = self.tmp
        mail_cfg_path = tmp / "mail.json"
        sync_cfg_path = tmp / "sync.json"
        win = SpoilageMainWindow(
            store_path=tmp / "w2.db", reference_dir=self.ref, parity=True,
            mail_config_path=mail_cfg_path, sync_config_path=sync_cfg_path)
        try:
            # — mail not configured yet: logs a clear message, no worker started
            win._load_mail_config = lambda: sm.MailConfig()
            win._send_email_now()
            self.assertIn("Email not configured:", win.log_edit.toPlainText())
            self.assertFalse(win._email_busy)
            self.assertEqual(win._workers, [])

            # — recipients dialog persists to the local config file (patched dialog)
            class FakeRecipientsDialog:
                def __init__(self, parent, current, on_save, daily_time=None, frequency=None):
                    self.current = current
                    self.daily_time = daily_time
                    self.frequency = frequency
                    self.result = None
                    ok, payload = on_save("ops@example.com\nstore@example.com",
                                          "06:45", "weekly")
                    self._ok = ok
                    self.result = payload

                def exec(self):
                    return (QDialog.DialogCode.Accepted if self._ok
                            else QDialog.DialogCode.Rejected)

            win._load_mail_config = lambda: sm.load_mail_config(path=mail_cfg_path, env={})
            with patch.object(app_module, "RecipientsDialog", FakeRecipientsDialog):
                win._edit_recipients()
            cfg = sm.load_mail_config(path=mail_cfg_path, env={})
            self.assertEqual(cfg.to_addrs, ["ops@example.com", "store@example.com"])
            self.assertEqual(cfg.daily_time, "06:45")
            self.assertEqual(cfg.frequency, "weekly")
            self.assertIn("Report recipients saved: ops@example.com, store@example.com",
                          win.log_edit.toPlainText())

            # — valid mail config + injectable sender: worker logs + records meta
            mail_cfg_path.write_text(json.dumps({
                "smtp_host": "smtp.example.invalid", "smtp_port": 465,
                "security": "ssl", "username": "sender@example.invalid",
                "password": "test-only", "from_addr": "sender@example.invalid",
                "to_addrs": ["ops@example.com"], "daily_time": "07:00",
                "frequency": "daily", "daily_auto": True,
                "subject_prefix": "Spoilage report",
            }), encoding="utf-8")
            sent = {}

            def fake_send(cfg_arg, entries, today=None, days_ahead=None):
                sent["addrs"] = list(cfg_arg.to_addrs)
                sent["entries"] = len(entries)
                sent["days_ahead"] = days_ahead
                return {"subject": "Spoilage report — test",
                        "sent_to": "ops@example.com"}

            win._email_send = fake_send
            win._send_email_now()
            for worker in list(win._workers):
                worker.wait(3000)
            APP.processEvents()
            self.assertEqual(sent["addrs"], ["ops@example.com"])
            self.assertEqual(sent["days_ahead"], sd.REPORT_DAYS)
            self.assertFalse(win._email_busy)
            self.assertIn("Email sent (manual): Spoilage report — test → ops@example.com",
                          win.log_edit.toPlainText())
            self.assertEqual(win.store.get_meta("last_daily_email_date"), TODAY.isoformat())

            # — failing sender path logs the error and clears the busy flag
            win._email_send = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("SMTP down"))
            win._send_email_now()
            for worker in list(win._workers):
                worker.wait(3000)
            APP.processEvents()
            self.assertIn("Email failed (manual): SMTP down", win.log_edit.toPlainText())
            self.assertFalse(win._email_busy)

            # — sync not configured
            win._load_sync_config = lambda: ss.SyncConfig()
            win._sync_now()
            self.assertIn("Cloud sync not configured:", win.log_edit.toPlainText())
            self.assertFalse(win._sync_busy)

            # — sync worker with fake cloud + github sync results
            class FakeCfg:
                configured = True
                enabled = True

                def problems(self):
                    return []

            win._load_sync_config = lambda: FakeCfg()
            win._cloud_sync_fn = lambda config, store, catalog: {
                "applied": {"created": 0, "updated": 1, "deleted": 0, "conflicts": 0},
                "cloud_entries": 2, "changed_local": True, "changed_upcs": []}
            win._github_sync_fn = lambda config, store, catalog: {
                "files": ["a.json", "b.json"], "repo": "org/repo",
                "uploaded_at": "2026-12-22T00:00:00Z"}
            with patch.object(ss, "cloud_configured", return_value=True):
                win._sync_now()
            for worker in list(win._workers):
                worker.wait(3000)
            APP.processEvents()
            text = win.log_edit.toPlainText()
            self.assertIn("Cloud sync (manual): updated 1 — 2 cloud entries", text)
            self.assertIn("Backup sync (manual): uploaded 2 files to org/repo "
                          "at 2026-12-22T00:00:00Z", text)
            self.assertFalse(win._sync_busy)

            # — cloud failure path
            win._cloud_sync_fn = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("offline"))
            with patch.object(ss, "cloud_configured", return_value=True):
                win._sync_now()
            for worker in list(win._workers):
                worker.wait(3000)
            APP.processEvents()
            self.assertIn("Cloud sync (manual) unavailable: offline", win.log_edit.toPlainText())
            self.assertFalse(win._sync_busy)
        finally:
            win.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
