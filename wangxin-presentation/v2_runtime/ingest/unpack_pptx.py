# -*- coding: utf-8 -*-
"""中国高校 PPT Skill · 旧 PPTX 逆向解包与高校官方模板视觉资产提取器。

职责边界：
  1. `unpack_pptx()`：提取旧 `.pptx` 或模板的每页正文、原生表格、演讲备注与原始图片，按内容去重并记录页码；
  2. `extract_template_theme()`：仅从高校官方模板 `.pptx` 提取主品牌色（经 WCAG AA 校验）、
     候选校徽（透明 PNG / SVG / 紧凑标）与校园实景图（高宽比接近 16:9 或 4:3），不复用脏占位符。
"""
from __future__ import annotations

import colorsys
import hashlib
import io
import math
import pathlib
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image
from pptx import Presentation

from v2_runtime.core import color_engine as CE
from v2_runtime.ingest.asset_collector import (
    _is_neutral_rgb,
    classify_color_family,
    decide_cover_tier,
    extract_dominant_brand_color,
)

# Office 默认未经定制的配色方案，若幻灯片/母版存在显式品牌 srgbClr 时降低其权重
_OFFICE_DEFAULT_ACCENTS = {
    "#5B9BD5",
    "#ED7D31",
    "#A5A5A5",
    "#FFC000",
    "#4472C4",
    "#70AD47",
    "#0563C1",
    "#954F72",
    "#44546A",
}

_SRGB_RE = re.compile(r'srgbClr\s+val="([0-9A-Fa-f]{6})"')
_SCHEME_RE = re.compile(r'schemeClr\s+val="(accent[1-6]|dk2)"')
_A_NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}


def _shannon_entropy(gray_arr: np.ndarray) -> float:
    hist, _ = np.histogram(gray_arr, bins=256, range=(0, 256))
    total = float(hist.sum())
    if total <= 0:
        return 0.0
    probs = hist[hist > 0] / total
    return float(-(probs * np.log2(probs)).sum())


