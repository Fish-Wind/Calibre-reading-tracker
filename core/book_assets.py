"""core/book_assets.py — 只读提取书名/封面元数据并拆解为 front/spine/back 三面贴图与清单。

严格约束：
- 仅读取 Calibre metadata.db（mode=ro）与同目录 cover.jpg，或 EPUB 内部 META-INF/container.xml、
  content.opf 与封面图片二进制，绝不读取任何书籍正文章节（.xhtml/.html）。
- 所有生成的贴图与 manifest.json 仅写入外部缓存目录（默认 %APPDATA%/CalibreReadingTracker/book_assets/）。
"""

from __future__ import annotations

import colorsys
import hashlib
import io
import json
import re
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from xml.etree import ElementTree as ET

from core.calibre_reader import find_calibre_db, lookup_book_meta_readonly

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None  # type: ignore[assignment]

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover
    Image = None  # type: ignore[assignment]
    ImageDraw = None  # type: ignore[assignment]
    ImageFont = None  # type: ignore[assignment]


@dataclass
class BookAssetManifest:
    book_id: str
    raw_title: str
    clean_title: str
    subtitle: str
    author: str
    publisher: str
    isbn: str
    pub_date: str
    language: str
    source_format: str
    source_path: str
    source_mtime_ns: int
    cover_source: str  # "calibre_cover" | "epub_embedded:<href>" | "generated_fallback"
    orig_cover_size: List[int]
    dominant_hex: str
    accent_hex: str
    text_on_spine_hex: str
    spine_ratio: float
    front_png: str
    spine_png: str
    back_png: str
    spread_png: str
    warnings: List[str] = field(default_factory=list)


def clean_book_title(raw: str) -> Tuple[str, str, List[str]]:
    """清洗常见视频/下载文件名噪声，并拆分为 (主标题, 副标题, 告警列表)。"""
    warnings: List[str] = []
    s = (raw or "").strip()
    orig = s

    if "¦" in s:
        s = s.replace("¦", ":")
        warnings.append("Normalized broken-bar separator '¦' to ':'.")

    new_s = re.sub(
        r"\s*[\(\[]\s*\d{3,4}x\d{3,4}[^\)\]]*[\)\]]?\s*$",
        "",
        s,
        flags=re.IGNORECASE,
    ).strip()
    if new_s != s:
        warnings.append("Removed trailing resolution/codec suffix from title.")
        s = new_s

    if ":" in s:
        left, right = s.split(":", 1)
        left, right = left.strip(), right.strip()
        if left:
            return left, right, warnings
    return s or orig or "未命名书籍", "", warnings


def _make_book_id(title: str, book_path: Optional[Path]) -> str:
    seed = f"{(title or '').strip().lower()}|{str(book_path or '').strip().lower()}"
    digest = hashlib.sha1(seed.encode("utf-8", errors="ignore")).hexdigest()[:12]
    slug = re.sub(r"[^a-zA-Z0-9\u4e00-\u9fff]+", "_", (title or "book").strip())[:24].strip("_")
    return f"{slug or 'book'}_{digest}"


def _pick_font(size: int, bold: bool = False):
    candidates = [
        r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
    ]
    for p in candidates:
        if Path(p).is_file():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"


def _hex_to_rgb(hx: str) -> Tuple[int, int, int]:
    h = hx.lstrip("#")
    if len(h) == 6:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return 45, 55, 72


def _luminance(rgb: Tuple[int, int, int]) -> float:
    r, g, b = [c / 255.0 for c in rgb]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _palette_from_title(title: str) -> Tuple[Tuple[int, int, int], Tuple[int, int, int], Tuple[int, int, int]]:
    h = (sum(ord(c) for c in (title or "Book")) % 360) / 360.0
    p = tuple(int(x * 255) for x in colorsys.hsv_to_rgb(h, 0.50, 0.36))
    d = tuple(int(x * 255) for x in colorsys.hsv_to_rgb((h + 0.06) % 1.0, 0.46, 0.23))
    a = tuple(int(x * 255) for x in colorsys.hsv_to_rgb((h + 0.12) % 1.0, 0.62, 0.88))
    return p, d, a  # type: ignore[return-value]


