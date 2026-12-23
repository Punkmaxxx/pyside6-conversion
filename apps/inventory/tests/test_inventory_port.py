#!/usr/bin/env python3
"""Offline (Qt offscreen) tests for the PySide6 Barcode Inventory port.

Run from pyside6-conversion:
    QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s apps/inventory/tests -v
"""
from __future__ import annotations

import csv
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

HERE = Path(__file__).resolve().parent
APP_DIR = HERE.parent
REPO = APP_DIR.parents[1]
for _p in (str(APP_DIR), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from suiteqt.theme import apply_theme  # noqa: E402

from app import (  # noqa: E402
    STUB_TOOLS,
    InventoryMainWindow,
    build_parser,
    ensure_demo_databases,
)
from bridge import dq, idb  # noqa: E402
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
    AUDIT_MISSING_BG,
    AUDIT_NEW_BG,
    DEFAULT_SPOILAGE_BASE_URL,
    NOT_FOUND_BG,
    ROW_EVEN_BG,
    ROW_ODD_BG,
    build_spoilage_check_link,
    display_title,
    fmt_price,
    needs_lookup_highlight,
    sort_rows,
    spoilage_check_args,
)

APP = QApplication.instance() or QApplication([])
apply_theme(APP)

# Synthetic valid GTIN-12 codes (check digits computed for test data only).
UPC_A = "000000000017"
UPC_B = "000000000024"
UPC_C = "000000000031"
UPC_D = "000000000048"
UPC_E = "000000000055"
UPC_F = "000000000062"
UPC_BAD = "000000000018"  # check digit mismatch


class QtInventoryCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="inventory-qt-test-")
        self.tmp = Path(self._tmp.name)
        self.dbdir = self.tmp / "databases"
        self._windows: list[InventoryMainWindow] = []

    def tearDown(self):
        for w in self._windows:
            try:
                w.prepare_close()
                app = QApplication.instance()
                if app is not None and hasattr(w, "scan_filter"):
                    app.removeEventFilter(w.scan_filter)
                w.close()
            except Exception:
                pass
        self._tmp.cleanup()

    def make_window(self, **kwargs) -> InventoryMainWindow:
        kwargs.setdefault("databases_dir", self.dbdir)
        w = InventoryMainWindow(**kwargs)
        self._windows.append(w)
        return w

    @staticmethod
    def seed_found(w: InventoryMainWindow, upc: str, title: str = "Test Product",
                   qty: int = 1, history: bool = False, **extra) -> dict:
        info = {
            "title": title, "brand": extra.pop("brand", "Test Brand"),
            "vendor": extra.pop("vendor", "Test Vendor"),
            "category": extra.pop("category", "Beverages"),
            "size": extra.pop("size", "1 L"),
            "srp": extra.pop("srp", 1.0), "cost": extra.pop("cost", 0.5),
            "lookup_status": extra.pop("lookup_status", "found"),
        }
        info.update(extra)
        return w.db.record_scan(upc, info, ["seed"], qty, history=history)

    @staticmethod
    def make_spoilage_db(path: Path) -> None:
        con = sqlite3.connect(str(path))
        con.execute(
            """CREATE TABLE expirations (
                   id INTEGER PRIMARY KEY AUTOINCREMENT, upc TEXT,
                   quantity INTEGER, thrown_away INTEGER DEFAULT 0,
                   location TEXT, deleted INTEGER DEFAULT 0)""")
        con.executemany(
            "INSERT INTO expirations (upc, quantity, thrown_away, location, deleted)"
            " VALUES (?, ?, ?, ?, ?)",
            [(UPC_A, 8, 2, "shelf", 0),
             (UPC_A, 5, 0, "backstock", 0),
             (UPC_A, 9, 0, "shelf", 1),
             (UPC_B, 3, 0, "", 0)])
        con.commit()
        con.close()


# ── Registry / database operations ───────────────────────────────────
class TestRegistryAndDatabases(QtInventoryCase):
    def test_registry_open_labels_independent_and_stats(self):
        reg = idb.DatabaseRegistry(base_dir=self.dbdir)
        self.assertEqual(idb.slugify("Canned Goods"), "canned-goods")
        self.assertEqual(idb.display_label("default"), "Default")
        self.assertEqual(idb.display_label("canned-goods"), "Canned goods")
        self.assertEqual(idb.slugify("  Aisle 5 - Dairy!! "), "aisle-5-dairy")
        a = reg.open("Aisle 1")
        a.record_scan(UPC_A, {"title": "Water", "lookup_status": "found"},
                      ["seed"], 2)
        a.close()
        b = reg.open("Aisle 2")
        self.assertIsNone(b.get(UPC_A))
        b.record_scan(UPC_A, {"title": "Water", "lookup_status": "found"}, [], 1)
        b.close()
        self.assertTrue((self.dbdir / "aisle-1.db").is_file())
        self.assertEqual(reg.list_labels(), ["Aisle 1", "Aisle 2"])
        reopened = reg.open("Aisle 1")
        self.assertEqual(reopened.get(UPC_A)["quantity_on_hand"], 2)
        reopened.close()
        totals = dict(reg.total_stats())
        self.assertEqual(totals["Aisle 1"]["products"], 1)
        self.assertEqual(totals["Aisle 2"]["units"], 1)

    def test_registry_legacy_default_and_protection(self):
        reg = idb.DatabaseRegistry(base_dir=self.dbdir)
        legacy_path = self.dbdir.parent / "inventory.db"
        legacy = idb.InventoryDB(str(legacy_path))
        legacy.record_scan(UPC_A, {"title": "Cereal", "lookup_status": "found"},
                           [], 3)
        legacy.close()
        self.assertTrue(reg.exists("Default"))
        self.assertIn("Default", reg.list_labels())
        db = reg.open(idb.DEFAULT_DATABASE_LABEL)
        self.assertEqual(Path(db.path), legacy_path)
        self.assertEqual(db.get(UPC_A)["quantity_on_hand"], 3)
        db.close()
        ok, message = reg.delete("Default")
        self.assertFalse(ok)
        self.assertIn("protected", message)
        ok, message = reg.rename("Default", "Other")
        self.assertFalse(ok)
        self.assertIn("protected", message)
        ok, message = reg.delete("No Such Aisle")
        self.assertFalse(ok)
        self.assertIn("No database", message)

    def test_registry_order_rename_copy_delete_parity(self):
        reg = idb.DatabaseRegistry(base_dir=self.dbdir)
        for label in ("Beverages", "Canned Goods", "Chips"):
            db = reg.open(label)
            db.record_scan(UPC_A, {"title": label, "lookup_status": "found"},
                           [], 2)
            db.close()
        self.assertEqual(reg.list_labels(), ["Beverages", "Canned goods", "Chips"])
        reg.set_order(["Chips", "Beverages", "Canned Goods"])
        reg2 = idb.DatabaseRegistry(base_dir=self.dbdir)
        self.assertEqual(reg2.list_labels(), ["Chips", "Beverages", "Canned goods"])
        ok, message = reg.rename("Beverages", "Drinks")
        self.assertTrue(ok, message)
        self.assertTrue((self.dbdir / "drinks.db").is_file())
        self.assertEqual(reg.list_labels(), ["Chips", "Drinks", "Canned goods"])
        db = reg.open("Drinks")
        self.assertEqual(db.get(UPC_A)["quantity_on_hand"], 2)
        db.close()
        # copy -> numbered clone placed after source, edit_history cleared
        db = reg.open("Chips")
        db.record_scan(UPC_A, {"lookup_status": "found"}, [], 1)  # creates history
        db.close()
        ok, message = reg.copy("Chips")
        self.assertTrue(ok, message)
        self.assertIn("Chips 2", reg.list_labels())
        copy_db = reg.open("Chips 2")
        self.assertEqual(copy_db.get(UPC_A)["quantity_on_hand"], 3)
        self.assertEqual(copy_db.recent_edits(10), [])
        copy_db.close()
        self.assertEqual(reg.list_labels().index("Chips 2"),
                         reg.list_labels().index("Chips") + 1)
        # copying a numbered copy continues from the base
        self.assertEqual(reg.copy_target("Chips 2"), "Chips 3")
        ok, message = reg.rename("Chips 2", "Chips")
        self.assertFalse(ok)
        self.assertIn("already exists", message)
        ok, message = reg.delete("Chips 2")
        self.assertTrue(ok, message)
        self.assertNotIn("Chips 2", reg.list_labels())
        self.assertFalse((self.dbdir / "chips-2.db").exists())

    def test_app_switch_new_database_and_combo(self):
        w = self.make_window()
        self.assertEqual(w.label, "Default")
        self.seed_found(w, UPC_A)
        w.refresh_list()
        ok, label = w.create_database("Aisle A")
        self.assertTrue(ok)
        self.assertEqual(label, "Aisle a")
        self.assertEqual(w.label, "Aisle a")
        self.assertEqual(w.header_db_label.text(), "Aisle a")
        self.assertEqual(w.db.stats()["products"], 0)
        self.assertIn("Aisle a", w.registry.list_labels())
        self.assertIn("Aisle a", [w.db_combo.itemText(i)
                                  for i in range(w.db_combo.count())])
        self.assertTrue(w._switch_db("Default"))
        self.assertEqual(w.label, "Default")
        self.assertEqual(w.db.stats()["products"], 1)
        self.assertFalse(w.create_database("   ")[0])
        self.assertFalse(w._switch_db("Default"))  # already current
        self.assertTrue((self.dbdir / "aisle-a.db").is_file())

    def test_edit_databases_dialog_reorder_and_info(self):
        w = self.make_window()
        w.create_database("Alpha")
        w.create_database("Beta")
        self.seed_found(w, UPC_A)
        dlg = w._edit_databases_ui()
        self.assertIsInstance(dlg, EditDatabasesDialog)
        labels = dlg.reload()
        self.assertEqual(labels, w.registry.list_labels())
        self.assertEqual(dlg.list_widget.count(), len(labels))
        # select Beta and move up
        idx = labels.index("Beta")
        dlg.list_widget.setCurrentRow(idx)
        self.assertEqual(dlg.selected_label(), "Beta")
        self.assertTrue(dlg.move_up())
        self.assertEqual(w.registry.list_labels()[idx - 1], "Beta")
        self.assertEqual(dlg.selected_label(), "Beta")
        self.assertTrue(dlg.move_down())
        self.assertEqual(w.registry.list_labels()[idx], "Beta")
        dlg.list_widget.setCurrentRow(w.registry.list_labels().index(w.label))
        dlg.update_info()
        self.assertIn("products", dlg.info_label.text())
        self.assertIn("current", dlg.info_label.text())
        dlg.close()

    def test_edit_databases_dialog_copy_rename_clear_delete(self):
        w = self.make_window()
        w.create_database("Chips")
        w.registry.open("Chips").close()
        db = w.registry.open("Chips")
        db.record_scan(UPC_A, {"title": "Chips", "lookup_status": "found"}, [], 2)
        db.close()
        w._switch_db("Default")
        dlg = w._edit_databases_ui()
        dlg.reload()
        dlg.list_widget.setCurrentRow(
            dlg.reload().index("Chips"))
        ok, _msg = dlg.copy_selected()
        self.assertTrue(ok)
        self.assertIn("Chips 2", w.registry.list_labels())
        copied = w.registry.open("Chips 2")
        self.assertEqual(copied.stats()["products"], 1)
        copied.close()
        # rename copy
        dlg.reload(select="Chips 2")
        ok, msg = dlg.rename_selected("Snacks")
        self.assertTrue(ok, msg)
        self.assertIn("Snacks", w.registry.list_labels())
        self.assertNotIn("Chips 2", w.registry.list_labels())
        self.assertEqual(dlg.selected_label(), "Snacks")
        # Default protected from rename/delete
        dlg.reload(select="Default")
        ok, msg = dlg.rename_selected("Nope")
        self.assertFalse(ok)
        self.assertIn("protected", msg)
        ok, msg = dlg.delete_selected()
        self.assertFalse(ok)
        self.assertIn("protected", msg)
        self.assertTrue(w.registry.exists("Default"))
        # clear entries needs confirmation, keeps database
        dlg.reload(select="Snacks")
        dlg.confirm = lambda title, text: False
        ok, removed = dlg.clear_selected()
        self.assertFalse(ok)
        self.assertEqual(removed, 0)
        self.assertEqual(w.database_stats("Snacks")["products"], 1)
        dlg.confirm = lambda title, text: True
        ok, removed = dlg.clear_selected()
        self.assertTrue(ok)
        self.assertEqual(removed, 1)
        self.assertEqual(w.database_stats("Snacks")["products"], 0)
        self.assertTrue(w.registry.exists("Snacks"))
        # delete refuses when cancelled, removes file when confirmed
        dlg.confirm = lambda title, text: False
        ok, msg = dlg.delete_selected()
        self.assertFalse(ok)
        self.assertTrue(w.registry.exists("Snacks"))
        dlg.confirm = lambda title, text: True
        ok, msg = dlg.delete_selected()
        self.assertTrue(ok, msg)
        self.assertFalse(w.registry.exists("Snacks"))
        self.assertNotIn("Snacks", w.registry.list_labels())
        dlg.close()