def _analyze_raster_blob(data: bytes, *, template: bool = True) -> Dict[str, Any]:
    """分析图片尺寸、透明度、熵、色彩复杂度，判断是否属于脏图/装饰条/低清水印底图。"""
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.load()
            w, h = im.size
            fmt = (im.format or "PNG").upper()
            has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
            if not template:
                return {
                    "ok": True, "keep": True, "kind": "image", "format": fmt,
                    "width": w, "height": h, "aspect_ratio": round(w / h, 3),
                    "has_alpha": has_alpha,
                }
            rgba = im.convert("RGBA")
            thumb = rgba.copy()
            thumb.thumbnail((256, 256), Image.Resampling.BILINEAR)
            arr = np.asarray(thumb, dtype=np.float32)
    except Exception as exc:
        return {"ok": False, "keep": False, "reject_reason": f"corrupt_image:{exc}"}

    aspect = w / float(max(h, 1))
    alpha = arr[..., 3]
    opaque_mask = alpha >= 32.0
    opaque_ratio = float(opaque_mask.mean())

    rgb = arr[..., :3]
    gray = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    entropy = _shannon_entropy(gray[opaque_mask] if np.any(opaque_mask) else gray)
    gray_std = float(gray[opaque_mask].std()) if np.any(opaque_mask) else 0.0
    mean_lum = float(gray[opaque_mask].mean()) if np.any(opaque_mask) else 255.0
    rgb_std = float(rgb[opaque_mask].std(axis=0).mean()) if np.any(opaque_mask) else 0.0

    # 判定是否为透明校徽/标识图（单色透明校徽允许较低像素熵，但需具备合理透明镂空结构）
    is_transparent_logo_like = (
        has_alpha
        and 0.03 <= opaque_ratio <= 0.94
        and min(w, h) >= 64
        and max(w, h) >= 100
        and 0.40 <= aspect <= 5.5
    )
    # 判定是否为透明横向书法校名标准字（允许略扁宽高比与 40px+ 高度）
    is_transparent_wordmark_like = (
        has_alpha
        and 0.04 <= opaque_ratio <= 0.85
        and min(w, h) >= 40
        and max(w, h) >= 120
        and 1.85 <= aspect <= 8.0
    )
    is_transparent_brand_like = is_transparent_logo_like or is_transparent_wordmark_like

    # 过滤 1：近乎全透明空白图
    if opaque_ratio < 0.015:
        return {
            "ok": True, "keep": False, "reject_reason": "empty_transparent",
            "width": w, "height": h, "aspect_ratio": round(aspect, 3),
            "has_alpha": has_alpha, "entropy": round(entropy, 3), "format": fmt,
        }

    # 过滤 2：纯色条 / 细长装饰分割线（放行透明横向校名标准字）
    if not is_transparent_wordmark_like and (aspect > 6.0 or aspect < (1.0 / 6.0)) and (min(w, h) < 160 or entropy < 2.5):
        return {
            "ok": True, "keep": False, "reject_reason": "solid_or_decorative_strip",
            "width": w, "height": h, "aspect_ratio": round(aspect, 3),
            "has_alpha": has_alpha, "entropy": round(entropy, 3), "format": fmt,
        }

    # 过滤 3：微小装饰图 / 项目符号 / 小图标（放行透明校徽与校名标准字）
    if not is_transparent_brand_like and (max(w, h) < 200 or min(w, h) < 90):
        return {
            "ok": True, "keep": False, "reject_reason": "tiny_decorative_image",
            "width": w, "height": h, "aspect_ratio": round(aspect, 3),
            "has_alpha": has_alpha, "entropy": round(entropy, 3), "format": fmt,
        }

    # 低熵也可能是白底折线图或标志，只有颜色和亮度都接近均匀才判为底块。
    if not is_transparent_brand_like and rgb_std < 7.5 and gray_std < 7.5:
        return {
            "ok": True, "keep": False, "reject_reason": "solid_or_flat_fill",
            "width": w, "height": h, "aspect_ratio": round(aspect, 3),
            "has_alpha": has_alpha, "entropy": round(entropy, 3), "format": fmt,
        }

    # 过滤 5：低清泛白水印底图
    if not is_transparent_brand_like and (w < 640 and h < 420 and mean_lum > 232.0 and gray_std < 22.0):
        return {
            "ok": True, "keep": False, "reject_reason": "low_res_watermark_bg",
            "width": w, "height": h, "aspect_ratio": round(aspect, 3),
            "has_alpha": has_alpha, "entropy": round(entropy, 3), "format": fmt,
        }

    # 分类保留图像
    if is_transparent_logo_like and max(w, h) <= 2200:
        kind = "logo_candidate"
    elif is_transparent_wordmark_like and max(w, h) <= 2400:
        kind = "wordmark_candidate"
    elif (not has_alpha or opaque_ratio > 0.96) and w >= 720 and h >= 420 and 1.15 <= aspect <= 2.35 and entropy >= 3.6:
        kind = "photo"
    elif entropy >= 2.2:
        kind = "figure"
    else:
        kind = "other"

    # 透明画布可能接近正方形，校徽和校名组合起来的可见区域却是横版。
    visible_aspect = aspect
    if kind == "logo_candidate":
        y, x = np.nonzero(opaque_mask)
        visible_aspect = float(x.max() - x.min() + 1) / float(y.max() - y.min() + 1)

    return {
        "ok": True,
        "keep": True,
        "reject_reason": "",
        "visible_aspect_ratio": round(visible_aspect, 3),
        "width": w,
        "height": h,
        "aspect_ratio": round(aspect, 3),
        "has_alpha": has_alpha,
        "opaque_ratio": round(opaque_ratio, 3),
        "entropy": round(entropy, 3),
        "gray_std": round(gray_std, 2),
        "mean_lum": round(mean_lum, 2),
        "format": fmt,
        "kind": kind,
    }


def _extract_tables_from_shape(shape: Any) -> Optional[Dict[str, Any]]:
    if not getattr(shape, "has_table", False):
        return None
    tbl = shape.table
    rows: List[List[str]] = []
    merges = []
    for row_number, row in enumerate(tbl.rows, 1):
        values = []
        for column, cell in enumerate(row.cells, 1):
            values.append(cell.text.strip().replace("\r\n", "\n"))
            if cell.is_merge_origin:
                merges.append({
                    "row": row_number, "column": column,
                    "rowspan": cell.span_height, "colspan": cell.span_width,
                })
        rows.append(values)
    return {
        "row_count": len(rows),
        "col_count": len(rows[0]) if rows else 0,
        "headers": rows[0] if rows else [],  # 兼容旧清单。续表首行也可能是数据。
        "rows": rows,
        "merges": merges,
    }