def _extract_palette_from_image(img) -> Tuple[Tuple[int, int, int], Tuple[int, int, int]]:
    """采样封面左侧（书脊折痕边）中位色作为主色，高饱和区域作为强调色。"""
    small = img.convert("RGB").resize((120, 180))
    if np is not None:
        arr = np.asarray(small, dtype=np.float32)
        edge = arr[:, :10, :].reshape(-1, 3)
        dom = tuple(int(x) for x in np.median(edge, axis=0))
        flat = arr.reshape(-1, 3)
        sat = flat.max(axis=1) - flat.min(axis=1)
        mask = sat > max(25.0, float(np.percentile(sat, 85)))
        if mask.any():
            acc = tuple(int(x) for x in np.median(flat[mask], axis=0))
        else:
            acc = (212, 175, 55) if _luminance(dom) < 0.5 else (45, 55, 72)
        return dom, acc  # type: ignore[return-value]

    # Pure-Pillow fallback when numpy is absent
    px = list(small.crop((0, 0, 10, 180)).getdata())
    r = sorted(c[0] for c in px)[len(px) // 2]
    g = sorted(c[1] for c in px)[len(px) // 2]
    b = sorted(c[2] for c in px)[len(px) // 2]
    dom = (int(r), int(g), int(b))
    acc = (212, 175, 55) if _luminance(dom) < 0.5 else (45, 55, 72)
    return dom, acc


def _wrap_text(draw, text: str, font, max_w: int) -> List[str]:
    """中英文混排安全换行，绝不溢出到相邻面。"""
    lines: List[str] = []
    cur = ""
    for ch in text:
        if ch == "\n":
            if cur:
                lines.append(cur)
                cur = ""
            continue
        test = cur + ch
        if draw.textlength(test, font=font) <= max_w or not cur:
            cur = test
        else:
            sp = cur.rfind(" ")
            if sp > len(cur) // 2 and ord(ch) < 128:
                lines.append(cur[:sp].rstrip())
                cur = (cur[sp + 1 :] + ch).lstrip()
            else:
                lines.append(cur)
                cur = ch.lstrip()
    if cur:
        lines.append(cur)
    return lines


def _draw_vertical_spine_label(
    spine_img,
    title: str,
    author: str,
    publisher: str,
    text_hex: str,
    muted_hex: str,
    accent_rgb: Tuple[int, int, int],
) -> None:
    spine_w, H = spine_img.size
    sd = ImageDraw.Draw(spine_img)
    has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in title)
    if has_cjk:
        chars = list(title.strip())[:14]
        y_start, y_end = 92, 520
        step = min(36, max(22, (y_end - y_start) // max(1, len(chars))))
        y = y_start + max(0, (y_end - y_start - step * len(chars)) // 2)
        f_t = _pick_font(min(28, max(20, int(spine_w * 0.36))), bold=True)
        for ch in chars:
            w = sd.textlength(ch, font=f_t)
            sd.text(((spine_w - w) / 2, y), ch, font=f_t, fill=text_hex)
            y += step
    else:
        tmp = Image.new("RGBA", (H - 220, spine_w), (0, 0, 0, 0))
        td = ImageDraw.Draw(tmp)
        f_sp = _pick_font(min(26, max(18, int(spine_w * 0.30))), bold=True)
        label = title if len(title) <= 32 else title[:30] + "…"
        tw = td.textlength(label, font=f_sp)
        td.text(((H - 220 - tw) / 2, (spine_w - 28) / 2), label, font=f_sp, fill=text_hex)
        rot = tmp.rotate(-90, expand=True)
        spine_img.paste(rot, (0, 74), rot)

    if author:
        a_has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in author)
        if a_has_cjk:
            chars = list(author.strip())[:10]
            y_start, y_end = 560, 760
            step = min(24, max(18, (y_end - y_start) // max(1, len(chars))))
            y = y_start + max(0, (y_end - y_start - step * len(chars)) // 2)
            f_a = _pick_font(17, bold=False)
            for ch in chars:
                w = sd.textlength(ch, font=f_a)
                sd.text(((spine_w - w) / 2, y), ch, font=f_a, fill=muted_hex)
                y += step

    if publisher:
        pub_tag = publisher[:2]
        f_p = _pick_font(14, bold=False)
        pw = sd.textlength(pub_tag, font=f_p)
        sd.text(((spine_w - pw) / 2, H - 86), pub_tag, font=f_p, fill=_rgb_to_hex(accent_rgb))


def _read_epub_meta_and_cover(epub_path: Path) -> Dict[str, Any]:
    """严格只读 container.xml、content.opf 和封面图片字节，绝不读取正文 XHTML。"""
    meta: Dict[str, Any] = {
        "title": "",
        "author": "",
        "publisher": "",
        "pub_date": "",
        "isbn": "",
        "language": "",
        "cover_bytes": None,
        "cover_href": "",
        "warnings": [],
    }
    try:
        with zipfile.ZipFile(epub_path, "r") as zf:
            names = zf.namelist()
            if "META-INF/container.xml" not in names:
                meta["warnings"].append("EPUB missing META-INF/container.xml.")
                return meta

            c_root = ET.fromstring(zf.read("META-INF/container.xml"))
            rf = c_root.find(".//{urn:oasis:names:tc:opendocument:xmlns:container}rootfile")
            opf_path = rf.attrib.get("full-path", "") if rf is not None else ""
            if not opf_path or opf_path not in names:
                meta["warnings"].append("EPUB OPF path not found.")
                return meta

            opf_dir = str(Path(opf_path).parent).replace("\\", "/")
            if opf_dir == ".":
                opf_dir = ""

            o_root = ET.fromstring(zf.read(opf_path))
            dc = "{http://purl.org/dc/elements/1.1/}"
            opf = "{http://www.idpf.org/2007/opf}"

            def first_dc(tag: str) -> str:
                el = o_root.find(f".//{dc}{tag}")
                return el.text.strip() if el is not None and el.text else ""

            meta["title"] = first_dc("title")
            creators = [e.text.strip() for e in o_root.findall(f".//{dc}creator") if e.text and e.text.strip()]
            meta["author"] = ", ".join(creators)
            meta["publisher"] = first_dc("publisher")
            meta["pub_date"] = first_dc("date")[:10]
            meta["language"] = first_dc("language")
            ids = [e.text.strip() for e in o_root.findall(f".//{dc}identifier") if e.text and e.text.strip()]
            meta["isbn"] = next((x for x in ids if x.isdigit() and len(x) in (10, 13)), "")

            cover_id = ""
            for m in o_root.findall(f".//{opf}meta"):
                if m.attrib.get("name") == "cover":
                    cover_id = m.attrib.get("content", "")
                    break

            cover_href = ""
            for it in o_root.findall(f".//{opf}item"):
                props = it.attrib.get("properties", "").split()
                if "cover-image" in props:
                    cover_href = it.attrib.get("href", "")
                    break
                if cover_id and it.attrib.get("id") == cover_id:
                    cover_href = it.attrib.get("href", "")

            if cover_href:
                full = f"{opf_dir}/{cover_href}".lstrip("/") if opf_dir else cover_href
                if full in names:
                    meta["cover_bytes"] = zf.read(full)
                    meta["cover_href"] = full

            if meta["cover_bytes"] is None:
                img_names = [
                    n for n in names if n.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))
                ]
                if img_names:
                    cand = next((n for n in img_names if "cover" in n.lower()), img_names[0])
                    meta["cover_bytes"] = zf.read(cand)
                    meta["cover_href"] = cand
                else:
                    meta["warnings"].append("EPUB contains no embedded image; using procedural cover fallback.")
    except Exception as exc:
        meta["warnings"].append(f"EPUB inspection warning: {exc}")
    return meta


def _find_calibre_sidecar_cover(book_path: Path, library_dir: str = "") -> Optional[bytes]:
    db_path = find_calibre_db(book_path=book_path, library_dir=library_dir)
    if db_path is None:
        return None
    cover_file = book_path.parent / "cover.jpg"
    if cover_file.is_file():
        try:
            return cover_file.read_bytes()
        except OSError:
            return None
    return None


def _build_procedural_front(
    front_w: int,
    H: int,
    clean_title: str,
    subtitle: str,
    author: str,
    dom_rgb: Tuple[int, int, int],
    dark_rgb: Tuple[int, int, int],
    acc_rgb: Tuple[int, int, int],
    fmt: str,
):
    img = Image.new("RGB", (front_w, H), dom_rgb)
    d = ImageDraw.Draw(img)
    acc_hex = _rgb_to_hex(acc_rgb)
    d.rectangle([34, 34, front_w - 34, H - 34], outline=acc_hex, width=2)
    d.rectangle([58, 108, 160, 118], fill=acc_hex)
    d.ellipse([front_w - 190, H - 260, front_w + 50, H - 20], fill=dark_rgb, outline=acc_hex, width=2)

    f_badge = _pick_font(20, bold=True)
    f_title = _pick_font(54, bold=True)
    f_sub = _pick_font(28, bold=False)
    f_author = _pick_font(24, bold=False)

    d.text((58, 66), f"{fmt or 'BOOK'} · GENERATED COVER", font=f_badge, fill=acc_hex)
    y = 158
    for line in _wrap_text(d, clean_title, f_title, front_w - 116)[:4]:
        d.text((58, y), line, font=f_title, fill="#FFFFFF")
        y += 66

    if subtitle:
        y += 18
        for line in _wrap_text(d, subtitle, f_sub, front_w - 116)[:3]:
            d.text((58, y), line, font=f_sub, fill=acc_hex)
            y += 38

    d.text((58, H - 102), author or "未知作者", font=f_author, fill="#E5E7EB")
    return img


def _build_back_cover(
    back_w: int,
    H: int,
    clean_title: str,
    author: str,
    publisher: str,
    pub_date: str,
    isbn: str,
    language: str,
    dom_rgb: Tuple[int, int, int],
    acc_rgb: Tuple[int, int, int],
    text_hex: str,
    muted_hex: str,
    cover_source: str,
):
    back_img = Image.new("RGB", (back_w, H), dom_rgb)
    bd = ImageDraw.Draw(back_img)
    acc_hex = _rgb_to_hex(acc_rgb)
    bd.rectangle([36, 36, back_w - 36, H - 36], outline=acc_hex, width=2)

    f_title = _pick_font(38, bold=True)
    y = 88
    for line in _wrap_text(bd, clean_title, f_title, back_w - 128)[:3]:
        bd.text((64, y), line, font=f_title, fill=text_hex)
        y += 48
    if author:
        bd.text((64, y + 10), author, font=_pick_font(24, bold=False), fill=muted_hex)
        y += 52
    bd.rectangle([64, y + 8, 180, y + 14], fill=acc_rgb)
    y += 42

    meta_lines = [
        f"出版社：{publisher}" if publisher else "",
        f"出版日期：{pub_date}" if pub_date else "",
        f"ISBN：{isbn}" if isbn else "",
        f"语言：{language}" if language else "",
        f"封面来源：{cover_source}",
    ]
    f_meta = _pick_font(20, bold=False)
    for line in meta_lines:
        if not line:
            continue
        for wline in _wrap_text(bd, line, f_meta, back_w - 128)[:2]:
            bd.text((64, y), wline, font=f_meta, fill=muted_hex)
            y += 32

    if isbn:
        bx, by, bw, bh = back_w - 240, H - 150, 176, 84
        bd.rectangle([bx, by, bx + bw, by + bh], fill="#FFFFFF")
        for i, ch in enumerate(isbn):
            if not ch.isdigit():
                continue
            x = bx + 12 + i * 11
            w = 2 if int(ch) % 2 == 0 else 4
            bd.rectangle([x, by + 10, x + w, by + bh - 22], fill="#111827")
        bd.text((bx + 20, by + bh - 20), isbn, font=_pick_font(13, bold=False), fill="#111827")
    return back_img


def _load_cached_manifest(manifest_path: Path, source_path_str: str, source_mtime_ns: int) -> Optional[BookAssetManifest]:
    if not manifest_path.is_file():
        return None
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest = BookAssetManifest(**data)
        if manifest.source_path != source_path_str or manifest.source_mtime_ns != source_mtime_ns:
            return None
        for p in (manifest.front_png, manifest.spine_png, manifest.back_png):
            if not p or not Path(p).is_file():
                return None
        return manifest
    except Exception:
        return None


def ensure_book_assets(
    book_path: Optional[Path],
    title: str,
    cache_root: Path,
    author: str = "",
    source_format: str = "",
    calibre_library_dir: str = "",
    force_rebuild: bool = False,
) -> BookAssetManifest:
    """获取并幂等缓存一本书的三面拆解贴图与 manifest.json。"""
    if Image is None or ImageDraw is None:
        raise RuntimeError("Pillow (PIL) is required to generate book cover assets. Run: pip install Pillow")

    bp: Optional[Path] = Path(book_path).expanduser() if book_path else None
    exists = bp is not None and bp.is_file()
    source_path_str = str(bp.resolve()) if exists and bp is not None else ""
    source_mtime_ns = int(bp.stat().st_mtime_ns) if exists and bp is not None else 0

    book_id = _make_book_id(title or (bp.stem if bp else "book"), bp if exists else None)
    out_dir = Path(cache_root).expanduser().resolve() / book_id
    manifest_path = out_dir / "manifest.json"

    if not force_rebuild:
        cached = _load_cached_manifest(manifest_path, source_path_str, source_mtime_ns)
        if cached is not None:
            return cached

    warnings: List[str] = []
    raw_title = (title or (bp.stem if bp else "未命名书籍")).strip()
    eff_author = (author or "").strip()
    publisher = ""
    pub_date = ""
    isbn = ""
    language = ""
    eff_fmt = (source_format or (bp.suffix.lstrip(".").upper() if bp else "") or "EPUB").upper()
    cover_bytes: Optional[bytes] = None
    cover_source = "generated_fallback"

    if exists and bp is not None:
        ro = lookup_book_meta_readonly(bp, library_dir=calibre_library_dir)
        if ro is not None:
            ro_title, ro_author, _ = ro
            if ro_title:
                raw_title = ro_title
            if not eff_author and ro_author:
                eff_author = ro_author
        sidecar = _find_calibre_sidecar_cover(bp, library_dir=calibre_library_dir)
        if sidecar is not None:
            cover_bytes = sidecar
            cover_source = "calibre_cover"

        if bp.suffix.lower() == ".epub":
            em = _read_epub_meta_and_cover(bp)
            warnings.extend(em["warnings"])
            if not raw_title and em["title"]:
                raw_title = em["title"]
            elif em["title"] and ro is None:
                raw_title = em["title"]
            if not eff_author and em["author"]:
                eff_author = em["author"]
            publisher = em["publisher"]
            pub_date = em["pub_date"]
            isbn = em["isbn"]
            language = em["language"]
            if cover_bytes is None and em["cover_bytes"] is not None:
                cover_bytes = em["cover_bytes"]
                cover_source = f"epub_embedded:{em['cover_href']}"

    clean_title, subtitle, title_warnings = clean_book_title(raw_title)
    warnings.extend(title_warnings)

    H = 900
    orig_size = [0, 0]
    if cover_bytes is not None:
        try:
            raw_cover = Image.open(io.BytesIO(cover_bytes)).convert("RGB")
            orig_size = [raw_cover.width, raw_cover.height]
            front_w = max(480, int(round(raw_cover.width * (H / max(1, raw_cover.height)))))
            front_img = raw_cover.resize((front_w, H), Image.Resampling.LANCZOS)
            dom_rgb, acc_rgb = _extract_palette_from_image(front_img)
            dark_rgb = tuple(max(0, c - 28) for c in dom_rgb)
        except Exception as exc:
            warnings.append(f"Cover decode failed, falling back to procedural cover: {exc}")
            cover_bytes = None
            cover_source = "generated_fallback"

    if cover_bytes is None:
        front_w = 600
        orig_size = [front_w, H]
        dom_rgb, dark_rgb, acc_rgb = _palette_from_title(clean_title)
        front_img = _build_procedural_front(
            front_w, H, clean_title, subtitle, eff_author, dom_rgb, dark_rgb, acc_rgb, eff_fmt
        )

    spine_w = max(68, int(round(front_w * 0.14)))
    back_w = front_w
    text_hex = "#F8FAFC" if _luminance(dom_rgb) < 0.52 else "#111827"
    muted_hex = "#CBD5E1" if _luminance(dom_rgb) < 0.52 else "#475569"

    # Spine
    spine_img = Image.new("RGB", (spine_w, H), dom_rgb)
    sd = ImageDraw.Draw(spine_img)
    hinge = tuple(max(0, c - 28) for c in dom_rgb)
    sd.rectangle([0, 0, 3, H], fill=hinge)
    sd.rectangle([spine_w - 4, 0, spine_w, H], fill=hinge)
    sd.rectangle([8, 48, spine_w - 8, 54], fill=acc_rgb)
    sd.rectangle([8, H - 120, spine_w - 8, H - 114], fill=acc_rgb)
    _draw_vertical_spine_label(spine_img, clean_title, eff_author, publisher, text_hex, muted_hex, acc_rgb)

    # Back cover
    back_img = _build_back_cover(
        back_w, H, clean_title, eff_author, publisher, pub_date, isbn, language,
        dom_rgb, acc_rgb, text_hex, muted_hex, cover_source,
    )

    # Spread preview: Back | Spine | Front
    spread_img = Image.new("RGB", (back_w + spine_w + front_w, H), dom_rgb)
    spread_img.paste(back_img, (0, 0))
    spread_img.paste(spine_img, (back_w, 0))
    spread_img.paste(front_img, (back_w + spine_w, 0))

    out_dir.mkdir(parents=True, exist_ok=True)
    front_p = out_dir / "front.png"
    spine_p = out_dir / "spine.png"
    back_p = out_dir / "back.png"
    spread_p = out_dir / "cover_spread.png"
    front_img.save(front_p)
    spine_img.save(spine_p)
    back_img.save(back_p)
    spread_img.save(spread_p)

    manifest = BookAssetManifest(
        book_id=book_id,
        raw_title=raw_title,
        clean_title=clean_title,
        subtitle=subtitle,
        author=eff_author,
        publisher=publisher,
        isbn=isbn,
        pub_date=pub_date,
        language=language,
        source_format=eff_fmt,
        source_path=source_path_str,
        source_mtime_ns=source_mtime_ns,
        cover_source=cover_source,
        orig_cover_size=orig_size,
        dominant_hex=_rgb_to_hex(dom_rgb),
        accent_hex=_rgb_to_hex(acc_rgb),
        text_on_spine_hex=text_hex,
        spine_ratio=round(spine_w / front_w, 3),
        front_png=str(front_p),
        spine_png=str(spine_p),
        back_png=str(back_p),
        spread_png=str(spread_p),
        warnings=warnings,
    )
    manifest_path.write_text(json.dumps(asdict(manifest), ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest
