"""
core/uninstaller.py — 完整卸载工具（不限于移除右键，还能清理桌面快捷方式，并询问是否保留阅读数据）。
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Dict, List

from core.config import ConfigStore
from core.win_register import unregister_open_with


def find_desktop_shortcut() -> Path:
    desktop = Path.home() / "Desktop"
    return desktop / "Calibre 阅读账本.lnk"


def remove_desktop_shortcut() -> bool:
    lnk = find_desktop_shortcut()
    if lnk.exists():
        lnk.unlink()
        return True
    return False


def run_uninstall(remove_data: bool = False) -> Dict[str, List[str]]:
    """执行完整卸载：1. 移除右键打开方式 2. 删除桌面快捷方式 3. 可选清理外部隐私数据目录。"""
    removed: List[str] = []
    skipped: List[str] = []

    if os.name == "nt":
        unregister_open_with()
        removed.append("Windows 右键“打开方式”注册表项")
        if remove_desktop_shortcut():
            removed.append("桌面快捷方式（Calibre 阅读账本.lnk）")
        else:
            skipped.append("桌面快捷方式（未找到）")
    else:
        skipped.append("非 Windows 系统，跳过注册表与桌面快捷方式")

    cfg = ConfigStore()
    data_dir = cfg.data_dir_path()
    if remove_data:
        if data_dir.exists():
            shutil.rmtree(data_dir, ignore_errors=True)
            removed.append(f"外部阅读数据目录（{data_dir}）")
        else:
            skipped.append("外部阅读数据目录（不存在）")
    else:
        skipped.append(f"已保留你的阅读数据目录：{data_dir}")

    return {"removed": removed, "skipped": skipped}