def _walk_shapes(shapes: Any, errors: Optional[List[str]] = None) -> Tuple[List[str], List[Dict[str, Any]], List[Tuple[bytes, str]]]:
    """递归遍历普通形状、表格与组合形状（GroupShape），收集文本、表格与内嵌图片二进制。"""
    texts: List[str] = []
    tables: List[Dict[str, Any]] = []
    blobs: List[Tuple[bytes, str]] = []
    for sh in shapes:
        if getattr(sh, "shape_type", None) == 6 and hasattr(sh, "shapes"):  # GROUP
            t2, tb2, b2 = _walk_shapes(sh.shapes, errors)
            texts.extend(t2)
            tables.extend(tb2)
            blobs.extend(b2)
            continue
        if getattr(sh, "has_text_frame", False):
            txt = "\n".join(p.text.strip() for p in sh.text_frame.paragraphs if p.text.strip())
            if txt:
                texts.append(txt)
        tbl = _extract_tables_from_shape(sh)
        if tbl:
            tables.append(tbl)
        # 图片形状
        if getattr(sh, "shape_type", None) == 13:  # PICTURE
            try:
                img = sh.image
                ext = "." + (img.ext or "png").lstrip(".").lower()
                blobs.append((img.blob, ext))
            except Exception as exc:
                if errors is not None:
                    errors.append(str(exc))
    return texts, tables, blobs


def _read_theme_scheme_colors(zf: zipfile.ZipFile) -> Dict[str, str]:
    """从 ppt/theme/theme*.xml 解析主题色方案映射。"""
    scheme: Dict[str, str] = {}
    theme_files = sorted(n for n in zf.namelist() if re.match(r"ppt/theme/theme\d+\.xml$", n))
    for tf in theme_files[:1]:
        try:
            root = ET.fromstring(zf.read(tf))
            clr = root.find(".//a:clrScheme", _A_NS)
            if clr is None:
                continue
            for child in clr:
                tag = child.tag.split("}")[-1]
                srgb = child.find("a:srgbClr", _A_NS)
                sysclr = child.find("a:sysClr", _A_NS)
                if srgb is not None and srgb.attrib.get("val"):
                    scheme[tag] = "#" + srgb.attrib["val"].upper()
                elif sysclr is not None and sysclr.attrib.get("lastClr"):
                    scheme[tag] = "#" + sysclr.attrib["lastClr"].upper()
        except Exception:
            continue
    return scheme


def _svg_aspect_ratio(svg_text: str) -> float:
    """从 SVG viewBox 或 width/height 解析宽高比，失败返回 1.0。"""
    try:
        root = ET.fromstring(svg_text)
    except Exception:
        return 1.0
    vb = (root.attrib.get("viewBox") or "").strip()
    if vb:
        parts = [p for p in re.split(r"[\s,]+", vb) if p]
        if len(parts) == 4:
            try:
                w, h = float(parts[2]), float(parts[3])
                if w > 0 and h > 0:
                    return round(w / h, 3)
            except ValueError:
                pass

    def _num(val: Optional[str]) -> Optional[float]:
        if not val:
            return None
        m = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*(?:px|pt)?\s*$", str(val), re.IGNORECASE)
        if m:
            v = float(m.group(1))
            return v if v > 0 else None
        return None

    w = _num(root.attrib.get("width"))
    h = _num(root.attrib.get("height"))
    if w and h:
        return round(w / h, 3)
    return 1.0


