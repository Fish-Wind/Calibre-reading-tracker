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
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from core.calibre_reader import detect_calibre_library, lookup_book_meta_readonly
from core.config import ConfigStore, detect_ebook_viewer
from core.models import FORMAT_OPTIONS, STATUS_OPTIONS, SessionRecord
from core.watcher import extract_book_meta
from core.win_register import create_desktop_shortcut, register_open_with, unregister_open_with


class SessionEditDialog(QDialog):
    def __init__(self, rec: Optional[SessionRecord] = None, calibre_library_dir: str = "", parent=None):
        super().__init__(parent)
        self.rec = rec
        self.calibre_library_dir = calibre_library_dir
        self.setWindowTitle("编辑阅读记录" if rec and rec.id else "新增 / 补录阅读记录")
        self.setMinimumWidth(500)
        self._build_ui()
        self._load(rec)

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
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("保存")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self._on_ok)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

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
        idx = self.status_combo.findText(rec.status)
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
        title, author, fmt = extract_book_meta(Path(path), calibre_library_dir=self.calibre_library_dir)
        ro_meta = lookup_book_meta_readonly(Path(path), library_dir=self.calibre_library_dir)
        if not self.title_edit.text().strip():
            self.title_edit.setText(title)
        if not self.author_edit.text().strip() and author:
            self.author_edit.setText(author)
        if ro_meta is not None and not self.tags_edit.text().strip() and ro_meta[2]:
            self.tags_edit.setText(ro_meta[2])
        if fmt:
            self.fmt_combo.setCurrentText(fmt)

    def _on_ok(self) -> None:
        if not self.title_edit.text().strip():
            QMessageBox.warning(self, "缺少书名", "请填写书名。")
            return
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
            if not (Path(d) / "metadata.db").is_file():
                QMessageBox.warning(self, "提示", "该目录下未找到 metadata.db，请确认是否选对了书库根目录。")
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
        self.cfg.set("viewer_path", self.viewer_edit.text().strip())
        self.cfg.set("calibre_library_dir", self.lib_edit.text().strip())
        self.cfg.set("data_dir", self.dir_edit.text().strip())
        self.cfg.set("max_session_minutes", int(self.max_spin.value()))
        self.cfg.set("min_save_seconds", int(self.min_spin.value()))
        self.cfg.save()
        self.accept()