# ── Scan / lookup provider ───────────────────────────────────────────
class TestScanningAndLookup(QtInventoryCase):
    def test_scan_new_product_found_via_provider(self):
        calls = []

        def provider(code):
            calls.append(code)
            return ({
                "lookup_status": "found", "title": "Test Water 1 L",
                "brand": "Acme", "vendor": "Acme Inc", "category": "Beverages",
                "size": "1 L", "srp": 0.89, "cost": 0.55,
            }, ["testdb"])

        w = self.make_window(lookup_provider=provider)
        w.scan_entry.setText(UPC_A)
        w._manual_add()
        self.assertEqual(calls, [UPC_A])
        row = w.db.get(UPC_A)
        self.assertEqual(row["title"], "Test Water 1 L")
        self.assertEqual(row["vendor"], "Acme Inc")
        self.assertEqual(row["lookup_status"], "found")
        self.assertEqual(row["lookup_sources"], "testdb")
        self.assertEqual((row["quantity_on_hand"], row["shelf_stock"], row["back_stock"]),
                         (1, 1, 0))
        self.assertAlmostEqual(row["srp"], 0.89)
        self.assertAlmostEqual(row["cost"], 0.55)
        self.assertEqual(w.db.pending_lookups(), [])
        self.assertTrue(row.get("lookup_attempted_at"))
        self.assertIn("Test Water 1 L", w.log_text())
        self.assertIn("via testdb", w.log_text())
        self.assertEqual(w.model.rowCount(), 1)
        self.assertEqual(w.scan_entry.text(), "")
        self.assertIn("1 products", w.stats_label.text())
        self.assertIn("1 identified", w.stats_label.text())
        self.assertIn("1 units on hand", w.stats_label.text())

    def test_scan_existing_found_increments_without_provider(self):
        calls = []

        def provider(code):
            calls.append(code)
            return {"lookup_status": "found", "title": "Should Not Call"}, []

        w = self.make_window(lookup_provider=provider)
        self.seed_found(w, UPC_A, "Known Item", qty=1)
        w.process_scan(UPC_A)
        w.process_scan(UPC_A)
        row = w.db.get(UPC_A)
        self.assertEqual((row["quantity_on_hand"], row["shelf_stock"], row["back_stock"]),
                         (3, 3, 0))
        self.assertEqual(row["title"], "Known Item")
        self.assertEqual(calls, [])
        self.assertIn("already in database", w.log_text())
        self.assertIn("[+1 → qty 2]", w.log_text())

    def test_scan_not_found_offline_default_saves_unknown(self):
        calls = []

        def provider(code):
            calls.append(code)
            return {"lookup_status": "not_found"}, []

        w = self.make_window(lookup_provider=provider)
        with mock.patch("socket.socket", side_effect=AssertionError("network used")):
            w.process_scan(UPC_B)
        self.assertEqual(calls, [UPC_B])
        row = w.db.get(UPC_B)
        self.assertEqual(row["lookup_status"], "not_found")
        self.assertEqual(row["title"], "")
        self.assertEqual(row["quantity_on_hand"], 1)
        self.assertEqual(w.db.pending_lookups(), [])
        log = w.log_text()
        self.assertIn("no online match", log)
        self.assertIn("saved as unknown", log)
        self.assertIn("[qty 1]", log)
        # not-found amber tint via the table model
        w.refresh_list()
        idx = w.model.index(w.model.index_of_key(UPC_B), 0)
        bg = w.model.data(idx, Qt.ItemDataRole.BackgroundRole)
        self.assertEqual(bg, QColor(NOT_FOUND_BG))
        # default offline provider produces the same row locally
        w2 = self.make_window(databases_dir=self.tmp / "db2")
        with mock.patch("socket.socket", side_effect=AssertionError("network used")):
            w2.process_scan(UPC_C)
        self.assertIn("offline lookup stub", w2.log_text())
        self.assertEqual(w2.db.get(UPC_C)["lookup_status"], "not_found")

    def test_scan_non_numeric_invalid_gtin_and_dedupe(self):
        w = self.make_window()
        w.process_scan("not-a-code")
        self.assertIn("Ignored non-numeric", w.log_text())
        self.assertEqual(w.db.stats()["products"], 0)
        w.process_scan(UPC_BAD)
        self.assertIn("GTIN check digit failed", w.log_text())
        self.assertIsNotNone(w.db.get(UPC_BAD))
        # burst handler
        w._on_burst_scan(UPC_C)
        self.assertIsNotNone(w.db.get(UPC_C))
        # rapid duplicate scan is ignored within 0.5s
        w.scan_entry.setText(UPC_D)
        w._manual_add()
        w.scan_entry.setText(UPC_D)
        w._manual_add()
        self.assertEqual(w.db.get(UPC_D)["quantity_on_hand"], 1)
        self.assertEqual(w.db.get(UPC_C)["quantity_on_hand"], 1)

    def test_scan_provider_error_marks_not_found_and_logs_note(self):
        def provider(code):
            raise RuntimeError("provider exploded")

        w = self.make_window(lookup_provider=provider)
        w.process_scan(UPC_E)
        row = w.db.get(UPC_E)
        self.assertEqual(row["lookup_status"], "not_found")
        self.assertEqual(row["quantity_on_hand"], 1)
        self.assertIn("no online match (provider exploded)", w.log_text())
        self.assertEqual(w.db.pending_lookups(), [])


