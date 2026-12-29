"""
features/wishlist_tab.py — 可插拔玩法 4：想读清单（预先登记计划阅读的书籍）。
删除此文件（或改为 _wishlist_tab.py）即可卸载本标签页，不影响其他模块。
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.models import SessionRecord, WantToReadBook, format_duration
from ui.dialogs import SessionEditDialog, WantToReadDialog


class WishlistTabWidget(QWidget):
    COLUMNS = ["登记日期", "书名", "作者", "来源/格式", "阅读进度", "标签", "备注"]

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.items: List[WantToReadBook] = []
        self._build_ui()

    def _calibre_library_dir(self) -> str:
        cfg = getattr(self.ctx, "cfg", None)
        if cfg is None:
            return ""
        if hasattr(cfg, "resolve_calibre_library_dir"):
            return str(cfg.resolve_calibre_library_dir() or "")
        return str(cfg.get("calibre_library_dir", "") or "")

    def _build_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 10, 8, 8)
        lay.setSpacing(8)

        top = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索想读书名 / 作者 / 标签 / 备注...")
        self.search_edit.textChanged.connect(self.refresh)

        self.btn_add = QPushButton("+ 添加想读")
        self.btn_add.setStyleSheet("background-color: #2D6A4F; color: white; font-weight: bold; padding: 5px 10px;")
        self.btn_add.clicked.connect(self.add_book)

        self.btn_from_lib = QPushButton("从书库添加")
        self.btn_from_lib.clicked.connect(self._open_library_picker)

        self.btn_start = QPushButton("开始阅读并计时")
        self.btn_start.clicked.connect(self.start_reading_selected)

        self.btn_edit = QPushButton("编辑选中")
        self.btn_edit.clicked.connect(self.edit_selected)

        self.btn_del = QPushButton("移出想读")
        self.btn_del.clicked.connect(self.delete_selected)

        self.count_lbl = QLabel("共 0 本")
        self.count_lbl.setStyleSheet("color:#2D6A4F; font-weight:bold;")

        top.addWidget(self.search_edit, 1)
        top.addWidget(self.btn_add)
        top.addWidget(self.btn_from_lib)
        top.addWidget(self.btn_start)
        top.addWidget(self.btn_edit)
        top.addWidget(self.btn_del)
        top.addWidget(self.count_lbl)
        lay.addLayout(top)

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
        for idx in (0, 2, 3, 4, 5):
            hdr.setSectionResizeMode(idx, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self.table)

    def _progress_map(self) -> Dict[str, str]:
        progress: Dict[str, str] = {}
        for b in self.ctx.store.get_book_rankings("全部"):
            key = (b.get("title") or "").strip().lower()
            if not key:
                continue
            dur = format_duration(int(b.get("total_sec") or 0))
            if b.get("is_completed"):
                progress[key] = f"已读完（累计 {dur}）"
            else:
                progress[key] = f"已开读（累计 {dur}）"
        return progress

    def refresh(self) -> None:
        self.items = self.ctx.store.list_want_to_read(keyword=self.search_edit.text())
        progress_map = self._progress_map()
        self.table.setRowCount(len(self.items))
        for row_idx, item in enumerate(self.items):
            status_text = progress_map.get((item.title or "").strip().lower(), "待读")
            vals = [
                item.added_date_str,
                item.title,
                item.author,
                item.source_format,
                status_text,
                item.tags,
                item.notes,
            ]
            for col_idx, val in enumerate(vals):
                cell = QTableWidgetItem(val)
                if col_idx in (0, 4):
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row_idx, col_idx, cell)
        self.count_lbl.setText(f"共 {len(self.items)} 本")

    def _selected(self) -> Optional[WantToReadBook]:
        row = self.table.currentRow()
        return self.items[row] if 0 <= row < len(self.items) else None

    def _open_library_picker(self) -> None:
        if hasattr(self.ctx, "open_library_browser"):
            self.ctx.open_library_browser()

    def add_book(self) -> None:
        dlg = WantToReadDialog(calibre_library_dir=self._calibre_library_dir(), parent=self)
        if dlg.exec() == WantToReadDialog.DialogCode.Accepted:
            book = dlg.build_book()
            if hasattr(self.ctx, "add_to_wishlist"):
                self.ctx.add_to_wishlist(book)
            else:
                self.ctx.store.add_want_to_read(book)
                self.ctx.refresh_all()

    def edit_selected(self) -> None:
        item = self._selected()
        if not item:
            QMessageBox.information(self, "提示", "请先选择一本想读书籍。")
            return
        dlg = WantToReadDialog(item=item, calibre_library_dir=self._calibre_library_dir(), parent=self)
        if dlg.exec() == WantToReadDialog.DialogCode.Accepted:
            self.ctx.store.update_want_to_read(dlg.build_book())
            self.ctx.refresh_all()

    def delete_selected(self) -> None:
        item = self._selected()
        if not item or item.id is None:
            return
        if (
            QMessageBox.question(
                self,
                "确认移出",
                f"确定将《{item.title}》移出想读清单吗？（不影响已有阅读记录）",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            == QMessageBox.StandardButton.Yes
        ):
            self.ctx.store.delete_want_to_read(item.id)
            self.ctx.refresh_all()

    def start_reading_selected(self) -> None:
        item = self._selected()
        if not item:
            QMessageBox.information(self, "提示", "请先选择一本想读书籍。")
            return
        if item.book_path and Path(item.book_path).exists():
            self.ctx.start_viewer_worker(
                book_path=Path(item.book_path),
                title=item.title,
                author=item.author,
                status="在读",
                library_dir_override=item.library_dir,
                calibre_book_id=item.calibre_book_id,
            )
            return
        QMessageBox.information(
            self,
            "未关联本地电子书文件",
            f"《{item.title}》尚未绑定本地电子书路径。\n你可以先点击“编辑选中”选择文件，或右键选择“补录阅读记录”。",
        )

    def record_manual_for_selected(self) -> None:
        item = self._selected()
        if not item:
            return
        now_ts = int(datetime.now().timestamp())
        prefill = SessionRecord(
            id=None,
            book_path=item.book_path,
            title=item.title,
            author=item.author,
            source_format=item.source_format or "手动补录",
            start_ts=now_ts - 1800,
            end_ts=now_ts,
            duration_sec=1800,
            status="在读",
            tags=item.tags,
            notes="",
            record_mode="manual",
            library_dir=item.library_dir,
            calibre_book_id=item.calibre_book_id,
        )
        dlg = SessionEditDialog(rec=prefill, calibre_library_dir=self._calibre_library_dir(), parent=self)
        if dlg.exec() == SessionEditDialog.DialogCode.Accepted:
            if dlg.save_as_wishlist:
                updated = dlg.build_want_to_read()
                updated.id = item.id
                updated.added_ts = item.added_ts
                self.ctx.store.update_want_to_read(updated)
            else:
                self.ctx.store.save_session(dlg.build_record())
            self.ctx.refresh_all()

    def _build_context_menu(self) -> Optional[QMenu]:
        item = self._selected()
        if not item:
            return None
        menu = QMenu(self)
        a_edit = QAction("编辑想读信息", self)
        a_edit.triggered.connect(self.edit_selected)
        menu.addAction(a_edit)

        if item.book_path and Path(item.book_path).exists():
            a_open = QAction("用 Calibre 阅读器开始阅读并计时", self)
            a_open.triggered.connect(self.start_reading_selected)
            menu.addAction(a_open)

        a_manual = QAction("补录阅读记录", self)
        a_manual.triggered.connect(self.record_manual_for_selected)
        menu.addAction(a_manual)

        a_del = QAction("移出想读清单", self)
        a_del.triggered.connect(self.delete_selected)
        menu.addAction(a_del)
        return menu

    def _show_menu(self, pos) -> None:
        menu = self._build_context_menu()
        if menu is not None:
            menu.exec(self.table.viewport().mapToGlobal(pos))


def register_feature(ctx) -> None:
    widget = WishlistTabWidget(ctx)
    ctx.add_feature_tab(widget, "想读清单")
    ctx.on_refresh(widget.refresh)
