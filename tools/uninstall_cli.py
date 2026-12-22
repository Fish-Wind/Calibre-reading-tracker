"""
tools/uninstall_cli.py — 交互式完整卸载入口（默认保留你的阅读数据，避免误删）。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import ConfigStore
from core.uninstaller import run_uninstall


def main() -> int:
    cfg = ConfigStore()
    print("=== Calibre Reading Tracker Uninstaller ===")
    print(f"Program folder : {ROOT}")
    print(f"Data folder    : {cfg.data_dir_path()}")
    print()
    print("This will remove:")
    print("  1. Windows 'Open With' menu entry")
    print("  2. Desktop shortcut (Calibre 阅读账本.lnk)")
    print()
    choice = input("Also DELETE all reading data/history folder? (y/N): ").strip().lower()
    remove_data = choice in ("y", "yes")

    res = run_uninstall(remove_data=remove_data)
    print()
    for item in res["removed"]:
        print(f"[REMOVED] {item}")
    for item in res["skipped"]:
        print(f"[KEPT]    {item}")
    print()
    print("To finish removing the program itself, you can now safely delete this folder:")
    print(f"  {ROOT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