# ── Details / manual add / flags / delete ────────────────────────────
class TestDetailsManualAndDelete(QtInventoryCase):
    def test_details_stock_warning_and_collect_validation(self):
        w = self.make_window()
        self.seed_found(w, UPC_A, "Milk", qty=5, shelf_stock=3, back_stock=2)
        w.db.update_fields(UPC_A, {"shelf_stock": 3, "back_stock": 2,
                                   "quantity_on_hand": 5}, history=False)
        dlg = w.build_details_dialog(UPC_A)
        self.assertIsNotNone(dlg)
        self.assertEqual(dlg.stock_warning_text, "")
        self.assertTrue(dlg.stock_warning_label.isHidden())
        # mismatch warning
        dlg.set_field("quantity_on_hand", "6")
        self.assertIn("Stock needs to be rechecked", dlg.stock_warning_text)
        self.assertIn("shelf stock + back stock (5)", dlg.stock_warning_text)
        self.assertIn("quantity on hand (6)", dlg.stock_warning_text)
        self.assertIn("recount", dlg.stock_warning_text)
        self.assertFalse(dlg.stock_warning_label.isHidden())
        dlg.set_field("quantity_on_hand", "5")
        self.assertEqual(dlg.stock_warning_text, "")
        self.assertTrue(dlg.stock_warning_label.isHidden())
        # negative / non-numeric
        dlg.set_field("shelf_stock", "-1")
        self.assertIn("cannot be negative", dlg.stock_warning_text)
        dlg.set_field("shelf_stock", "x")
        self.assertIn("whole numbers", dlg.stock_warning_text)
        dlg.set_field("shelf_stock", "3")
        # field collection validation
        fields, err = dlg._collect_fields()
        self.assertEqual(err, "")
        self.assertEqual(fields["discontinued"], 0)
        self.assertEqual(fields["manually_populated"], 0)
        dlg.set_field("srp", "1,25")
        dlg.set_field("cost", "")
        fields, err = dlg._collect_fields()
        self.assertEqual(err, "")
        self.assertAlmostEqual(fields["srp"], 1.25)
        self.assertIsNone(fields["cost"])
        dlg.set_field("srp", "abc")
        self.assertIn("SRP must be a number", dlg._collect_fields()[1])
        dlg.set_field("srp", "-1")
        self.assertIn("SRP cannot be negative", dlg._collect_fields()[1])
        dlg.set_field("srp", "1.0")
        dlg.set_field("cost", "-2")
        self.assertIn("Cost cannot be negative", dlg._collect_fields()[1])
        dlg.set_field("cost", "0.5")
        # nutrition JSON
        dlg.set_field("nutriments", "{broken")
        self.assertIn("Nutrition must be valid JSON", dlg._collect_fields()[1])
        dlg.set_field("nutriments", '{ "b": 1, "a": 2 }')
        fields, err = dlg._collect_fields()
        self.assertEqual(err, "")
        self.assertEqual(json.loads(fields["nutriments"]), {"b": 1, "a": 2})
        dlg.set_field("nutriments", "")
        # quantity blank -> negative error
        dlg.set_field("quantity_on_hand", "")
        self.assertIn("Quantity on hand cannot be negative", dlg._collect_fields()[1])
        dlg.set_field("quantity_on_hand", "5")
        # flags + category + text fields
        dlg.discontinued_check.setChecked(True)
        dlg.manually_populated_check.setChecked(True)
        dlg.category_combo.setCurrentText("Milk")
        dlg.set_field("title", "New Milk")
        fields, err = dlg._collect_fields()
        self.assertEqual(err, "")
        self.assertEqual(fields["discontinued"], 1)
        self.assertEqual(fields["manually_populated"], 1)
        self.assertEqual(fields["category"], "Milk")
        self.assertEqual(fields["title"], "New Milk")
        dlg.close()

    def test_details_save_uses_base_fields_and_updates_db(self):
        w = self.make_window()
        self.seed_found(w, UPC_A, "Old Milk", qty=1, srp=0.89, cost=0.55)
        dlg = w.build_details_dialog(UPC_A)
        dlg.set_field("title", "New Milk")
        dlg.set_field("srp", "1.50")
        dlg.set_field("shelf_stock", "2")
        dlg.set_field("back_stock", "1")
        dlg.set_field("quantity_on_hand", "3")
        dlg.category_combo.setCurrentText("Milk")
        dlg.discontinued_check.setChecked(True)
        dlg.manually_populated_check.setChecked(True)
        self.assertTrue(dlg._save())
        self.assertEqual(dlg.status_label.text(), "Saved ✓")
        row = w.db.get(UPC_A)
        self.assertEqual(row["title"], "New Milk")
        self.assertAlmostEqual(row["srp"], 1.5)
        self.assertEqual((row["shelf_stock"], row["back_stock"], row["quantity_on_hand"]),
                         (2, 1, 3))
        self.assertEqual(row["category"], "Milk")
        self.assertEqual((row["discontinued"], row["manually_populated"]), (1, 1))
        edits = w.db.recent_edits(5)
        self.assertTrue(edits)
        self.assertIn("Title Old Milk → New Milk", edits[0]["summary"])
        # changed-only fields + base_fields hold the previous values
        captured = {}

        def on_save(upc, fields, base_fields=None):
            captured["upc"] = upc
            captured["fields"] = dict(fields)
            captured["base"] = dict(base_fields or {})
            ok, row = w._save_product(upc, fields, base_fields=base_fields)
            return ok, row

        dlg2 = ProductDetailsDialog(w, w.db.get(UPC_A), on_save=on_save,
                                    categories=w.category_reg.list_categories())
        dlg2.set_field("brand", "New Brand")
        self.assertTrue(dlg2._save())
        self.assertEqual(captured["upc"], UPC_A)
        self.assertEqual(captured["fields"], {"brand": "New Brand"})
        self.assertEqual(captured["base"], {"brand": "Test Brand"})
        # error path keeps the dialog open and reports inline
        dlg2.set_field("srp", "bad")
        self.assertFalse(dlg2._save())
        self.assertIn("SRP must be a number", dlg2.error_label.text())
        dlg.close()
        dlg2.close()

    def test_details_highlight_flags_discontinued_title_and_delete_confirm(self):
        w = self.make_window()
        self.seed_found(w, UPC_A, "Mystery Item", qty=1,
                        lookup_status="not_found")
        w.db.update_fields(UPC_A, {"title": ""}, history=False)
        self.seed_found(w, UPC_B, "Known Item", qty=2)
        w.refresh_list()
        idx_a = w.model.index(w.model.index_of_key(UPC_A), 0)
        idx_b = w.model.index(w.model.index_of_key(UPC_B), 0)
        self.assertEqual(w.model.data(idx_a, Qt.ItemDataRole.BackgroundRole),
                         QColor(NOT_FOUND_BG))
        # flag mismatch highlight assertions
        self.assertIn(w.model.data(idx_b, Qt.ItemDataRole.BackgroundRole),
                      (QColor(ROW_EVEN_BG), QColor(ROW_ODD_BG)))
        self.assertEqual(w.model.data(idx_a, Qt.ItemDataRole.DisplayRole), UPC_A)
        title_col = 1
        title_idx = w.model.index(w.model.index_of_key(UPC_A), title_col)
        self.assertEqual(w.model.data(title_idx, Qt.ItemDataRole.DisplayRole),
                         "(unknown)")
        # manual populate hides tint and shows badge in details
        dlg = w.build_details_dialog(UPC_A)
        self.assertIn("Not found online", dlg.badge_label.text())
        dlg.manually_populated_check.setChecked(True)
        dlg.set_field("title", "Manual Item")
        self.assertTrue(dlg._save())
        self.assertIn("Manually populated", dlg.badge_label.text())
        w.refresh_list()
        idx_a = w.model.index(w.model.index_of_key(UPC_A), 0)
        self.assertNotEqual(w.model.data(idx_a, Qt.ItemDataRole.BackgroundRole),
                            QColor(NOT_FOUND_BG))
        self.assertIn(w.model.data(idx_a, Qt.ItemDataRole.BackgroundRole),
                      (QColor(ROW_EVEN_BG), QColor(ROW_ODD_BG)))
        self.assertTrue(w.db.get(UPC_A)["manually_populated"])
        # unchecking through save path restores tint
        ok, _row = w._save_product(UPC_A, {"manually_populated": 0})
        self.assertTrue(ok)
        idx_a = w.model.index(w.model.index_of_key(UPC_A), 0)
        self.assertEqual(w.model.data(idx_a, Qt.ItemDataRole.BackgroundRole),
                         QColor(NOT_FOUND_BG))
        # discontinued keeps the row with a title prefix
        ok, _row = w._save_product(UPC_A, {"discontinued": 1})
        self.assertTrue(ok)
        self.assertIsNotNone(w.db.get(UPC_A))
        idx_a = w.model.index(w.model.index_of_key(UPC_A), 1)
        self.assertIn("DISCONTINUED", w.model.data(idx_a, Qt.ItemDataRole.DisplayRole))
        self.assertEqual(display_title({"title": "X", "discontinued": 1}),
                         "DISCONTINUED · X")
        dlg.close()
        # delete with confirm false leaves row; true removes it
        dlg2 = ProductDetailsDialog(
            w, w.db.get(UPC_A), on_save=w._save_product,
            on_delete=w._delete_product_from_dialog,
            categories=w.category_reg.list_categories())
        dlg2.confirm = lambda title, text: False
        dlg2._delete_clicked()
        self.assertIsNotNone(w.db.get(UPC_A))
        dlg2.confirm = lambda title, text: True
        dlg2._delete_clicked()
        self.assertIsNone(w.db.get(UPC_A))
        dlg2.close()
        # main-window delete respects the confirmation hook too
        self.seed_found(w, UPC_C, "Third", qty=1)
        w.refresh_list()
        w.select_row(UPC_C)
        w.ask_confirm = lambda title, text: False
        self.assertEqual(w._delete_selected(), 0)
        self.assertIsNotNone(w.db.get(UPC_C))
        w.ask_confirm = lambda title, text: True
        self.assertEqual(w._delete_selected(), 1)
        self.assertIsNone(w.db.get(UPC_C))

    def test_manual_add_dialog_and_app_duplicate_and_stock_defaults(self):
        w = self.make_window()
        dlg = ManualAddDialog(
            w, categories=w.category_reg.list_categories(),
            on_submit=w.manual_add_product)
        self.assertIn("Enter a UPC", dlg._collect_fields()[1])
        dlg.upc_edit.setText("ABC")
        self.assertIn("must be digits", dlg._collect_fields()[1])
        dlg.upc_edit.setText(UPC_A)
        dlg.line_edits["srp"].setText("bad")
        self.assertIn("SRP must be a number", dlg._collect_fields()[1])
        dlg.line_edits["srp"].setText("2,50")
        dlg.line_edits["cost"].setText("1.10")
        dlg.line_edits["shelf_stock"].setText("-1")
        self.assertIn("cannot be negative", dlg._collect_fields()[1])
        dlg.line_edits["shelf_stock"].setText("3")
        dlg.line_edits["back_stock"].setText("1")
        dlg.line_edits["quantity_on_hand"].setText("4")
        dlg.line_edits["title"].setText("Hand Added")
        dlg.line_edits["brand"].setText("HB")
        dlg.line_edits["vendor"].setText("HV")
        dlg.line_edits["size"].setText("12 oz")
        dlg.category_combo.setCurrentText("Milk")
        dlg.description_edit.setPlainText("entered by hand")
        dlg.manually_populated_check.setChecked(True)
        self.assertTrue(dlg._submit())
        row = w.db.get(UPC_A)
        self.assertEqual(row["title"], "Hand Added")
        self.assertEqual(row["lookup_status"], "found")
        self.assertAlmostEqual(row["srp"], 2.5)
        self.assertAlmostEqual(row["cost"], 1.1)
        self.assertEqual((row["shelf_stock"], row["back_stock"], row["quantity_on_hand"]),
                         (3, 1, 4))
        self.assertEqual(row["category"], "Milk")
        self.assertEqual(row["description"], "entered by hand")
        self.assertEqual(row["manually_populated"], 1)
        self.assertEqual(row["discontinued"], 0)
        self.assertIn("Added product", w.log_text())
        # duplicate UPC is refused
        ok, msg = w.manual_add_product({"upc": UPC_A, "title": "Dup"})
        self.assertFalse(ok)
        self.assertIn("already in", msg)
        # blank shelf/back derive from quantity
        ok, row2 = w.manual_add_product({
            "upc": UPC_B, "title": "Second Hand", "quantity_on_hand": 2,
            "shelf_stock": None, "back_stock": None, "srp": None, "cost": None})
        self.assertTrue(ok, row2)
        row_b = w.db.get(UPC_B)
        self.assertEqual((row_b["shelf_stock"], row_b["back_stock"],
                          row_b["quantity_on_hand"]), (2, 0, 2))
        dlg.close()

    def test_selection_actions_category_and_discontinued(self):
        w = self.make_window()
        self.seed_found(w, UPC_A, "Alpha", qty=2)
        self.seed_found(w, UPC_B, "Beta", qty=1)
        w.refresh_list()
        self.assertFalse(any(b.isEnabled() for b in w.action_buttons))
        w.select_row(UPC_A)
        self.assertEqual(w.selected_codes(), [UPC_A])
        self.assertTrue(all(b.isEnabled() for b in w.action_buttons))
        self.assertTrue(w.table_cat_combo.isEnabled())
        self.assertTrue(w.discontinued_check.isEnabled())
        self.assertEqual(w.table_cat_combo.currentText(), "Beverages")
        self.assertEqual(w._adjust_qty(1), 3)
        self.assertEqual(w.db.get(UPC_A)["quantity_on_hand"], 3)
        self.assertEqual(w._adjust_qty(-1), 2)
        w.select_row(UPC_A)
        self.assertTrue(w.set_category_for_code(UPC_A, "Milk"))
        self.assertEqual(w.db.get(UPC_A)["category"], "Milk")
        self.assertFalse(w.set_category_for_code(UPC_A, "Not A Preset"))
        self.assertIn("preset list", w.log_text())
        self.assertTrue(w.set_category_for_code(UPC_A, ""))
        self.assertEqual(w.db.get(UPC_A)["category"], "")
        self.assertEqual(w.set_discontinued([UPC_A], 1), 1)
        self.assertEqual(w.db.get(UPC_A)["discontinued"], 1)
        # multi-select adjust
        w._select_codes([UPC_A, UPC_B], prefer=UPC_A)
        self.assertEqual(sorted(w.selected_codes()), sorted([UPC_A, UPC_B]))
        self.assertEqual(w._adjust_qty(1), 2)
        self.assertEqual(w.db.get(UPC_A)["quantity_on_hand"], 3)
        self.assertEqual(w.db.get(UPC_B)["quantity_on_hand"], 2)
        self.assertEqual(w.table_cat_combo.currentText(), "")  # multi -> no single cat


