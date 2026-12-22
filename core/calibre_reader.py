"""core/calibre_reader.py — Calibre 书库 metadata.db 严格只读访问与诊断模块。

只使用 SQLite 只读 URI 模式（mode=ro）与 PRAGMA query_only = ON，
绝不写入、修改或锁住 Calibre 书库数据库。
"""

from __future__ import annotations

import logging
import os
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote

logger = logging.getLogger(__name__)


@dataclass
class LibraryBookItem:
    book_id: int
    title: str
    author: str
    tags: str
    rel_path: str
    library_dir: str
    formats: List[Tuple[str, Path]] = field(default_factory=list)
    default_format: str = ""
    default_path: Optional[Path] = None


@dataclass
class MetaLookupResult:
    """区分三种只读查询状态：library_hit / outside_library / library_error。"""

    status: str  # "library_hit" | "outside_library" | "library_error"
    title: str = ""
    author: str = ""
    tags: str = ""
    library_dir: str = ""
    book_id: str = ""
    diagnostic: str = ""

    @property
    def is_hit(self) -> bool:
        return self.status == "library_hit"


def _norm_abs(path: Path) -> str:
    return os.path.normcase(os.path.normpath(str(Path(path).expanduser().resolve())))


def _normalize_rel_path(book_path: Path, lib_root: Path) -> Optional[str]:
    """Windows 大小写与分隔符安全归一化，返回相对于书库根目录的 POSIX 路径。"""
    book_norm = _norm_abs(book_path.parent)
    root_norm = _norm_abs(lib_root)
    if book_norm == root_norm:
        return ""
    sep_root = root_norm if root_norm.endswith(os.sep) else root_norm + os.sep
    if not book_norm.startswith(sep_root):
        return None
    rel = os.path.relpath(str(Path(book_path).expanduser().resolve().parent), str(lib_root.resolve()))
    return rel.replace("\\", "/")


def detect_calibre_library() -> str:
    """尝试探测常见的 Calibre 书库目录（包含 metadata.db 的目录）。"""
    env_lib = os.environ.get("CALIBRE_LIBRARY_DIR", "").strip()
    if env_lib and (Path(env_lib).expanduser() / "metadata.db").is_file():
        return str(Path(env_lib).expanduser().resolve())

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


def validate_calibre_library(library_dir: str) -> Tuple[bool, Optional[Path], str]:
    """校验指定目录是否包含可读的 Calibre metadata.db（严格只读探测）。"""
    raw = (library_dir or "").strip()
    if not raw:
        return False, None, "未指定 Calibre 书库目录。"
    lib_path = Path(raw).expanduser().resolve()
    if not lib_path.exists():
        return False, None, f"书库目录不存在：{lib_path}"
    if not lib_path.is_dir():
        return False, None, f"所选路径不是文件夹：{lib_path}"
    db_path = lib_path / "metadata.db"
    if not db_path.is_file():
        return False, None, f"该目录下未找到 metadata.db：{lib_path}"

    conn: Optional[sqlite3.Connection] = None
    try:
        conn = _connect_readonly(db_path)
        conn.execute("SELECT id FROM books LIMIT 1").fetchall()
        return True, db_path, f"书库校验通过（只读）：{db_path}"
    except sqlite3.Error as exc:
        msg = f"metadata.db 不可读或已损坏：{db_path} ({exc})"
        logger.warning(msg)
        return False, db_path, msg
    finally:
        if conn is not None:
            conn.close()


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
    except sqlite3.Error as exc:
        logger.warning("读取书目标签失败 (book_id=%s): %s", book_id, exc)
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
    except sqlite3.Error as exc:
        logger.warning("读取书目作者失败 (book_id=%s): %s", book_id, exc)
        return ""


def _resolve_book_formats(
    conn: sqlite3.Connection,
    lib_root: Path,
    book_id: int,
    rel_dir: str,
) -> List[Tuple[str, Path]]:
    formats: List[Tuple[str, Path]] = []
    book_folder = lib_root / rel_dir if rel_dir else lib_root
    try:
        rows = conn.execute(
            "SELECT format, name FROM data WHERE book = ? ORDER BY id",
            (book_id,),
        ).fetchall()
    except sqlite3.Error as exc:
        logger.warning("读取书目格式列表失败 (book_id=%s): %s", book_id, exc)
        return formats

    dir_files: Optional[Dict[str, Path]] = None
    for row in rows:
        fmt = (row["format"] or "").strip().upper()
        name = (row["name"] or "").strip()
        if not fmt or not name:
            continue
        candidate = book_folder / f"{name}.{fmt.lower()}"
        if candidate.is_file():
            formats.append((fmt, candidate.resolve()))
            continue
        # Windows 大小写或扩展名大小写兜底
        if dir_files is None and book_folder.is_dir():
            try:
                dir_files = {p.name.lower(): p.resolve() for p in book_folder.iterdir() if p.is_file()}
            except OSError:
                dir_files = {}
        matched = (dir_files or {}).get(f"{name}.{fmt}".lower())
        if matched is not None:
            formats.append((fmt, matched))
    return formats


