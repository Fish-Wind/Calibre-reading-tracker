from __future__ import annotations

import os
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QDate
from PyQt6.QtWidgets import QApplication, QMessageBox

from core.config import ConfigStore
from core.models import (
    STATUS_OPTIONS,
    DailyBookSummary,
    SessionRecord,
    aggregate_daily_book_sessions,
    book_day_key,
    format_duration,
)
from core.store import ReadingStore
from features.ledger_tab import DailyBookSessionsDialog, LedgerTabWidget
from features.ranking_tab import RankingTabWidget
from ui.dialogs import SessionEditDialog
from ui.main_window import TrackerMainWindow


def _ts(year: int, month: int, day: int, hour: int, minute: int = 0) -> int:
    return int(datetime(year, month, day, hour, minute, 0).timestamp())


class FakeContext:
    def __init__(self, store: ReadingStore, cfg: ConfigStore | None = None):
        self.store = store
        self.cfg = cfg
        self.refresh_hooks = []
        self.refresh_calls = 0
        self.opened_books = []

    def refresh_all(self) -> None:
        self.refresh_calls += 1
        for fn in list(self.refresh_hooks):
            fn()

    def start_viewer_worker(self, book_path: Path, title: str = "", author: str = "", status: str = "在读") -> None:
        self.opened_books.append((book_path, title, author, status))


