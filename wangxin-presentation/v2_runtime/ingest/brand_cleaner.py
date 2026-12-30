# -*- coding: utf-8 -*-
"""中国高校 PPT Skill · 院校品牌资产统一清洗内核（校徽 + 校园封面实景）。

职责边界：
  1. `process_logo()`：统一处理真矢量 SVG、透明 PNG 与白底/纯色底 PNG/JPG/WEBP 校徽，
     拒收内嵌 `<image>` 假 SVG、低清图与杂乱背景图；输出深浅双版（浅底原色紧裁版 +
     深底单色纯白反白版或「原色 + 贴边柔白圆衬/胶囊衬」版）；
  2. `process_campus_photo()`：默认要求宽度至少 1280 像素、高度至少 720 像素。水印疑点仅提示，
     保留完整构图，宽度超过 1920 像素时等比缩小。

本模块为离线 116 校建库脚本（`tools/build_university_repo.py`）与运行时 S1 档案入库的共用底座。
"""
from __future__ import annotations

import math
import pathlib
import re
import tempfile
from collections import deque
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from lxml import etree
from PIL import Image, ImageDraw, ImageFilter

from v2_runtime.core import color_engine as CE
from v2_runtime.core import svg_raster as SRAS
from v2_runtime.ingest.asset_collector import (
    assess_and_crop_watermark,
    extract_dominant_brand_color,
)

_SVG_NS = "http://www.w3.org/2000/svg"
_SVG_PRIMITIVE_TAGS = frozenset({"path", "polygon", "polyline", "circle", "ellipse", "rect", "line"})
MAX_SVG_OUTPUT_BYTES = 512 * 1024  # 超过 512 KB 的高密度描摹 SVG 自动转为高清透明 PNG
MAX_SVG_PRIMITIVES = 3000          # 超过 3000 个基础矢量图元的描摹 SVG 自动转为高清透明 PNG
_RASTER_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
_WHITISH_NAMES = {"white", "#fff", "#ffffff", "rgb(255,255,255)", "rgb(255, 255, 255)"}
_NONE_VALS = {"", "none", "transparent"}


def _parse_svg_len(raw: Optional[str]) -> Optional[float]:
    if not raw:
        return None
    m = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*(?:px|pt)?\s*$", str(raw), re.IGNORECASE)
    if not m:
        return None
    val = float(m.group(1))
    return val if val > 0 else None


def _parse_viewbox(root: etree._Element) -> Tuple[float, float, float, float]:
    vb = (root.get("viewBox") or "").strip()
    if vb:
        parts = [p for p in re.split(r"[\s,]+", vb) if p]
        if len(parts) == 4:
            try:
                x, y, w, h = (float(p) for p in parts)
                if w > 0 and h > 0:
                    return x, y, w, h
            except ValueError:
                pass
    w = _parse_svg_len(root.get("width")) or 100.0
    h = _parse_svg_len(root.get("height")) or 100.0
    return 0.0, 0.0, w, h


def _is_light_neutral_color(val: str) -> bool:
    s = (val or "").strip().lower().replace(" ", "")
    if s in _WHITISH_NAMES:
        return True
    if s.startswith("#"):
        try:
            hx = CE.normalize_hex(s)
            r, g, b = CE.hex_to_rgb(hx)
            return min(r, g, b) >= 242 and (max(r, g, b) - min(r, g, b)) <= 12
        except ValueError:
            return False
    m = re.match(r"^rgb\((\d+),(\d+),(\d+)\)$", s)
    if m:
        r, g, b = int(m.group(1)), int(m.group(2)), int(m.group(3))
        return min(r, g, b) >= 242 and (max(r, g, b) - min(r, g, b)) <= 12
    return False


def _has_embedded_raster_image(root: etree._Element) -> bool:
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        if etree.QName(el.tag).localname.lower() == "image":
            return True
    return False


def _count_svg_primitives(root: etree._Element) -> int:
    """统计 SVG 内基础矢量图形元素数量，用于识别自动描摹产生的巨型伪矢量。"""
    count = 0
    for el in root.iter():
        if isinstance(el.tag, str) and etree.QName(el.tag).localname.lower() in _SVG_PRIMITIVE_TAGS:
            count += 1
    return count


def _get_svg_paint(el: etree._Element, prop: str) -> str:
    val = (el.get(prop) or "").strip()
    if val:
        return val
    style = el.get("style") or ""
    if style:
        m = re.search(rf"(?:^|;)\s*{re.escape(prop)}\s*:\s*([^;]+)", style, re.IGNORECASE)
        if m:
            return m.group(1).strip()
    return ""


def _is_large_rect_frame_path(d_attr: str, vw: float, vh: float) -> bool:
    """识别仅由 M/H/V/L/Z 构成且覆盖画布 ≥90% 的闭合矩形路径（如 Inkscape 导出的页面外框）。"""
    d_str = (d_attr or "").strip()
    if not d_str or re.search(r"[CcSsQqTtAa]", d_str):
        return False
    tokens = re.findall(r"[MmHhVvLlZz]|[-+]?(?:\d*\.\d+|\d+)(?:[eE][-+]?\d+)?", d_str)
    if not tokens:
        return False
    xs: List[float] = []
    ys: List[float] = []
    cx, cy = 0.0, 0.0
    idx = 0
    cmd = ""
    while idx < len(tokens):
        tok = tokens[idx]
        if tok.isalpha():
            cmd = tok
            idx += 1
            if cmd in ("Z", "z"):
                continue
        if idx >= len(tokens):
            break
        if cmd in ("M", "m", "L", "l"):
            if idx + 1 >= len(tokens) or tokens[idx + 1].isalpha():
                return False
            nx, ny = float(tokens[idx]), float(tokens[idx + 1])
            idx += 2
            if cmd in ("m", "l"):
                cx += nx
                cy += ny
            else:
                cx, cy = nx, ny
            xs.append(cx)
            ys.append(cy)
            if cmd == "M":
                cmd = "L"
            elif cmd == "m":
                cmd = "l"
        elif cmd in ("H", "h"):
            nx = float(tokens[idx])
            idx += 1
            cx = (cx + nx) if cmd == "h" else nx
            xs.append(cx)
            ys.append(cy)
        elif cmd in ("V", "v"):
            ny = float(tokens[idx])
            idx += 1
            cy = (cy + ny) if cmd == "v" else ny
            xs.append(cx)
            ys.append(cy)
        else:
            return False
        if len(xs) > 6:
            return False
    if len(xs) < 3:
        return False
    span_w = max(xs) - min(xs)
    span_h = max(ys) - min(ys)
    return span_w >= vw * 0.90 and span_h >= vh * 0.90


def _strip_svg_metadata_and_bg(root: etree._Element, vx: float, vy: float, vw: float, vh: float) -> None:
    """移除 `<metadata>`、覆盖画布 ≥90% 的纯白背景矩形，以及覆盖画布 ≥90% 的 `fill:none` 页面矩形边框线。"""
    to_remove: List[Tuple[etree._Element, etree._Element]] = []
    for parent in root.iter():
        for child in list(parent):
            if not isinstance(child.tag, str):
                continue
            lname = etree.QName(child.tag).localname.lower()
            if lname in ("metadata", "title", "desc"):
                to_remove.append((parent, child))
                continue
            fill = _get_svg_paint(child, "fill")
            stroke = _get_svg_paint(child, "stroke")
            is_empty_stroke_frame = (fill.lower() in _NONE_VALS) and (stroke.lower() not in _NONE_VALS)
            if lname == "rect":
                rw = _parse_svg_len(child.get("width"))
                rh = _parse_svg_len(child.get("height"))
                w_pct = (child.get("width") or "").strip() == "100%"
                h_pct = (child.get("height") or "").strip() == "100%"
                covers = (w_pct and h_pct) or (
                    rw is not None and rh is not None and rw >= vw * 0.90 and rh >= vh * 0.90
                )
                if covers and ((parent is root and _is_light_neutral_color(fill)) or is_empty_stroke_frame):
                    to_remove.append((parent, child))
            elif lname == "path" and is_empty_stroke_frame:
                if _is_large_rect_frame_path(child.get("d") or "", vw, vh):
                    to_remove.append((parent, child))
    for parent, child in to_remove:
        try:
            parent.remove(child)
        except ValueError:
            pass


def _is_already_inverted_white_logo(rgba: Image.Image) -> bool:
    """检测输入透明底校徽是否属于已被预反白的纯白图形（放浅底白卡或柔白衬会隐形）。"""
    arr = np.asarray(rgba, dtype=np.uint8)
    fg = arr[arr[..., 3] >= 64][..., :3]
    if fg.size == 0:
        return True
    min_ch = fg.min(axis=1)
    max_ch = fg.max(axis=1)
    white_mask = (min_ch >= 232) & ((max_ch - min_ch) <= 24)
    return float(white_mask.mean()) >= 0.92


def _extract_color_from_pil(rgba: Image.Image) -> str:
    """复用 `extract_dominant_brand_color` 从实际渲染后的 RGBA 像素面积提主色。"""
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
        tmp_path = pathlib.Path(tf.name)
    try:
        rgba.save(tmp_path, format="PNG")
        return extract_dominant_brand_color(tmp_path)
    finally:
        try:
            tmp_path.unlink()
        except OSError:
            pass


def _alpha_bbox(rgba: Image.Image, alpha_thresh: int = 16) -> Optional[Tuple[int, int, int, int]]:
    arr = np.asarray(rgba, dtype=np.uint8)
    mask = arr[..., 3] >= alpha_thresh
    if not np.any(mask):
        return None
    ys, xs = np.where(mask)
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def _is_circular_silhouette(rgba: Image.Image) -> bool:
    """判断紧密裁切后的近方形校徽是否更接近圆形（收紧宽高比至 0.90–1.11，避免竖盾徽误判为圆形）。"""
    arr = np.asarray(rgba, dtype=np.uint8)
    h, w = arr.shape[:2]
    ar = w / float(max(1, h))
    if not (0.90 <= ar <= 1.11):
        return False
    ch = max(4, int(round(h * 0.14)))
    cw = max(4, int(round(w * 0.14)))
    alpha = arr[..., 3] >= 64
    top_corners = np.concatenate([
        alpha[:ch, :cw].ravel(),
        alpha[:ch, w - cw :].ravel(),
    ])
    bot_corners = np.concatenate([
        alpha[h - ch :, :cw].ravel(),
        alpha[h - ch :, w - cw :].ravel(),
    ])
    top_fill = float(top_corners.mean()) if top_corners.size else 1.0
    bot_fill = float(bot_corners.mean()) if bot_corners.size else 1.0
    corner_fill = 0.5 * (top_fill + bot_fill)
    return top_fill < 0.24 and bot_fill < 0.24 and corner_fill < 0.22


def _classify_logo_multicolor(rgba: Image.Image) -> Tuple[bool, Dict[str, Any]]:
    """判断校徽是否属于多色或带内部白块套印的复杂校徽。

    规则：
      1. 提取非透明像素（alpha >= 64）中的非中性彩色像素，按 20 个色相桶聚类；
         若主色相簇（±1 邻桶）之外仍存在 ≥8% 的彩色像素或第二个显著色相峰值（≥6%），判为多色；
      2. 若同时存在相当比例的纯白实心像素（≥6%）与深色/彩色像素，说明全刷白会吞噬内部层次，亦需走柔白圆衬。
    """
    thumb = rgba.copy()
    thumb.thumbnail((192, 192), Image.Resampling.BILINEAR)
    arr = np.asarray(thumb, dtype=np.float32)
    alpha = arr[..., 3]
    fg_mask = alpha >= 64.0
    fg_count = int(fg_mask.sum())
    if fg_count == 0:
        return False, {"reason": "empty"}

    rgb = arr[..., :3][fg_mask] / 255.0
    cmax = rgb.max(axis=1)
    cmin = rgb.min(axis=1)
    delta = cmax - cmin
    sat = np.where(cmax > 1e-6, delta / np.maximum(cmax, 1e-6), 0.0)
    val = cmax

    # 检测内部纯白或近白实心区域（如徽章内白底环/白底字层）
    white_mask = (val >= 0.90) & (sat <= 0.14)
    white_ratio = float(white_mask.mean())

    chromatic = (sat >= 0.18) & (val >= 0.12) & ~((val > 0.95) & (sat < 0.25))
    chroma_count = int(chromatic.sum())
    if chroma_count < 10:
        # 纯黑白灰校徽：若含内部白色实心块则不能暴力全白
        if white_ratio >= 0.10:
            return True, {"reason": "achromatic_with_white_fill", "white_ratio": round(white_ratio, 3)}
        return False, {"reason": "monochrome_achromatic", "white_ratio": round(white_ratio, 3)}

    crgb = rgb[chromatic]
    csat = sat[chromatic]
    cval = val[chromatic]
    cdelta = delta[chromatic]
    c_cmax = cmax[chromatic]

    r_c, g_c, b_c = crgb[:, 0], crgb[:, 1], crgb[:, 2]
    hue = np.zeros_like(cval)
    nz = cdelta > 1e-6
    rm = nz & (c_cmax == r_c)
    gm = nz & (c_cmax == g_c) & ~rm
    bm = nz & ~rm & ~gm
    hue[rm] = (60.0 * (((g_c[rm] - b_c[rm]) / cdelta[rm]) % 6.0)) % 360.0
    hue[gm] = (60.0 * (((b_c[gm] - r_c[gm]) / cdelta[gm]) + 2.0)) % 360.0
    hue[bm] = (60.0 * (((r_c[bm] - g_c[bm]) / cdelta[bm]) + 4.0)) % 360.0

    weights = csat * (0.5 + 0.5 * (1.0 - np.abs(cval - 0.5)))
    bins = np.floor(hue / 18.0).astype(np.int32) % 20
    hist = np.bincount(bins, weights=weights, minlength=20)
    total_w = float(hist.sum()) or 1.0

    # 主色相簇：连续 3 个桶（54°）
    smooth = np.array([hist[(i - 1) % 20] + hist[i] + hist[(i + 1) % 20] for i in range(20)])
    best_i = int(np.argmax(smooth))
    primary_bins = {(best_i - 1) % 20, best_i, (best_i + 1) % 20}
    # 将紧邻主簇边缘的第 2 桶也宽容纳入同一色系过渡（如抗锯齿或金黄到橙微偏）
    wide_primary = {(best_i - 2) % 20, *primary_bins, (best_i + 2) % 20}

    outside_w = sum(float(hist[i]) for i in range(20) if i not in wide_primary)
    outside_ratio = outside_w / total_w

    # 检查是否存在独立次色峰值（且不含在主色邻近 2 桶内）
    other_peak = max((float(hist[i]) / total_w for i in range(20) if i not in wide_primary), default=0.0)

    # 检测彩色+非白中性深黑并存（如红徽配黑字，直接刷白尚可，但若同时有白块则不行）
    dark_neutral_ratio = float(((val <= 0.25) & (sat <= 0.20)).mean())

    if outside_ratio >= 0.08 or other_peak >= 0.06:
        return True, {
            "reason": "multi_hue_clusters",
            "outside_ratio": round(outside_ratio, 3),
            "other_peak": round(other_peak, 3),
            "white_ratio": round(white_ratio, 3),
        }
    if white_ratio >= 0.08 and (chroma_count / float(fg_count) >= 0.15 or dark_neutral_ratio >= 0.12):
        return True, {
            "reason": "chromatic_plus_white_layer",
            "white_ratio": round(white_ratio, 3),
            "outside_ratio": round(outside_ratio, 3),
        }

    return False, {
        "reason": "monochrome",
        "outside_ratio": round(outside_ratio, 3),
        "white_ratio": round(white_ratio, 3),
    }