# ── Search / sort / table columns / audit catalog ────────────────────
class TestTableSearchSortAuditCatalog(QtInventoryCase):
    def test_table_columns_search_filter_and_sort(self):
        w = self.make_window()
        self.seed_found(w, UPC_B, "Zebra Chips", qty=2, srp=3.0, cost=1.5,
                        category="Chips & Crisps")
        self.seed_found(w, UPC_A, "apple juice", qty=10, srp=2.0, cost=1.0,
                        category="Beverages")
        self.seed_found(w, UPC_C, "Milk", qty=1, srp=4.0, cost=2.0,
                        category="Milk")
        w.refresh_list()
        headings = [w.model.headerData(i, Qt.Orientation.Horizontal)
                    for i in range(w.model.columnCount())]
        self.assertEqual(headings, ["UPC/EAN", "Product", "Brand", "Category",
                                    "Size", "SRP", "Cost", "Qty", "Database"])
        self.assertEqual(w.model.rowCount(), 3)
        self.assertEqual(w.model.data(w.model.index(w.model.index_of_key(UPC_A), 0),
                                      Qt.ItemDataRole.DisplayRole), UPC_A)
        self.assertEqual(w.model.data(w.model.index(w.model.index_of_key(UPC_A), 8),
                                      Qt.ItemDataRole.DisplayRole), "Default")
        # fmt_price column
        row_b_idx = w.model.index_of_key(UPC_B)
        self.assertEqual(w.model.data(w.model.index(row_b_idx, 5),
                                      Qt.ItemDataRole.DisplayRole), "3.00")
        # title sort ascending / descending (case-insensitive)
        w._sort_by("title")
        self.assertEqual([r["upc"] for r in w.model.rows], [UPC_A, UPC_C, UPC_B])
        w._sort_by("title")
        self.assertEqual([r["upc"] for r in w.model.rows], [UPC_B, UPC_C, UPC_A])
        self.assertIn("▼", [c.label for c in w.columns if c.key == "title"][0])
        # numeric qty sort
        w._sort_by("qty")
        self.assertEqual([r["upc"] for r in w.model.rows], [UPC_C, UPC_B, UPC_A])
        # numeric srp sort
        w._sort_by("srp")
        self.assertEqual([r["upc"] for r in w.model.rows], [UPC_A, UPC_B, UPC_C])
        # search filter (signal-triggered refresh)
        w.search_entry.setText("milk")
        self.assertEqual(w.model.rowCount(), 1)
        self.assertEqual(w.model.rows[0]["upc"], UPC_C)
        w.search_entry.setText("000000000024")
        self.assertEqual(w.model.rowCount(), 1)
        self.assertEqual(w.model.rows[0]["upc"], UPC_B)
        w.search_entry.setText("")
        self.assertEqual(w.model.rowCount(), 3)
        self.assertIn("3 products", w.stats_label.text())
        # direct helpers parity
        self.assertEqual(fmt_price(None), "")
        self.assertEqual(fmt_price("2.5"), "2.50")
        rows = [{"upc": "b", "title": "B", "quantity_on_hand": 10},
                {"upc": "a", "title": "a", "quantity_on_hand": 2}]
        self.assertEqual([r["upc"] for r in sort_rows(rows, "qty")], ["a", "b"])
        self.assertEqual([r["upc"] for r in sort_rows(rows, "unknown")], ["b", "a"])
        self.assertTrue(needs_lookup_highlight({"lookup_status": "not_found"}))
        self.assertFalse(needs_lookup_highlight({"lookup_status": "found"}))
        self.assertFalse(needs_lookup_highlight(
            {"lookup_status": "not_found", "manually_populated": 1}))
        self.assertTrue(needs_lookup_highlight(
            {"lookup_status": "", "manually_populated": "0"}))

    def test_audit_catalog_marks_highlights_anomalies_reset(self):
        calls = []

        def provider(code):
            calls.append(code)
            return {"lookup_status": "found", "title": "Gamma New Item",
                    "brand": "GB"}, ["audit"]

        w = self.make_window(lookup_provider=provider)
        self.seed_found(w, UPC_A, "Alpha", qty=3)
        self.seed_found(w, UPC_B, "Beta", qty=2)
        w.refresh_list()
        w.toggle_audit_mode()
        self.assertTrue(w.audit_mode)
        self.assertTrue(w.audit_btn.isChecked())
        self.assertIn("Audit catalog", w.windowTitle())
        # existing item: ignored, qty unchanged, marked scanned (not new)
        w.process_scan(UPC_A)
        self.assertEqual(w.db.get(UPC_A)["quantity_on_hand"], 3)
        marks = w._audit_marks_for()
        self.assertIn(UPC_A, marks["scanned"])
        self.assertNotIn(UPC_A, marks["new"])
        self.assertIn("audit catalog ignored", w.log_text())
        # new item: added, queued+looked up via provider, marked new
        w.process_scan(UPC_C)
        self.assertEqual(calls, [UPC_C])
        row_c = w.db.get(UPC_C)
        self.assertEqual(row_c["title"], "Gamma New Item")
        self.assertEqual(row_c["quantity_on_hand"], 1)
        marks = w._audit_marks_for()
        self.assertIn(UPC_C, marks["scanned"])
        self.assertIn(UPC_C, marks["new"])
        self.assertIn("audit catalog — new UPC added", w.log_text())
        new_rows, missing_rows = w._audit_rows()
        self.assertEqual([r["upc"] for r in new_rows], [UPC_C])
        self.assertEqual([r["upc"] for r in missing_rows], [UPC_B])
        # table highlight: new green, unscanned existing orange
        w.refresh_list()
        idx_c = w.model.index(w.model.index_of_key(UPC_C), 0)
        idx_b = w.model.index(w.model.index_of_key(UPC_B), 0)
        idx_a = w.model.index(w.model.index_of_key(UPC_A), 0)
        self.assertEqual(w.model.data(idx_c, Qt.ItemDataRole.BackgroundRole),
                         QColor(AUDIT_NEW_BG))
        self.assertEqual(w.model.data(idx_b, Qt.ItemDataRole.BackgroundRole),
                         QColor(AUDIT_MISSING_BG))
        self.assertNotIn(w.model.data(idx_a, Qt.ItemDataRole.BackgroundRole),
                         (QColor(AUDIT_NEW_BG), QColor(AUDIT_MISSING_BG)))
        # anomalies dialog lists new + missing, reset clears marks
        dlg = w.show_audit_anomalies()
        self.assertIsInstance(dlg, AuditAnomaliesDialog)
        self.assertEqual(len(dlg.rows), 2)
        self.assertEqual({r["kind"] for r in dlg.rows}, {"New", "Missing"})
        self.assertTrue(dlg.reset_btn.isEnabled())
        dlg.reset_marks()
        self.assertEqual(w._audit_marks_for(), {"scanned": set(), "new": set()})
        self.assertIn("Audit marks cleared", w.log_text())
        self.assertEqual(w._audit_rows(), ([], []))
        idx_c = w.model.index(w.model.index_of_key(UPC_C), 0)
        self.assertNotEqual(w.model.data(idx_c, Qt.ItemDataRole.BackgroundRole),
                            QColor(AUDIT_NEW_BG))
        # fresh window anomalies with no marks has reset disabled
        w2 = self.make_window(databases_dir=self.tmp / "db-anom")
        dlg2 = w2.show_audit_anomalies()
        self.assertFalse(dlg2.reset_btn.isEnabled())
        self.assertEqual(dlg2.rows, [])
        # turning audit mode off restores normal increment scanning
        w.toggle_audit_mode()
        self.assertFalse(w.audit_mode)
        self.assertFalse(w.audit_btn.isChecked())
        w.process_scan(UPC_A)
        self.assertEqual(w.db.get(UPC_A)["quantity_on_hand"], 4)


# ── Audit inventory / spoilage ────────────────────────────────────────
class TestAuditInventory(QtInventoryCase):
    def _seed_milk(self, w):
        row = self.seed_found(w, UPC_A, "Milk", qty=5, brand="Dairy Co",
                              size="1 gal")
        w.db.update_fields(UPC_A, {"shelf_stock": 3, "back_stock": 2,
                                   "quantity_on_hand": 5}, history=False)
        return w.db.get(UPC_A)

    def test_audit_inventory_conflict_stages_and_deeplink(self):
        w = self.make_window()
        row = self._seed_milk(w)
        spoilage = {"ok": True, "available": True, "shelf": 4, "backstock": 2,
                    "total": 6, "lots": 2}
        dlg = InventoryAuditDialog(w, UPC_A, row, spoilage=spoilage)
        self.assertEqual(dlg.stage, "entry")
        self.assertIn("5 units total", dlg.current_label.text())
        self.assertIn("Spoilage Tracker dated stock: 6 units total",
                      dlg.spoilage_label.text())
        # invalid entry keeps entry stage with error
        dlg.qty_edit.setText("abc")
        self.assertFalse(dlg._review("enter"))
        self.assertIn("whole number", dlg.error_label.text())
        self.assertEqual(dlg.stage, "entry")
        dlg.qty_edit.setText("7")
        self.assertTrue(dlg._review("enter"))
        self.assertEqual(dlg.stage, "confirm")
        # nothing saved just by reviewing the count
        row_db = w.db.get(UPC_A)
        self.assertEqual((row_db["shelf_stock"], row_db["back_stock"],
                          row_db["quantity_on_hand"]), (3, 2, 5))
        summary = dlg.confirm_summary_label.text()
        self.assertIn("5 → 7 units total", summary)
        self.assertIn("Shelf 3 → 5 · Backstock 2 → 2", summary)
        self.assertIn("Spoilage Tracker dated stock: 6 units total", summary)
        warning = dlg.confirm_warning_label.text()
        self.assertIn("Count conflict", warning)
        self.assertIn("+1 units", warning)
        self.assertIn("Spoilage check", warning)
        self.assertFalse(dlg.confirm_warning_label.isHidden())
        # back returns to entry without saving, then review again
        dlg._back_to_entry()
        self.assertEqual(dlg.stage, "entry")
        self.assertTrue(dlg._review("enter"))
        captured = []

        def callback(link, info):
            captured.append((link, info))
            return True, "opened"

        w.open_link_callback = callback
        dlg._confirm_override()
        row_db = w.db.get(UPC_A)
        self.assertEqual((row_db["shelf_stock"], row_db["back_stock"],
                          row_db["quantity_on_hand"]), (5, 2, 7))
        self.assertEqual(dlg.stage, "spoilage")
        prompt = dlg.spoilage_prompt_label.text()
        self.assertIn("overridden to 7 units", prompt)
        self.assertIn("Shelf 5 · Backstock 2", prompt)
        self.assertIn("6 dated units", prompt)
        self.assertIn("Run a Spoilage check", prompt)
        dlg._open_spoilage_check()
        self.assertTrue(dlg._closed)
        self.assertEqual(len(captured), 1)
        link, info = captured[0]
        self.assertTrue(link.startswith(DEFAULT_SPOILAGE_BASE_URL + "/spoilage/?"))
        self.assertIn("inventory_check=" + UPC_A, link)
        self.assertIn("shelf=5", link)
        self.assertIn("backstock=2", link)
        self.assertIn("total=7", link)
        self.assertEqual(info["args"], spoilage_check_args(UPC_A, 5, 2, 7))
        self.assertEqual(info["args"], ["--inventory-check", UPC_A, "--shelf", "5",
                                        "--backstock", "2", "--total", "7"])
        self.assertIn("opened Spoilage Tracker inventory check", w.log_text())
        self.assertIn("audit inventory override — stock 5 → 7 (confirmed)",
                      w.log_text())

    def test_audit_inventory_matching_unavailable_next_scan_cancel(self):
        w = self.make_window()
        self._seed_milk(w)
        matching = {"ok": True, "available": True, "shelf": 5, "backstock": 2,
                    "total": 7, "lots": 2}
        dlg = InventoryAuditDialog(w, UPC_A, w.db.get(UPC_A), spoilage=matching)
        dlg.qty_edit.setText("7")
        self.assertTrue(dlg._review("enter"))
        self.assertEqual(dlg.confirm_warning_label.text(), "")
        self.assertTrue(dlg.confirm_warning_label.isHidden())
        dlg._confirm_override()
        row_db = w.db.get(UPC_A)
        self.assertEqual((row_db["shelf_stock"], row_db["back_stock"],
                          row_db["quantity_on_hand"]), (5, 2, 7))
        self.assertTrue(dlg._closed)
        self.assertEqual(dlg.stage, "confirm")  # no spoilage prompt shown
        # cancel discards unconfirmed count
        dlg2 = InventoryAuditDialog(w, UPC_A, w.db.get(UPC_A),
                                    spoilage=matching)
        dlg2.qty_edit.setText("9")
        self.assertTrue(dlg2._review("enter"))
        dlg2._cancel_dialog()
        self.assertTrue(dlg2._closed)
        self.assertEqual(w.db.get(UPC_A)["quantity_on_hand"], 7)
        # unavailable spoilage warns; scan-reason queues next UPC after closing
        unavailable = {"ok": False, "available": False,
                       "error": "no spoilage database", "shelf": 0,
                       "backstock": 0, "total": 0, "lots": 0}
        next_seen = []
        w._handle_code = lambda code: next_seen.append(code)
        dlg3 = InventoryAuditDialog(w, UPC_A, w.db.get(UPC_A),
                                    spoilage=unavailable)
        dlg3.qty_edit.setText("8")
        self.assertTrue(dlg3._review("scan", next_code=UPC_B))
        self.assertEqual(dlg3.stage, "confirm")
        self.assertIn("could not be checked", dlg3.confirm_warning_label.text())
        self.assertIn("no spoilage database", dlg3.confirm_warning_label.text())
        dlg3._confirm_override()
        self.assertEqual(dlg3.stage, "spoilage")
        self.assertIn("could not be checked",
                      dlg3.spoilage_prompt_label.text())
        dlg3._close_spoilage_prompt()
        self.assertEqual(next_seen, [UPC_B])
        self.assertTrue(dlg3._closed)
        # scan-reason with invalid units closes without saving and queues next
        next_seen.clear()
        dlg4 = InventoryAuditDialog(w, UPC_A, w.db.get(UPC_A),
                                    spoilage=unavailable)
        dlg4.qty_edit.setText("xx")
        self.assertFalse(dlg4._review("scan", next_code=UPC_C))
        self.assertTrue(dlg4._closed)
        self.assertEqual(next_seen, [UPC_C])
        self.assertIn("no valid units entered", w.log_text())

    def test_audit_inventory_mode_process_scan_popup(self):
        w = self.make_window()
        self._seed_milk(w)
        w.toggle_inventory_audit_mode()
        self.assertTrue(w.inventory_audit_mode)
        self.assertTrue(w.inventory_audit_btn.isChecked())
        self.assertIn("Audit inventory", w.windowTitle())
        # unknown item is skipped
        w.process_scan(UPC_B)
        self.assertIn("audit inventory skipped", w.log_text())
        self.assertIsNone(w.db.get(UPC_B))
        self.assertIsNone(w._inventory_audit_popup)
        # existing item opens the override popup (non-blocking show)
        w.process_scan(UPC_A)
        popup = w._inventory_audit_popup
        self.assertIsInstance(popup, InventoryAuditDialog)
        self.assertEqual(popup.stage, "entry")
        self.assertEqual(popup.qty_edit.text(), "5")
        self.assertFalse(popup.spoilage["ok"])
        # scanning another existing item closes the old unconfirmed popup
        old = popup
        w.process_scan(UPC_A)
        self.assertTrue(old._closed)
        self.assertIsNotNone(w._inventory_audit_popup)
        self.assertIsNot(w._inventory_audit_popup, old)
        # switching to audit catalog turns inventory mode off and closes popup
        w.toggle_audit_mode()
        self.assertTrue(w.audit_mode)
        self.assertFalse(w.inventory_audit_mode)
        self.assertIsNone(w._inventory_audit_popup)
        self.assertIn("Audit catalog mode ON", w.log_text())
        w.toggle_audit_mode()
        w.toggle_inventory_audit_mode()
        self.assertTrue(w.inventory_audit_mode)
        self.assertIn("Audit inventory mode ON", w.log_text())
        w.toggle_inventory_audit_mode()
        self.assertIn("Audit inventory mode OFF", w.log_text())
        self.assertFalse(w.inventory_audit_btn.isChecked())

    def test_spoilage_stock_read_deeplink_and_callbacks(self):
        store = self.tmp / "spoilage.db"
        self.make_spoilage_db(store)
        w = self.make_window(spoilage_db_path=str(store))
        res = w._spoilage_stock_for(UPC_A)
        self.assertTrue(res["ok"])
        self.assertTrue(res["available"])
        self.assertEqual((res["shelf"], res["backstock"], res["total"], res["lots"]),
                         (6, 5, 11, 2))
        legacy = w._spoilage_stock_for(UPC_B)
        self.assertEqual((legacy["shelf"], legacy["backstock"], legacy["total"]),
                         (0, 3, 3))
        zero = w._spoilage_stock_for(UPC_C)
        self.assertTrue(zero["ok"])
        self.assertEqual(zero["total"], 0)
        # missing configured store path reports not found
        w_bad = self.make_window(
            databases_dir=self.tmp / "db-bad",
            spoilage_db_path=str(self.tmp / "missing.db"))
        missing = w_bad._spoilage_stock_for(UPC_A)
        self.assertFalse(missing["ok"])
        self.assertFalse(missing["available"])
        self.assertIn("not found", missing["error"])
        # default (not configured) is unavailable, never points at a real store
        w_none = self.make_window(databases_dir=self.tmp / "db-none")
        none_res = w_none._spoilage_stock_for(UPC_A)
        self.assertFalse(none_res["ok"])
        self.assertIn("not configured", none_res["error"])
        # deep-link + args builders
        link = build_spoilage_check_link("https://example.invalid/", UPC_A, 5, 2, 7)
        self.assertEqual(
            link,
            "https://example.invalid/spoilage/?inventory_check=000000000017"
            "&shelf=5&backstock=2&total=7")
        default_link = build_spoilage_check_link(None, UPC_A, 5, 2, 7)
        self.assertTrue(default_link.startswith(
            DEFAULT_SPOILAGE_BASE_URL + "/spoilage/?"))
        self.assertEqual(spoilage_check_args(UPC_A, 5, 2, 7),
                         ["--inventory-check", UPC_A, "--shelf", "5",
                          "--backstock", "2", "--total", "7"])
        # app callback receives link + info; errors propagate as (False, msg)
        captured = []

        def cb(link, info):
            captured.append((link, info))
            return True, "opened"

        w.open_link_callback = cb
        ok, msg = w.open_spoilage_check(UPC_A, 5, 2, 7)
        self.assertTrue(ok, msg)
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0][0], default_link)
        self.assertEqual(captured[0][1]["args"], spoilage_check_args(UPC_A, 5, 2, 7))
        w.open_link_callback = lambda link, info: (_ for _ in ()).throw(
            RuntimeError("boom"))
        ok, msg = w.open_spoilage_check(UPC_A, 0, 0, 0)
        self.assertFalse(ok)
        self.assertIn("boom", msg)
        self.assertIn("could not open Spoilage Tracker check", w.log_text())
        w.open_link_callback = lambda link, info: (False, "missing app")
        ok, msg = w.open_spoilage_check(UPC_A, 0, 0, 0)
        self.assertFalse(ok)
        self.assertIn("missing app", msg)
        # default (no callback) logs the link and launches nothing
        w.open_link_callback = None
        ok, msg = w.open_spoilage_check(UPC_A, 5, 2, 7)
        self.assertTrue(ok)
        self.assertIn("opened Spoilage check", msg)
        self.assertEqual(w._last_spoilage_link["link"], default_link)


