"""core/store.py — 独立 SQLite 阅读记录、排行榜聚合与完结标记存储层。"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from core.models import COMPLETED_STATUSES, SessionRecord


class ReadingStore:
    def __init__(self, db_path: Union[str, Path]):
        self.db_path = Path(db_path).expanduser().resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS reading_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    book_path TEXT DEFAULT '',
                    title TEXT NOT NULL,
                    author TEXT DEFAULT '',
                    source_format TEXT DEFAULT '',
                    start_ts INTEGER NOT NULL,
                    end_ts INTEGER NOT NULL,
                    duration_sec INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT '在读',
                    tags TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    record_mode TEXT NOT NULL DEFAULT 'manual',
                    library_dir TEXT DEFAULT '',
                    calibre_book_id TEXT DEFAULT ''
                )
                """
            )
            existing_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(reading_sessions)").fetchall()
            }
            if "library_dir" not in existing_cols:
                conn.execute("ALTER TABLE reading_sessions ADD COLUMN library_dir TEXT DEFAULT ''")
            if "calibre_book_id" not in existing_cols:
                conn.execute("ALTER TABLE reading_sessions ADD COLUMN calibre_book_id TEXT DEFAULT ''")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_start_ts ON reading_sessions(start_ts)")
            conn.commit()

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> SessionRecord:
        keys = set(row.keys())
        return SessionRecord(
            id=int(row["id"]),
            book_path=row["book_path"] or "",
            title=row["title"] or "",
            author=row["author"] or "",
            source_format=row["source_format"] or "",
            start_ts=int(row["start_ts"] or 0),
            end_ts=int(row["end_ts"] or 0),
            duration_sec=int(row["duration_sec"] or 0),
            status=row["status"] or "在读",
            tags=row["tags"] or "",
            notes=row["notes"] or "",
            record_mode=row["record_mode"] or "manual",
            library_dir=(row["library_dir"] or "") if "library_dir" in keys else "",
            calibre_book_id=(row["calibre_book_id"] or "") if "calibre_book_id" in keys else "",
        )

    def save_session(self, rec: SessionRecord) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO reading_sessions (
                    book_path, title, author, source_format,
                    start_ts, end_ts, duration_sec, status, tags, notes, record_mode,
                    library_dir, calibre_book_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec.book_path.strip(),
                    (rec.title or "未命名书籍").strip(),
                    rec.author.strip(),
                    rec.source_format.strip(),
                    int(rec.start_ts),
                    int(rec.end_ts),
                    max(0, int(rec.duration_sec)),
                    rec.status.strip() or "在读",
                    rec.tags.strip(),
                    rec.notes.strip(),
                    rec.record_mode.strip() or "manual",
                    rec.library_dir.strip(),
                    str(rec.calibre_book_id or "").strip(),
                ),
            )
            conn.commit()
            return int(cur.lastrowid)

    def update_session(self, rec: SessionRecord) -> bool:
        if rec.id is None:
            raise ValueError("更新记录时 id 不能为空")
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE reading_sessions
                SET book_path = ?, title = ?, author = ?, source_format = ?,
                    start_ts = ?, end_ts = ?, duration_sec = ?,
                    status = ?, tags = ?, notes = ?, record_mode = ?,
                    library_dir = ?, calibre_book_id = ?
                WHERE id = ?
                """,
                (
                    rec.book_path.strip(),
                    (rec.title or "未命名书籍").strip(),
                    rec.author.strip(),
                    rec.source_format.strip(),
                    int(rec.start_ts),
                    int(rec.end_ts),
                    max(0, int(rec.duration_sec)),
                    rec.status.strip() or "在读",
                    rec.tags.strip(),
                    rec.notes.strip(),
                    rec.record_mode.strip() or "manual",
                    rec.library_dir.strip(),
                    str(rec.calibre_book_id or "").strip(),
                    int(rec.id),
                ),
            )
            conn.commit()
            return cur.rowcount > 0

    def delete_session(self, record_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM reading_sessions WHERE id = ?", (int(record_id),))
            conn.commit()
            return cur.rowcount > 0

    def set_book_status(self, title: str, new_status: str) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE reading_sessions SET status = ? WHERE lower(trim(title)) = lower(trim(?))",
                (new_status.strip(), title.strip()),
            )
            conn.commit()
            return cur.rowcount

    def list_sessions(
        self,
        date_filter: Optional[str] = None,
        status_filter: Optional[str] = None,
        keyword: str = "",
    ) -> List[SessionRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM reading_sessions ORDER BY start_ts DESC, id DESC"
            ).fetchall()

        kw = (keyword or "").strip().lower()
        results: List[SessionRecord] = []
        for row in rows:
            rec = self._row_to_record(row)
            if date_filter and rec.date_str != date_filter:
                continue
            if status_filter and status_filter != "全部状态":
                if status_filter == "已完结" and rec.status not in COMPLETED_STATUSES:
                    continue
                if status_filter == "未完结" and rec.status in COMPLETED_STATUSES:
                    continue
                if status_filter not in ("已完结", "未完结") and rec.status != status_filter:
                    continue
            if kw:
                hay = " ".join([rec.title, rec.author, rec.source_format, rec.status, rec.tags, rec.notes]).lower()
                if kw not in hay:
                    continue
            results.append(rec)
        return results

    def get_book_rankings(self, completion_filter: str = "全部") -> List[Dict[str, Any]]:
        books: Dict[str, Dict[str, Any]] = {}
        for r in self.list_sessions():
            key = r.title.strip().lower()
            if not key:
                continue
            if key not in books:
                books[key] = {
                    "title": r.title.strip(),
                    "author": r.author.strip(),
                    "book_path": r.book_path.strip(),
                    "format": r.source_format.strip(),
                    "status": r.status.strip() or "在读",
                    "sessions": 0,
                    "total_sec": 0,
                    "last_ts": r.start_ts,
                    "last_date": r.date_str,
                    "tags": r.tags.strip(),
                    "notes": r.notes.strip(),
                    "library_dir": r.library_dir.strip(),
                    "calibre_book_id": str(r.calibre_book_id or "").strip(),
                }
            b = books[key]
            b["sessions"] += 1
            b["total_sec"] += r.duration_sec
            if not b["author"] and r.author:
                b["author"] = r.author.strip()
            if not b["book_path"] and r.book_path:
                b["book_path"] = r.book_path.strip()
            if not b["format"] and r.source_format:
                b["format"] = r.source_format.strip()
            if not b["library_dir"] and r.library_dir:
                b["library_dir"] = r.library_dir.strip()
            if not b["calibre_book_id"] and r.calibre_book_id:
                b["calibre_book_id"] = str(r.calibre_book_id or "").strip()
            if r.start_ts >= b["last_ts"]:
                b["last_ts"] = r.start_ts
                b["last_date"] = r.date_str
                b["status"] = r.status.strip() or "在读"
                if r.book_path.strip():
                    b["book_path"] = r.book_path.strip()
                if r.notes.strip():
                    b["notes"] = r.notes.strip()

        ranked: List[Dict[str, Any]] = []
        for b in books.values():
            completed = b["status"] in COMPLETED_STATUSES
            b["is_completed"] = completed
            if completion_filter == "已完结" and not completed:
                continue
            if completion_filter == "未完结" and completed:
                continue
            ranked.append(b)

        ranked.sort(key=lambda x: (-x["total_sec"], -x["sessions"], x["title"]))
        for idx, item in enumerate(ranked, start=1):
            item["rank"] = idx
        return ranked

    def daily_totals(self) -> Dict[str, int]:
        totals: Dict[str, int] = {}
        for rec in self.list_sessions():
            if rec.date_str:
                totals[rec.date_str] = totals.get(rec.date_str, 0) + rec.duration_sec
        return totals

    def summary_stats(self, reference_date: Optional[date] = None) -> Dict[str, Any]:
        today = reference_date or date.today()
        month_prefix = today.strftime("%Y-%m")
        records = self.list_sessions()
        rankings = self.get_book_rankings("全部")

        total_sec = sum(r.duration_sec for r in records)
        month_sec = sum(r.duration_sec for r in records if r.date_str.startswith(month_prefix))
        completed_count = sum(1 for b in rankings if b["is_completed"])

        active_dates = set()
        for r in records:
            if r.date_str:
                try:
                    active_dates.add(date.fromisoformat(r.date_str))
                except ValueError:
                    pass

        longest_streak = 0
        run = 0
        prev: Optional[date] = None
        for d in sorted(active_dates):
            run = run + 1 if (prev is not None and d == prev + timedelta(days=1)) else 1
            longest_streak = max(longest_streak, run)
            prev = d

        current_streak = 0
        cursor = today
        if cursor not in active_dates and (cursor - timedelta(days=1)) in active_dates:
            cursor -= timedelta(days=1)
        while cursor in active_dates:
            current_streak += 1
            cursor -= timedelta(days=1)

        return {
            "total_sec": total_sec,
            "month_sec": month_sec,
            "book_count": len(rankings),
            "completed_count": completed_count,
            "ongoing_count": len(rankings) - completed_count,
            "session_count": len(records),
            "current_streak": current_streak,
            "longest_streak": longest_streak,
        }