class TestDailyBookAggregation(unittest.TestCase):
    def test_empty_and_single_record(self) -> None:
        self.assertEqual(aggregate_daily_book_sessions([]), [])

        rec = SessionRecord(
            id=1,
            book_path="",
            title="三体",
            author="刘慈欣",
            source_format="EPUB",
            start_ts=_ts(2026, 3, 1, 9, 0),
            end_ts=_ts(2026, 3, 1, 9, 30),
            duration_sec=1800,
            status="在读",
            tags="科幻",
            notes="开篇",
        )
        summaries = aggregate_daily_book_sessions([rec])
        self.assertEqual(len(summaries), 1)
        s = summaries[0]
        self.assertIsInstance(s, DailyBookSummary)
        self.assertEqual(s.date_str, "2026-03-01")
        self.assertEqual(s.title, "三体")
        self.assertEqual(s.author, "刘慈欣")
        self.assertEqual(s.source_format, "EPUB")
        self.assertEqual(s.total_duration_sec, 1800)
        self.assertEqual(s.status, "在读")
        self.assertEqual(s.tags, "科幻")
        self.assertEqual(s.notes, "开篇")
        self.assertEqual(s.session_count, 1)
        self.assertEqual(s.first_start_ts, rec.start_ts)
        self.assertEqual(s.last_start_ts, rec.start_ts)
        self.assertEqual(s.last_end_ts, rec.end_ts)

    def test_multi_session_merge_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            existing_book = Path(tmp) / "dune_real.epub"
            existing_book.write_text("epub", encoding="utf-8")
            missing_book = Path(tmp) / "dune_missing.epub"

            r1 = SessionRecord(
                id=10,
                book_path=str(existing_book),
                title="  dune  ",
                author="Frank Herbert",
                source_format="EPUB",
                start_ts=_ts(2026, 3, 2, 8, 0),
                end_ts=_ts(2026, 3, 2, 8, 25),
                duration_sec=1500,
                status="在读",
                tags="Sci-Fi, 经典；沙漠",
                notes="第一章",
            )
            r2 = SessionRecord(
                id=11,
                book_path="",
                title="Dune",
                author="",
                source_format="EPUB",
                start_ts=_ts(2026, 3, 2, 12, 0),
                end_ts=_ts(2026, 3, 2, 12, 40),
                duration_sec=2400,
                status="在读",
                tags="sci-fi，政治; 经典",
                notes="  第一章  ",
            )
            r3 = SessionRecord(
                id=12,
                book_path=str(missing_book),
                title="DUNE ",
                author="  ",
                source_format="纸质书",
                start_ts=_ts(2026, 3, 2, 21, 0),
                end_ts=_ts(2026, 3, 2, 21, 50),
                duration_sec=3000,
                status="读完",
                tags="史诗",
                notes="读完收尾",
            )

            summaries = aggregate_daily_book_sessions([r2, r3, r1])
            self.assertEqual(len(summaries), 1)
            s = summaries[0]
            self.assertEqual(s.date_str, "2026-03-02")
            self.assertEqual(s.title, "DUNE")
            self.assertEqual(s.author, "Frank Herbert")
            self.assertEqual(s.source_format, "EPUB / 纸质书")
            self.assertEqual(s.total_duration_sec, 6900)
            self.assertEqual(s.status, "读完")
            self.assertEqual(s.tags, "Sci-Fi, 经典, 沙漠, 政治, 史诗")
            self.assertEqual(s.notes, "第一章 | 读完收尾")
            self.assertEqual(s.book_path, str(existing_book))
            self.assertEqual(s.session_count, 3)
            self.assertEqual([r.id for r in s.sessions], [12, 11, 10])
            self.assertEqual(s.first_start_ts, r1.start_ts)
            self.assertEqual(s.last_start_ts, r3.start_ts)
            self.assertEqual(s.last_end_ts, r3.end_ts)

    def test_book_path_falls_back_to_latest_non_empty_when_none_exist(self) -> None:
        r1 = SessionRecord(
            id=1,
            book_path="/nonexistent/old.epub",
            title="Test",
            author="A",
            source_format="EPUB",
            start_ts=_ts(2026, 3, 3, 10, 0),
            end_ts=_ts(2026, 3, 3, 10, 30),
            duration_sec=1800,
        )
        r2 = SessionRecord(
            id=2,
            book_path="/nonexistent/new.epub",
            title="Test",
            author="B",
            source_format="PDF",
            start_ts=_ts(2026, 3, 3, 10, 0),
            end_ts=_ts(2026, 3, 3, 10, 45),
            duration_sec=2700,
            status="读完",
        )
        summaries = aggregate_daily_book_sessions([r1, r2])
        self.assertEqual(len(summaries), 1)
        s = summaries[0]
        self.assertEqual(s.book_path, "/nonexistent/new.epub")
        self.assertEqual(s.author, "B")
        self.assertEqual(s.status, "读完")
        self.assertEqual(s.source_format, "EPUB / PDF")

    def test_multi_day_multi_book_blank_title_and_ordering(self) -> None:
        records = [
            SessionRecord(
                id=1,
                book_path="",
                title="Book A",
                author="",
                source_format="EPUB",
                start_ts=_ts(2026, 3, 1, 9, 0),
                end_ts=_ts(2026, 3, 1, 9, 20),
                duration_sec=1200,
            ),
            SessionRecord(
                id=2,
                book_path="",
                title="Book A",
                author="",
                source_format="EPUB",
                start_ts=_ts(2026, 3, 2, 10, 0),
                end_ts=_ts(2026, 3, 2, 10, 20),
                duration_sec=1200,
            ),
            SessionRecord(
                id=3,
                book_path="",
                title="Book B",
                author="",
                source_format="PDF",
                start_ts=_ts(2026, 3, 2, 18, 0),
                end_ts=_ts(2026, 3, 2, 18, 30),
                duration_sec=1800,
            ),
            SessionRecord(
                id=4,
                book_path="",
                title="   ",
                author="",
                source_format="手动补录",
                start_ts=_ts(2026, 3, 1, 20, 0),
                end_ts=_ts(2026, 3, 1, 20, 15),
                duration_sec=900,
            ),
        ]
        summaries = aggregate_daily_book_sessions(records)
        self.assertEqual(len(summaries), 4)
        self.assertEqual(sum(s.session_count for s in summaries), len(records))
        self.assertEqual(sum(s.total_duration_sec for s in summaries), sum(r.duration_sec for r in records))
        self.assertEqual(
            [(s.date_str, s.title) for s in summaries],
            [
                ("2026-03-02", "Book B"),
                ("2026-03-02", "Book A"),
                ("2026-03-01", ""),
                ("2026-03-01", "Book A"),
            ],
        )
        self.assertEqual(book_day_key(records[3]), ("2026-03-01", ""))


