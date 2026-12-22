"""
features/bookshelf_3d/__init__.py — 可插拔玩法 3：参数化 Three.js 3D 互动书架。
想卸载这个玩法？直接删除整个 bookshelf_3d 文件夹（或改名为 _bookshelf_3d）即可！
"""

from __future__ import annotations

import traceback
import webbrowser

from features.bookshelf_3d.builder import build_bookshelf_page


def register_feature(ctx) -> None:
    from PyQt6.QtWidgets import QMessageBox

    def open_bookshelf() -> None:
        try:
            data_dir = ctx.cfg.data_dir_path()
            out_html = data_dir / "bookshelf_3d.html"
            build_bookshelf_page(
                ctx.store,
                out_html,
                cache_root=data_dir / "book_assets",
                calibre_library_dir=str(ctx.cfg.get("calibre_library_dir", "")),
            )
            webbrowser.open(out_html.resolve().as_uri())
        except Exception:
            QMessageBox.critical(ctx, "打开 3D 书架失败", traceback.format_exc())

    ctx.add_toolbar_button(
        "打开 3D 互动书架",
        open_bookshelf,
        style="background-color:#B45309; color:white; font-weight:bold; padding:6px 12px;",
    )