# ── Undo / export / data quality / stubs / parity ────────────────────
class TestUndoExportDataQualityStubs(QtInventoryCase):
    def test_undo_history_dialog_selective_undo_and_parity(self):
        w = self.make_window()
        w.db.history_user = "tester"
        w.db.history_actor_name = "Tester"
        w.db.record_scan(UPC_A, {"title": "Milk", "lookup_status": "found"}, [], 1)
        w.db.update_fields(UPC_A, {"title": "Whole Milk"})
        w.db.update_fields(UPC_A, {"discontinued": 1})
        w.db.set_quantity(UPC_A, 4)
        w.db.delete(UPC_A)
        edits = w.db.recent_edits(10)
        self.assertEqual([e["action"] for e in edits],
                         ["delete", "quantity", "edit", "edit", "scan"])
        callbacks = []
        dlg = UndoHistoryDialog(w, w.db,
                                on_undone=lambda ok, msg: callbacks.append((ok, msg)))
        self.assertEqual(dlg.table.rowCount(), 5)
        self.assertFalse(dlg.undo_btn.isEnabled())
        # undo the deletion -> restores the full snapshot
        delete_id = edits[0]["id"]
        dlg.select_ids([delete_id])
        self.assertEqual(dlg.selected_ids(), [delete_id])
        self.assertTrue(dlg.undo_btn.isEnabled())
        ok, msg = dlg.undo_selected()
        self.assertTrue(ok, msg)
        row = w.db.get(UPC_A)
        self.assertIsNotNone(row)
        self.assertEqual((row["title"], row["quantity_on_hand"],
                          row["discontinued"]), ("Whole Milk", 4, 1))
        self.assertIn("Undid:", msg)
        self.assertEqual(len(callbacks), 1)
        self.assertTrue(callbacks[0][0])
        # parity: reopen with upstream InventoryDB and compare fields
        up = idb.InventoryDB(w.db_path)
        try:
            up_row = up.get(UPC_A)
            for key in ("title", "brand", "category", "srp", "cost",
                        "shelf_stock", "back_stock", "quantity_on_hand",
                        "lookup_status", "discontinued", "manually_populated"):
                self.assertEqual(up_row[key], row[key], key)
        finally:
            up.close()
        # undo title edit (newer unrelated edits remain but touch other fields)
        title_entry = next(e for e in dlg.entries
                           if e["action"] == "edit"
                           and "Title Milk → Whole Milk" in e["summary"])
        dlg.select_ids([title_entry["id"]])
        ok, _msg = dlg.undo_selected()
        self.assertTrue(ok)
        self.assertEqual(w.db.get(UPC_A)["title"], "Milk")
        # undo quantity edit
        qty_entry = next(e for e in dlg.entries if e["action"] == "quantity")
        dlg.select_ids([qty_entry["id"]])
        ok, _msg = dlg.undo_selected()
        self.assertTrue(ok)
        self.assertEqual(w.db.get(UPC_A)["quantity_on_hand"], 1)
        # undo discontinued edit
        disc_entry = next(e for e in dlg.entries
                          if e["action"] == "edit" and "Discontinued" in e["summary"])
        dlg.select_ids([disc_entry["id"]])
        ok, _msg = dlg.undo_selected()
        self.assertTrue(ok)
        self.assertEqual(w.db.get(UPC_A)["discontinued"], 0)
        # undo original scan removes the added product
        scan_entry = next(e for e in dlg.entries if e["action"] == "scan")
        dlg.select_ids([scan_entry["id"]])
        ok, _msg = dlg.undo_selected()
        self.assertTrue(ok)
        self.assertIsNone(w.db.get(UPC_A))
        self.assertEqual(dlg.entries, [])
        self.assertEqual(dlg.table.rowCount(), 0)
        self.assertIn("Undid:", dlg.status_label.text())
        dlg.close()
        # callback fires, conflict stops and reports
        w.db.record_scan(UPC_B, {"title": "Milk", "lookup_status": "found"}, [], 1)
        w.db.record_scan(UPC_B, {"title": "Milk", "lookup_status": "found"}, [], 1)
        w.db.record_scan(UPC_B, {"title": "Milk", "lookup_status": "found"}, [], 1)
        recent = w.db.recent_edits(4)
        older, newer = recent[1], recent[0]
        dlg2 = UndoHistoryDialog(w, w.db,
                                 on_undone=lambda ok, msg: callbacks.append((ok, msg)))
        dlg2.select_ids([older["id"]])
        ok, msg = dlg2.undo_selected()
        self.assertFalse(ok)
        self.assertIn("changed later", msg)
        dlg2.select_ids([newer["id"]])
        ok, msg = dlg2.undo_selected()
        self.assertTrue(ok)
        dlg2.select_ids([older["id"]])
        ok, msg = dlg2.undo_selected()
        self.assertTrue(ok)
        self.assertEqual(w.db.get(UPC_B)["quantity_on_hand"], 1)
        self.assertTrue(callbacks)
        dlg2.close()

    def test_export_csv_json_and_logging(self):
        w = self.make_window()
        self.seed_found(w, UPC_A, "=SUM(A1)", qty=2, srp=1.5, cost=0.75)
        self.seed_found(w, UPC_B, "Plain Item", qty=1)
        csv_path = self.tmp / "out.csv"
        count = w.export_to(csv_path, "csv")
        self.assertEqual(count, 2)
        with open(csv_path, newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            self.assertEqual(reader.fieldnames, list(idb.ALL_FIELDS))
            rows = list(reader)
        self.assertEqual(len(rows), 2)
        by_upc = {r["upc"]: r for r in rows}
        self.assertEqual(by_upc[UPC_A]["title"], "'=SUM(A1)")  # formula neutralized
        self.assertEqual(by_upc[UPC_B]["title"], "Plain Item")
        self.assertEqual(by_upc[UPC_A]["quantity_on_hand"], "2")
        json_path = self.tmp / "out.json"
        count = w.export_to(json_path, "json")
        self.assertEqual(count, 2)
        data = json.loads(json_path.read_text(encoding="utf-8"))
        self.assertEqual(len(data), 2)
        self.assertEqual({r["upc"] for r in data}, {UPC_A, UPC_B})
        self.assertEqual(next(r for r in data if r["upc"] == UPC_A)["title"],
                         "=SUM(A1)")  # JSON keeps the raw value
        self.assertIn("Exported 2 products", w.log_text())
        with self.assertRaises(ValueError):
            w.export_to(self.tmp / "x.txt", "xml")
        # empty database
        w.create_database("Empty Aisle")
        self.assertEqual(w.export_to(self.tmp / "empty.csv", "csv"), 0)
        self.assertIn("Nothing to export", w.log_text())

    def test_data_quality_report_dialog_and_cross_aisle_fill(self):
        w = self.make_window()
        self.seed_found(w, UPC_A, "Milk", qty=2, category="Milk",
                        vendor="", cost=None)
        w.db.update_fields(UPC_A, {"vendor": "", "cost": None}, history=False)
        self.seed_found(w, UPC_BAD, "Bad Code", qty=1)
        # second aisle has the same UPC with the empty fields filled
        dairy = w.registry.open("Dairy")
        try:
            dairy.record_scan(UPC_A, {
                "title": "Milk", "brand": "Test Brand", "vendor": "Dairy Co",
                "category": "Milk", "size": "1 L", "srp": 1.0, "cost": 1.25,
                "lookup_status": "found"}, ["seed"], 3)
        finally:
            dairy.close()
        w.refresh_list()
        report = w.data_quality_report()
        s = report["summary"]
        self.assertEqual(s["products"], 3)
        self.assertEqual(s["databases"], 2)
        self.assertEqual(s["duplicate_groups"], 1)
        self.assertGreaterEqual(s["missing"]["vendor"], 1)
        self.assertGreaterEqual(s["missing"]["cost"], 1)
        self.assertEqual(s["invalid_gtins"], 1)
        dup = report["duplicates"][0]
        self.assertEqual(dup["upc"], UPC_A)
        self.assertEqual(sorted(dup["databases"]), ["Dairy", "Default"])
        dlg = DataQualityDialog(w, w)
        self.assertEqual(len(dlg.issue_rows), len(dlg.model.rows))
        kinds = {r["kind"] for r in dlg.issue_rows}
        self.assertIn("Duplicate", kinds)
        self.assertIn("Missing vendor", kinds)
        self.assertIn("Missing cost", kinds)
        self.assertIn("Invalid GTIN", kinds)
        self.assertIn("duplicate", dlg.summary_label.text().lower())
        self.assertIn("invalid GTIN", dlg.summary_label.text())
        # cross-aisle proposals fill only empty fields and never overwrite
        proposals = w.data_quality_cross_aisle_proposals()
        self.assertTrue(proposals)
        prop = next(p for p in proposals
                    if p["db_slug"] == "default" and p["upc"] == UPC_A)
        self.assertIn("vendor", prop["fields"])
        self.assertIn("cost", prop["fields"])
        self.assertNotIn("title", prop["fields"])
        result = dlg.apply_cross_aisle()
        self.assertGreaterEqual(result["applied_rows"], 1)
        self.assertEqual(result["errors"], [])
        row = w.db.get(UPC_A)
        self.assertEqual(row["vendor"], "Dairy Co")
        self.assertAlmostEqual(row["cost"], 1.25)
        self.assertEqual(row["title"], "Milk")
        # re-applying identical proposals skips (already filled / no overwrite)
        result2 = w.apply_data_quality_proposals(proposals,
                                                 allowed_categories=["Milk", "Beverages"])
        self.assertEqual(result2["applied_rows"], 0)
        self.assertGreaterEqual(result2["skipped"], 1)
        # explicit overwrite attempt against a filled field is refused
        forced = [{"db_slug": "default", "upc": UPC_A,
                   "fields": {"vendor": "SHOULD NOT APPLY"}}]
        result3 = w.apply_data_quality_proposals(forced)
        self.assertEqual(result3["applied_rows"], 0)
        self.assertEqual(w.db.get(UPC_A)["vendor"], "Dairy Co")
        # jump to a product in another aisle
        dlg.refresh()
        target_row = next(i for i, r in enumerate(dlg.model.rows)
                          if r["db_slug"] == "dairy")
        dlg.table.selectRow(target_row)
        product = dlg.open_selected()
        self.assertIsNotNone(product)
        self.assertEqual(w.label, "Dairy")
        self.assertEqual(product["upc"], UPC_A)
        dlg.close()

    def test_stubs_never_touch_network_and_offline_scan(self):
        network_calls = []

        def blocked(*args, **kwargs):
            network_calls.append(args)
            raise AssertionError("network access attempted")

        w = self.make_window()
        with mock.patch("socket.socket", side_effect=blocked), \
                mock.patch("urllib.request.urlopen", side_effect=blocked):
            for key, title in STUB_TOOLS:
                handler = getattr(w, {"price_batches": "stub_price_batches",
                                      "category_changes": "stub_category_changes",
                                      "workflow": "stub_workflow",
                                      "sync_data": "stub_sync_data",
                                      "copos_populate": "stub_copos_populate",
                                      "manage_categories": "stub_manage_categories"}[key])
                message = handler()
                self.assertIn("not wired in PySide6 port yet", message)
                self.assertIn(title, message)
            self.assertEqual(w.stub_log, [k for k, _t in STUB_TOOLS])
            self.assertEqual(network_calls, [])
            # offline scanning / re-lookup also stays local
            w.process_scan(UPC_A)
            w.refresh_code(UPC_A)
            self.assertEqual(w.db.get(UPC_A)["lookup_status"], "not_found")
            self.assertEqual(network_calls, [])
        self.assertEqual(set(w.stub_actions), {k for k, _t in STUB_TOOLS})
        for act in w.stub_actions.values():
            self.assertIn("not wired in PySide6 port yet", act.toolTip())
        self.assertIn("not wired in PySide6 port yet", w.log_text())

    def test_parity_roundtrip_reopen_upstream_inventorydb(self):
        def provider(code):
            return ({"lookup_status": "found", "title": "Provider Milk",
                     "brand": "Acme", "vendor": "Acme Inc",
                     "category": "Beverages", "size": "1 L",
                     "srp": 0.89, "cost": 0.55}, ["testdb"])

        w = self.make_window(lookup_provider=provider)
        w.process_scan(UPC_A)
        self.assertTrue(w.set_category_for_code(UPC_A, "Milk"))
        dlg = w.build_details_dialog(UPC_A)
        dlg.set_field("title", "Updated Milk")
        dlg.set_field("srp", "1.25")
        dlg.set_field("shelf_stock", "2")
        dlg.set_field("back_stock", "1")
        dlg.set_field("quantity_on_hand", "3")
        dlg.discontinued_check.setChecked(True)
        dlg.manually_populated_check.setChecked(True)
        self.assertTrue(dlg._save())
        ok, _row = w.manual_add_product({
            "upc": UPC_B, "title": "Hand Item", "brand": "HB", "vendor": "HV",
            "category": "Candy", "size": "2 oz", "srp": 3.5, "cost": 1.25,
            "shelf_stock": 1, "back_stock": 1, "quantity_on_hand": 2,
            "description": "note", "discontinued": 0, "manually_populated": 1})
        self.assertTrue(ok)
        w.refresh_list()
        w.select_row(UPC_B)
        w._adjust_qty(1)
        self.assertEqual(w.db.get(UPC_B)["quantity_on_hand"], 3)
        snapshot = {upc: w.db.get(upc) for upc in (UPC_A, UPC_B)}
        db_path = w.db_path
        w.prepare_close()
        # reopen with the upstream InventoryDB and compare stored fields
        up = idb.InventoryDB(db_path)
        try:
            for upc, expected in snapshot.items():
                actual = up.get(upc)
                self.assertIsNotNone(actual, upc)
                for key in ("upc", "title", "brand", "vendor", "category",
                            "size", "description", "srp", "cost",
                            "shelf_stock", "back_stock", "quantity_on_hand",
                            "discontinued", "manually_populated",
                            "lookup_status"):
                    self.assertEqual(actual[key], expected[key], f"{key} {upc}")
            stats = up.stats()
            self.assertEqual(stats["products"], 2)
            self.assertEqual(stats["units"], 6)
        finally:
            up.close()
        # reopen the PySide6 port on the same file: same rows displayed
        w2 = self.make_window(db_path=db_path)
        self.assertEqual(w2.db.stats()["products"], 2)
        self.assertEqual(w2.model.rowCount(), 2)
        self.assertEqual(w2.db.get(UPC_A)["title"], "Updated Milk")

    def test_cli_parser_demo_seed_and_explicit_db_mode(self):
        parser = build_parser()
        args = parser.parse_args([])
        self.assertIsNone(args.db)
        self.assertIsNone(args.databases_dir)
        self.assertIsNone(args.spoilage_db)
        self.assertTrue(args.offline)
        self.assertFalse(args.online)
        args = parser.parse_args(["--db", "x.db", "--spoilage-db", "s.db", "--online"])
        self.assertEqual(args.db, "x.db")
        self.assertEqual(args.spoilage_db, "s.db")
        self.assertTrue(args.online)
        # demo seeding only writes inside the given (temp) folder
        demo_dir = self.tmp / "demo-databases"
        self.assertTrue(ensure_demo_databases(demo_dir))
        self.assertFalse(ensure_demo_databases(demo_dir))  # already seeded
        reg = idb.DatabaseRegistry(base_dir=demo_dir)
        self.assertEqual(reg.list_labels(), ["Default", "Demo aisle"])
        default_db = reg.open("Default")
        try:
            self.assertEqual(default_db.stats()["products"], 2)
            self.assertEqual(default_db.stats()["units"], 4)
            self.assertIsNotNone(default_db.get("000000000017"))
        finally:
            default_db.close()
        # explicit single-DB --db mode opens that path and shows its rows
        explicit = self.tmp / "single-aisle.db"
        seed_db = idb.InventoryDB(str(explicit))
        seed_db.record_scan(UPC_A, {"title": "Explicit Row",
                                    "lookup_status": "found"}, [], 2)
        seed_db.close()
        w = self.make_window(db_path=str(explicit))
        self.assertEqual(Path(w.db_path), explicit)
        self.assertEqual(w.label, idb.DatabaseRegistry.label_for_path(explicit))
        self.assertEqual(w.model.rowCount(), 1)
        self.assertEqual(w.db.get(UPC_A)["quantity_on_hand"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