class TestStoreBatchDelete(unittest.TestCase):
    def test_delete_sessions_transactional_and_consistent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ReadingStore(Path(tmp) / "reading_tracker.sqlite")
            id1 = store.save_session(
                SessionRecord(
                    id=None,
                    book_path="",
                    title="三体",
                    author="刘慈欣",
                    source_format="EPUB",
                    start_ts=_ts(2026, 3, 1, 9, 0),
                    end_ts=_ts(2026, 3, 1, 9, 30),
                    duration_sec=1800,
                    status="在读",
                )
            )
            id2 = store.save_session(
                SessionRecord(
                    id=None,
                    book_path="",
                    title="三体",
                    author="刘慈欣",
                    source_format="EPUB",
                    start_ts=_ts(2026, 3, 1, 20, 0),
                    end_ts=_ts(2026, 3, 1, 20, 45),
                    duration_sec=2700,
                    status="在读",
                )
            )
            id3 = store.save_session(
                SessionRecord(
                    id=None,
                    book_path="",
                    title="人类简史",
                    author="赫拉利",
                    source_format="PDF",
                    start_ts=_ts(2026, 3, 2, 10, 0),
                    end_ts=_ts(2026, 3, 2, 11, 0),
                    duration_sec=3600,
                    status="读完",
                )
            )

            self.assertEqual(store.delete_sessions([]), 0)
            self.assertEqual(store.delete_sessions([None, "bad"]), 0)

            deleted = store.delete_sessions([id1, id2, id1, 99999])
            self.assertEqual(deleted, 2)

            remaining = store.list_sessions()
            self.assertEqual([r.id for r in remaining], [id3])
            self.assertEqual(store.daily_totals(), {"2026-03-02": 3600})
            stats = store.summary_stats(reference_date=date(2026, 3, 2))
            self.assertEqual(stats["total_sec"], 3600)
            self.assertEqual(stats["session_count"], 1)
            self.assertEqual(stats["book_count"], 1)
            self.assertEqual(stats["completed_count"], 1)
            rankings = store.get_book_rankings("全部")
            self.assertEqual(len(rankings), 1)
            self.assertEqual(rankings[0]["title"], "人类简史")
            self.assertEqual(rankings[0]["total_sec"], 3600)


class TestLedgerTabMergeUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmpdir.name)
        self.cfg = ConfigStore(self.tmp_path)
        self.store = ReadingStore(self.tmp_path / "reading_tracker.sqlite")
        self.ctx = FakeContext(self.store, self.cfg)
        self.book_file = self.tmp_path / "three_body.epub"
        self.book_file.write_text("demo", encoding="utf-8")

        self.id_a1 = self.store.save_session(
            SessionRecord(
                id=None,
                book_path=str(self.book_file),
                title="三体",
                author="刘慈欣",
                source_format="EPUB",
                start_ts=_ts(2026, 3, 1, 9, 0),
                end_ts=_ts(2026, 3, 1, 9, 30),
                duration_sec=1800,
                status="在读",
                tags="科幻",
                notes="上午读完第一章",
            )
        )
        self.id_a2 = self.store.save_session(
            SessionRecord(
                id=None,
                book_path=str(self.book_file),
                title="三体",
                author="刘慈欣",
                source_format="纸质书",
                start_ts=_ts(2026, 3, 1, 21, 0),
                end_ts=_ts(2026, 3, 1, 21, 45),
                duration_sec=2700,
                status="在读",
                tags="科幻, 物理",
                notes="晚上读完第二章",
            )
        )
        self.id_b1 = self.store.save_session(
            SessionRecord(
                id=None,
                book_path="",
                title="人类简史",
                author="赫拉利",
                source_format="PDF",
                start_ts=_ts(2026, 3, 1, 14, 0),
                end_ts=_ts(2026, 3, 1, 15, 0),
                duration_sec=3600,
                status="读完",
                tags="历史",
                notes="精彩",
            )
        )
        self.id_a3 = self.store.save_session(
            SessionRecord(
                id=None,
                book_path=str(self.book_file),
                title="三体",
                author="刘慈欣",
                source_format="EPUB",
                start_ts=_ts(2026, 3, 2, 10, 0),
                end_ts=_ts(2026, 3, 2, 10, 20),
                duration_sec=1200,
                status="在读",
                tags="科幻",
                notes="第二天继续",
            )
        )

        self.widget = LedgerTabWidget(self.ctx)
        self.ctx.refresh_hooks.append(self.widget.refresh)
        self.widget.refresh()

    def tearDown(self) -> None:
        self.widget.close()
        self._tmpdir.cleanup()

    def _headers(self) -> list[str]:
        return [
            self.widget.table.horizontalHeaderItem(i).text()
            for i in range(self.widget.table.columnCount())
        ]

    def test_toggle_merge_mode_and_persist_config(self) -> None:
        self.assertTrue(self.widget.is_merged_mode)
        self.assertEqual(self._headers(), LedgerTabWidget.MERGED_COLUMNS)
        self.assertEqual(self.widget.table.rowCount(), 3)
        self.assertEqual(self.widget.scope_lbl.text(), "全部日期（3项 / 共4条）")

        self.assertEqual(self.widget.table.item(1, 1).text(), "三体")
        self.assertEqual(self.widget.table.item(1, 4).text(), "2 次")
        self.assertEqual(self.widget.table.item(1, 5).text(), format_duration(4500))
        self.assertIn("共 2 次阅读", self.widget.table.item(1, 1).toolTip())
        self.assertIn("09:00 - 09:30", self.widget.table.item(1, 1).toolTip())
        self.assertIn("21:00 - 21:45", self.widget.table.item(1, 1).toolTip())

        self.widget.merge_checkbox.setChecked(False)
        self.assertFalse(self.widget.is_merged_mode)
        self.assertEqual(self._headers(), LedgerTabWidget.COLUMNS)
        self.assertEqual(self.widget.table.rowCount(), 4)
        self.assertEqual(self.widget.scope_lbl.text(), "全部日期（4条）")

        reloaded_cfg = ConfigStore(self.tmp_path)
        self.assertFalse(reloaded_cfg.get("ledger_merge_by_book_day"))
        widget2 = LedgerTabWidget(FakeContext(self.store, reloaded_cfg))
        self.assertFalse(widget2.is_merged_mode)
        widget2.close()

    def test_duration_and_count_consistency_across_all_filters(self) -> None:
        def assert_consistent() -> None:
            raw = self.store.list_sessions(
                date_filter=self.widget.active_date_filter,
                status_filter=self.widget.status_filter.currentText(),
                keyword=self.widget.search_edit.text(),
            )
            self.assertEqual(len(self.widget.current_records), len(raw))
            self.assertEqual(sum(s.total_duration_sec for s in self.widget.current_summaries), sum(r.duration_sec for r in raw))
            self.assertEqual(sum(s.session_count for s in self.widget.current_summaries), len(raw))

        assert_consistent()
        self.assertEqual(
            sum(s.total_duration_sec for s in self.widget.current_summaries),
            sum(self.store.daily_totals().values()),
        )
        self.assertEqual(
            sum(s.total_duration_sec for s in self.widget.current_summaries),
            self.store.summary_stats(reference_date=date(2026, 3, 2))["total_sec"],
        )

        self.widget._on_date_clicked(QDate(2026, 3, 1))
        self.assertEqual(self.widget.table.rowCount(), 2)
        self.assertEqual(self.widget.scope_lbl.text(), "2026-03-01（2项 / 共3条）")
        assert_consistent()

        self.widget.status_filter.setCurrentText("在读")
        self.assertEqual(self.widget.table.rowCount(), 1)
        assert_consistent()

        self.widget.status_filter.setCurrentText("读完")
        self.assertEqual(self.widget.table.rowCount(), 1)
        assert_consistent()

        self.widget._clear_date()
        self.widget.status_filter.setCurrentText("全部状态")
        self.widget.search_edit.setText("物理")
        self.assertEqual(self.widget.table.rowCount(), 1)
        self.assertEqual(self.widget.current_summaries[0].session_count, 1)
        assert_consistent()

    def test_merged_single_session_edit_and_delete(self) -> None:
        self.widget.table.selectRow(0)
        self.assertEqual(self.widget.current_summaries[0].session_count, 1)

        def fake_exec(dlg_self):
            dlg_self.notes_edit.setPlainText("已修改单条备注")
            return SessionEditDialog.DialogCode.Accepted

        with patch.object(SessionEditDialog, "exec", fake_exec):
            self.widget.edit_selected()

        updated = [r for r in self.store.list_sessions() if r.id == self.id_a3][0]
        self.assertEqual(updated.notes, "已修改单条备注")
        self.assertEqual(self.widget.table.item(0, 8).text(), "已修改单条备注")

        self.widget.table.selectRow(0)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            self.widget.delete_selected()

        remaining_ids = {r.id for r in self.store.list_sessions()}
        self.assertNotIn(self.id_a3, remaining_ids)
        self.assertEqual(self.widget.table.rowCount(), 2)

    def test_merged_multi_session_dialog_edit_delete_and_autoclose(self) -> None:
        summary = self.widget.current_summaries[1]
        self.assertEqual(summary.session_count, 2)

        with patch.object(DailyBookSessionsDialog, "exec", return_value=DailyBookSessionsDialog.DialogCode.Accepted) as mock_exec:
            self.widget.table.selectRow(1)
            self.widget.edit_selected()
            mock_exec.assert_called_once()

        dlg = DailyBookSessionsDialog(
            ctx=self.ctx,
            summary=summary,
            status_filter=self.widget.status_filter.currentText(),
            keyword=self.widget.search_edit.text(),
            parent=self.widget,
        )
        self.assertEqual(dlg.table.rowCount(), 2)
        self.assertIn("共 2 次", dlg.header_lbl.text())

        dlg.table.selectRow(0)

        def fake_edit(edit_dlg):
            edit_dlg.dur_spin.setValue(60)
            edit_dlg.notes_edit.setPlainText("更新晚间记录")
            return SessionEditDialog.DialogCode.Accepted

        with patch.object(SessionEditDialog, "exec", fake_edit):
            dlg.edit_selected()

        self.assertEqual(dlg.table.rowCount(), 2)
        self.assertIn(format_duration(1800 + 3600), dlg.header_lbl.text())

        dlg.table.selectRow(0)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            dlg.delete_selected()
        self.assertEqual(dlg.table.rowCount(), 1)
        self.assertEqual(dlg.result(), 0)

        dlg.table.selectRow(0)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            dlg.delete_selected()
        self.assertEqual(dlg.table.rowCount(), 0)
        self.assertEqual(dlg.result(), DailyBookSessionsDialog.DialogCode.Accepted)

        remaining_ids = {r.id for r in self.store.list_sessions()}
        self.assertEqual(remaining_ids, {self.id_b1, self.id_a3})
        self.assertEqual(self.widget.table.rowCount(), 2)
        dlg.close()

    def test_dialog_respects_active_filter_after_edit(self) -> None:
        self.widget.status_filter.setCurrentText("在读")
        summary = self.widget.current_summaries[1]
        dlg = DailyBookSessionsDialog(
            ctx=self.ctx,
            summary=summary,
            status_filter="在读",
            keyword="",
            parent=self.widget,
        )
        self.assertEqual(dlg.table.rowCount(), 2)

        def mark_completed(edit_dlg):
            edit_dlg.status_combo.setCurrentText("读完")
            return SessionEditDialog.DialogCode.Accepted

        dlg.table.selectRow(0)
        with patch.object(SessionEditDialog, "exec", mark_completed):
            dlg.edit_selected()

        self.assertEqual(dlg.table.rowCount(), 1)
        dlg.close()

    def test_merged_multi_session_delete_choices(self) -> None:
        self.widget.table.selectRow(1)

        def exec_cancel(box_self):
            self.assertEqual(box_self.defaultButton().text(), "取消")
            box_self._clicked_override = box_self.defaultButton()
            return 0

        with patch.object(QMessageBox, "exec", exec_cancel), patch.object(
            QMessageBox, "clickedButton", lambda b: b._clicked_override
        ):
            self.widget.delete_selected()
        self.assertEqual(len(self.store.list_sessions()), 4)

        def exec_manage(box_self):
            for btn in box_self.buttons():
                if btn.text() == "管理单条明细":
                    box_self._clicked_override = btn
                    break
            return 0

        with patch.object(QMessageBox, "exec", exec_manage), patch.object(
            QMessageBox, "clickedButton", lambda b: b._clicked_override
        ), patch.object(DailyBookSessionsDialog, "exec", return_value=0) as mock_dlg:
            self.widget.delete_selected()
            mock_dlg.assert_called_once()
        self.assertEqual(len(self.store.list_sessions()), 4)

        def exec_delete_all(box_self):
            for btn in box_self.buttons():
                if "删除当日全部 2 条" in btn.text():
                    box_self._clicked_override = btn
                    break
            return 0

        with patch.object(QMessageBox, "exec", exec_delete_all), patch.object(
            QMessageBox, "clickedButton", lambda b: b._clicked_override
        ):
            self.widget.delete_selected()

        remaining_ids = {r.id for r in self.store.list_sessions()}
        self.assertEqual(remaining_ids, {self.id_b1, self.id_a3})
        self.assertEqual(self.widget.table.rowCount(), 2)

    def test_context_menu_actions_merged_and_raw(self) -> None:
        self.widget.table.selectRow(1)
        menu = self.widget._build_context_menu()
        self.assertIsNotNone(menu)
        texts = [a.text() for a in menu.actions()]
        self.assertIn("查看 / 编辑当日明细（2 条）", texts)
        self.assertIn("标为【读完】", texts)
        self.assertIn("用 Calibre 阅读器再次打开并计时", texts)
        self.assertIn("删除当日记录（2 条）...", texts)

        self.widget.table.selectRow(2)
        menu_single = self.widget._build_context_menu()
        self.assertIsNotNone(menu_single)
        texts_single = [a.text() for a in menu_single.actions()]
        self.assertEqual(texts_single, ["编辑记录", "标为【读完】", "删除记录"])

        self.widget.merge_checkbox.setChecked(False)
        self.widget.table.selectRow(0)
        menu_raw = self.widget._build_context_menu()
        self.assertIsNotNone(menu_raw)
        self.assertIn("编辑记录", [a.text() for a in menu_raw.actions()])
        self.assertIn("删除记录", [a.text() for a in menu_raw.actions()])