def _recolor_svg_element_white(el: etree._Element) -> None:
    """将单个 SVG 元素的可见填充与描边颜色改写为纯白 `#FFFFFF`（保留 opacity / none）。"""
    for attr in ("fill", "stroke"):
        val = el.get(attr)
        if val is not None:
            low = val.strip().lower()
            if low not in _NONE_VALS and not low.startswith("url("):
                el.set(attr, "#FFFFFF")

    style = el.get("style")
    if style:
        parts = []
        for seg in style.split(";"):
            seg_s = seg.strip()
            if not seg_s or ":" not in seg_s:
                continue
            k, v = seg_s.split(":", 1)
            kl = k.strip().lower()
            vl = v.strip().lower()
            if kl in ("fill", "stroke") and vl not in _NONE_VALS and not vl.startswith("url("):
                parts.append(f"{k.strip()}:#FFFFFF")
            else:
                parts.append(seg_s)
        el.set("style", ";".join(parts))


def _build_inverted_white_svg(svg_text: str) -> str:
    parser = etree.XMLParser(remove_comments=True, resolve_entities=False)
    root = etree.fromstring(svg_text.encode("utf-8"), parser=parser)
    shape_tags = {"path", "circle", "ellipse", "rect", "polygon", "polyline", "line", "text", "tspan", "use"}
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        lname = etree.QName(el.tag).localname.lower()
        if lname in ("stop",):
            el.set("stop-color", "#FFFFFF")
            continue
        if lname in shape_tags or lname in ("g", "svg"):
            _recolor_svg_element_white(el)
            # 若图形既无显式 fill 属性也无 style fill，SVG 默认 fill 为 black，必须显式设为 #FFFFFF
            if lname in shape_tags and el.get("fill") is None:
                st = (el.get("style") or "").lower()
                if "fill:" not in st:
                    el.set("fill", "#FFFFFF")
    return etree.tostring(root, encoding="unicode")


def _wrap_svg_with_soft_white_backdrop(
    svg_text: str,
    *,
    is_circular: bool,
    force_pill: bool = False,
) -> Tuple[str, str]:
    """为多色复杂 SVG 校徽添加底层贴边柔白圆衬或胶囊衬，返回 `(new_svg, strategy)`。"""
    parser = etree.XMLParser(remove_comments=True, resolve_entities=False)
    root = etree.fromstring(svg_text.encode("utf-8"), parser=parser)
    vx, vy, vw, vh = _parse_viewbox(root)
    ar = vw / float(max(1e-6, vh))
    cx = vx + vw * 0.5
    cy = vy + vh * 0.5

    if not force_pill and 0.78 <= ar <= 1.28:
        strategy = "soft_white_circle"
        if is_circular:
            r = max(vw, vh) * 0.5 * 1.032
        else:
            r = math.hypot(vw, vh) * 0.5 * 1.035
        nvx = cx - r
        nvy = cy - r
        nvw = r * 2.0
        nvh = r * 2.0
        backdrop = etree.Element(f"{{{_SVG_NS}}}circle")
        backdrop.set("cx", f"{cx:.3f}")
        backdrop.set("cy", f"{cy:.3f}")
        backdrop.set("r", f"{r:.3f}")
        backdrop.set("fill", "#FFFFFF")
        backdrop.set("fill-opacity", "0.94")
    else:
        strategy = "soft_white_pill"
        pad_y = max(vh * 0.14, min(vw, vh) * 0.08)
        pad_x = max(vw * 0.055, pad_y * 1.35)
        nvw = vw + pad_x * 2.0
        nvh = vh + pad_y * 2.0
        nvx = vx - pad_x
        nvy = vy - pad_y
        rx = min(nvh * 0.42, nvw * 0.12)
        backdrop = etree.Element(f"{{{_SVG_NS}}}rect")
        backdrop.set("x", f"{nvx:.3f}")
        backdrop.set("y", f"{nvy:.3f}")
        backdrop.set("width", f"{nvw:.3f}")
        backdrop.set("height", f"{nvh:.3f}")
        backdrop.set("rx", f"{rx:.3f}")
        backdrop.set("ry", f"{rx:.3f}")
        backdrop.set("fill", "#FFFFFF")
        backdrop.set("fill-opacity", "0.94")

    root.set("viewBox", f"{nvx:.3f} {nvy:.3f} {nvw:.3f} {nvh:.3f}")
    root.set("width", f"{nvw:.3f}")
    root.set("height", f"{nvh:.3f}")
    # 插入到 defs 之后（若有 defs）或第一个子元素之前
    insert_idx = 0
    for idx, ch in enumerate(list(root)):
        if isinstance(ch.tag, str) and etree.QName(ch.tag).localname.lower() == "defs":
            insert_idx = idx + 1
    root.insert(insert_idx, backdrop)
    return etree.tostring(root, encoding="unicode"), strategy


def _add_soft_white_backdrop_pil(
    rgba: Image.Image,
    *,
    is_circular: bool,
    force_pill: bool = False,
) -> Tuple[Image.Image, str]:
    """为多色透明 PNG 校徽在 4x 超采样下绘制贴边柔白圆衬或胶囊衬。"""
    w, h = rgba.size
    ar = w / float(max(1, h))
    ss = 4

    if not force_pill and 0.78 <= ar <= 1.28:
        strategy = "soft_white_circle"
        if is_circular:
            diam = int(math.ceil(max(w, h) * 1.068))
        else:
            diam = int(math.ceil(math.hypot(w, h) * 1.07))
        diam = max(diam, max(w, h) + 6)
        canvas_w, canvas_h = diam, diam
        hi = Image.new("RGBA", (canvas_w * ss, canvas_h * ss), (0, 0, 0, 0))
        draw = ImageDraw.Draw(hi)
        margin = max(2, ss)
        draw.ellipse(
            (margin, margin, canvas_w * ss - margin, canvas_h * ss - margin),
            fill=(255, 255, 255, 240),
        )
    else:
        strategy = "soft_white_pill"
        pad_y = max(6, int(round(h * 0.14)))
        pad_x = max(8, int(round(max(w * 0.055, pad_y * 1.35))))
        canvas_w = w + pad_x * 2
        canvas_h = h + pad_y * 2
        hi = Image.new("RGBA", (canvas_w * ss, canvas_h * ss), (0, 0, 0, 0))
        draw = ImageDraw.Draw(hi)
        radius = int(round(min(canvas_h * 0.42, canvas_w * 0.12) * ss))
        margin = max(2, ss)
        draw.rounded_rectangle(
            (margin, margin, canvas_w * ss - margin, canvas_h * ss - margin),
            radius=radius,
            fill=(255, 255, 255, 240),
        )

    bg = hi.resize((canvas_w, canvas_h), Image.Resampling.LANCZOS)
    ox = (canvas_w - w) // 2
    oy = (canvas_h - h) // 2
    bg.alpha_composite(rgba, (ox, oy))
    return bg, strategy


