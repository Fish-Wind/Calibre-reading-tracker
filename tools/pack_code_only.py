"""
tools/pack_code_only.py — 一键打包“纯源码（绝对不含任何隐私数据）”。
强行跳过所有数据库、个人配置文件、导出报告、生成后的 3D 页面与缓存文件，
确保打包上传给 AI 修改时零隐私泄露。
"""

from __future__ import annotations

import zipfile
from datetime import datetime
from pathlib import Path

EXCLUDE_DIR_NAMES = {"__pycache__", ".git", ".venv", "venv", "dist", "build", "data", "private", "exports", "backup", "book_assets"}
EXCLUDE_EXTS = {".sqlite", ".sqlite3", ".db", ".db-wal", ".db-shm", ".csv", ".log", ".bak", ".tmp", ".lnk", ".zip"}
EXCLUDE_FILENAMES = {
    "config.json",
    "bookshelf_3d.html",
    "reading_tracker.sqlite",
    "reading_tracker.db",
}


def should_skip(rel_path: Path) -> bool:
    if any(part.lower() in EXCLUDE_DIR_NAMES for part in rel_path.parts):
        return True
    name_low = rel_path.name.lower()
    if name_low in EXCLUDE_FILENAMES:
        return True
    if rel_path.suffix.lower() in EXCLUDE_EXTS:
        return True
    if name_low.startswith("reading_report_") or name_low.startswith("reading_log_"):
        return True
    return False


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_zip = root / f"CalibreReadingTracker_CODE_ONLY_{stamp}.zip"

    included = []
    skipped = []
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for item in sorted(root.rglob("*")):
            if not item.is_file() or item == out_zip:
                continue
            rel = item.relative_to(root)
            if should_skip(rel):
                skipped.append(str(rel))
                continue
            zf.write(item, arcname=Path("CalibreReadingTracker") / rel)
            included.append(str(rel))

    print(f"[OK] Code-only ZIP created: {out_zip}")
    print(f"[OK] Included files: {len(included)} | Skipped private/temp files: {len(skipped)}")
    if skipped:
        print("Skipped list:")
        for s in skipped:
            print(f"  - {s}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