def extract_template_theme(
    pptx_path: str | pathlib.Path,
    out_assets_dir: str | pathlib.Path,
) -> Dict[str, Any]:
    """从高校官方模板 `.pptx` 提取主品牌色 Hex（WCAG AA 校验）、候选校徽、校名标准字与校园实景图。"""
    src = pathlib.Path(pptx_path)
    out_dir = pathlib.Path(out_assets_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    if not src.exists():
        raise FileNotFoundError(f"PPTX 模板不存在: {src}")

    explicit_colors: Counter[str] = Counter()
    scheme_usage: Counter[str] = Counter()
    candidate_logos: List[Dict[str, Any]] = []
    candidate_wordmarks: List[Dict[str, Any]] = []
    candidate_photos: List[Dict[str, Any]] = []
    seen_hashes: set[str] = set()

    with zipfile.ZipFile(src, "r") as zf:
        theme_scheme = _read_theme_scheme_colors(zf)

        # 统计幻灯片、母版与版式中的色彩使用频次（母版与版式加权更高）
        for fn in zf.namelist():
            if not fn.endswith(".xml"):
                continue
            if fn.startswith(("ppt/slides/slide", "ppt/slideMasters/", "ppt/slideLayouts/")):
                weight = 3 if ("slideMaster" in fn or "slideLayout" in fn) else 1
                xml_text = zf.read(fn).decode("utf-8", errors="ignore")
                for hx in _SRGB_RE.findall(xml_text):
                    explicit_colors["#" + hx.upper()] += weight
                for sk in _SCHEME_RE.findall(xml_text):
                    if sk in theme_scheme:
                        scheme_usage[theme_scheme[sk]] += weight

        # 解包 ppt/media/* 识别候选校徽、校名标准字与校园实景图
        media_idx = 0
        for fn in sorted(zf.namelist()):
            if not fn.startswith("ppt/media/") or fn.endswith("/"):
                continue
            data = zf.read(fn)
            if not data or len(data) < 64:
                continue
            digest = hashlib.sha256(data).hexdigest()[:16]
            if digest in seen_hashes:
                continue
            seen_hashes.add(digest)

            ext = pathlib.Path(fn).suffix.lower()
            if ext == ".svg":
                text_svg = data.decode("utf-8", errors="ignore")
                if "<svg" in text_svg.lower():
                    media_idx += 1
                    out_p = out_dir / f"tpl_logo_{media_idx:02d}.svg"
                    out_p.write_bytes(data)
                    svg_ar = _svg_aspect_ratio(text_svg)
                    candidate_logos.append({
                        "path": str(out_p),
                        "format": "SVG",
                        "width": 0,
                        "height": 0,
                        "aspect_ratio": svg_ar,
                        "has_alpha": True,
                        "score": 95.0,
                        "source_member": fn,
                    })
                continue

            if ext not in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff"):
                continue

            info = _analyze_raster_blob(data)
            if not info.get("ok") or not info.get("keep"):
                continue

            w, h = info["width"], info["height"]
            ar = info["aspect_ratio"]
            if info["kind"] == "logo_candidate":
                media_idx += 1
                save_ext = ".png" if info["has_alpha"] else ext
                out_p = out_dir / f"tpl_logo_{media_idx:02d}{save_ext}"
                out_p.write_bytes(data)
                # 评分偏好近方形或紧凑横标透明校徽（避免满屏叠加框）
                sq_bonus = 30.0 if 0.75 <= ar <= 1.35 else (20.0 if 1.35 < ar <= 3.8 else 5.0)
                size_bonus = 25.0 if 100 <= max(w, h) <= 1200 else 10.0
                score = 40.0 + sq_bonus + size_bonus + (1.0 - abs(info["opaque_ratio"] - 0.35)) * 15.0
                candidate_logos.append({
                    "path": str(out_p),
                    "format": info["format"],
                    "width": w,
                    "height": h,
                    "aspect_ratio": ar,
                    "visible_aspect_ratio": info["visible_aspect_ratio"],
                    "has_alpha": True,
                    "score": round(score, 2),
                    "source_member": fn,
                })
            elif info["kind"] == "wordmark_candidate":
                media_idx += 1
                save_ext = ".png" if info["has_alpha"] else ext
                out_p = out_dir / f"tpl_wordmark_{media_idx:02d}{save_ext}"
                out_p.write_bytes(data)
                ar_bonus = 30.0 if 2.2 <= ar <= 6.5 else 15.0
                size_bonus = 25.0 if 180 <= w <= 1600 else 12.0
                score = 40.0 + ar_bonus + size_bonus + (1.0 - abs(info["opaque_ratio"] - 0.25)) * 15.0
                candidate_wordmarks.append({
                    "path": str(out_p),
                    "format": info["format"],
                    "width": w,
                    "height": h,
                    "aspect_ratio": ar,
                    "has_alpha": True,
                    "score": round(score, 2),
                    "source_member": fn,
                })
            elif info["kind"] == "photo":
                media_idx += 1
                out_p = out_dir / f"tpl_campus_{media_idx:02d}{ext}"
                out_p.write_bytes(data)
                # 评分偏好高分辨率、接近 16:9 或 4:3 的校园实景照
                ar_dist = min(abs(ar - 16.0 / 9.0), abs(ar - 4.0 / 3.0))
                score = (
                    min(40.0, (w * h) / 40000.0)
                    + max(0.0, 35.0 - ar_dist * 30.0)
                    + min(25.0, info["entropy"] * 3.5)
                )
                candidate_photos.append({
                    "path": str(out_p),
                    "format": info["format"],
                    "width": w,
                    "height": h,
                    "aspect_ratio": ar,
                    "entropy": info.get("entropy"),
                    "score": round(score, 2),
                    "source_member": fn,
                })

    candidate_logos.sort(key=lambda x: x["score"], reverse=True)
    candidate_wordmarks.sort(key=lambda x: x["score"], reverse=True)
    candidate_photos.sort(key=lambda x: x["score"], reverse=True)

    # 综合筛选主品牌色（过滤黑白灰、极浅粉灰底色与未定制 Office 默认色，按饱和度与明度适中度加权）
    def _brand_chroma_factor(hx: str) -> float:
        r, g, b = CE.hex_to_rgb(hx)
        _, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        if _is_neutral_rgb(r, g, b):
            return 0.0
        # 极浅低饱和浅底（如 #AFC1D3 / #DCE6F2）属于背景淡色而非品牌主色，大幅降权
        if v > 0.78 and s < 0.28:
            return 0.08
        return (0.35 + (s ** 1.35)) * (0.55 + 0.45 * (1.0 - abs(v - 0.50)))

    scored_colors: Dict[str, float] = {}
    has_custom_srgb = any(
        (hx not in _OFFICE_DEFAULT_ACCENTS) and (_brand_chroma_factor(hx) >= 0.25)
        for hx in explicit_colors
    )
    for hx, cnt in explicit_colors.items():
        cf = _brand_chroma_factor(hx)
        if cf <= 0.0:
            continue
        penalty = 0.15 if (has_custom_srgb and hx in _OFFICE_DEFAULT_ACCENTS) else 1.0
        scored_colors[hx] = scored_colors.get(hx, 0.0) + cnt * 2.0 * cf * penalty

    for hx, cnt in scheme_usage.items():
        cf = _brand_chroma_factor(hx)
        if cf <= 0.0:
            continue
        penalty = 0.10 if (has_custom_srgb and hx in _OFFICE_DEFAULT_ACCENTS) else 0.9
        scored_colors[hx] = scored_colors.get(hx, 0.0) + cnt * cf * penalty

    for key in ("accent1", "accent2", "accent5", "accent6", "dk2"):
        hx = theme_scheme.get(key)
        if not hx:
            continue
        try:
            cf = _brand_chroma_factor(hx)
        except ValueError:
            continue
        if cf <= 0.0:
            continue
        if has_custom_srgb and hx in _OFFICE_DEFAULT_ACCENTS:
            continue
        scored_colors[hx] = scored_colors.get(hx, 0.0) + (1.8 if key == "accent1" else 0.9) * cf

    ranked_colors = sorted(scored_colors.items(), key=lambda kv: kv[1], reverse=True)
    if ranked_colors:
        raw_brand = ranked_colors[0][0]
    elif candidate_logos:
        raw_brand = extract_dominant_brand_color(candidate_logos[0]["path"])
    else:
        raw_brand = CE.W1_BASE_TOKENS["blue"]["brand_primary"]

    brand_color = CE.ensure_white_contrast(raw_brand, min_cr=4.55)
    color_family = classify_color_family(brand_color)

    rec_logo = candidate_logos[0]["path"] if candidate_logos else ""
    rec_wordmark = candidate_wordmarks[0]["path"] if candidate_wordmarks else ""
    rec_photo = candidate_photos[0]["path"] if candidate_photos else ""
    cover_tier = decide_cover_tier(rec_photo, rec_logo)

    return {
        "source_path": str(src),
        "brand_color": brand_color,
        "raw_brand_color": raw_brand,
        "color_family": color_family,
        "candidate_colors": [
            {"hex": hx, "wcag_hex": CE.ensure_white_contrast(hx, 4.55), "score": round(sc, 2)}
            for hx, sc in ranked_colors[:6]
        ],
        "matched_university": None,
        "university_info": None,
        "candidate_logos": candidate_logos,
        "candidate_wordmarks": candidate_wordmarks,
        "candidate_campus_photos": candidate_photos,
        "recommended_school_logo": rec_logo,
        "recommended_school_wordmark": rec_wordmark,
        "recommended_cover_photo": rec_photo,
        "cover_tier": cover_tier,
    }


def unpack_pptx(
    pptx_path: str | pathlib.Path,
    out_assets_dir: str | pathlib.Path,
    is_template: bool = False,
) -> Dict[str, Any]:
    """逆向解包旧 `.pptx` 或官方模板 `.pptx`：提取每页文本、原生表格、备注与图片。"""
    src = pathlib.Path(pptx_path)
    out_dir = pathlib.Path(out_assets_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if not src.exists():
        raise FileNotFoundError(f"PPTX 文件不存在: {src}")

    prs = Presentation(str(src))
    slides_data: List[Dict[str, Any]] = []
    kept_by_hash: Dict[str, Dict[str, Any]] = {}
    filtered_images: List[Dict[str, Any]] = []
    img_counter = 0
    total_tables = 0
    all_text_parts: List[str] = []

    for idx, slide in enumerate(prs.slides, start=1):
        errors: List[str] = []
        texts, tables, blobs = _walk_shapes(slide.shapes, errors)
        filtered_images.extend({"page": idx, "reason": reason} for reason in errors)
        title = ""
        if slide.shapes.title and slide.shapes.title.has_text_frame:
            title = slide.shapes.title.text.strip()
        elif texts:
            title = texts[0].splitlines()[0].strip()

        notes = ""
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes = slide.notes_slide.notes_text_frame.text.strip()

        slide_img_refs: List[str] = []
        for blob, ext in blobs:
            digest = hashlib.sha256(blob).hexdigest()[:16]
            if digest in kept_by_hash:
                entry = kept_by_hash[digest]
                if idx not in entry["pages"]:
                    entry["pages"].append(idx)
                slide_img_refs.append(entry["path"])
                continue

            if ext == ".svg":
                if b"<svg" in blob.lower():
                    img_counter += 1
                    out_p = out_dir / f"pptx_img_{img_counter:02d}.svg"
                    out_p.write_bytes(blob)
                    entry = {
                        "path": str(out_p),
                        "sha256": digest,
                        "width": 0,
                        "height": 0,
                        "aspect_ratio": 1.0,
                        "has_alpha": True,
                        "entropy": 0.0,
                        "kind": "logo_candidate" if is_template else "image",
                        "pages": [idx],
                    }
                    kept_by_hash[digest] = entry
                    slide_img_refs.append(str(out_p))
                continue

            info = _analyze_raster_blob(blob, template=is_template)
            if not info.get("ok") or not info.get("keep"):
                filtered_images.append({
                    "sha256": digest,
                    "page": idx,
                    "reason": info.get("reject_reason", "filtered"),
                    "width": info.get("width", 0),
                    "height": info.get("height", 0),
                    "entropy": info.get("entropy", 0.0),
                })
                continue

            img_counter += 1
            save_ext = ext if ext in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tiff", ".tif") else ".png"
            out_p = out_dir / f"pptx_img_{img_counter:02d}{save_ext}"
            out_p.write_bytes(blob)
            entry = {
                "path": str(out_p),
                "sha256": digest,
                "width": info["width"],
                "height": info["height"],
                "aspect_ratio": info["aspect_ratio"],
                "has_alpha": info["has_alpha"],
                "entropy": info.get("entropy"),
                "kind": info["kind"],
                "pages": [idx],
            }
            kept_by_hash[digest] = entry
            slide_img_refs.append(str(out_p))

        total_tables += len(tables)
        if texts:
            all_text_parts.append(f"--- Slide {idx} ---\n" + "\n".join(texts))

        slides_data.append({
            "slide_index": idx,
            "title": title,
            "texts": texts,
            "tables": tables,
            "notes": notes,
            "image_refs": slide_img_refs,
        })

    result: Dict[str, Any] = {
        "source_path": str(src),
        "file_type": "pptx",
        "is_template": bool(is_template),
        "slide_count": len(slides_data),
        "slides": slides_data,
        "full_text": "\n\n".join(all_text_parts),
        "tables_count": total_tables,
        "images": list(kept_by_hash.values()),
        "filtered_images": filtered_images,
    }

    if is_template:
        result["theme"] = extract_template_theme(src, out_dir)

    return result