def _add_contour_white_backdrop_pil(
    rgba: Image.Image,
    *,
    pad_frac: float = 0.036,
) -> Tuple[Image.Image, str]:
    """为盾形/异形多色校徽基于纯 NumPy FFT 圆形膨胀生成贴合轮廓的柔白描边衬底。"""
    work = rgba.convert("RGBA")
    w, h = work.size
    rad = max(4, int(round(max(w, h) * pad_frac)))
    pad = rad + 6
    cw, ch = w + pad * 2, h + pad * 2
    canvas = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    canvas.paste(work, (pad, pad))

    arr_a = np.asarray(canvas.split()[3], dtype=np.uint8)
    fg = (arr_a >= 24).astype(np.float32)

    yy, xx = np.ogrid[-rad : rad + 1, -rad : rad + 1]
    disk = ((xx * xx + yy * yy) <= rad * rad).astype(np.float32)
    fh = fg.shape[0] + disk.shape[0] - 1
    fw = fg.shape[1] + disk.shape[1] - 1
    conv = np.fft.irfft2(
        np.fft.rfft2(fg, s=(fh, fw)) * np.fft.rfft2(disk, s=(fh, fw)),
        s=(fh, fw),
    )
    dilated = (conv[rad : rad + ch, rad : rad + cw] > 0.5).astype(np.uint8) * 255
    blurred = Image.fromarray(dilated, mode="L").filter(ImageFilter.GaussianBlur(radius=1.0))
    ba = np.asarray(blurred, dtype=np.float32)
    soft_a = np.clip((ba - 64.0) / 128.0, 0.0, 1.0) * 244.0

    bg_arr = np.zeros((ch, cw, 4), dtype=np.uint8)
    bg_arr[..., 0] = 255
    bg_arr[..., 1] = 255
    bg_arr[..., 2] = 255
    bg_arr[..., 3] = soft_a.astype(np.uint8)
    bg_im = Image.fromarray(bg_arr, mode="RGBA")
    bg_im.alpha_composite(canvas)

    bbox = _alpha_bbox(bg_im, alpha_thresh=8)
    if bbox is not None:
        mx0 = max(0, bbox[0] - 2)
        my0 = max(0, bbox[1] - 2)
        mx1 = min(cw, bbox[2] + 2)
        my1 = min(ch, bbox[3] + 2)
        bg_im = bg_im.crop((mx0, my0, mx1, my1))
    return bg_im, "soft_white_contour"


def _knockout_white_to_invert_rgba(
    rgba: Image.Image,
    *,
    drop_pale_tint: bool = False,
) -> Image.Image:
    """将白底/浅色底图形的白色衬底抠空，仅保留深色线条与有效图形为纯白镂空前景。"""
    arr = np.asarray(rgba.convert("RGBA"), dtype=np.float32) / 255.0
    r, g, b, a = arr[..., 0], arr[..., 1], arr[..., 2], arr[..., 3]
    if drop_pale_tint:
        cmax = np.maximum(np.maximum(r, g), b)
        cmin = np.minimum(np.minimum(r, g), b)
        sat = np.where(cmax > 1e-6, (cmax - cmin) / np.maximum(cmax, 1e-6), 0.0)
        luma = 0.299 * r + 0.587 * g + 0.114 * b
        ink = np.maximum(
            np.clip((0.92 - luma) / 0.28, 0.0, 1.0),
            np.clip((sat - 0.35) / 0.25, 0.0, 1.0),
        )
    else:
        dist_w = np.sqrt((1.0 - r) ** 2 + (1.0 - g) ** 2 + (1.0 - b) ** 2) / math.sqrt(3.0)
        ink = np.clip((dist_w - 0.08) / 0.22, 0.0, 1.0)

    out = np.zeros_like(arr)
    out[..., 0] = 1.0
    out[..., 1] = 1.0
    out[..., 2] = 1.0
    out[..., 3] = np.clip(a * ink, 0.0, 1.0)
    return Image.fromarray((out * 255.0).astype(np.uint8), mode="RGBA")


def _punch_monochrome_white_interior(rgba: Image.Image) -> Image.Image:
    """抠空单色书法字内部封闭白区（如字腔白孔），生成干净透明镂空 RGBA。"""
    arr = np.asarray(rgba.convert("RGBA"), dtype=np.float32) / 255.0
    r, g, b, a = arr[..., 0], arr[..., 1], arr[..., 2], arr[..., 3]
    dist_w = np.sqrt((1.0 - r) ** 2 + (1.0 - g) ** 2 + (1.0 - b) ** 2) / math.sqrt(3.0)
    keep = np.clip((dist_w - 0.06) / 0.18, 0.0, 1.0)
    out = arr.copy()
    out[..., 3] = np.clip(a * keep, 0.0, 1.0)
    return Image.fromarray((out * 255.0).astype(np.uint8), mode="RGBA")


def _invert_rgba_to_white(rgba: Image.Image) -> Image.Image:
    arr = np.asarray(rgba, dtype=np.uint8).copy()
    arr[..., 0] = 255
    arr[..., 1] = 255
    arr[..., 2] = 255
    return Image.fromarray(arr, mode="RGBA")


def _extract_solid_bg_to_rgba(im: Image.Image) -> Tuple[Optional[Image.Image], str]:
    """对白底/纯色底位图执行边缘泛洪去底（保护内部封闭白区），杂乱背景则返回 None。"""
    rgba = im.convert("RGBA")
    arr = np.asarray(rgba, dtype=np.float32)
    h, w = arr.shape[:2]
    bw = max(2, min(6, min(w, h) // 25))

    border_pixels = np.concatenate([
        arr[:bw, :, :3].reshape(-1, 3),
        arr[h - bw :, :, :3].reshape(-1, 3),
        arr[:, :bw, :3].reshape(-1, 3),
        arr[:, w - bw :, :3].reshape(-1, 3),
    ], axis=0)
    bg_med = np.median(border_pixels, axis=0)
    bg_dist = np.linalg.norm(border_pixels - bg_med, axis=1)
    bg_std = float(bg_dist.std())
    bg_p90 = float(np.percentile(bg_dist, 90))

    # 背景必须均匀且干净（避免风景/照片/渐变网格杂底误抠）
    if bg_std > 22.0 or bg_p90 > 42.0:
        return None, f"noisy_background(std={bg_std:.1f},p90={bg_p90:.1f})"

    rgb = arr[..., :3]
    diff = np.linalg.norm(rgb - bg_med[None, None, :], axis=2)
    bg_cand = diff <= 34.0

    # 4-邻域边缘泛洪，仅标记与画布外框连通的背景像素
    visited = np.zeros((h, w), dtype=bool)
    q: deque[Tuple[int, int]] = deque()
    for x in range(w):
        if bg_cand[0, x] and not visited[0, x]:
            visited[0, x] = True
            q.append((0, x))
        if bg_cand[h - 1, x] and not visited[h - 1, x]:
            visited[h - 1, x] = True
            q.append((h - 1, x))
    for y in range(h):
        if bg_cand[y, 0] and not visited[y, 0]:
            visited[y, 0] = True
            q.append((y, 0))
        if bg_cand[y, w - 1] and not visited[y, w - 1]:
            visited[y, w - 1] = True
            q.append((y, w - 1))

    while q:
        cy, cx = q.popleft()
        if cy > 0 and bg_cand[cy - 1, cx] and not visited[cy - 1, cx]:
            visited[cy - 1, cx] = True
            q.append((cy - 1, cx))
        if cy + 1 < h and bg_cand[cy + 1, cx] and not visited[cy + 1, cx]:
            visited[cy + 1, cx] = True
            q.append((cy + 1, cx))
        if cx > 0 and bg_cand[cy, cx - 1] and not visited[cy, cx - 1]:
            visited[cy, cx - 1] = True
            q.append((cy, cx - 1))
        if cx + 1 < w and bg_cand[cy, cx + 1] and not visited[cy, cx + 1]:
            visited[cy, cx + 1] = True
            q.append((cy, cx + 1))

    fg_ratio = 1.0 - float(visited.mean())
    if fg_ratio < 0.03 or fg_ratio > 0.94:
        return None, f"invalid_foreground_ratio({fg_ratio:.2%})"

    out = arr.copy()
    out[visited, 3] = 0.0

    # 对紧邻透明背景 1px 过渡抗锯齿像素做温和 Alpha 羽化，减轻白底白毛边
    edge_band = np.zeros((h, w), dtype=bool)
    edge_band[1:, :] |= visited[:-1, :]
    edge_band[:-1, :] |= visited[1:, :]
    edge_band[:, 1:] |= visited[:, :-1]
    edge_band[:, :-1] |= visited[:, 1:]
    edge_band &= ~visited
    soft_band = edge_band & (diff < 68.0)
    if np.any(soft_band):
        factor = np.clip((diff[soft_band] - 18.0) / 50.0, 0.15, 1.0)
        out[soft_band, 3] = out[soft_band, 3] * factor

    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), mode="RGBA"), "ok"


