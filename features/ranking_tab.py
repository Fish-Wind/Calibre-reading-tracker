"""
features/ranking_tab.py — 可插拔玩法 2：阅读时长排行榜与完结/未完结一键标记。
删除此文件（或改为 _ranking_tab.py）即可卸载本玩法。
"""

from __future__ import annotations

from typing import Dict, List

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.models import format_duration


class RankingTabWidget(QWidget):
    COLUMNS = ["排名", "书名", "作者", "完结标记", "累计时长", "阅读次数", "最近阅读"]

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.items: List[Dict] = []
        self._build_ui()

    def _build_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 10, 8, 8)
        lay.setSpacing(8)

        top = QHBoxLayout()
        top.addWidget(QLabel("筛选："))
        self.filter_combo = QComboBox()
        self.filter_combo.addItems(["全部", "已完结", "未完结"])
        self.filter_combo.currentIndexChanged.connect(self.refresh)
        top.addWidget(self.filter_combo)

        for label, status in [("标为【完结】", "完结"), ("标为【在读/未完结】", "在读"), ("标为【搁置】", "搁置")]:
            btn = QPushButton(label)
            btn.clicked.connect(lambda _, st=status: self._set_selected_status(st))
            top.addWidget(btn)
        top.addStretch()
        lay.addLayout(top)

        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.doubleClicked.connect(self._toggle_selected)

        hdr = self.table.horizontalHeader()
        for idx in (0, 2, 3, 4, 5, 6):
            hdr.setSectionResizeMode(idx, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self.table)

    def refresh(self) -> None:
        self.items = self.ctx.store.get_book_rankings(self.filter_combo.currentText())
        self.table.setRowCount(len(self.items))
        for row_idx, b in enumerate(self.items):
            badge = {1: "🥇 #1", 2: "🥈 #2", 3: "🥉 #3"}.get(b["rank"], f"#{b['rank']}")
            comp = f"✅ 已完结（{b['status']}）" if b["is_completed"] else f"⏳ 未完结（{b['status']}）"
            vals = [badge, b["title"], b["author"], comp, format_duration(b["total_sec"]), f"{b['sessions']} 次", b["last_date"]]
            for col_idx, val in enumerate(vals):
                item = QTableWidgetItem(val)
                if col_idx in (0, 4, 5):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row_idx, col_idx, item)

    def _set_selected_status(self, new_status: str) -> None:
        row = self.table.currentRow()
        if not (0 <= row < len(self.items)):
            QMessageBox.information(self, "提示", "请先在排行榜中选中一本书。")
            return
        self.ctx.store.set_book_status(self.items[row]["title"], new_status)
        self.ctx.refresh_all()

    def _toggle_selected(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self.items):
            b = self.items[row]
            self.ctx.store.set_book_status(b["title"], "在读" if b["is_completed"] else "完结")
            self.ctx.refresh_all()


def register_feature(ctx) -> None:
    widget = RankingTabWidget(ctx)
    ctx.add_feature_tab(widget, "排行榜与完结标记")
    ctx.on_refresh(widget.refresh)
