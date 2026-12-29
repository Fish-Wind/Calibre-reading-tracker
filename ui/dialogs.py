"""ui/dialogs.py — 新增/编辑阅读记录对话框与设置/系统集成对话框。"""

from __future__ import annotations

import os
import traceback
from datetime import datetime
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import QDateTime, Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from core.calibre_reader import (
    LibraryBookItem,
    detect_calibre_library,
    list_library_books_with_diagnostics,
    validate_calibre_library,
)
from core.config import ConfigStore, detect_ebook_viewer
from core.models import FORMAT_OPTIONS, STATUS_OPTIONS, SessionRecord, WantToReadBook
from core.watcher import extract_book_meta_with_diagnostics
from core.win_register import create_desktop_shortcut, register_open_with, unregister_open_with


class SessionEditDialog(QDialog):
    def __init__(self, rec: Optional[SessionRecord] = None, calibre_library_dir: str = "", parent=None):
        super().__init__(parent)
        self.rec = rec
        self.calibre_library_dir = calibre_library_dir
        self._is_new_record = not (rec and rec.id is not None)
        self.save_as_wishlist = False
        self._resolved_library_dir = rec.library_dir if rec else ""
        self._resolved_book_id = rec.calibre_book_id if rec else ""
        self.setWindowTitle("编辑阅读记录" if not self._is_new_record else "新增 / 补录书籍与记录")
        self.setMinimumWidth(520)
        self._build_ui()
        self._load(rec)
        self._sync_status_mode()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("必填")
        form.addRow("书名 *：", self.title_edit)

        self.author_edit = QLineEdit()
        form.addRow("作者：", self.author_edit)

        self.fmt_combo = QComboBox()
        self.fmt_combo.setEditable(True)
        self.fmt_combo.addItems(FORMAT_OPTIONS)
        form.addRow("来源 / 格式：", self.fmt_combo)

        self.start_edit = QDateTimeEdit()
        self.start_edit.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.start_edit.setCalendarPopup(True)
        form.addRow("阅读时间：", self.start_edit)

        self.dur_spin = QSpinBox()
        self.dur_spin.setRange(1, 100000)
        self.dur_spin.setSuffix(" 分钟")
        form.addRow("阅读时长：", self.dur_spin)

        self.status_combo = QComboBox()
        self.status_combo.addItems(STATUS_OPTIONS)
        self.status_combo.currentTextChanged.connect(self._sync_status_mode)
        form.addRow("状态：", self.status_combo)

        p_row = QHBoxLayout()
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("可选，纸质书可留空")
        btn_pick = QPushButton("选择文件...")
        btn_pick.clicked.connect(self._pick_book)
        p_row.addWidget(self.path_edit)
        p_row.addWidget(btn_pick)
        form.addRow("书籍路径：", p_row)

        self.tags_edit = QLineEdit()
        form.addRow("标签：", self.tags_edit)

        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setMaximumHeight(90)
        form.addRow("备注：", self.notes_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok_btn.setText("保存")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        self.btn_save_wishlist = buttons.addButton("加入想读清单", QDialogButtonBox.ButtonRole.ActionRole)
        self.btn_save_wishlist.clicked.connect(self._on_save_wishlist)
        buttons.accepted.connect(self._on_ok)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _sync_status_mode(self) -> None:
        is_wishlist = self._is_new_record and (self.status_combo.currentText().strip() == "想读")
        self.start_edit.setEnabled(not is_wishlist)
        self.dur_spin.setEnabled(not is_wishlist)
        self.ok_btn.setText("保存到想读清单" if is_wishlist else "保存")
        self.btn_save_wishlist.setVisible(self._is_new_record and not is_wishlist)

    def _load(self, rec: Optional[SessionRecord]) -> None:
        if not rec:
            self.start_edit.setDateTime(QDateTime.currentDateTime().addSecs(-1800))
            self.dur_spin.setValue(30)
            self.fmt_combo.setCurrentText("手动补录")
            self.status_combo.setCurrentText("在读")
            return
        self.title_edit.setText(rec.title)
        self.author_edit.setText(rec.author)
        self.fmt_combo.setCurrentText(rec.source_format or "手动补录")
        qdt = QDateTime.fromString(
            datetime.fromtimestamp(rec.start_ts).strftime("%Y-%m-%d %H:%M:%S"), "yyyy-MM-dd HH:mm:ss"
        )
        if qdt.isValid():
            self.start_edit.setDateTime(qdt)
        self.dur_spin.setValue(max(1, int(round(rec.duration_sec / 60))))
        mapped_status = "读完" if rec.status == "完结" else rec.status
        idx = self.status_combo.findText(mapped_status)
        if idx >= 0:
            self.status_combo.setCurrentIndex(idx)
        self.path_edit.setText(rec.book_path)
        self.tags_edit.setText(rec.tags)
        self.notes_edit.setPlainText(rec.notes)

    def _pick_book(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择电子书", "", "电子书 (*.epub *.azw3 *.mobi *.pdf *.kfx *.fb2 *.txt);;所有文件 (*.*)"
        )
        if not path:
            return
        self.path_edit.setText(path)
        title, author, fmt, meta_res = extract_book_meta_with_diagnostics(
            Path(path), calibre_library_dir=self.calibre_library_dir
        )
        if not self.title_edit.text().strip():
            self.title_edit.setText(title)
        if not self.author_edit.text().strip() and author:
            self.author_edit.setText(author)
        if meta_res.is_hit:
            if not self.tags_edit.text().strip() and meta_res.tags:
                self.tags_edit.setText(meta_res.tags)
            self._resolved_library_dir = meta_res.library_dir
            self._resolved_book_id = str(meta_res.book_id or "")
        elif meta_res.status == "library_error":
            QMessageBox.warning(self, "书库只读诊断", meta_res.diagnostic)
        if fmt:
            self.fmt_combo.setCurrentText(fmt)

    def _on_ok(self) -> None:
        if not self.title_edit.text().strip():
            QMessageBox.warning(self, "缺少书名", "请填写书名。")
            return
        self.save_as_wishlist = self._is_new_record and (self.status_combo.currentText().strip() == "想读")
        self.accept()

    def _on_save_wishlist(self) -> None:
        if not self.title_edit.text().strip():
            QMessageBox.warning(self, "缺少书名", "请填写书名。")
            return
        self.save_as_wishlist = True
        self.accept()

    def build_record(self) -> SessionRecord:
        start_ts = int(self.start_edit.dateTime().toSecsSinceEpoch())
        dur_sec = int(self.dur_spin.value()) * 60
        return SessionRecord(
            id=self.rec.id if self.rec else None,
            book_path=self.path_edit.text().strip(),
            title=self.title_edit.text().strip(),
            author=self.author_edit.text().strip(),
            source_format=self.fmt_combo.currentText().strip() or "手动补录",
            start_ts=start_ts,
            end_ts=start_ts + dur_sec,
            duration_sec=dur_sec,
            status=self.status_combo.currentText().strip() or "在读",
            tags=self.tags_edit.text().strip(),
            notes=self.notes_edit.toPlainText().strip(),
            record_mode=self.rec.record_mode if self.rec else "manual",
            library_dir=self._resolved_library_dir,
            calibre_book_id=self._resolved_book_id,
        )

    def build_want_to_read(self) -> WantToReadBook:
        return WantToReadBook(
            id=None,
            book_path=self.path_edit.text().strip(),
            title=self.title_edit.text().strip(),
            author=self.author_edit.text().strip(),
            source_format=self.fmt_combo.currentText().strip(),
            added_ts=int(datetime.now().timestamp()),
            tags=self.tags_edit.text().strip(),
            notes=self.notes_edit.toPlainText().strip(),
            library_dir=self._resolved_library_dir,
            calibre_book_id=self._resolved_book_id,
        )


class WantToReadDialog(QDialog):
    def __init__(self, item: Optional[WantToReadBook] = None, calibre_library_dir: str = "", parent=None):
        super().__init__(parent)
        self.item = item
        self.calibre_library_dir = calibre_library_dir
        self._resolved_library_dir = item.library_dir if item else ""
        self._resolved_book_id = item.calibre_book_id if item else ""
        self.setWindowTitle("编辑想读书籍" if item and item.id else "添加到想读清单")
        self.setMinimumWidth(480)
        self._build_ui()
        self._load(item)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("必填")
        form.addRow("书名 *：", self.title_edit)

        self.author_edit = QLineEdit()
        form.addRow("作者：", self.author_edit)

        self.fmt_combo = QComboBox()
        self.fmt_combo.setEditable(True)
        self.fmt_combo.addItems(FORMAT_OPTIONS)
        form.addRow("来源 / 格式：", self.fmt_combo)

        p_row = QHBoxLayout()
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("可选，选择电子书可自动识别书名/作者")
        btn_pick = QPushButton("选择文件...")
        btn_pick.clicked.connect(self._pick_book)
        p_row.addWidget(self.path_edit)
        p_row.addWidget(btn_pick)
        form.addRow("书籍路径：", p_row)

        self.tags_edit = QLineEdit()
        form.addRow("标签：", self.tags_edit)

        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setMaximumHeight(90)
        self.notes_edit.setPlaceholderText("为什么想读、推荐人或阅读计划...")
        form.addRow("备注：", self.notes_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("保存")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self._on_ok)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _load(self, item: Optional[WantToReadBook]) -> None:
        if not item:
            self.fmt_combo.setCurrentText("EPUB")
            return
        self.title_edit.setText(item.title)
        self.author_edit.setText(item.author)
        self.fmt_combo.setCurrentText(item.source_format or "EPUB")
        self.path_edit.setText(item.book_path)
        self.tags_edit.setText(item.tags)
        self.notes_edit.setPlainText(item.notes)

    def _pick_book(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择电子书", "", "电子书 (*.epub *.azw3 *.mobi *.pdf *.kfx *.fb2 *.txt);;所有文件 (*.*)"
        )
        if not path:
            return
        self.path_edit.setText(path)
        title, author, fmt, meta_res = extract_book_meta_with_diagnostics(
            Path(path), calibre_library_dir=self.calibre_library_dir
        )
        if not self.title_edit.text().strip():
            self.title_edit.setText(title)
        if not self.author_edit.text().strip() and author:
            self.author_edit.setText(author)
        if meta_res.is_hit:
            if not self.tags_edit.text().strip() and meta_res.tags:
                self.tags_edit.setText(meta_res.tags)
            self._resolved_library_dir = meta_res.library_dir
            self._resolved_book_id = str(meta_res.book_id or "")
        elif meta_res.status == "library_error":
            QMessageBox.warning(self, "书库只读诊断", meta_res.diagnostic)
        if fmt:
            self.fmt_combo.setCurrentText(fmt)

    def _on_ok(self) -> None:
        if not self.title_edit.text().strip():
            QMessageBox.warning(self, "缺少书名", "请填写书名。")
            return
        self.accept()

    def build_book(self) -> WantToReadBook:
        return WantToReadBook(
            id=self.item.id if self.item else None,
            book_path=self.path_edit.text().strip(),
            title=self.title_edit.text().strip(),
            author=self.author_edit.text().strip(),
            source_format=self.fmt_combo.currentText().strip(),
            added_ts=self.item.added_ts if self.item else int(datetime.now().timestamp()),
            tags=self.tags_edit.text().strip(),
            notes=self.notes_edit.toPlainText().strip(),
            library_dir=self._resolved_library_dir,
            calibre_book_id=self._resolved_book_id,
        )


class SettingsDialog(QDialog):
    def __init__(self, cfg: ConfigStore, app_dir: Path, icon_path: Path, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.app_dir = app_dir
        self.icon_path = icon_path
        self.setWindowTitle("设置与系统集成")
        self.setMinimumWidth(560)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        v_row = QHBoxLayout()
        self.viewer_edit = QLineEdit(self.cfg.get("viewer_path", ""))
        btn_v = QPushButton("浏览...")
        btn_v.clicked.connect(self._pick_viewer)
        btn_det = QPushButton("自动查找")
        btn_det.clicked.connect(self._detect_viewer)
        v_row.addWidget(self.viewer_edit)
        v_row.addWidget(btn_v)
        v_row.addWidget(btn_det)
        form.addRow("Calibre 阅读器路径：", v_row)

        lib_row = QHBoxLayout()
        self.lib_edit = QLineEdit(self.cfg.get("calibre_library_dir", ""))
        self.lib_edit.setPlaceholderText("可选，只读读取 metadata.db 的书名/作者/标签")
        btn_lib = QPushButton("浏览...")
        btn_lib.clicked.connect(self._pick_library)
        btn_lib_det = QPushButton("自动查找")
        btn_lib_det.clicked.connect(self._detect_library)
        lib_row.addWidget(self.lib_edit)
        lib_row.addWidget(btn_lib)
        lib_row.addWidget(btn_lib_det)
        form.addRow("Calibre 书库目录（只读）：", lib_row)

        d_row = QHBoxLayout()
        self.dir_edit = QLineEdit(self.cfg.get("data_dir", ""))
        btn_d = QPushButton("更改目录...")
        btn_d.clicked.connect(self._pick_dir)
        d_row.addWidget(self.dir_edit)
        d_row.addWidget(btn_d)
        form.addRow("独立隐私数据目录：", d_row)

        self.max_spin = QSpinBox()
        self.max_spin.setRange(5, 1440)
        self.max_spin.setSuffix(" 分钟")
        self.max_spin.setValue(int(self.cfg.get("max_session_minutes", 240)))
        form.addRow("单次最长计时上限：", self.max_spin)

        self.min_spin = QSpinBox()
        self.min_spin.setRange(0, 600)
        self.min_spin.setSuffix(" 秒")
        self.min_spin.setValue(int(self.cfg.get("min_save_seconds", 10)))
        form.addRow("最短记录阈值：", self.min_spin)
        layout.addLayout(form)

        if os.name == "nt":
            box = QFrame()
            box.setFrameShape(QFrame.Shape.StyledPanel)
            box.setStyleSheet("QFrame { background:#F9FAFB; border:1px solid #E5E7EB; border-radius:6px; padding:8px; }")
            bl = QVBoxLayout(box)
            bl.addWidget(QLabel("Windows 快捷集成（无需管理员权限，基于当前 Python 环境）："))
            br = QHBoxLayout()
            b1 = QPushButton("添加到右键“打开方式”")
            b1.clicked.connect(self._do_reg)
            b2 = QPushButton("创建桌面账本图标")
            b2.clicked.connect(self._do_lnk)
            b3 = QPushButton("移除右键“打开方式”")
            b3.clicked.connect(self._do_unreg)
            for b in (b1, b2, b3):
                br.addWidget(b)
            bl.addLayout(br)
            layout.addWidget(box)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("保存")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _pick_viewer(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择 ebook-viewer.exe", "", "可执行文件 (*.exe);;所有文件 (*.*)")
        if path:
            self.viewer_edit.setText(path)

    def _detect_viewer(self) -> None:
        found = detect_ebook_viewer()
        if found:
            self.viewer_edit.setText(found)
        else:
            QMessageBox.information(self, "提示", "未自动找到，请手动浏览选择。")

    def _pick_library(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "选择包含 metadata.db 的 Calibre 书库目录", self.lib_edit.text())
        if d:
            ok, _, msg = validate_calibre_library(d)
            if not ok:
                QMessageBox.warning(self, "书库校验提示", msg)
            self.lib_edit.setText(d)

    def _detect_library(self) -> None:
        found = detect_calibre_library()
        if found:
            self.lib_edit.setText(found)
        else:
            QMessageBox.information(self, "提示", "未自动找到含 metadata.db 的目录，请手动浏览选择。")

    def _pick_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "选择独立数据目录（建议放在代码目录之外）", self.dir_edit.text())
        if d:
            self.dir_edit.setText(d)

    def _do_reg(self) -> None:
        try:
            register_open_with(self.app_dir, self.icon_path)
            QMessageBox.information(self, "成功", "已添加到 Windows 右键“打开方式”。")
        except Exception:
            QMessageBox.critical(self, "失败", traceback.format_exc())

    def _do_lnk(self) -> None:
        try:
            lnk = create_desktop_shortcut(self.app_dir, self.icon_path)
            QMessageBox.information(self, "成功", f"已创建桌面图标：\n{lnk}")
        except Exception:
            QMessageBox.critical(self, "失败", traceback.format_exc())

    def _do_unreg(self) -> None:
        try:
            unregister_open_with()
            QMessageBox.information(self, "成功", "已移除右键“打开方式”项。")
        except Exception:
            QMessageBox.critical(self, "失败", traceback.format_exc())

    def _save(self) -> None:
        lib_raw = self.lib_edit.text().strip()
        if lib_raw:
            ok, msg = self.cfg.set_calibre_library_dir(lib_raw)
            if not ok:
                QMessageBox.warning(self, "书库校验未通过", msg)
                return
        else:
            self.cfg.set("calibre_library_dir", "")
        self.cfg.set("viewer_path", self.viewer_edit.text().strip())
        self.cfg.set("data_dir", self.dir_edit.text().strip())
        self.cfg.set("max_session_minutes", int(self.max_spin.value()))
        self.cfg.set("min_save_seconds", int(self.min_spin.value()))
        self.cfg.save()
        self.accept()


class LibraryBrowserDialog(QDialog):
    """只读浏览并自由切换 Calibre 书库，选中库内书籍格式后直接拉起阅读并计时或加入想读。"""

    def __init__(self, cfg: ConfigStore, on_add_wishlist=None, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.on_add_wishlist = on_add_wishlist
        self.items: list[LibraryBookItem] = []
        self.selected_item: Optional[LibraryBookItem] = None
        self.selected_format: str = ""
        self.selected_path: Optional[Path] = None

        self.setWindowTitle("Calibre 书库选书（严格只读）")
        self.resize(860, 560)
        self._build_ui()
        self._reload_books()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        top = QHBoxLayout()
        top.addWidget(QLabel("当前书库："))
        self.lib_path_edit = QLineEdit(self.cfg.resolve_calibre_library_dir())
        self.lib_path_edit.setReadOnly(True)
        self.lib_path_edit.setPlaceholderText("尚未选择 Calibre 书库目录")
        btn_choose = QPushButton("选择/切换书库...")
        btn_choose.clicked.connect(self._choose_library)
        btn_refresh = QPushButton("刷新")
        btn_refresh.clicked.connect(self._reload_books)
        top.addWidget(self.lib_path_edit, 1)
        top.addWidget(btn_choose)
        top.addWidget(btn_refresh)
        layout.addLayout(top)

        self.diag_label = QLabel("")
        self.diag_label.setWordWrap(True)
        self.diag_label.setStyleSheet("padding: 4px 8px; border-radius: 4px; background: #F3F4F6; color: #374151;")
        layout.addWidget(self.diag_label)

        search_row = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索书名 / 作者 / 标签 / 路径...")
        self.search_edit.textChanged.connect(self._reload_books)
        search_row.addWidget(self.search_edit, 1)
        layout.addLayout(search_row)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["书名", "作者", "标签", "可用格式"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.cellDoubleClicked.connect(lambda _r, _c: self._accept_selected())
        layout.addWidget(self.table, 1)

        bottom = QHBoxLayout()
        bottom.addWidget(QLabel("启动格式："))
        self.fmt_combo = QComboBox()
        self.fmt_combo.setMinimumWidth(120)
        bottom.addWidget(self.fmt_combo)
        bottom.addStretch()
        self.btn_wishlist = QPushButton("+ 加入想读")
        self.btn_wishlist.setEnabled(False)
        self.btn_wishlist.setVisible(self.on_add_wishlist is not None)
        self.btn_wishlist.clicked.connect(self._add_selected_to_wishlist)
        self.btn_open = QPushButton("启动阅读并计时")
        self.btn_open.setStyleSheet("background-color: #2D6A4F; color: white; font-weight: bold; padding: 6px 14px;")
        self.btn_open.setEnabled(False)
        self.btn_open.clicked.connect(self._accept_selected)
        btn_cancel = QPushButton("关闭")
        btn_cancel.clicked.connect(self.reject)
        bottom.addWidget(self.btn_wishlist)
        bottom.addWidget(self.btn_open)
        bottom.addWidget(btn_cancel)
        layout.addLayout(bottom)

    def _choose_library(self) -> None:
        current = self.lib_path_edit.text().strip()
        chosen = QFileDialog.getExistingDirectory(self, "选择包含 metadata.db 的 Calibre 书库目录", current)
        if not chosen:
            return
        ok, msg = self.cfg.set_calibre_library_dir(chosen)
        if not ok:
            QMessageBox.warning(self, "无法切换书库", msg)
            self._set_diag("error", msg)
            return
        self.lib_path_edit.setText(self.cfg.resolve_calibre_library_dir())
        self._reload_books()

    def _set_diag(self, level: str, text: str) -> None:
        styles = {
            "ok": "padding: 4px 8px; border-radius: 4px; background: #ECFDF5; color: #065F46;",
            "warn": "padding: 4px 8px; border-radius: 4px; background: #FFFBEB; color: #92400E;",
            "error": "padding: 4px 8px; border-radius: 4px; background: #FEF2F2; color: #991B1B;",
        }
        self.diag_label.setStyleSheet(styles.get(level, styles["warn"]))
        self.diag_label.setText(text)

    def _reload_books(self) -> None:
        lib_dir = self.lib_path_edit.text().strip() or self.cfg.resolve_calibre_library_dir()
        if not lib_dir:
            self.items = []
            self.table.setRowCount(0)
            self._set_diag("warn", "尚未配置 Calibre 书库目录，请点击右上角「选择/切换书库...」。")
            self._on_selection_changed()
            return

        items, status, diag = list_library_books_with_diagnostics(
            lib_dir, limit=500, keyword=self.search_edit.text().strip()
        )
        self.items = items
        self.table.setRowCount(len(items))
        for row_idx, item in enumerate(items):
            fmts_text = ", ".join(f for f, _ in item.formats) if item.formats else "无可用文件"
            self.table.setItem(row_idx, 0, QTableWidgetItem(item.title))
            self.table.setItem(row_idx, 1, QTableWidgetItem(item.author))
            self.table.setItem(row_idx, 2, QTableWidgetItem(item.tags))
            self.table.setItem(row_idx, 3, QTableWidgetItem(fmts_text))

        if status == "ok":
            self._set_diag("ok", diag)
        elif status == "missing_db":
            self._set_diag("warn", diag)
        else:
            self._set_diag("error", diag)
        self._on_selection_changed()

    def _current_item(self) -> Optional[LibraryBookItem]:
        row = self.table.currentRow()
        if 0 <= row < len(self.items):
            return self.items[row]
        return None

    def _on_selection_changed(self) -> None:
        self.fmt_combo.clear()
        item = self._current_item()
        if item is None:
            self.btn_wishlist.setEnabled(False)
            self.btn_open.setEnabled(False)
            return
        self.btn_wishlist.setEnabled(self.on_add_wishlist is not None)
        if not item.formats:
            self.btn_open.setEnabled(False)
            return
        for fmt, path in item.formats:
            self.fmt_combo.addItem(fmt, str(path))
        self.btn_open.setEnabled(True)

    def _add_selected_to_wishlist(self) -> None:
        item = self._current_item()
        if item is None or self.on_add_wishlist is None:
            return
        raw_path = self.fmt_combo.currentData()
        fmt = self.fmt_combo.currentText() if raw_path else ""
        book = WantToReadBook(
            id=None,
            book_path=str(raw_path) if raw_path else "",
            title=item.title,
            author=item.author,
            source_format=fmt,
            added_ts=int(datetime.now().timestamp()),
            tags=item.tags,
            notes="",
            library_dir=item.library_dir,
            calibre_book_id=str(item.book_id),
        )
        edit_dlg = WantToReadDialog(item=book, calibre_library_dir=item.library_dir, parent=self)
        if edit_dlg.exec() != WantToReadDialog.DialogCode.Accepted:
            return
        edited = edit_dlg.build_book()
        created = self.on_add_wishlist(edited)
        if created:
            self._set_diag("ok", f"已加入想读清单：《{edited.title}》")
        else:
            self._set_diag("ok", f"《{edited.title}》已在想读清单中，已更新书籍信息。")

    def _accept_selected(self) -> None:
        item = self._current_item()
        if item is None:
            return
        if not item.formats:
            QMessageBox.information(self, "无可用文件", f"《{item.title}》在书库目录下未找到可打开的电子书文件。")
            return
        raw_path = self.fmt_combo.currentData()
        if not raw_path:
            return
        target = Path(str(raw_path))
        if not target.is_file():
            QMessageBox.warning(self, "文件不存在", f"未找到格式文件：\n{target}")
            return
        self.selected_item = item
        self.selected_format = self.fmt_combo.currentText()
        self.selected_path = target
        self.accept()