def _should_auto_knockout(
    multi_info: Dict[str, Any],
    *,
    is_circular: bool,
    force_pill: bool,
) -> bool:
    if force_pill or is_circular:
        return False
    return (
        multi_info.get("reason") == "chromatic_plus_white_layer"
        and float(multi_info.get("outside_ratio", 1.0)) < 0.06
    )


def _apply_dark_mode_pil(
    src_rgba: Image.Image,
    *,
    dark_mode: str,
    is_multi: bool,
    multi_info: Dict[str, Any],
    is_circular: bool,
    force_pill: bool,
) -> Tuple[Image.Image, str]:
    mode = (dark_mode or "auto").strip().lower()
    w, h = src_rgba.size
    ar = w / float(max(1, h))
    if mode == "knockout_white":
        return _knockout_white_to_invert_rgba(src_rgba, drop_pale_tint=False), "invert_white"
    if mode == "knockout_white_clean":
        return _knockout_white_to_invert_rgba(src_rgba, drop_pale_tint=True), "invert_white"
    if mode == "soft_white_contour":
        return _add_contour_white_backdrop_pil(src_rgba)
    if mode == "soft_white_circle":
        return _add_soft_white_backdrop_pil(src_rgba, is_circular=is_circular, force_pill=False)
    if mode == "soft_white_pill":
        return _add_soft_white_backdrop_pil(src_rgba, is_circular=False, force_pill=True)

    if not is_multi:
        return _invert_rgba_to_white(src_rgba), "invert_white"
    if _should_auto_knockout(multi_info, is_circular=is_circular, force_pill=force_pill):
        return _knockout_white_to_invert_rgba(src_rgba, drop_pale_tint=False), "invert_white"
    if not force_pill and not is_circular and 0.62 <= ar <= 1.45:
        return _add_contour_white_backdrop_pil(src_rgba)
    return _add_soft_white_backdrop_pil(src_rgba, is_circular=is_circular, force_pill=force_pill)


