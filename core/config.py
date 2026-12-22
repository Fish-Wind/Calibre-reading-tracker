"""core/config.py — 独立配置管理（隐私数据严格放在源码目录外，如 %APPDATA%/CalibreReadingTracker/）。"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from core.calibre_reader import detect_calibre_library, find_calibre_db

APP_NAME = "CalibreReadingTracker"
APP_VERSION = "0.1.0"
DEFAULT_MAX_SESSION_MINUTES = 240
DEFAULT_MIN_SAVE_SECONDS = 10


def get_default_data_dir() -> Path:
    env_dir = os.environ.get("CALIBRE_TRACKER_DATA_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / APP_NAME
        return Path.home() / "AppData" / "Roaming" / APP_NAME
    return Path.home() / ".local" / "share" / APP_NAME


def detect_ebook_viewer() -> str:
    found = shutil.which("ebook-viewer") or shutil.which("ebook-viewer.exe")
    if found:
        return str(Path(found))

    candidates: List[Path] = []
    if os.name == "nt":
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        candidates.extend([
            Path(pf) / "Calibre2" / "ebook-viewer.exe",
            Path(pf86) / "Calibre2" / "ebook-viewer.exe",
            Path(r"D:\Calibre2\ebook-viewer.exe"),
            Path(r"D:\Calibre Portable\Calibre\ebook-viewer.exe"),
            Path(r"C:\Calibre Portable\Calibre\ebook-viewer.exe"),
        ])
    else:
        candidates.extend([
            Path("/usr/bin/ebook-viewer"),
            Path("/usr/local/bin/ebook-viewer"),
            Path("/Applications/calibre.app/Contents/MacOS/ebook-viewer"),
        ])

    for path in candidates:
        if path.exists():
            return str(path)
    return ""


class ConfigStore:
    """所有个人配置与数据库路径都指向外部数据目录，绝不写入代码目录。"""

    def __init__(self, data_dir: Optional[Union[str, Path]] = None):
        self.base_dir = Path(data_dir).expanduser().resolve() if data_dir else get_default_data_dir()
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.config_path = self.base_dir / "config.json"
        self.data: Dict[str, Any] = self._load()

    def _defaults(self) -> Dict[str, Any]:
        return {
            "data_dir": str(self.base_dir),
            "viewer_path": detect_ebook_viewer(),
            "calibre_library_dir": detect_calibre_library(),
            "max_session_minutes": DEFAULT_MAX_SESSION_MINUTES,
            "min_save_seconds": DEFAULT_MIN_SAVE_SECONDS,
        }

    def _load(self) -> Dict[str, Any]:
        cfg = self._defaults()
        if self.config_path.exists():
            try:
                loaded = json.loads(self.config_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    cfg.update(loaded)
            except Exception:
                pass
        if not cfg.get("viewer_path"):
            cfg["viewer_path"] = detect_ebook_viewer()
        if not cfg.get("calibre_library_dir"):
            cfg["calibre_library_dir"] = detect_calibre_library()
        return cfg

    def save(self) -> None:
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.config_path.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self.data[key] = value

    def data_dir_path(self) -> Path:
        target = Path(self.data.get("data_dir") or self.base_dir).expanduser().resolve()
        target.mkdir(parents=True, exist_ok=True)
        return target

    def db_path(self) -> Path:
        return self.data_dir_path() / "reading_tracker.sqlite"

    def calibre_db_path(self) -> Optional[Path]:
        return find_calibre_db(library_dir=str(self.get("calibre_library_dir", "")))
