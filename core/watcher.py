"""core/watcher.py — 净化 Qt 环境变量后拉起原版 ebook-viewer.exe 并后台静默计时。"""

from __future__ import annotations

import os
import subprocess
import time
import zipfile
from pathlib import Path
from typing import Dict, Optional, Tuple
from xml.etree import ElementTree as ET

from core.calibre_reader import lookup_book_meta_readonly
from core.models import SessionRecord

_STRIP_ENV_KEYS = {
    "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "QT_QPA_PLATFORM",
    "QML2_IMPORT_PATH", "QML_IMPORT_PATH", "QT_STYLE_OVERRIDE",
    "QT_SCREEN_SCALE_FACTORS", "QT_SCALE_FACTOR", "QT_AUTO_SCREEN_SCALE_FACTOR",
    "QT_FONT_DPI", "PYTHONHOME", "PYTHONPATH", "PYTHONUSERBASE",
    "VIRTUAL_ENV", "LD_LIBRARY_PATH",
}


def build_clean_env() -> Dict[str, str]:
    """剥离当前 PyQt6/Python 环境变量，防止 Calibre 自带 Qt 启动冲突。"""
    env: Dict[str, str] = {}
    for k, v in os.environ.items():
        if k.upper() in _STRIP_ENV_KEYS:
            continue
        if k.upper().startswith("QT_") and k.upper() != "QT_DEVICE_PIXEL_RATIO":
            continue
        env[k] = v

    path_key = next((k for k in env if k.upper() == "PATH"), "PATH")
    raw_path = env.get(path_key, "")
    if raw_path:
        cleaned = []
        for part in raw_path.split(os.pathsep):
            low = part.lower()
            if "pyqt6" in low or "qt6\\bin" in low or "qt6/bin" in low:
                continue
            cleaned.append(part)
        env[path_key] = os.pathsep.join(cleaned)
    return env


def extract_book_meta(book_path: Path, calibre_library_dir: str = "") -> Tuple[str, str, str]:
    """优先只读查询 Calibre metadata.db，未命中时回退至 EPUB OPF 或文件名。"""
    p = Path(book_path)
    ext = p.suffix.lstrip(".").upper() or "未知"
    title = p.stem if p.stem else "未命名书籍"
    author = ""

    ro_meta = lookup_book_meta_readonly(p, library_dir=calibre_library_dir)
    if ro_meta is not None:
        ro_title, ro_author, _ = ro_meta
        return ro_title, ro_author, ext

    if p.exists() and p.is_file() and p.suffix.lower() == ".epub":
        try:
            with zipfile.ZipFile(p, "r") as zf:
                c_root = ET.fromstring(zf.read("META-INF/container.xml"))
                rf = c_root.find(".//{urn:oasis:names:tc:opendocument:xmlns:container}rootfile")
                opf_path = rf.attrib.get("full-path", "") if rf is not None else ""
                if opf_path and opf_path in zf.namelist():
                    o_root = ET.fromstring(zf.read(opf_path))
                    dc_ns = "{http://purl.org/dc/elements/1.1/}"
                    t_el = o_root.find(f".//{dc_ns}title")
                    if t_el is not None and t_el.text and t_el.text.strip():
                        title = t_el.text.strip()
                    creators = [e.text.strip() for e in o_root.findall(f".//{dc_ns}creator") if e.text and e.text.strip()]
                    if creators:
                        author = ", ".join(creators)
        except Exception:
            pass
    return title, author, ext


def run_and_track(
    viewer_exe: Path,
    book_path: Path,
    max_minutes: int = 240,
    min_save_seconds: int = 10,
    title_override: str = "",
    author_override: str = "",
    status: str = "在读",
    calibre_library_dir: str = "",
) -> Optional[SessionRecord]:
    ro_meta = lookup_book_meta_readonly(book_path, library_dir=calibre_library_dir)
    tags = ro_meta[2] if ro_meta is not None else ""
    title, author, fmt = extract_book_meta(book_path, calibre_library_dir=calibre_library_dir)
    title = title_override.strip() or title
    author = author_override.strip() or author

    start_ts = int(time.time())
    proc = subprocess.Popen(
        [str(viewer_exe), str(book_path)],
        env=build_clean_env(),
        cwd=str(viewer_exe.parent),
    )

    max_sec = max(60, int(max_minutes) * 60)
    capped_by_timeout = False
    exit_code: Optional[int] = None
    while True:
        exit_code = proc.poll()
        if exit_code is not None:
            break
        if int(time.time()) - start_ts >= max_sec:
            capped_by_timeout = True
            break
        time.sleep(1.0)

    raw_sec = max(0, int(time.time()) - start_ts)
    if raw_sec < max(0, int(min_save_seconds)) and not capped_by_timeout:
        return None

    was_capped = capped_by_timeout or raw_sec > max_sec
    effective_sec = min(raw_sec, max_sec)
    notes = []
    if was_capped:
        notes.append(f"[超出单次上限{max_minutes}分钟已自动截断]")
    if exit_code is not None and exit_code != 0:
        notes.append(f"[阅读器异常退出(code={exit_code})]")

    return SessionRecord(
        id=None, book_path=str(book_path), title=title, author=author,
        source_format=fmt, start_ts=start_ts, end_ts=start_ts + effective_sec,
        duration_sec=effective_sec, status=status or "在读",
        tags=tags, notes=" ".join(notes),
        record_mode="auto_capped" if was_capped else "auto_viewer",
    )
