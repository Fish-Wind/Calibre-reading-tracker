"""ui/worker.py — 后台线程监听 ebook-viewer.exe 退出，并通过生命周期信号同步记录。"""

from __future__ import annotations

import traceback
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from core.watcher import run_and_track


class ViewerTrackWorker(QThread):
    session_started = pyqtSignal(object)
    session_progress = pyqtSignal(object)
    finished_record = pyqtSignal(object, str)

    def __init__(
        self,
        viewer_exe: Path,
        book_path: Path,
        max_minutes: int,
        min_save_seconds: int,
        title: str = "",
        author: str = "",
        status: str = "在读",
        calibre_library_dir: str = "",
        library_dir_override: str = "",
        calibre_book_id: str = "",
    ):
        super().__init__()
        self.viewer_exe = viewer_exe
        self.book_path = book_path
        self.max_minutes = max_minutes
        self.min_save_seconds = min_save_seconds
        self.title = title
        self.author = author
        self.status = status
        self.calibre_library_dir = calibre_library_dir
        self.library_dir_override = library_dir_override
        self.calibre_book_id = calibre_book_id

    def run(self) -> None:
        try:
            rec = run_and_track(
                viewer_exe=self.viewer_exe,
                book_path=self.book_path,
                max_minutes=self.max_minutes,
                min_save_seconds=self.min_save_seconds,
                title_override=self.title,
                author_override=self.author,
                status=self.status,
                calibre_library_dir=self.calibre_library_dir,
                library_dir_override=self.library_dir_override,
                calibre_book_id=self.calibre_book_id,
                on_started=lambda r: self.session_started.emit(r),
                on_progress=lambda r: self.session_progress.emit(r),
            )
            self.finished_record.emit(rec, "")
        except Exception:
            self.finished_record.emit(None, traceback.format_exc())
