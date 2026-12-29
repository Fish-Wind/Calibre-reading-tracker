from __future__ import annotations

import os
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QMessageBox

from core.calibre_reader import LibraryBookItem
from core.config import ConfigStore
from core.models import SessionRecord, WantToReadBook
from core.store import ReadingStore
from features.wishlist_tab import WishlistTabWidget
from ui.dialogs import LibraryBrowserDialog, SessionEditDialog, WantToReadDialog
from ui.main_window import TrackerMainWindow


def _ts(year: int, month: int, day: int, hour: int, minute: int = 0) -> int:
    return int(datetime(year, month, day, hour, minute, 0).timestamp())


class TestWishlistStoreAndUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmpdir.name)
        self.cfg = ConfigStore(self.tmp_path)
        self.store = ReadingStore(self.cfg.db_path())
        self.repo_dir = Path(__file__).resolve().parent.parent

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_store_crud_dedupe_and_does_not_pollute_reading_stats(self) -> None:
        row_id, created = self.store.add_want_to_read(
            WantToReadBook(
                id=None,
                book_path="",
                title="银河帝国",
                author="阿西莫夫",
                source_format="EPUB",
                added_ts=_ts(2026, 12, 29, 9, 0),
                tags="科幻",
                notes="周末开坑",
            )
        )
        self.assertTrue(created)
        self.assertGreater(row_id, 0)

        row_id_2, created_2 = self.store.add_want_to_read(
            WantToReadBook(
                id=None,
                book_path="/books/foundation.epub",
                title="  银河帝国 ",
                author="",
                source_format="",
                added_ts=_ts(2026, 12, 29, 10, 0),
                tags="",
                notes="补充路径",
            )
        )
        self.assertFalse(created_2)
        self.assertEqual(row_id_2, row_id)

        items = self.store.list_want_to_read()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].author, "阿西莫夫")
        self.assertEqual(items[0].book_path, "/books/foundation.epub")
        self.assertEqual(items[0].notes, "补充路径")

        self.assertEqual(self.store.list_sessions(), [])
        self.assertEqual(self.store.daily_totals(), {})
        stats = self.store.summary_stats(reference_date=date(2026, 12, 29))
        self.assertEqual(stats["session_count"], 0)
        self.assertEqual(stats["book_count"], 0)
        self.assertEqual(stats["current_streak"], 0)

        items[0].notes = "已修改备注"
        self.assertTrue(self.store.update_want_to_read(items[0]))
        self.assertEqual(self.store.list_want_to_read(keyword="已修改")[0].id, row_id)

        self.assertTrue(self.store.delete_want_to_read(row_id))
        self.assertEqual(self.store.list_want_to_read(), [])

    def test_wishlist_tab_end_to_end_and_progress_display(self) -> None:
        book_file = self.tmp_path / "dune.epub"
        book_file.write_text("epub", encoding="utf-8")

        self.store.save_session(
            SessionRecord(
                id=None,
                book_path=str(book_file),
                title="沙丘",
                author="Frank Herbert",
                source_format="EPUB",
                start_ts=_ts(2026, 12, 28, 20, 0),
                end_ts=_ts(2026, 12, 28, 20, 45),
                duration_sec=2700,
                status="在读",
            )
        )

        self.cfg.set("calibre_library_dir", str(self.tmp_path))
        win = TrackerMainWindow(self.cfg, self.store, self.repo_dir, self.repo_dir / "assets" / "app_icon.png")
        wishlist = None
        for i in range(win.tabs.count()):
            w = win.tabs.widget(i)
            if isinstance(w, WishlistTabWidget):
                wishlist = w
                break
        self.assertIsNotNone(wishlist)

        def fake_add(dlg_self):
            dlg_self.title_edit.setText("百年孤独")
            dlg_self.author_edit.setText("马尔克斯")
            dlg_self.fmt_combo.setCurrentText("纸质书")
            dlg_self.tags_edit.setText("文学")
            dlg_self.notes_edit.setPlainText("计划下周读")
            return WantToReadDialog.DialogCode.Accepted

        with patch.object(WantToReadDialog, "exec", fake_add):
            wishlist.add_book()

        win.add_to_wishlist(
            WantToReadBook(
                id=None,
                book_path=str(book_file),
                title="沙丘",
                author="Frank Herbert",
                source_format="EPUB",
                added_ts=_ts(2026, 12, 29, 10, 0),
                tags="科幻",
            )
        )

        self.assertEqual(wishlist.table.rowCount(), 2)
        self.assertEqual(wishlist.count_lbl.text(), "共 2 本")

        rows_by_title = {
            wishlist.table.item(r, 1).text(): wishlist.table.item(r, 4).text()
            for r in range(wishlist.table.rowCount())
        }
        self.assertEqual(rows_by_title["百年孤独"], "待读")
        self.assertIn("已开读", rows_by_title["沙丘"])
        self.assertIn("45分钟", rows_by_title["沙丘"])

        wishlist.search_edit.setText("百年")
        self.assertEqual(wishlist.table.rowCount(), 1)
        wishlist.search_edit.setText("")

        dune_row = next(r for r in range(wishlist.table.rowCount()) if wishlist.table.item(r, 1).text() == "沙丘")
        wishlist.table.selectRow(dune_row)
        with patch.object(win, "start_viewer_worker") as mock_start:
            wishlist.start_reading_selected()
            mock_start.assert_called_once()
            self.assertEqual(mock_start.call_args.kwargs["title"], "沙丘")

        def fake_manual(dlg_self):
            self.assertEqual(dlg_self.title_edit.text(), "沙丘")
            dlg_self.dur_spin.setValue(30)
            return SessionEditDialog.DialogCode.Accepted

        with patch.object(SessionEditDialog, "exec", fake_manual):
            wishlist.record_manual_for_selected()
        self.assertEqual(len(self.store.list_sessions()), 2)

        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            wishlist.delete_selected()
        self.assertEqual(wishlist.table.rowCount(), 1)
        self.assertEqual(len(self.store.list_sessions()), 2)
        win.close()

    def test_library_browser_add_to_wishlist_button(self) -> None:
        book_file = self.tmp_path / "lib_book.epub"
        book_file.write_text("epub", encoding="utf-8")
        fake_item = LibraryBookItem(
            book_id=42,
            title="书库想读测试书",
            author="测试作者",
            tags="历史, 传记",
            rel_path="author/book",
            formats=[("EPUB", book_file)],
            library_dir=str(self.tmp_path),
        )

        self.cfg.set("calibre_library_dir", str(self.tmp_path))
        win = TrackerMainWindow(self.cfg, self.store, self.repo_dir, self.repo_dir / "assets" / "app_icon.png")

        def fake_edit_before_add(edit_dlg):
            self.assertEqual(edit_dlg.title_edit.text(), "书库想读测试书")
            self.assertTrue(edit_dlg.title_edit.isEnabled())
            self.assertTrue(edit_dlg.notes_edit.isEnabled())
            edit_dlg.title_edit.setText("书库想读测试书（修订版）")
            edit_dlg.notes_edit.setPlainText("优先安排阅读")
            return WantToReadDialog.DialogCode.Accepted

        with patch(
            "ui.dialogs.list_library_books_with_diagnostics",
            return_value=([fake_item], "ok", "已加载 1 本书"),
        ), patch.object(WantToReadDialog, "exec", fake_edit_before_add):
            dlg = LibraryBrowserDialog(self.cfg, on_add_wishlist=win.add_to_wishlist, parent=win)
            self.assertFalse(dlg.btn_wishlist.isEnabled())
            dlg.table.selectRow(0)
            self.assertTrue(dlg.btn_wishlist.isEnabled())
            dlg.btn_wishlist.click()
            self.assertIn("已加入想读清单：《书库想读测试书（修订版）》", dlg.diag_label.text())
            dlg.close()

        items = self.store.list_want_to_read()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].title, "书库想读测试书（修订版）")
        self.assertEqual(items[0].notes, "优先安排阅读")
        self.assertEqual(items[0].calibre_book_id, "42")
        self.assertEqual(items[0].book_path, str(book_file))
        win.close()

    def test_add_manual_record_dialog_can_add_editable_wishlist_book(self) -> None:
        win = TrackerMainWindow(self.cfg, self.store, self.repo_dir, self.repo_dir / "assets" / "app_icon.png")

        def choose_status_wishlist(dlg_self):
            dlg_self.title_edit.setText("置身事内")
            dlg_self.author_edit.setText("兰小欢")
            dlg_self.fmt_combo.setCurrentText("纸质书")
            dlg_self.tags_edit.setText("经济")
            dlg_self.notes_edit.setPlainText("从补录窗口直接登记想读")
            dlg_self.status_combo.setCurrentText("想读")
            self.assertFalse(dlg_self.start_edit.isEnabled())
            self.assertFalse(dlg_self.dur_spin.isEnabled())
            self.assertTrue(dlg_self.title_edit.isEnabled())
            self.assertTrue(dlg_self.notes_edit.isEnabled())
            self.assertEqual(dlg_self.ok_btn.text(), "保存到想读清单")
            dlg_self._on_ok()
            return SessionEditDialog.DialogCode.Accepted

        with patch.object(SessionEditDialog, "exec", choose_status_wishlist):
            win.add_manual_record()

        self.assertEqual(self.store.list_sessions(), [])
        items = self.store.list_want_to_read()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].title, "置身事内")
        self.assertEqual(items[0].notes, "从补录窗口直接登记想读")

        def click_wishlist_button(dlg_self):
            dlg_self.title_edit.setText("深入理解计算机系统")
            dlg_self.author_edit.setText("Bryant")
            dlg_self.notes_edit.setPlainText("按钮直存想读")
            self.assertFalse(dlg_self.btn_save_wishlist.isHidden())
            dlg_self._on_save_wishlist()
            return SessionEditDialog.DialogCode.Accepted

        with patch.object(SessionEditDialog, "exec", click_wishlist_button):
            win.add_manual_record()

        self.assertEqual(self.store.list_sessions(), [])
        titles = {b.title for b in self.store.list_want_to_read()}
        self.assertEqual(titles, {"置身事内", "深入理解计算机系统"})

        existing = SessionRecord(
            id=99,
            book_path="",
            title="已有记录",
            author="作者",
            source_format="EPUB",
            start_ts=_ts(2026, 12, 29, 9, 0),
            end_ts=_ts(2026, 12, 29, 9, 30),
            duration_sec=1800,
            status="在读",
        )
        edit_existing_dlg = SessionEditDialog(rec=existing, parent=win)
        self.assertTrue(edit_existing_dlg.btn_save_wishlist.isHidden())
        edit_existing_dlg.status_combo.setCurrentText("想读")
        self.assertTrue(edit_existing_dlg.start_edit.isEnabled())
        self.assertTrue(edit_existing_dlg.dur_spin.isEnabled())
        edit_existing_dlg.close()
        win.close()


if __name__ == "__main__":
    unittest.main()
