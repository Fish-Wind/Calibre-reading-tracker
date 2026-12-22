"""
features/ledger_tab.py — 可插拔玩法 1：日历热力图与可编辑阅读账本。
删除此文件（或改为 _ledger_tab.py）即可卸载本标签页，不影响其他模块。
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from PyQt6.QtCore import QDate, Qt
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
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

from core.models import STATUS_OPTIONS, SessionRecord, format_duration
from ui.calendar_widget import HeatmapCalendarWidget
from ui.dialogs import SessionEditDialog


class LedgerTabWidget(QWidget):
    COLUMNS = ["日期", "书名", "作者", "来源/格式", "时长", "状态", "标签", "备注"]

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.active_date_filter: Optional[str] = None
        self.current_records: List[SessionRecord] = []
        self._build_ui()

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
        self.status_filter.addItems(["全部状态", "已完结", "未完结"] + STATUS_OPTIONS)
        self.status_filter.currentIndexChanged.connect(self.refresh_table)

        btn_edit = QPushButton("编辑选中")
        btn_edit.clicked.connect(self.edit_selected)
        btn_del = QPushButton("删除选中")
        btn_del.clicked.connect(self.delete_selected)

        self.scope_lbl = QLabel("全部日期")
        self.scope_lbl.setStyleSheet("color:#2D6A4F; font-weight:bold;")

        f_row.addWidget(self.search_edit, 1)
        f_row.addWidget(self.status_filter)
        f_row.addWidget(btn_edit)
        f_row.addWidget(btn_del)
        f_row.addWidget(self.scope_lbl)
        r_lay.addLayout(f_row)

        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.doubleClicked.connect(self.edit_selected)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_menu)

        hdr = self.table.horizontalHeader()
        for idx in (0, 2, 3, 4, 5, 6):
            hdr.setSectionResizeMode(idx, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(7, QHeaderView.ResizeMode.Stretch)
        r_lay.addWidget(self.table)

        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([350, 810])
        lay.addWidget(splitter)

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

    def _show_menu(self, pos) -> None:
        rec = self._selected()
        if not rec:
            return
        menu = QMenu(self)
        a_edit = QAction("编辑记录", self)
        a_edit.triggered.connect(self.edit_selected)
        menu.addAction(a_edit)
        a_done = QAction("标为【完结】", self)
        a_done.triggered.connect(lambda: (self.ctx.store.set_book_status(rec.title, "完结"), self.ctx.refresh_all()))
        menu.addAction(a_done)
        if rec.book_path and Path(rec.book_path).exists():
            a_open = QAction("用 Calibre 阅读器再次打开并计时", self)
            a_open.triggered.connect(lambda: self.ctx.start_viewer_worker(Path(rec.book_path), rec.title, rec.author, rec.status))
            menu.addAction(a_open)
        a_del = QAction("删除记录", self)
        a_del.triggered.connect(self.delete_selected)
        menu.addAction(a_del)
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def edit_selected(self) -> None:
        rec = self._selected()
        if not rec:
            QMessageBox.information(self, "提示", "请先选择一条记录。")
            return
        dlg = SessionEditDialog(rec=rec, parent=self)
        if dlg.exec() == SessionEditDialog.DialogCode.Accepted:
            self.ctx.store.update_session(dlg.build_record())
            self.ctx.refresh_all()

    def delete_selected(self) -> None:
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
