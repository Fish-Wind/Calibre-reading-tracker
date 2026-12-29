"""core/models.py — 阅读记录数据结构、状态常量与时间格式化。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

STATUS_OPTIONS = ["在读", "读完", "想读"]
COMPLETED_STATUSES = {"读完", "完结"}
FORMAT_OPTIONS = ["EPUB", "AZW3", "MOBI", "PDF", "KFX", "FB2", "TXT", "纸质书", "手动补录"]
_TAG_SPLIT_RE = re.compile(r"[,，;；]+")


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


@dataclass
class WantToReadBook:
    id: Optional[int]
    book_path: str
    title: str
    author: str = ""
    source_format: str = ""
    added_ts: int = 0
    tags: str = ""
    notes: str = ""
    library_dir: str = ""
    calibre_book_id: str = ""

    @property
    def added_date_str(self) -> str:
        return ts_to_date_str(self.added_ts)


@dataclass
class DailyBookSummary:
    date_str: str
    title: str
    author: str
    source_format: str
    total_duration_sec: int
    status: str
    tags: str
    notes: str
    book_path: str
    sessions: List[SessionRecord]
    first_start_ts: int
    last_start_ts: int
    last_end_ts: int

    @property
    def session_count(self) -> int:
        return len(self.sessions)


def book_day_key(rec: SessionRecord) -> Tuple[str, str]:
    return (rec.date_str, (rec.title or "").strip().lower())


def aggregate_daily_book_sessions(records: List[SessionRecord]) -> List[DailyBookSummary]:
    if not records:
        return []

    groups: Dict[Tuple[str, str], List[SessionRecord]] = {}
    for rec in records:
        key = book_day_key(rec)
        groups.setdefault(key, []).append(rec)

    summaries: List[DailyBookSummary] = []
    for (date_str, _book_key), group in groups.items():
        newest_first = sorted(group, key=lambda r: (-r.start_ts, -(r.id or 0)))
        chronological = sorted(group, key=lambda r: (r.start_ts, r.id or 0))
        latest = newest_first[0]

        author = ""
        for r in newest_first:
            cand = (r.author or "").strip()
            if cand:
                author = cand
                break

        non_empty_paths = [(r.book_path or "").strip() for r in newest_first if (r.book_path or "").strip()]
        book_path = ""
        for p in non_empty_paths:
            try:
                if Path(p).exists():
                    book_path = p
                    break
            except OSError:
                continue
        if not book_path and non_empty_paths:
            book_path = non_empty_paths[0]

        formats: List[str] = []
        seen_formats = set()
        for r in chronological:
            fmt = (r.source_format or "").strip()
            if fmt and fmt not in seen_formats:
                seen_formats.add(fmt)
                formats.append(fmt)

        tags: List[str] = []
        seen_tags_lower = set()
        for r in chronological:
            for token in _TAG_SPLIT_RE.split(r.tags or ""):
                cleaned = token.strip()
                if cleaned and cleaned.lower() not in seen_tags_lower:
                    seen_tags_lower.add(cleaned.lower())
                    tags.append(cleaned)

        notes: List[str] = []
        seen_notes = set()
        for r in chronological:
            note = (r.notes or "").strip()
            if note and note not in seen_notes:
                seen_notes.add(note)
                notes.append(note)

        summaries.append(
            DailyBookSummary(
                date_str=date_str,
                title=(latest.title or "").strip(),
                author=author,
                source_format=" / ".join(formats),
                total_duration_sec=sum(r.duration_sec for r in group),
                status=(latest.status or "").strip() or "在读",
                tags=", ".join(tags),
                notes=" | ".join(notes),
                book_path=book_path,
                sessions=newest_first,
                first_start_ts=min(r.start_ts for r in group),
                last_start_ts=max(r.start_ts for r in group),
                last_end_ts=max(r.end_ts for r in group),
            )
        )

    summaries.sort(
        key=lambda s: (s.date_str, s.last_start_ts, max((r.id or 0) for r in s.sessions)),
        reverse=True,
    )
    return summaries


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
