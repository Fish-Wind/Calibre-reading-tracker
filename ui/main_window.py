"""
ui/main_window.py — 轻量化主窗口外壳（插件容器）。
自身只负责顶部 KPI、核心按钮、后台计时线程与动态挂载 features/ 下的玩法模块。
"""

from __future__ import annotations

import traceback
from datetime import datetime
from pathlib import Path
from typing import Callable, List, Optional

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core.config import APP_VERSION, ConfigStore
from core.exporter import export_csv, export_markdown
from core.feature_loader import load_features
from core.models import SessionRecord, format_duration
from core.store import ReadingStore
from core.watcher import extract_book_meta
from ui.calendar_widget import StatCard
from ui.dialogs import SessionEditDialog, SettingsDialog
from ui.worker import ViewerTrackWorker


class TrackerMainWindow(QMainWindow):
    """主窗口外壳兼插件上下文（ctx）：所有 features/ 模块通过公开方法挂载与联动。"""

    def __init__(self, cfg: ConfigStore, store: ReadingStore, app_dir: Path, icon_path: Path):
        super().__init__()
        self.cfg = cfg
        self.store = store
        self.app_dir = app_dir
        self.icon_path = icon_path
        self._workers: List[ViewerTrackWorker] = []
        self._refresh_hooks: List[Callable[[], None]] = []

        self.setWindowTitle(f"Calibre 计时阅读 v{APP_VERSION} · 模块化阅读平台")
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))
        self.resize(1200, 740)

        self._build_shell()
        loaded, errors = load_features(self, self.app_dir / "features")
        if errors:
            detail = "\n\n".join(f"[{name}]\n{err}" for name, err in errors)
            QMessageBox.warning(self, "部分玩法模块加载失败", detail)
        self.refresh_all()

    def _build_shell(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        self.status_banner = QLabel("")
        self.status_banner.setStyleSheet(
            "background-color: #ECFDF5; color: #065F46; border: 1px solid #A7F3D0; "
            "border-radius: 6px; padding: 6px 10px; font-weight: bold;"
        )
        self.status_banner.setVisible(False)
        root.addWidget(self.status_banner)

        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.card_total = StatCard("总阅读时长")
        self.card_month = StatCard("本月时长")
        self.card_books = StatCard("累计书目 / 完结进度")
        self.card_streak = StatCard("连续阅读天数")
        for c in (self.card_total, self.card_month, self.card_books, self.card_streak):
            kpi_row.addWidget(c)
        root.addLayout(kpi_row)

        self.toolbar_row = QHBoxLayout()
        self.toolbar_row.setSpacing(8)

        btn_read = QPushButton("打开电子书并计时")
        btn_read.setStyleSheet("background-color: #2D6A4F; color: white; font-weight: bold; padding: 6px 12px;")
        btn_read.clicked.connect(self.open_book_and_track)

        btn_add = QPushButton("+ 新增补录")
        btn_add.clicked.connect(self.add_manual_record)

        self.toolbar_row.addWidget(btn_read)
        self.toolbar_row.addWidget(btn_add)

        self.feature_btn_row = QHBoxLayout()
        self.feature_btn_row.setSpacing(8)
        self.toolbar_row.addLayout(self.feature_btn_row)
        self.toolbar_row.addStretch()

        btn_export = QPushButton("导出报告")
        btn_export.clicked.connect(self.open_export_dialog)
        btn_settings = QPushButton("设置与系统集成")
        btn_settings.clicked.connect(self.open_settings)

        self.toolbar_row.addWidget(btn_export)
        self.toolbar_row.addWidget(btn_settings)
        root.addLayout(self.toolbar_row)

        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)

    # ===== 公开给 features/ 插件的注册接口 =====
    def add_feature_tab(self, widget: QWidget, title: str) -> None:
        self.tabs.addTab(widget, title)

    def add_toolbar_button(self, text: str, callback: Callable[[], None], style: str = "") -> QPushButton:
        btn = QPushButton(text)
        if style:
            btn.setStyleSheet(style)
        btn.clicked.connect(callback)
        self.feature_btn_row.addWidget(btn)
        return btn

    def on_refresh(self, callback: Callable[[], None]) -> None:
        self._refresh_hooks.append(callback)

    def refresh_all(self) -> None:
        stats = self.store.summary_stats()
        self.card_total.set_data(format_duration(stats["total_sec"]), f"共 {stats['session_count']} 条记录")
        self.card_month.set_data(format_duration(stats["month_sec"]), "当前自然月")
        self.card_books.set_data(
            f"{stats['book_count']} 本",
            f"已完结 {stats['completed_count']} / 未完结 {stats['ongoing_count']}",
        )
        self.card_streak.set_data(f"{stats['current_streak']} 天", f"最长连续 {stats['longest_streak']} 天")
        for fn in self._refresh_hooks:
            try:
                fn()
            except Exception:
                pass

    # ===== 通用动作 =====
    def add_manual_record(self) -> None:
        lib_dir = str(self.cfg.get("calibre_library_dir", ""))
        dlg = SessionEditDialog(calibre_library_dir=lib_dir, parent=self)
        if dlg.exec() == SessionEditDialog.DialogCode.Accepted:
            self.store.save_session(dlg.build_record())
            self.refresh_all()

    def open_book_and_track(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择电子书", "", "电子书 (*.epub *.azw3 *.mobi *.pdf *.kfx *.fb2 *.txt);;所有文件 (*.*)"
        )
        if path:
            self.start_viewer_worker(Path(path))

    def start_viewer_worker(
        self, book_path: Path, title: str = "", author: str = "", status: str = "在读"
    ) -> None:
        viewer = self.cfg.get("viewer_path", "")
        if not viewer or not Path(viewer).exists():
            QMessageBox.warning(self, "未找到阅读器", "请先在“设置与系统集成”中指定 ebook-viewer.exe 路径。")
            self.open_settings()
            return

        lib_dir = str(self.cfg.get("calibre_library_dir", ""))
        book_title = title or extract_book_meta(book_path, calibre_library_dir=lib_dir)[0]
        self.status_banner.setText(f"正在后台计时：《{book_title}》（关闭 Calibre 阅读器后自动入账）")
        self.status_banner.setVisible(True)

        worker = ViewerTrackWorker(
            viewer_exe=Path(viewer),
            book_path=book_path,
            max_minutes=int(self.cfg.get("max_session_minutes", 240)),
            min_save_seconds=int(self.cfg.get("min_save_seconds", 10)),
            title=title,
            author=author,
            status=status,
            calibre_library_dir=lib_dir,
        )
        worker.finished_record.connect(self._on_worker_done)
        self._workers.append(worker)
        worker.start()

    def _on_worker_done(self, rec: Optional[SessionRecord], err: str) -> None:
        self.status_banner.setVisible(False)
        if err:
            QMessageBox.critical(self, "计时出错", err)
            return
        if rec is not None:
            self.store.save_session(rec)
            self.refresh_all()

    def open_export_dialog(self) -> None:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path, sel = QFileDialog.getSaveFileName(
            self, "导出阅读报告", f"reading_report_{stamp}.md",
            "Markdown 汇总报告 (*.md);;UTF-8 CSV 明细表 (*.csv)",
        )
        if not path:
            return
        try:
            if path.lower().endswith(".csv") or "CSV" in sel:
                out = export_csv(self.store, path if path.lower().endswith(".csv") else path + ".csv")
            else:
                out = export_markdown(self.store, path if path.lower().endswith(".md") else path + ".md")
            QMessageBox.information(self, "导出成功", f"已导出至：\n{out}")
        except Exception:
            QMessageBox.critical(self, "导出失败", traceback.format_exc())

    def open_settings(self) -> None:
        old_db = self.store.db_path
        dlg = SettingsDialog(self.cfg, self.app_dir, self.icon_path, parent=self)
        if dlg.exec() == SettingsDialog.DialogCode.Accepted:
            new_db = self.cfg.db_path()
            if new_db != old_db:
                self.store = ReadingStore(new_db)
            self.refresh_all()
