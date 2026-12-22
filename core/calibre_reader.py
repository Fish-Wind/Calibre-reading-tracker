"""core/calibre_reader.py — Calibre 书库 metadata.db 严格只读访问模块。

只使用 SQLite 只读 URI 模式（mode=ro）与 PRAGMA query_only = ON，
绝不写入、修改或锁住 Calibre 书库数据库。
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote


def detect_calibre_library() -> str:
    """尝试探测常见的 Calibre 书库目录（包含 metadata.db 的目录）。"""
    home = Path.home()
    candidates: List[Path] = [
        home / "Calibre Library",
        home / "Calibre 书库",
    ]
    if os.name == "nt":
        candidates.extend([
            Path(r"D:\Calibre Library"),
            Path(r"D:\Calibre 书库"),
            Path(r"D:\Calibre Portable\Calibre Library"),
            Path(r"C:\Calibre Portable\Calibre Library"),
        ])
    for path in candidates:
        if (path / "metadata.db").is_file():
            return str(path)
    return ""


def find_calibre_db(book_path: Optional[Path] = None, library_dir: str = "") -> Optional[Path]:
    """优先使用配置好的书库目录；否则从书籍文件向上逐级查找 metadata.db。"""
    if library_dir and library_dir.strip():
        db = Path(library_dir.strip()).expanduser().resolve() / "metadata.db"
        if db.is_file():
            return db

    if book_path is not None:
        p = Path(book_path).expanduser().resolve()
        start = p.parent if p.is_file() or p.suffix else p
        for folder in (start, *start.parents):
            candidate = folder / "metadata.db"
            if candidate.is_file():
                return candidate
    return None


def _connect_readonly(db_path: Path) -> sqlite3.Connection:
    """以严格只读模式打开 SQLite 数据库。"""
    uri = f"file:{quote(db_path.resolve().as_posix(), safe='/:')}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=2.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON;")
    return conn


def _fetch_book_tags(conn: sqlite3.Connection, book_id: int) -> str:
    try:
        rows = conn.execute(
            """
            SELECT t.name
            FROM tags t
            JOIN books_tags_link l ON l.tag = t.id
            WHERE l.book = ?
            ORDER BY t.name COLLATE NOCASE
            """,
            (book_id,),
        ).fetchall()
        return ", ".join(r["name"] for r in rows if r["name"])
    except sqlite3.Error:
        return ""


def _fetch_book_authors(conn: sqlite3.Connection, book_id: int) -> str:
    try:
        rows = conn.execute(
            """
            SELECT a.name
            FROM authors a
            JOIN books_authors_link l ON l.author = a.id
            WHERE l.book = ?
            ORDER BY l.id
            """,
            (book_id,),
        ).fetchall()
        return ", ".join(r["name"] for r in rows if r["name"])
    except sqlite3.Error:
        return ""


def lookup_book_meta_readonly(
    book_path: Path,
    library_dir: str = "",
) -> Optional[Tuple[str, str, str]]:
    """只读查询书籍在 Calibre metadata.db 中的 (书名, 作者, 标签)。

    未命中或数据库不可读时返回 None，不影响外部回退解析。
    """
    db_path = find_calibre_db(book_path=book_path, library_dir=library_dir)
    if db_path is None:
        return None

    book_resolved = Path(book_path).expanduser().resolve()
    lib_root = db_path.parent.resolve()
    try:
        rel_dir = book_resolved.parent.relative_to(lib_root).as_posix()
    except ValueError:
        return None

    fmt = book_resolved.suffix.lstrip(".").upper()
    conn: Optional[sqlite3.Connection] = None
    try:
        conn = _connect_readonly(db_path)
        row = conn.execute(
            "SELECT id, title, author_sort FROM books WHERE path = ? LIMIT 1",
            (rel_dir,),
        ).fetchone()
        if row is None and fmt:
            row = conn.execute(
                """
                SELECT b.id, b.title, b.author_sort
                FROM books b
                JOIN data d ON d.book = b.id
                WHERE b.path = ? AND UPPER(d.format) = ?
                LIMIT 1
                """,
                (rel_dir, fmt),
            ).fetchone()
        if row is None:
            return None

        book_id = int(row["id"])
        title = (row["title"] or "").strip()
        authors = _fetch_book_authors(conn, book_id) or (row["author_sort"] or "").strip()
        tags = _fetch_book_tags(conn, book_id)
        if not title:
            return None
        return title, authors, tags
    except sqlite3.Error:
        return None
    finally:
        if conn is not None:
            conn.close()


def list_library_books_readonly(library_dir: str, limit: int = 500) -> List[Dict[str, str]]:
    """只读列出 Calibre 书库中的书籍基本信息（供后续书架/摆书模块按需调用）。"""
    db_path = find_calibre_db(library_dir=library_dir)
    if db_path is None:
        return []

    conn: Optional[sqlite3.Connection] = None
    results: List[Dict[str, str]] = []
    try:
        conn = _connect_readonly(db_path)
        rows = conn.execute(
            "SELECT id, title, author_sort, path FROM books ORDER BY id DESC LIMIT ?",
            (max(1, int(limit)),),
        ).fetchall()
        for row in rows:
            book_id = int(row["id"])
            results.append({
                "id": str(book_id),
                "title": (row["title"] or "").strip(),
                "author": _fetch_book_authors(conn, book_id) or (row["author_sort"] or "").strip(),
                "tags": _fetch_book_tags(conn, book_id),
                "rel_path": (row["path"] or "").strip(),
            })
        return results
    except sqlite3.Error:
        return []
    finally:
        if conn is not None:
            conn.close()
