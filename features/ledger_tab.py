"""
features/ledger_tab.py — 可插拔玩法 1：日历热力图与可编辑阅读账本。
删除此文件（或改为 _ledger_tab.py）即可卸载本标签页，不影响其他模块。
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import List, Optional

from PyQt6.QtCore import QDate, Qt
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.models import (
    STATUS_OPTIONS,
    DailyBookSummary,
    SessionRecord,
    aggregate_daily_book_sessions,
    book_day_key,
    format_duration,
)
from ui.calendar_widget import HeatmapCalendarWidget
from ui.dialogs import SessionEditDialog


def _format_time_range(rec: SessionRecord) -> str:
    start_str = datetime.fromtimestamp(int(rec.start_ts)).strftime("%H:%M") if rec.start_ts else "--:--"
    end_ts = rec.end_ts or (rec.start_ts + rec.duration_sec if rec.start_ts else 0)
    end_str = datetime.fromtimestamp(int(end_ts)).strftime("%H:%M") if end_ts else "--:--"
    return f"{start_str} - {end_str}"


def _build_summary_tooltip(summary: DailyBookSummary) -> str:
    ordered = sorted(summary.sessions, key=lambda r: (r.start_ts, r.id or 0))
    if summary.session_count <= 1 and ordered:
        rec = ordered[0]
        fmt_suffix = f" [{rec.source_format}]" if rec.source_format else ""
        return f"{summary.date_str} {_format_time_range(rec)} · {format_duration(rec.duration_sec)}{fmt_suffix}"

    lines = [
        f"《{summary.title}》 {summary.date_str} 共 {summary.session_count} 次阅读（合计 {format_duration(summary.total_duration_sec)}）"
    ]
    for rec in ordered:
        fmt_suffix = f" [{rec.source_format}]" if rec.source_format else ""
        lines.append(f"• {_format_time_range(rec)}  {format_duration(rec.duration_sec)}{fmt_suffix}")
    return "\n".join(lines)


class DailyBookSessionsDialog(QDialog):
    COLUMNS = ["时间段", "来源/格式", "时长", "状态", "标签", "备注"]

    def __init__(
        self,
        ctx,
        summary: DailyBookSummary,
        status_filter: Optional[str] = None,
        keyword: str = "",
        calibre_library_dir: str = "",
        parent=None,
    ):
        super().__init__(parent)
        self.ctx = ctx
        self.date_str = summary.date_str
        self.book_key = (summary.title or "").strip().lower()
        self.display_title = summary.title
        self.status_filter = status_filter
        self.keyword = keyword
        self.calibre_library_dir = calibre_library_dir
        self.sessions: List[SessionRecord] = []

        self.setMinimumWidth(720)
        self.resize(780, 420)
        self._build_ui()
        self._reload_sessions(auto_close=False)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        self.header_lbl = QLabel("")
        self.header_lbl.setWordWrap(True)
        self.header_lbl.setStyleSheet("font-weight: bold; color: #1F2937;")
        layout.addWidget(self.header_lbl)

        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.doubleClicked.connect(self.edit_selected)

        hdr = self.table.horizontalHeader()
        for idx in (0, 1, 2, 3, 4):
            hdr.setSectionResizeMode(idx, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table, 1)

        btn_row = QHBoxLayout()
        self.btn_edit = QPushButton("编辑选中明细")
        self.btn_edit.clicked.connect(self.edit_selected)
        self.btn_del = QPushButton("删除选中明细")
        self.btn_del.clicked.connect(self.delete_selected)
        self.btn_close = QPushButton("关闭")
        self.btn_close.clicked.connect(self.accept)

        btn_row.addWidget(self.btn_edit)
        btn_row.addWidget(self.btn_del)
        btn_row.addStretch()
        btn_row.addWidget(self.btn_close)
        layout.addLayout(btn_row)

    def _reload_sessions(self, auto_close: bool = True) -> None:
        recs = self.ctx.store.list_sessions(
            date_filter=self.date_str,
            status_filter=self.status_filter,
            keyword=self.keyword,
        )
        matched = [r for r in recs if book_day_key(r) == (self.date_str, self.book_key)]
        self.sessions = matched

        if not matched:
            self.table.setRowCount(0)
            self.header_lbl.setText(f"《{self.display_title}》 · {self.date_str} · 共 0 次")
            if auto_close:
                self.accept()
            return

        self.display_title = matched[0].title
        total_sec = sum(r.duration_sec for r in matched)
        self.setWindowTitle(f"当日阅读明细 - 《{self.display_title}》 ({self.date_str})")
        self.header_lbl.setText(
            f"《{self.display_title}》  |  日期：{self.date_str}  |  共 {len(matched)} 次  |  当日合计：{format_duration(total_sec)}"
        )

        self.table.setRowCount(len(matched))
        for row_idx, rec in enumerate(matched):
            vals = [
                _format_time_range(rec),
                rec.source_format,
                format_duration(rec.duration_sec),
                rec.status,
                rec.tags,
                rec.notes,
            ]
            for col_idx, val in enumerate(vals):
                item = QTableWidgetItem(val)
                if col_idx == 2:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row_idx, col_idx, item)
        self.table.selectRow(0)

    def _selected(self) -> Optional[SessionRecord]:
        row = self.table.currentRow()
        return self.sessions[row] if 0 <= row < len(self.sessions) else None

    def edit_selected(self) -> None:
        rec = self._selected()
        if not rec:
            QMessageBox.information(self, "提示", "请先选择一条明细记录。")
            return
        dlg = SessionEditDialog(rec=rec, calibre_library_dir=self.calibre_library_dir, parent=self)
        if dlg.exec() == SessionEditDialog.DialogCode.Accepted:
            self.ctx.store.update_session(dlg.build_record())
            self.ctx.refresh_all()
            self._reload_sessions(auto_close=True)

    def delete_selected(self) -> None:
        rec = self._selected()
        if not rec or rec.id is None:
            return
        if (
            QMessageBox.question(
                self,
                "确认删除",
                f"确定删除《{rec.title}》在 {_format_time_range(rec)} 的这条记录吗？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            == QMessageBox.StandardButton.Yes
        ):
            self.ctx.store.delete_session(rec.id)
            self.ctx.refresh_all()
            self._reload_sessions(auto_close=True)


class LedgerTabWidget(QWidget):
    COLUMNS = ["日期", "书名", "作者", "来源/格式", "时长", "状态", "标签", "备注"]
    MERGED_COLUMNS = ["日期", "书名", "作者", "来源/格式", "次数", "当日时长", "状态", "标签", "备注"]

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.active_date_filter: Optional[str] = None
        self.current_records: List[SessionRecord] = []
        self.current_summaries: List[DailyBookSummary] = []
        self._build_ui()

    @property
    def is_merged_mode(self) -> bool:
        return self.merge_checkbox.isChecked()

    def _calibre_library_dir(self) -> str:
        cfg = getattr(self.ctx, "cfg", None)
        if cfg is None:
            return ""
        if hasattr(cfg, "resolve_calibre_library_dir"):
            return str(cfg.resolve_calibre_library_dir() or "")
        return str(cfg.get("calibre_library_dir", "") or "")

    def _build_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 8, 4, 4)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        left = QWidget()
        l_lay = QVBoxLayout(left)
        l_lay.setContentsMargins(0, 0, 6, 0)
        l_lay.setSpacing(8)
        l_lay.addWidget(QLabel("阅读日历热力图（点击日期筛选记录）"))

        self.calendar = HeatmapCalendarWidget()
        self.calendar.clicked.connect(self._on_date_clicked)
        l_lay.addWidget(self.calendar)

        self.btn_clear = QPushButton("清除日期筛选（显示全部）")
        self.btn_clear.setEnabled(False)
        self.btn_clear.clicked.connect(self._clear_date)
        l_lay.addWidget(self.btn_clear)

        self.db_lbl = QLabel("")
        self.db_lbl.setWordWrap(True)
        self.db_lbl.setStyleSheet("color:#6B7280; font-size:11px;")
        l_lay.addWidget(self.db_lbl)
        l_lay.addStretch()

        right = QWidget()
        r_lay = QVBoxLayout(right)
        r_lay.setContentsMargins(6, 0, 0, 0)
        r_lay.setSpacing(8)

        f_row = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索书名 / 作者 / 标签 / 备注...")
        self.search_edit.textChanged.connect(self.refresh_table)

        self.status_filter = QComboBox()
        self.status_filter.addItems(["全部状态"] + STATUS_OPTIONS)
        self.status_filter.currentIndexChanged.connect(self.refresh_table)

        cfg = getattr(self.ctx, "cfg", None)
        initial_merged = bool(cfg.get("ledger_merge_by_book_day", True)) if cfg is not None else True
        self.merge_checkbox = QCheckBox("按书按日合并")
        self.merge_checkbox.setChecked(initial_merged)
        self.merge_checkbox.toggled.connect(self._on_merge_toggled)

        btn_edit = QPushButton("编辑选中")
        btn_edit.clicked.connect(self.edit_selected)
        btn_del = QPushButton("删除选中")
        btn_del.clicked.connect(self.delete_selected)

        self.scope_lbl = QLabel("全部日期")
        self.scope_lbl.setStyleSheet("color:#2D6A4F; font-weight:bold;")

        f_row.addWidget(self.search_edit, 1)
        f_row.addWidget(self.status_filter)
        f_row.addWidget(self.merge_checkbox)
        f_row.addWidget(btn_edit)
        f_row.addWidget(btn_del)
        f_row.addWidget(self.scope_lbl)
        r_lay.addLayout(f_row)

        self.table = QTableWidget(0, len(self.MERGED_COLUMNS if initial_merged else self.COLUMNS))
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.doubleClicked.connect(self.edit_selected)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_menu)
        self._configure_table_columns(initial_merged)
        r_lay.addWidget(self.table)

        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([350, 810])
        lay.addWidget(splitter)

    def _configure_table_columns(self, merged: bool) -> None:
        cols = self.MERGED_COLUMNS if merged else self.COLUMNS
        self.table.setColumnCount(len(cols))
        self.table.setHorizontalHeaderLabels(cols)
        hdr = self.table.horizontalHeader()
        if merged:
            for idx in (0, 2, 3, 4, 5, 6, 7):
                hdr.setSectionResizeMode(idx, QHeaderView.ResizeMode.ResizeToContents)
            hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
            hdr.setSectionResizeMode(8, QHeaderView.ResizeMode.Stretch)
        else:
            for idx in (0, 2, 3, 4, 5, 6):
                hdr.setSectionResizeMode(idx, QHeaderView.ResizeMode.ResizeToContents)
            hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
            hdr.setSectionResizeMode(7, QHeaderView.ResizeMode.Stretch)

    def _on_merge_toggled(self, checked: bool) -> None:
        cfg = getattr(self.ctx, "cfg", None)
        if cfg is not None:
            cfg.set("ledger_merge_by_book_day", bool(checked))
            cfg.save()
        self.refresh_table()

    def refresh(self) -> None:
        self.calendar.set_daily_totals(self.ctx.store.daily_totals())
        self.db_lbl.setText(f"独立隐私数据文件：\n{self.ctx.store.db_path}")
        self.refresh_table()

    def refresh_table(self) -> None:
        recs = self.ctx.store.list_sessions(
            date_filter=self.active_date_filter,
            status_filter=self.status_filter.currentText(),
            keyword=self.search_edit.text(),
        )
        self.current_records = recs

        if self.is_merged_mode:
            summaries = aggregate_daily_book_sessions(recs)
            self.current_summaries = summaries
            self._configure_table_columns(True)
            self.table.setRowCount(len(summaries))
            for row_idx, s in enumerate(summaries):
                vals = [
                    s.date_str,
                    s.title,
                    s.author,
                    s.source_format,
                    f"{s.session_count} 次",
                    format_duration(s.total_duration_sec),
                    s.status,
                    s.tags,
                    s.notes,
                ]
                tooltip = _build_summary_tooltip(s)
                for col_idx, val in enumerate(vals):
                    item = QTableWidgetItem(val)
                    item.setToolTip(tooltip)
                    if col_idx == 4:
                        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    elif col_idx == 5:
                        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    self.table.setItem(row_idx, col_idx, item)
            self.scope_lbl.setText(f"{self.active_date_filter or '全部日期'}（{len(summaries)}项 / 共{len(recs)}条）")
            return

        self.current_summaries = []
        self._configure_table_columns(False)
        self.table.setRowCount(len(recs))
        for row_idx, r in enumerate(recs):
            vals = [r.date_str, r.title, r.author, r.source_format, format_duration(r.duration_sec), r.status, r.tags, r.notes]
            for col_idx, val in enumerate(vals):
                item = QTableWidgetItem(val)
                if col_idx == 4:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row_idx, col_idx, item)
        self.scope_lbl.setText(f"{self.active_date_filter or '全部日期'}（{len(recs)}条）")

    def _on_date_clicked(self, qdate: QDate) -> None:
        self.active_date_filter = qdate.toString("yyyy-MM-dd")
        self.btn_clear.setEnabled(True)
        self.refresh_table()

    def _clear_date(self) -> None:
        self.active_date_filter = None
        self.btn_clear.setEnabled(False)
        self.refresh_table()

    def _selected(self) -> Optional[SessionRecord]:
        row = self.table.currentRow()
        return self.current_records[row] if 0 <= row < len(self.current_records) else None

    def _selected_summary(self) -> Optional[DailyBookSummary]:
        row = self.table.currentRow()
        return self.current_summaries[row] if 0 <= row < len(self.current_summaries) else None

    def _open_sessions_dialog(self, summary: DailyBookSummary) -> None:
        dlg = DailyBookSessionsDialog(
            ctx=self.ctx,
            summary=summary,
            status_filter=self.status_filter.currentText(),
            keyword=self.search_edit.text(),
            calibre_library_dir=self._calibre_library_dir(),
            parent=self,
        )
        dlg.exec()

    def _build_context_menu(self) -> Optional[QMenu]:
        if self.is_merged_mode:
            summary = self._selected_summary()
            if not summary:
                return None
            menu = QMenu(self)
            edit_text = "编辑记录" if summary.session_count == 1 else f"查看 / 编辑当日明细（{summary.session_count} 条）"
            a_edit = QAction(edit_text, self)
            a_edit.triggered.connect(self.edit_selected)
            menu.addAction(a_edit)

            a_done = QAction("标为【读完】", self)
            a_done.triggered.connect(lambda: (self.ctx.store.set_book_status(summary.title, "读完"), self.ctx.refresh_all()))
            menu.addAction(a_done)

            if summary.book_path and Path(summary.book_path).exists():
                a_open = QAction("用 Calibre 阅读器再次打开并计时", self)
                a_open.triggered.connect(
                    lambda: self.ctx.start_viewer_worker(Path(summary.book_path), summary.title, summary.author, summary.status)
                )
                menu.addAction(a_open)

            del_text = "删除记录" if summary.session_count == 1 else f"删除当日记录（{summary.session_count} 条）..."
            a_del = QAction(del_text, self)
            a_del.triggered.connect(self.delete_selected)
            menu.addAction(a_del)
            return menu

        rec = self._selected()
        if not rec:
            return None
        menu = QMenu(self)
        a_edit = QAction("编辑记录", self)
        a_edit.triggered.connect(self.edit_selected)
        menu.addAction(a_edit)
        a_done = QAction("标为【读完】", self)
        a_done.triggered.connect(lambda: (self.ctx.store.set_book_status(rec.title, "读完"), self.ctx.refresh_all()))
        menu.addAction(a_done)
        if rec.book_path and Path(rec.book_path).exists():
            a_open = QAction("用 Calibre 阅读器再次打开并计时", self)
            a_open.triggered.connect(lambda: self.ctx.start_viewer_worker(Path(rec.book_path), rec.title, rec.author, rec.status))
            menu.addAction(a_open)
        a_del = QAction("删除记录", self)
        a_del.triggered.connect(self.delete_selected)
        menu.addAction(a_del)
        return menu

    def _show_menu(self, pos) -> None:
        menu = self._build_context_menu()
        if menu is not None:
            menu.exec(self.table.viewport().mapToGlobal(pos))

    def edit_selected(self) -> None:
        if self.is_merged_mode:
            summary = self._selected_summary()
            if not summary:
                QMessageBox.information(self, "提示", "请先选择一条记录。")
                return
            if summary.session_count == 1:
                dlg = SessionEditDialog(
                    rec=summary.sessions[0],
                    calibre_library_dir=self._calibre_library_dir(),
                    parent=self,
                )
                if dlg.exec() == SessionEditDialog.DialogCode.Accepted:
                    self.ctx.store.update_session(dlg.build_record())
                    self.ctx.refresh_all()
            else:
                self._open_sessions_dialog(summary)
            return

        rec = self._selected()
        if not rec:
            QMessageBox.information(self, "提示", "请先选择一条记录。")
            return
        dlg = SessionEditDialog(rec=rec, calibre_library_dir=self._calibre_library_dir(), parent=self)
        if dlg.exec() == SessionEditDialog.DialogCode.Accepted:
            self.ctx.store.update_session(dlg.build_record())
            self.ctx.refresh_all()

    def delete_selected(self) -> None:
        if self.is_merged_mode:
            summary = self._selected_summary()
            if not summary:
                return
            if summary.session_count == 1:
                rec = summary.sessions[0]
                if rec.id is None:
                    return
                if (
                    QMessageBox.question(
                        self,
                        "确认删除",
                        f"确定删除《{rec.title}》这条记录吗？",
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    )
                    == QMessageBox.StandardButton.Yes
                ):
                    self.ctx.store.delete_session(rec.id)
                    self.ctx.refresh_all()
                return

            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Question)
            box.setWindowTitle("确认删除当日合并记录")
            box.setText(
                f"《{summary.title}》在 {summary.date_str} 共有 {summary.session_count} 条阅读记录"
                f"（累计 {format_duration(summary.total_duration_sec)}），请选择删除方式："
            )
            btn_manage = box.addButton("管理单条明细", QMessageBox.ButtonRole.ActionRole)
            btn_del_all = box.addButton(f"删除当日全部 {summary.session_count} 条", QMessageBox.ButtonRole.DestructiveRole)
            btn_cancel = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(btn_cancel)
            box.setEscapeButton(btn_cancel)
            box.exec()

            clicked = box.clickedButton()
            if clicked == btn_manage:
                self._open_sessions_dialog(summary)
            elif clicked == btn_del_all:
                ids = [r.id for r in summary.sessions if r.id is not None]
                self.ctx.store.delete_sessions(ids)
                self.ctx.refresh_all()
            return

        rec = self._selected()
        if not rec or rec.id is None:
            return
        if QMessageBox.question(self, "确认删除", f"确定删除《{rec.title}》这条记录吗？",
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self.ctx.store.delete_session(rec.id)
            self.ctx.refresh_all()


def register_feature(ctx) -> None:
    widget = LedgerTabWidget(ctx)
    ctx.add_feature_tab(widget, "日历与账本")
    ctx.on_refresh(widget.refresh)
