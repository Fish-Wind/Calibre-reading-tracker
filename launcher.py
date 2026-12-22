"""
launcher.py — Calibre 计时阅读（v0.1.0）无状态启动总入口。
代码目录保持零隐私数据；所有记录、配置与生成页面都存于外部目录（默认 %APPDATA%/CalibreReadingTracker/）。
"""

from __future__ import annotations

import argparse
import ctypes
import os
import sys
import traceback
from pathlib import Path
from typing import List, Optional

from core.config import ConfigStore
from core.store import ReadingStore
from core.watcher import run_and_track
from core.win_register import create_desktop_shortcut, register_open_with, unregister_open_with


def get_app_dir() -> Path:
    return Path(__file__).resolve().parent


def get_icon_path(app_dir: Path) -> Path:
    return app_dir / "assets" / "app_icon.ico"


def show_native_error(title: str, message: str) -> None:
    if os.name == "nt":
        try:
            ctypes.windll.user32.MessageBoxW(0, message, title, 0x10)
            return
        except Exception:
            pass
    print(f"[{title}]\n{message}", file=sys.stderr)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="CalibreReadingTracker")
    parser.add_argument("book_file", nargs="?", default="")
    parser.add_argument("--book-path", default="")
    parser.add_argument("--title", default="")
    parser.add_argument("--author", default="")
    parser.add_argument("--data-dir", default="")
    parser.add_argument("--viewer-path", default="")
    parser.add_argument("--library-dir", default="")
    parser.add_argument("--max-minutes", type=int, default=0)
    parser.add_argument("--install-windows", action="store_true")
    parser.add_argument("--uninstall-windows", action="store_true")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    try:
        args = build_parser().parse_args(argv)
        app_dir = get_app_dir()
        icon_path = get_icon_path(app_dir)

        if args.install_windows:
            register_open_with(app_dir, icon_path)
            lnk = create_desktop_shortcut(app_dir, icon_path)
            print(f"[OK] Registered Open-With entry and created shortcut: {lnk}")
            return 0

        if args.uninstall_windows:
            unregister_open_with()
            print("[OK] Removed Open-With entry.")
            return 0

        cfg = ConfigStore(args.data_dir or None)
        store = ReadingStore(cfg.db_path())

        target_book = (args.book_path or args.book_file or "").strip()
        if target_book:
            viewer = args.viewer_path.strip() or cfg.get("viewer_path", "")
            if not viewer or not Path(viewer).exists():
                show_native_error(
                    "未找到 Calibre 阅读器",
                    "请先双击桌面“Calibre 阅读账本”→ 设置与系统集成 → 指定 ebook-viewer.exe 路径。",
                )
                return 1
            max_min = args.max_minutes if args.max_minutes > 0 else int(cfg.get("max_session_minutes", 240))
            library_dir = cfg.resolve_calibre_library_dir(args.library_dir)
            resolved_book = Path(target_book).expanduser().resolve()
            from core.calibre_reader import lookup_book_meta_with_diagnostics

            meta_res = lookup_book_meta_with_diagnostics(resolved_book, library_dir=library_dir)
            if meta_res.status != "library_hit":
                print(f"[DIAG:{meta_res.status}] {meta_res.diagnostic}", file=sys.stderr)

            active_id: Optional[int] = None

            def _on_started(srec) -> None:
                nonlocal active_id
                active_id = store.save_session(srec)

            def _on_progress(srec) -> None:
                if active_id is not None:
                    srec.id = active_id
                    store.update_session(srec)

            rec = run_and_track(
                viewer_exe=Path(viewer),
                book_path=resolved_book,
                max_minutes=max_min,
                min_save_seconds=int(cfg.get("min_save_seconds", 10)),
                title_override=args.title,
                author_override=args.author,
                calibre_library_dir=library_dir,
                on_started=_on_started,
                on_progress=_on_progress,
            )
            if rec is None:
                if active_id is not None:
                    store.delete_session(active_id)
            elif active_id is not None:
                rec.id = active_id
                store.update_session(rec)
            else:
                store.save_session(rec)
            return 0

        from PyQt6.QtWidgets import QApplication
        from ui.main_window import TrackerMainWindow

        app = QApplication(sys.argv)
        app.setApplicationName("CalibreReadingTracker")
        app.setStyle("Fusion")
        win = TrackerMainWindow(cfg, store, app_dir, icon_path)
        win.show()
        return app.exec()
    except Exception:
        show_native_error("Calibre 计时阅读运行出错", traceback.format_exc())
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