def lookup_book_meta_with_diagnostics(
    book_path: Path,
    library_dir: str = "",
) -> MetaLookupResult:
    """只读查询书籍在 Calibre metadata.db 中的元数据，返回明确三态与诊断信息。"""
    db_path = find_calibre_db(book_path=book_path, library_dir=library_dir)
    if db_path is None:
        return MetaLookupResult(
            status="outside_library",
            diagnostic="未找到关联的 Calibre metadata.db，已安全回退为本地元数据解析。",
        )

    book_resolved = Path(book_path).expanduser().resolve()
    lib_root = db_path.parent.resolve()
    rel_dir = _normalize_rel_path(book_resolved, lib_root)
    if rel_dir is None:
        return MetaLookupResult(
            status="outside_library",
            library_dir=str(lib_root),
            diagnostic=f"书籍不在当前 Calibre 书库目录内（{lib_root}），已安全回退。",
        )

    fmt = book_resolved.suffix.lstrip(".").upper()
    conn: Optional[sqlite3.Connection] = None
    try:
        conn = _connect_readonly(db_path)
        row = conn.execute(
            """
            SELECT id, title, author_sort
            FROM books
            WHERE path = ? OR LOWER(REPLACE(path, '\\', '/')) = LOWER(?)
            LIMIT 1
            """,
            (rel_dir, rel_dir),
        ).fetchone()
        if row is None and fmt:
            row = conn.execute(
                """
                SELECT b.id, b.title, b.author_sort
                FROM books b
                JOIN data d ON d.book = b.id
                WHERE (b.path = ? OR LOWER(REPLACE(b.path, '\\', '/')) = LOWER(?))
                  AND UPPER(d.format) = ?
                LIMIT 1
                """,
                (rel_dir, rel_dir, fmt),
            ).fetchone()
        if row is None:
            return MetaLookupResult(
                status="outside_library",
                library_dir=str(lib_root),
                diagnostic=f"书库目录匹配但 metadata.db 未收录该路径（{rel_dir}），已安全回退。",
            )

        book_id = int(row["id"])
        title = (row["title"] or "").strip()
        authors = _fetch_book_authors(conn, book_id) or (row["author_sort"] or "").strip()
        tags = _fetch_book_tags(conn, book_id)
        if not title:
            return MetaLookupResult(
                status="outside_library",
                library_dir=str(lib_root),
                book_id=str(book_id),
                diagnostic=f"metadata.db 中记录 id={book_id} 缺少书名，已安全回退。",
            )
        return MetaLookupResult(
            status="library_hit",
            title=title,
            author=authors,
            tags=tags,
            library_dir=str(lib_root),
            book_id=str(book_id),
            diagnostic=f"已命中 Calibre 书库元数据（id={book_id}）。",
        )
    except sqlite3.Error as exc:
        msg = f"读取 Calibre metadata.db 失败（{db_path}）：{exc}"
        logger.warning(msg)
        return MetaLookupResult(
            status="library_error",
            library_dir=str(lib_root),
            diagnostic=msg,
        )
    finally:
        if conn is not None:
            conn.close()


def lookup_book_meta_readonly(
    book_path: Path,
    library_dir: str = "",
) -> Optional[Tuple[str, str, str]]:
    """兼容旧调用方：库内命中时返回 (书名, 作者, 标签)，否则返回 None。"""
    res = lookup_book_meta_with_diagnostics(book_path, library_dir=library_dir)
    if res.is_hit:
        return res.title, res.author, res.tags
    return None


def list_library_books_with_diagnostics(
    library_dir: str,
    limit: int = 500,
    keyword: str = "",
) -> Tuple[List[LibraryBookItem], str, str]:
    """只读列出 Calibre 书库书籍及可用格式绝对路径，附带明确状态与诊断信息。

    status: "ok" | "missing_db" | "library_error"
    """
    ok, db_path, msg = validate_calibre_library(library_dir)
    if not ok or db_path is None:
        status = "library_error" if db_path is not None else "missing_db"
        return [], status, msg

    lib_root = db_path.parent.resolve()
    kw = (keyword or "").strip().lower()
    conn: Optional[sqlite3.Connection] = None
    results: List[LibraryBookItem] = []
    try:
        conn = _connect_readonly(db_path)
        rows = conn.execute(
            "SELECT id, title, author_sort, path FROM books ORDER BY id DESC LIMIT ?",
            (max(1, int(limit)),),
        ).fetchall()
        for row in rows:
            book_id = int(row["id"])
            title = (row["title"] or "").strip()
            author = _fetch_book_authors(conn, book_id) or (row["author_sort"] or "").strip()
            tags = _fetch_book_tags(conn, book_id)
            rel_path = (row["path"] or "").replace("\\", "/").strip()
            if kw:
                hay = f"{title} {author} {tags} {rel_path}".lower()
                if kw not in hay:
                    continue
            formats = _resolve_book_formats(conn, lib_root, book_id, rel_path)
            default_fmt, default_path = formats[0] if formats else ("", None)
            results.append(
                LibraryBookItem(
                    book_id=book_id,
                    title=title or "未命名书籍",
                    author=author,
                    tags=tags,
                    rel_path=rel_path,
                    library_dir=str(lib_root),
                    formats=formats,
                    default_format=default_fmt,
                    default_path=default_path,
                )
            )
        return results, "ok", f"已只读加载 {len(results)} 本书目（{lib_root}）。"
    except sqlite3.Error as exc:
        err = f"只读查询书库列表失败（{db_path}）：{exc}"
        logger.warning(err)
        return [], "library_error", err
    finally:
        if conn is not None:
            conn.close()


def list_library_books_readonly(
    library_dir: str,
    limit: int = 500,
    keyword: str = "",
) -> List[LibraryBookItem]:
    """只读列出 Calibre 书库中的 LibraryBookItem（含可用格式路径）。"""
    items, _, _ = list_library_books_with_diagnostics(library_dir, limit=limit, keyword=keyword)
    return items