def _process_svg_logo(
    src: pathlib.Path,
    out_dir: pathlib.Path,
    stem: str,
    *,
    output_prefix: str = "logo",
    force_pill: bool = False,
    dark_mode: str = "auto",
) -> Dict[str, Any]:
    raw_text = src.read_text(encoding="utf-8", errors="ignore")
    try:
        parser = etree.XMLParser(remove_comments=True, resolve_entities=False)
        root = etree.fromstring(raw_text.encode("utf-8"), parser=parser)
    except Exception as exc:
        return {"accepted": False, "input_type": "rejected", "reason": f"invalid_svg:{exc}"}

    if etree.QName(root.tag).localname.lower() != "svg":
        return {"accepted": False, "input_type": "rejected", "reason": "not_svg_root"}

    if _has_embedded_raster_image(root):
        return {
            "accepted": False,
            "input_type": "rejected",
            "reason": "fake_svg_embedded_raster",
            "warnings": ["检测到内嵌位图 <image> 的假矢量 SVG，已拒收。"],
        }

    vx, vy, vw, vh = _parse_viewbox(root)
    if not (root.get("viewBox") or "").strip():
        root.set("viewBox", f"{vx:g} {vy:g} {vw:g} {vh:g}")
    _strip_svg_metadata_and_bg(root, vx, vy, vw, vh)

    cleaned_svg = SRAS.normalize_svg_for_mupdf(etree.tostring(root, encoding="unicode"))
    light_pil = SRAS.rasterize_svg_to_pil(cleaned_svg, target_px=768, max_px=1024)
    if light_pil is None:
        return {"accepted": False, "input_type": "rejected", "reason": "svg_rasterize_failed"}

    bbox = _alpha_bbox(light_pil, alpha_thresh=16)
    if bbox is None:
        return {"accepted": False, "input_type": "rejected", "reason": "empty_svg_canvas"}

    # 根据光栅像素紧裁 viewBox（保留 2% 呼吸边）
    pw, ph = light_pil.size
    bx0, by0, bx1, by1 = bbox
    root_norm = etree.fromstring(cleaned_svg.encode("utf-8"), parser=parser)
    nx0 = vx + (bx0 / float(pw)) * vw
    ny0 = vy + (by0 / float(ph)) * vh
    nx1 = vx + (bx1 / float(pw)) * vw
    ny1 = vy + (by1 / float(ph)) * vh
    nw = max(1e-3, nx1 - nx0)
    nh = max(1e-3, ny1 - ny0)
    pad_x = nw * 0.02
    pad_y = nh * 0.02
    tvx, tvy, tvw, tvh = nx0 - pad_x, ny0 - pad_y, nw + pad_x * 2.0, nh + pad_y * 2.0
    root_norm.set("viewBox", f"{tvx:.3f} {tvy:.3f} {tvw:.3f} {tvh:.3f}")
    root_norm.set("width", f"{tvw:.3f}")
    root_norm.set("height", f"{tvh:.3f}")
    light_svg = etree.tostring(root_norm, encoding="unicode")

    tight_pil = SRAS.rasterize_svg_to_pil(light_svg, target_px=768, max_px=1024)
    if tight_pil is None:
        tight_pil = light_pil.crop(bbox)

    if _is_already_inverted_white_logo(tight_pil):
        return {
            "accepted": False,
            "input_type": "rejected",
            "reason": "already_inverted_white_logo",
        }

    out_dir.mkdir(parents=True, exist_ok=True)
    # 按光栅真实像素面积提主色（避免被 SVG 源码中极小辅助色 hex 干扰）并检测多色
    brand_color = _extract_color_from_pil(tight_pil)
    is_multi, multi_info = _classify_logo_multicolor(tight_pil)
    circular = False if force_pill else _is_circular_silhouette(tight_pil)
    warnings: List[str] = []
    mode = (dark_mode or "auto").strip().lower()
    ar = tvw / float(max(1e-6, tvh))

    # 拦截高密度位图描摹产生的巨型 SVG（体积超 512 KB 或基础图元超 3000）：
    # 自动转为 1024px 高清透明 PNG，避免演示文稿与远端仓库被单张异常 SVG 撑爆并拖慢渲染。
    svg_bytes = len(light_svg.encode("utf-8"))
    svg_primitives = _count_svg_primitives(root_norm)
    if svg_bytes > MAX_SVG_OUTPUT_BYTES or svg_primitives > MAX_SVG_PRIMITIVES:
        hi_pil = SRAS.rasterize_svg_to_pil(light_svg, target_px=1024, max_px=1024)
        if hi_pil is None:
            hi_pil = tight_pil
        light_png_path = out_dir / f"{stem}_on_light.png"
        hi_pil.save(light_png_path, format="PNG", optimize=True)
        dark_im, dark_strategy = _apply_dark_mode_pil(
            hi_pil,
            dark_mode=mode,
            is_multi=is_multi,
            multi_info=multi_info,
            is_circular=circular,
            force_pill=force_pill,
        )
        dark_png_path = out_dir / f"{stem}_on_dark.png"
        dark_im.save(dark_png_path, format="PNG", optimize=True)
        detail = dict(multi_info)
        detail["oversized_svg"] = {
            "bytes": svg_bytes,
            "primitives": svg_primitives,
            "rasterized_size": hi_pil.size,
        }
        return {
            "accepted": True,
            "reason": "ok",
            "input_type": "svg_rasterized",
            "is_multicolor": bool(dark_strategy != "invert_white"),
            "dark_strategy": dark_strategy,
            "brand_color": brand_color,
            "orig_size": (int(round(vw)), int(round(vh))),
            "final_size": hi_pil.size,
            f"{output_prefix}_on_light": str(light_png_path),
            f"{output_prefix}_on_dark": str(dark_png_path),
            "warnings": warnings,
            "detail": detail,
        }

    light_path = out_dir / f"{stem}_on_light.svg"
    light_path.write_text(light_svg, encoding="utf-8", newline="\n")
    dark_path = out_dir / f"{stem}_on_dark.svg"

    def _write_svg_pil_dark(forced_mode: str) -> Tuple[pathlib.Path, str, bool]:
        hi_pil = SRAS.rasterize_svg_to_pil(light_svg, target_px=1024, max_px=1024)
        if hi_pil is None:
            hi_pil = tight_pil
        dark_im, d_strat = _apply_dark_mode_pil(
            hi_pil,
            dark_mode=forced_mode,
            is_multi=is_multi,
            multi_info=multi_info,
            is_circular=circular,
            force_pill=force_pill,
        )
        dark_png_path = out_dir / f"{stem}_on_dark.png"
        dark_im.save(dark_png_path, format="PNG", optimize=True)
        return dark_png_path, d_strat, (d_strat != "invert_white")

    if mode in ("knockout_white", "knockout_white_clean", "soft_white_contour"):
        dark_path, dark_strategy, is_multi = _write_svg_pil_dark(mode)
    elif mode in ("soft_white_circle", "soft_white_pill"):
        is_multi = True
        dark_svg, dark_strategy = _wrap_svg_with_soft_white_backdrop(
            light_svg,
            is_circular=circular,
            force_pill=(mode == "soft_white_pill" or force_pill),
        )
        dark_path.write_text(dark_svg, encoding="utf-8", newline="\n")
    elif not is_multi:
        inv_svg = _build_inverted_white_svg(light_svg)
        inv_pil = SRAS.rasterize_svg_to_pil(inv_svg, target_px=512, max_px=768)
        orig_alpha = np.asarray(tight_pil.resize((256, 256), Image.Resampling.BILINEAR))[..., 3] >= 32
        inv_ok = False
        if inv_pil is not None:
            inv_alpha = np.asarray(inv_pil.resize((256, 256), Image.Resampling.BILINEAR))[..., 3] >= 32
            orig_ratio = float(orig_alpha.mean()) or 1e-4
            inv_ratio = float(inv_alpha.mean())
            # 若全刷白后像素面积并未异常膨胀，则证明反白未吞噬内部层次
            if inv_ratio <= orig_ratio * 1.32:
                inv_ok = True
        if inv_ok:
            dark_path.write_text(inv_svg, encoding="utf-8", newline="\n")
            dark_strategy = "invert_white"
        else:
            is_multi = True
            warnings.append("反白实心面积膨胀，已自动改用原色 + 贴边柔白衬底。")
            if not force_pill and not circular and 0.62 <= ar <= 1.45:
                dark_path, dark_strategy, is_multi = _write_svg_pil_dark("soft_white_contour")
            else:
                dark_svg, dark_strategy = _wrap_svg_with_soft_white_backdrop(
                    light_svg, is_circular=circular, force_pill=force_pill
                )
                dark_path.write_text(dark_svg, encoding="utf-8", newline="\n")
    elif _should_auto_knockout(multi_info, is_circular=circular, force_pill=force_pill):
        dark_path, dark_strategy, is_multi = _write_svg_pil_dark("knockout_white")
    elif not force_pill and not circular and 0.62 <= ar <= 1.45:
        dark_path, dark_strategy, is_multi = _write_svg_pil_dark("soft_white_contour")
    else:
        dark_svg, dark_strategy = _wrap_svg_with_soft_white_backdrop(
            light_svg, is_circular=circular, force_pill=force_pill
        )
        dark_path.write_text(dark_svg, encoding="utf-8", newline="\n")

    return {
        "accepted": True,
        "reason": "ok",
        "input_type": "svg",
        "is_multicolor": bool(is_multi),
        "dark_strategy": dark_strategy,
        "brand_color": brand_color,
        "orig_size": (int(round(vw)), int(round(vh))),
        "final_size": (int(round(tvw)), int(round(tvh))),
        f"{output_prefix}_on_light": str(light_path),
        f"{output_prefix}_on_dark": str(dark_path),
        "warnings": warnings,
        "detail": multi_info,
    }


