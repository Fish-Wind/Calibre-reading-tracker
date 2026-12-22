"""core/models.py — 阅读记录数据结构、状态常量与时间格式化。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional

STATUS_OPTIONS = ["在读", "读完", "完结", "搁置", "想读"]
COMPLETED_STATUSES = {"读完", "完结"}
FORMAT_OPTIONS = ["EPUB", "AZW3", "MOBI", "PDF", "KFX", "FB2", "TXT", "纸质书", "手动补录"]


@dataclass
class SessionRecord:
    id: Optional[int]
    book_path: str
    title: str
    author: str
    source_format: str
    start_ts: int
    end_ts: int
    duration_sec: int
    status: str = "在读"
    tags: str = ""
    notes: str = ""
    record_mode: str = "manual"
    library_dir: str = ""
    calibre_book_id: str = ""

    @property
    def date_str(self) -> str:
        return ts_to_date_str(self.start_ts)


def ts_to_date_str(ts: int) -> str:
    return datetime.fromtimestamp(int(ts)).strftime("%Y-%m-%d") if ts else ""


def ts_to_datetime_str(ts: int) -> str:
    return datetime.fromtimestamp(int(ts)).strftime("%Y-%m-%d %H:%M:%S") if ts else ""


def format_duration(seconds: int) -> str:
    total_min = max(0, int(round(seconds / 60)))
    hours, mins = divmod(total_min, 60)
    if hours > 0 and mins > 0:
        return f"{hours}小时{mins}分"
    if hours > 0:
        return f"{hours}小时"
    return f"{mins}分钟"