class TestStatusSimplificationAndArchiveRefresh(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_removed_shelved_and_finished_duplicate_statuses(self) -> None:
        self.assertEqual(STATUS_OPTIONS, ["在读", "读完", "想读"])
        self.assertNotIn("搁置", STATUS_OPTIONS)
        self.assertNotIn("完结", STATUS_OPTIONS)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg = ConfigStore(tmp_path)
            store = ReadingStore(cfg.db_path())
            repo_dir = Path(__file__).resolve().parent.parent
            win = TrackerMainWindow(cfg, store, repo_dir, repo_dir / "assets" / "app_icon.png")

            ledger = None
            ranking = None
            for i in range(win.tabs.count()):
                w = win.tabs.widget(i)
                if isinstance(w, LedgerTabWidget):
                    ledger = w
                elif isinstance(w, RankingTabWidget):
                    ranking = w
            self.assertIsNotNone(ledger)
            self.assertIsNotNone(ranking)

            ledger_filters = [ledger.status_filter.itemText(i) for i in range(ledger.status_filter.count())]
            self.assertEqual(ledger_filters, ["全部状态", "在读", "读完", "想读"])

            ranking_filters = [ranking.filter_combo.itemText(i) for i in range(ranking.filter_combo.count())]
            self.assertEqual(ranking_filters, ["全部", "已读完", "未读完"])

            ranking_buttons = [btn.text() for btn in ranking.findChildren(type(win.btn_refresh_archive))]
            self.assertEqual(ranking_buttons, ["标为【读完】", "标为【在读】"])

            legacy_rec = SessionRecord(
                id=1,
                book_path="",
                title="旧记录",
                author="作者",
                source_format="EPUB",
                start_ts=_ts(2026, 3, 1, 9, 0),
                end_ts=_ts(2026, 3, 1, 9, 30),
                duration_sec=1800,
                status="完结",
            )
            dlg = SessionEditDialog(rec=legacy_rec, parent=win)
            dlg_statuses = [dlg.status_combo.itemText(i) for i in range(dlg.status_combo.count())]
            self.assertEqual(dlg_statuses, ["在读", "读完", "想读"])
            self.assertEqual(dlg.status_combo.currentText(), "读完")
            dlg.close()
            win.close()

    def test_archive_refresh_reloads_external_db_and_config_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg = ConfigStore(tmp_path)
            store = ReadingStore(cfg.db_path())
            repo_dir = Path(__file__).resolve().parent.parent
            win = TrackerMainWindow(cfg, store, repo_dir, repo_dir / "assets" / "app_icon.png")

            ledger = None
            ranking = None
            for i in range(win.tabs.count()):
                w = win.tabs.widget(i)
                if isinstance(w, LedgerTabWidget):
                    ledger = w
                elif isinstance(w, RankingTabWidget):
                    ranking = w
            self.assertIsNotNone(ledger)
            self.assertIsNotNone(ranking)
            self.assertEqual(win.btn_refresh_archive.text(), "刷新存档")
            self.assertEqual(ledger.table.rowCount(), 0)

            external_store = ReadingStore(cfg.db_path())
            external_store.save_session(
                SessionRecord(
                    id=None,
                    book_path="",
                    title="外部同步书籍",
                    author="作者甲",
                    source_format="EPUB",
                    start_ts=_ts(2026, 12, 29, 10, 0),
                    end_ts=_ts(2026, 12, 29, 10, 40),
                    duration_sec=2400,
                    status="读完",
                )
            )
            win.btn_refresh_archive.click()

            self.assertEqual(ledger.table.rowCount(), 1)
            self.assertEqual(ranking.table.rowCount(), 1)
            self.assertIn("已刷新存档", win.statusBar().currentMessage())
            self.assertIn("1 条记录", win.statusBar().currentMessage())

            alt_dir = tmp_path / "alt_archive"
            alt_dir.mkdir()
            alt_store = ReadingStore(alt_dir / "reading_tracker.sqlite")
            alt_store.save_session(
                SessionRecord(
                    id=None,
                    book_path="",
                    title="切换目录后的书",
                    author="作者乙",
                    source_format="PDF",
                    start_ts=_ts(2026, 12, 29, 11, 0),
                    end_ts=_ts(2026, 12, 29, 11, 30),
                    duration_sec=1800,
                    status="在读",
                )
            )
            external_cfg = ConfigStore(tmp_path)
            external_cfg.set("data_dir", str(alt_dir))
            external_cfg.save()

            win.refresh_archive()
            self.assertEqual(win.store.db_path, alt_store.db_path)
            self.assertEqual(ledger.table.rowCount(), 1)
            self.assertEqual(ledger.table.item(0, 1).text(), "切换目录后的书")
            win.close()


if __name__ == "__main__":
    unittest.main()