def _process_raster_logo(
    src: pathlib.Path,
    out_dir: pathlib.Path,
    stem: str,
    *,
    output_prefix: str = "logo",
    min_short_edge: int = 120,
    min_long_edge: int = 180,
    min_solid_short_edge: int = 200,
    min_sub_long: int = 140,
    min_sub_short: int = 64,
    force_pill: bool = False,
    punch_interior_white: bool = False,
    dark_mode: str = "auto",
) -> Dict[str, Any]:
    try:
        with Image.open(src) as im:
            im.load()
            orig_w, orig_h = im.size
            has_alpha_mode = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
            rgba_raw = im.convert("RGBA")
    except Exception as exc:
        return {"accepted": False, "input_type": "rejected", "reason": f"decode_error:{exc}"}

    if min(orig_w, orig_h) < min_short_edge or max(orig_w, orig_h) < min_long_edge:
        return {
            "accepted": False,
            "input_type": "rejected",
            "reason": f"low_resolution({orig_w}x{orig_h})",
        }

    # 判断四边外缘是否本身已是透明底
    arr = np.asarray(rgba_raw, dtype=np.uint8)
    edge_alpha = np.concatenate([
        arr[0, :, 3],
        arr[-1, :, 3],
        arr[:, 0, 3],
        arr[:, -1, 3],
    ])
    is_transparent_png = has_alpha_mode and float((edge_alpha < 32).mean()) >= 0.55

    if is_transparent_png:
        input_type = "png_transparent"
        clean_rgba = rgba_raw
    else:
        if min(orig_w, orig_h) < min_solid_short_edge:
            return {
                "accepted": False,
                "input_type": "rejected",
                "reason": f"low_resolution_solid_bg({orig_w}x{orig_h}, need >={min_solid_short_edge}px short edge)",
            }
        clean_rgba, bg_msg = _extract_solid_bg_to_rgba(rgba_raw)
        if clean_rgba is None:
            return {
                "accepted": False,
                "input_type": "rejected",
                "reason": bg_msg,
            }
        input_type = "raster_solid_bg"

    bbox = _alpha_bbox(clean_rgba, alpha_thresh=16)
    if bbox is None:
        return {"accepted": False, "input_type": "rejected", "reason": "empty_after_clean"}

    bw = bbox[2] - bbox[0]
    bh = bbox[3] - bbox[1]
    if max(bw, bh) < min_sub_long or min(bw, bh) < min_sub_short:
        return {
            "accepted": False,
            "input_type": "rejected",
            "reason": f"tiny_subject_after_crop({bw}x{bh})",
        }

    # 紧裁并留 2px 呼吸边
    x0 = max(0, bbox[0] - 2)
    y0 = max(0, bbox[1] - 2)
    x1 = min(orig_w, bbox[2] + 2)
    y1 = min(orig_h, bbox[3] + 2)
    tight_rgba = clean_rgba.crop((x0, y0, x1, y1))
    if _is_already_inverted_white_logo(tight_rgba):
        return {
            "accepted": False,
            "input_type": "rejected",
            "reason": "already_inverted_white_logo",
        }

    if punch_interior_white:
        _pm, _pinfo = _classify_logo_multicolor(tight_rgba)
        if (
            _pm
            and float(_pinfo.get("white_ratio", 0.0)) >= 0.04
            and float(_pinfo.get("outside_ratio", 0.0)) < 0.08
            and float(_pinfo.get("other_peak", 0.0)) < 0.06
        ):
            tight_rgba = _punch_monochrome_white_interior(tight_rgba)

    out_dir.mkdir(parents=True, exist_ok=True)
    light_path = out_dir / f"{stem}_on_light.png"
    dark_path = out_dir / f"{stem}_on_dark.png"
    tight_rgba.save(light_path, format="PNG", optimize=True)

    brand_color = extract_dominant_brand_color(light_path)
    is_multi, multi_info = _classify_logo_multicolor(tight_rgba)
    circular = False if force_pill else _is_circular_silhouette(tight_rgba)

    dark_img, dark_strategy = _apply_dark_mode_pil(
        tight_rgba,
        dark_mode=dark_mode,
        is_multi=is_multi,
        multi_info=multi_info,
        is_circular=circular,
        force_pill=force_pill,
    )
    if dark_strategy == "invert_white":
        is_multi = False
    else:
        is_multi = True

    dark_img.save(dark_path, format="PNG", optimize=True)

    return {
        "accepted": True,
        "reason": "ok",
        "input_type": input_type,
        "is_multicolor": bool(is_multi),
        "dark_strategy": dark_strategy,
        "brand_color": brand_color,
        "orig_size": (orig_w, orig_h),
        "final_size": tight_rgba.size,
        f"{output_prefix}_on_light": str(light_path),
        f"{output_prefix}_on_dark": str(dark_path),
        "warnings": [],
        "detail": multi_info,
    }


def process_logo(
    raw_path: str | pathlib.Path,
    out_dir: str | pathlib.Path,
    *,
    stem: str = "logo",
    dark_mode: str = "auto",
) -> Dict[str, Any]:
    """清洗任意校徽输入（SVG / 透明 PNG / 纯色底位图），输出深浅双版与质检报告。"""
    src = pathlib.Path(raw_path)
    out = pathlib.Path(out_dir)
    if not src.exists() or not src.is_file():
        return {"accepted": False, "input_type": "rejected", "reason": f"missing_file:{src}"}

    ext = src.suffix.lower()
    if ext == ".svg":
        return _process_svg_logo(src, out, stem, output_prefix="logo", force_pill=False, dark_mode=dark_mode)
    if ext in _RASTER_EXTS:
        return _process_raster_logo(src, out, stem, output_prefix="logo", force_pill=False, dark_mode=dark_mode)
    return {"accepted": False, "input_type": "rejected", "reason": f"unsupported_format:{ext}"}


def process_wordmark(
    raw_path: str | pathlib.Path,
    out_dir: str | pathlib.Path,
    *,
    stem: str = "wordmark",
    dark_mode: str = "auto",
) -> Dict[str, Any]:
    """清洗横向书法中文校名（SVG / 透明 PNG / 纯色底位图），输出深浅双版（单色自动反白，多色用柔白胶囊衬）。"""
    src = pathlib.Path(raw_path)
    out = pathlib.Path(out_dir)
    if not src.exists() or not src.is_file():
        return {"accepted": False, "input_type": "rejected", "reason": f"missing_file:{src}"}

    ext = src.suffix.lower()
    if ext == ".svg":
        return _process_svg_logo(src, out, stem, output_prefix="wordmark", force_pill=True, dark_mode=dark_mode)
    if ext in _RASTER_EXTS:
        return _process_raster_logo(
            src,
            out,
            stem,
            output_prefix="wordmark",
            min_short_edge=40,
            min_long_edge=120,
            min_solid_short_edge=48,
            min_sub_long=100,
            min_sub_short=32,
            force_pill=True,
            punch_interior_white=True,
            dark_mode=dark_mode,
        )
    return {"accepted": False, "input_type": "rejected", "reason": f"unsupported_format:{ext}"}


