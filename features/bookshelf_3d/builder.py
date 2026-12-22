"""
features/bookshelf_3d/builder.py — 把书目数据、拆解贴图与胡桃木书架纯参数合成到离线 Three.js 页面。
所有真实书目与封面缓存只写入外部数据目录（默认 %APPDATA%/CalibreReadingTracker/），代码目录零隐私数据。
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.book_assets import ensure_book_assets
from core.models import format_duration
from core.store import ReadingStore

SAMPLE_BOOKS = [
    {"rank": 1, "title": "示例书籍 A", "author": "作者甲", "format": "EPUB", "status": "在读", "is_completed": False, "sessions": 4, "total_sec": 7200, "notes": "书架根据书本数量自动加列、加层；滚轮上下、Shift+滚轮左右或拖拽浏览。", "book_path": ""},
    {"rank": 2, "title": "示例书籍 B", "author": "作者乙", "format": "EPUB", "status": "已完结", "is_completed": True, "sessions": 3, "total_sec": 5400, "notes": "点击书本抽拉并翻看封面、封底。", "book_path": ""},
    {"rank": 3, "title": "示例书籍 C", "author": "作者丙", "format": "PDF", "status": "已完结", "is_completed": True, "sessions": 2, "total_sec": 3600, "notes": "双击书本查看三面封面拆解细节。", "book_path": ""},
    {"rank": 4, "title": "示例书籍 D", "author": "作者丁", "format": "EPUB", "status": "在读", "is_completed": False, "sessions": 1, "total_sec": 1800, "notes": "记录真实阅读会话后自动替换示例数据。", "book_path": ""},
]


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def load_shelf_params(params_path: Optional[Path] = None) -> Dict[str, Any]:
    target = Path(params_path) if params_path else (_repo_root() / "assets" / "bookshelf_params.json")
    return json.loads(target.read_text(encoding="utf-8"))


def _png_to_data_uri(path_str: str) -> str:
    if not path_str:
        return ""
    p = Path(path_str)
    if not p.is_file():
        return ""
    return "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode("ascii")


def _serialize_books(
    rankings: List[Dict[str, Any]],
    cache_root: Path,
    calibre_library_dir: str = "",
) -> List[Dict[str, Any]]:
    src = rankings if rankings else SAMPLE_BOOKS
    out: List[Dict[str, Any]] = []
    for idx, b in enumerate(src):
        raw_path = str(b.get("book_path") or "").strip()
        bp = Path(raw_path) if raw_path else None
        manifest = ensure_book_assets(
            book_path=bp,
            title=str(b.get("title") or f"未命名_{idx + 1}"),
            author=str(b.get("author") or ""),
            source_format=str(b.get("format") or "EPUB"),
            cache_root=cache_root,
            calibre_library_dir=calibre_library_dir,
        )
        out.append({
            "id": manifest.book_id,
            "rank": int(b.get("rank", idx + 1)),
            "title": manifest.clean_title,
            "raw_title": manifest.raw_title,
            "subtitle": manifest.subtitle,
            "author": manifest.author or "未知作者",
            "publisher": manifest.publisher,
            "isbn": manifest.isbn,
            "format": manifest.source_format,
            "status": str(b.get("status") or "在读"),
            "is_completed": bool(b.get("is_completed", False)),
            "sessions": int(b.get("sessions", 1)),
            "total_sec": int(b.get("total_sec", 0)),
            "duration_text": format_duration(int(b.get("total_sec", 0))),
            "notes": str(b.get("notes") or ""),
            "cover_source": manifest.cover_source,
            "dominant_hex": manifest.dominant_hex,
            "accent_hex": manifest.accent_hex,
            "spine_ratio": float(manifest.spine_ratio),
            "warnings": manifest.warnings,
            "front_uri": _png_to_data_uri(manifest.front_png),
            "spine_uri": _png_to_data_uri(manifest.spine_png),
            "back_uri": _png_to_data_uri(manifest.back_png),
        })
    return out


def build_bookshelf_page(
    store: ReadingStore,
    output_path: Path,
    cache_root: Optional[Path] = None,
    calibre_library_dir: str = "",
    params_path: Optional[Path] = None,
    books_override: Optional[List[Dict[str, Any]]] = None,
) -> Path:
    here = Path(__file__).resolve().parent
    html_tpl = (here / "index.html").read_text(encoding="utf-8")
    css_text = (here / "style.css").read_text(encoding="utf-8")
    js_text = (here / "app.js").read_text(encoding="utf-8")
    vendor_three = here / "vendor" / "three.min.js"
    three_js = vendor_three.read_text(encoding="utf-8") if vendor_three.is_file() else ""

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    eff_cache = Path(cache_root) if cache_root else (out.parent / "book_assets")
    eff_cache.mkdir(parents=True, exist_ok=True)

    rankings = books_override if books_override is not None else store.get_book_rankings("全部")
    shelf_params = load_shelf_params(params_path)
    serialized_books = _serialize_books(rankings, cache_root=eff_cache, calibre_library_dir=calibre_library_dir)

    hint = (
        "当前账本为空，先展示示例书目供试玩；记录真实书籍后自动同步并生成封面贴图"
        if not rankings
        else f"已同步 {len(serialized_books)} 本书目 · 纯 Three.js 参数化胡桃木书架"
    )

    page = (
        html_tpl
        .replace("/*__STYLE__*/", css_text)
        .replace("/*__THREE_JS__*/", three_js)
        .replace("/*__SCRIPT__*/", js_text)
        .replace("__SHELF_PARAMS_JSON__", json.dumps(shelf_params, ensure_ascii=False))
        .replace("__BOOKS_JSON__", json.dumps(serialized_books, ensure_ascii=False))
        .replace("__STATUS_HINT__", hint)
    )
    out.write_text(page, encoding="utf-8")
    return out