def split_lockup_to_emblem_and_wordmark(
    raw_path: str | pathlib.Path,
    emblem_out_path: str | pathlib.Path,
    wordmark_out_path: str | pathlib.Path,
    *,
    strip_english_below: bool = True,
) -> Dict[str, Any]:
    """将横向组合校标 `[左圆校徽] + [右中英文校名]` 按投影谷底拆分为独立校徽 PNG 与纯中文标准字 PNG。"""
    src = pathlib.Path(raw_path)
    if not src.exists() or not src.is_file():
        return {"accepted": False, "reason": f"missing_file:{src}"}

    ext = src.suffix.lower()
    if ext == ".svg":
        raw_text = src.read_text(encoding="utf-8", errors="ignore")
        cleaned_svg = SRAS.normalize_svg_for_mupdf(raw_text)
        rgba_raw = SRAS.rasterize_svg_to_pil(cleaned_svg, target_px=1200, max_px=1600)
        if rgba_raw is None:
            return {"accepted": False, "reason": "svg_rasterize_failed"}
        clean_rgba = rgba_raw.convert("RGBA")
    elif ext in _RASTER_EXTS:
        try:
            with Image.open(src) as im:
                im.load()
                has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
                rgba_raw = im.convert("RGBA")
        except Exception as exc:
            return {"accepted": False, "reason": f"decode_error:{exc}"}
        arr_raw = np.asarray(rgba_raw, dtype=np.uint8)
        edge_alpha = np.concatenate([
            arr_raw[0, :, 3], arr_raw[-1, :, 3], arr_raw[:, 0, 3], arr_raw[:, -1, 3]
        ])
        if has_alpha and float((edge_alpha < 32).mean()) >= 0.55:
            clean_rgba = rgba_raw
        else:
            clean_rgba, bg_msg = _extract_solid_bg_to_rgba(rgba_raw)
            if clean_rgba is None:
                return {"accepted": False, "reason": bg_msg}
    else:
        return {"accepted": False, "reason": f"unsupported_format:{ext}"}

    bbox = _alpha_bbox(clean_rgba, alpha_thresh=16)
    if bbox is None:
        return {"accepted": False, "reason": "empty_lockup"}

    cropped = clean_rgba.crop(bbox)
    cw, ch = cropped.size
    if ch < 36 or cw / float(max(1, ch)) < 1.85:
        return {"accepted": False, "reason": f"not_horizontal_lockup({cw}x{ch})"}

    arr = np.asarray(cropped, dtype=np.uint8)
    mask = arr[..., 3] >= 20
    col_ink = mask.sum(axis=0)

    # 在预期左徽与右字分界区间收集全部清晰分隔带，优先取紧贴左徽（左半近似方/圆）的最左合法缺口，避免跨过第 1 个汉字
    lo = max(1, int(ch * 0.62))
    hi = min(cw - 2, int(min(ch * 1.45, cw * 0.46)))
    if hi <= lo:
        return {"accepted": False, "reason": "invalid_split_window"}

    thresh = max(0, int(ch * 0.015))
    cand_spans: List[Tuple[int, int]] = []
    in_gap = False
    gap_s = lo
    for x in range(lo, hi + 1):
        if col_ink[x] <= thresh:
            if not in_gap:
                in_gap = True
                gap_s = x
        else:
            if in_gap:
                cand_spans.append((gap_s, x))
                in_gap = False
    if in_gap:
        cand_spans.append((gap_s, hi + 1))

    min_gap_w = max(2, int(ch * 0.02))
    valid_spans = [sp for sp in cand_spans if (sp[1] - sp[0]) >= min_gap_w]
    chosen_x: Optional[int] = None
    for sp in valid_spans:
        mid = (sp[0] + sp[1]) // 2
        lb = _alpha_bbox(cropped.crop((0, 0, mid, ch)), alpha_thresh=16)
        if lb is not None:
            lw, lh = lb[2] - lb[0], lb[3] - lb[1]
            if lh >= ch * 0.55 and 0.72 <= (lw / float(max(1, lh))) <= 1.32:
                chosen_x = mid
                break

    if chosen_x is not None:
        split_x = chosen_x
    elif valid_spans:
        best_span = max(valid_spans, key=lambda sp: sp[1] - sp[0])
        split_x = (best_span[0] + best_span[1]) // 2
    else:
        split_x = lo + int(np.argmin(col_ink[lo:hi]))
        if col_ink[split_x] > max(2, int(ch * 0.06)):
            return {"accepted": False, "reason": "no_clear_gap_between_emblem_and_wordmark"}

    left_raw = cropped.crop((0, 0, split_x, ch))
    right_raw = cropped.crop((split_x, 0, cw, ch))
    lbox = _alpha_bbox(left_raw, alpha_thresh=16)
    rbox = _alpha_bbox(right_raw, alpha_thresh=16)
    if lbox is None or rbox is None:
        return {"accepted": False, "reason": "empty_half_after_split"}

    emblem_img = left_raw.crop(lbox)
    ew, eh = emblem_img.size
    if not (0.65 <= (ew / float(max(1, eh))) <= 1.45):
        return {"accepted": False, "reason": f"left_not_emblem_shape({ew}x{eh})"}

    wordmark_img = right_raw.crop(rbox)
    rw, rh = wordmark_img.size
    english_stripped = False

    if strip_english_below and rh >= 40:
        warr = np.asarray(wordmark_img, dtype=np.uint8)
        wmask = warr[..., 3] >= 20
        row_ink = wmask.sum(axis=1)
        rlo = max(1, int(rh * 0.42))
        rhi = min(rh - 2, int(rh * 0.93))
        rthresh = max(0, int(rw * 0.004))
        best_rgap: Optional[Tuple[int, int]] = None
        in_rgap = False
        rgap_s = rlo
        for y in range(rlo, rhi + 1):
            if row_ink[y] <= rthresh:
                if not in_rgap:
                    in_rgap = True
                    rgap_s = y
            else:
                if in_rgap:
                    rspan = (rgap_s, y)
                    if best_rgap is None or (rspan[1] - rspan[0]) > (best_rgap[1] - best_rgap[0]):
                        best_rgap = rspan
                    in_rgap = False
        if in_rgap:
            rspan = (rgap_s, rhi + 1)
            if best_rgap is None or (rspan[1] - rspan[0]) > (best_rgap[1] - best_rgap[0]):
                best_rgap = rspan
        if best_rgap is not None and (best_rgap[1] - best_rgap[0]) >= max(2, int(rh * 0.02)):
            g0, g1 = best_rgap
            top_h = g0
            bot_h = rh - g1
            total_ink = int(wmask.sum()) or 1
            top_ink = int(wmask[:g0, :].sum())
            if top_h >= int(rh * 0.45) and 6 <= bot_h <= int(rh * 0.42) and (top_ink / total_ink) >= 0.52:
                top_crop = wordmark_img.crop((0, 0, rw, g0))
                tbox = _alpha_bbox(top_crop, alpha_thresh=16)
                if tbox is not None and (tbox[3] - tbox[1]) >= 28:
                    wordmark_img = top_crop.crop(tbox)
                    english_stripped = True

    emblem_dest = pathlib.Path(emblem_out_path)
    wm_dest = pathlib.Path(wordmark_out_path)
    emblem_dest.parent.mkdir(parents=True, exist_ok=True)
    wm_dest.parent.mkdir(parents=True, exist_ok=True)
    emblem_img.save(emblem_dest, format="PNG", optimize=True)
    wordmark_img.save(wm_dest, format="PNG", optimize=True)

    return {
        "accepted": True,
        "reason": "ok",
        "emblem_path": str(emblem_dest),
        "wordmark_path": str(wm_dest),
        "emblem_size": emblem_img.size,
        "wordmark_size": wordmark_img.size,
        "english_stripped": english_stripped,
    }


def process_campus_photo(
    raw_path: str | pathlib.Path,
    out_dir: str | pathlib.Path,
    *,
    stem: str = "campus_cover",
    min_width: int = 1280,
    min_height: int = 720,
    max_width: int = 1920,
) -> Dict[str, Any]:
    """清洗校园封面实景图：水印仅提示，保留完整构图并等比缩放。"""
    src = pathlib.Path(raw_path)
    out = pathlib.Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    if not src.exists() or not src.is_file():
        return {"accepted": False, "reason": f"missing_file:{src}", "output_path": ""}

    tmp_clean = out / f"_{stem}_wm_tmp{src.suffix.lower() or '.png'}"
    wm = assess_and_crop_watermark(src, out_path=tmp_clean, min_width=min_width, min_height=min_height, review_only=True)
    if not wm.get("accepted") or not wm.get("output_path"):
        if tmp_clean.exists():
            tmp_clean.unlink()
        return {
            "accepted": False,
            "cropped": False,
            "risk": wm.get("risk", "watermark_rejected"),
            "reason": wm.get("reason", "watermark_rejected"),
            "orig_size": wm.get("orig_size", (0, 0)),
            "final_size": wm.get("final_size", (0, 0)),
            "output_path": "",
            "watermark_info": wm,
        }

    try:
        with Image.open(tmp_clean) as im:
            im.load()
            cw, ch = im.size
            work = im.convert("RGB")
            if cw > max_width:
                work = work.resize((max_width, max(1, round(ch * max_width / cw))), Image.Resampling.LANCZOS)

            dest = out / f"{stem}.jpg"
            work.save(dest, format="JPEG", quality=90, optimize=True)
            return {
                "accepted": True,
                "cropped": False,
                "reason": "ok",
                "orig_size": wm.get("orig_size", (cw, ch)),
                "final_size": work.size,
                "output_path": str(dest),
                "watermark_info": wm,
            }
    finally:
        if tmp_clean.exists():
            try:
                tmp_clean.unlink()
            except OSError:
                pass
