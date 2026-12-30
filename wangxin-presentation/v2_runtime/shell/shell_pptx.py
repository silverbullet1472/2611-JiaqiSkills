# -*- coding: utf-8 -*-
"""网信中心原生 PPTX 外壳。固定页使用随包背景和独立文本框，正文画布沿用 v2。"""
from __future__ import annotations

from v2_runtime.shell import wangxin as WX

import base64
import io
import math
import pathlib
import re
import threading
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from lxml import etree
from PIL import Image, ImageOps
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn

from v2_runtime.core import color_engine as CE
from v2_runtime.core import layout_engine as LE
from v2_runtime.shell import shell_spec as SS
from v2_runtime.core import svg_raster as SRAS
from v2_runtime.core import vector_ir as VIR
from v2_runtime.render_pptx import pptx_utils as PU

SLIDE_W = 960.0
SLIDE_H = 540.0
SAFE_X0 = 42.0
SAFE_X1 = 918.0
SAFE_W = 876.0

NAV_HEIGHTS: Dict[int, float] = {
    1: 44.0,  # Nav-1 星轨聚光
    2: 40.0,  # Nav-2 浅底深囊
    3: 38.0,  # Nav-3 极简底线
    4: 49.0,  # Nav-4 双层阶梯（29 + 20）
}
GAP_TOP = 20.0
FOOTER_Y = 514.0
FOOTER_H = 26.0

_DATA_URI_RE = re.compile(r"^data:image/([a-zA-Z0-9.+-]+);base64,(.+)$", re.DOTALL)
_MEDIA_CTX = threading.local()


def set_media_base_dir(base_dir: Optional[Union[str, pathlib.Path]]) -> Optional[pathlib.Path]:
    """设置当前线程的相对图片解析基准目录，返回旧值以便调用方恢复。"""
    prev = getattr(_MEDIA_CTX, "base_dir", None)
    _MEDIA_CTX.base_dir = pathlib.Path(base_dir).resolve() if base_dir else None
    return prev


def get_media_base_dir() -> Optional[pathlib.Path]:
    return getattr(_MEDIA_CTX, "base_dir", None)


# ══════════════════════════════════════════════════════════════════════
# 一、OOXML 原生线性渐变 & 图片智能裁切工具
# ══════════════════════════════════════════════════════════════════════

def apply_linear_gradient(
    shape,
    stops: Sequence[Tuple[Any, ...]],
    angle_deg: float = 0.0,
) -> None:
    """向原生形状写入标准 OOXML `<a:gradFill>` 线性渐变（零位图、零阴影）。

    参数：
      stops: [(pos_ratio, hex_color)] 或 [(pos_ratio, hex_color, alpha)]，pos_ratio ∈ [0, 1]。
      angle_deg: OOXML 渐变角度（0° = 从左到右水平，90° = 从上到下垂直）。
    """
    if not stops:
        return
    spPr = shape._element.spPr
    for tag in ("a:noFill", "a:solidFill", "a:gradFill", "a:blipFill", "a:pattFill", "a:grpFill"):
        for old in list(spPr.findall(qn(tag))):
            spPr.remove(old)

    grad = etree.Element(qn("a:gradFill"))
    grad.set("rotWithShape", "1")
    gsLst = etree.SubElement(grad, qn("a:gsLst"))

    for st in stops:
        pos = max(0.0, min(1.0, float(st[0])))
        hex_col = PU.clean_hex(str(st[1]))
        alpha = float(st[2]) if len(st) >= 3 and st[2] is not None else 1.0

        gs = etree.SubElement(gsLst, qn("a:gs"))
        gs.set("pos", str(int(round(pos * 100000))))
        srgb = etree.SubElement(gs, qn("a:srgbClr"))
        srgb.set("val", hex_col)
        if alpha < 0.999:
            a_el = etree.SubElement(srgb, qn("a:alpha"))
            a_el.set("val", str(max(0, min(100000, int(round(alpha * 100000))))))

    lin = etree.SubElement(grad, qn("a:lin"))
    ang_val = int(round((float(angle_deg) % 360.0) * 60000.0))
    lin.set("ang", str(ang_val))
    lin.set("scaled", "1")

    # 严格遵守 ECMA-376 spPr 子节点顺序：置于几何节点之后、ln/effectLst 之前
    insert_idx = len(spPr)
    for idx, child in enumerate(spPr):
        local = child.tag.split("}")[-1]
        if local in ("ln", "effectLst", "effectDag", "scene3d", "sp3d", "extLst"):
            insert_idx = idx
            break
    spPr.insert(insert_idx, grad)
    PU.disable_shape_shadow(shape)


def load_pil_image(
    src: str,
    base_dir: Optional[Union[str, pathlib.Path]] = None,
    *,
    svg_target_px: int = 480,
) -> Optional[Image.Image]:
    """从本地路径（支持相对 base_dir）、base64 Data URI 或 SVG 源码加载图像（自动高精光栅化 SVG，绝不抛异常）。"""
    if not src or not isinstance(src, str):
        return None
    s = src.strip()
    if not s:
        return None
    try:
        if s.lower().startswith("<svg") or "image/svg+xml" in s[:64].lower():
            return SRAS.rasterize_svg_to_pil(s, target_px=svg_target_px)
        m = _DATA_URI_RE.match(s)
        if m:
            raw = base64.b64decode(m.group(2))
            img = Image.open(io.BytesIO(raw))
            img.load()
            return img
        if s.lower().startswith(("http://", "https://", "data:")):
            return None
        p = pathlib.Path(s)
        if not p.is_absolute():
            eff_base = pathlib.Path(base_dir).resolve() if base_dir else get_media_base_dir()
            if eff_base is not None:
                cand = (eff_base / p).resolve()
                if cand.exists() and cand.is_file():
                    p = cand
        if not p.exists() or not p.is_file():
            return None
        if p.suffix.lower() == ".svg":
            return SRAS.rasterize_svg_to_pil(str(p), target_px=svg_target_px)
        img = Image.open(p)
        img.load()
        return img
    except Exception:
        return None


def add_picture_fitted(
    slide,
    src: str,
    x_pt: float,
    y_pt: float,
    w_pt: float,
    h_pt: float,
    *,
    fit: str = "cover",
    focal_x: float = 0.5,
    focal_y: float = 0.5,
    grayscale: bool = False,
) -> Optional[Any]:
    """按 cover 裁切或 contain 留白，焦点对应 CSS object-position 的百分比。"""
    img = load_pil_image(src)
    if img is None or w_pt <= 1.0 or h_pt <= 1.0:
        return None

    try:
        ImageOps.exif_transpose(img, in_place=True)
        has_alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
        if grayscale:
            if has_alpha:
                rgba = img.convert("RGBA")
                gray = rgba.convert("L").convert("RGB")
                alpha = rgba.split()[-1]
                img = Image.merge("RGBA", (*gray.split(), alpha))
            else:
                img = img.convert("L").convert("RGB")
        else:
            img = img.convert("RGBA" if has_alpha else "RGB")

        iw, ih = img.size
        if iw <= 0 or ih <= 0:
            return None
        target_ar = float(w_pt) / float(h_pt)
        src_ar = float(iw) / float(ih)

        if fit == "cover":
            if src_ar > target_ar:
                new_w = max(1, int(round(ih * target_ar)))
                left = int(round((iw - new_w) * max(0.0, min(1.0, focal_x))))
                left = max(0, min(iw - new_w, left))
                img = img.crop((left, 0, left + new_w, ih))
            elif src_ar < target_ar:
                new_h = max(1, int(round(iw / target_ar)))
                top = int(round((ih - new_h) * max(0.0, min(1.0, focal_y))))
                top = max(0, min(ih - new_h, top))
                img = img.crop((0, top, iw, top + new_h))
            dx, dy, dw, dh = x_pt, y_pt, w_pt, h_pt
        else:
            # contain 的位置由剩余留白决定。
            if src_ar > target_ar:
                dw = w_pt
                dh = w_pt / src_ar
            else:
                dh = h_pt
                dw = h_pt * src_ar
            dx = x_pt + (w_pt - dw) * focal_x
            dy = y_pt + (h_pt - dh) * focal_y

        # 限制超大原图避免体积膨胀，同时保持 300DPI 级清晰度
        max_px = 2400
        if max(img.size) > max_px:
            img.thumbnail((max_px, max_px), Image.Resampling.LANCZOS)

        buf = io.BytesIO()
        if img.mode == "RGBA":
            img.save(buf, format="PNG", optimize=True)
        else:
            img.save(buf, format="JPEG", quality=90, optimize=True)
        buf.seek(0)
        pic = slide.shapes.add_picture(buf, PU.emu(dx), PU.emu(dy), PU.emu(dw), PU.emu(dh))
        PU.disable_shape_shadow(pic)
        return pic
    except Exception:
        return None


def _add_rect(
    slide,
    x: float,
    y: float,
    w: float,
    h: float,
    *,
    fill: Optional[str] = None,
    alpha: float = 1.0,
    stroke: Optional[str] = None,
    stroke_w: float = 0.75,
    stroke_alpha: float = 1.0,
    rx: float = 0.0,
):
    st = MSO_SHAPE.ROUNDED_RECTANGLE if rx > 0.2 else MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(st, PU.emu(x), PU.emu(y), PU.emu(max(0.5, w)), PU.emu(max(0.5, h)))
    if rx > 0.2:
        PU.set_rounded_rect_radius(shp, rx, w, h)
    PU.set_shape_fill(shp, fill, alpha=alpha)
    PU.set_shape_line(shp, stroke, width_pt=stroke_w if stroke else 0.0, alpha=stroke_alpha)
    PU.disable_shape_shadow(shp)
    return shp


def _add_oval(
    slide,
    x: float,
    y: float,
    w: float,
    h: float,
    *,
    fill: Optional[str] = None,
    alpha: float = 1.0,
    stroke: Optional[str] = None,
    stroke_w: float = 0.75,
    stroke_alpha: float = 1.0,
):
    shp = slide.shapes.add_shape(MSO_SHAPE.OVAL, PU.emu(x), PU.emu(y), PU.emu(max(0.5, w)), PU.emu(max(0.5, h)))
    PU.set_shape_fill(shp, fill, alpha=alpha)
    PU.set_shape_line(shp, stroke, width_pt=stroke_w if stroke else 0.0, alpha=stroke_alpha)
    PU.disable_shape_shadow(shp)
    return shp


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(v)))


def _measure_single_line_w(text: str, font_pt: float, bold: bool = False) -> float:
    plain = LE.strip_html(text or "")
    return sum(LE.char_width_em(ch, bold=bold) for ch in plain) * font_pt * LE.PPTX_WIDTH_SAFETY


def _fit_title_font_size(
    text: str,
    max_w: float,
    sizes: Sequence[float],
    max_lines: int = 2,
    bold: bool = True,
) -> float:
    clean = re.sub(r"<br\s*/?>", "\n", str(text or ""), flags=re.IGNORECASE)
    for fs in sizes:
        ln = LE.measure_text_lines(clean, fs, max_w, bold=bold, target="pptx")
        if ln <= max_lines:
            return float(fs)
    return float(sizes[-1])


# ══════════════════════════════════════════════════════════════════════
# 二、原生矢量校徽与三种封面/目录/封底几何肌理（Tex-1 / Tex-2 / Tex-3）
# ══════════════════════════════════════════════════════════════════════

def _draw_emblem_vector(slide, x: float, y: float, size: float, color_hex: str) -> None:
    """绘制默认学术矢量徽章（双环 + 学院牌坊线，用于无外置校徽图的 L1/L2 档）。"""
    vc = VIR.VectorCanvas(width=32.0, height=32.0)
    vc.circle(16.0, 16.0, 14.0, fill="none", stroke=color_hex, stroke_width=1.8)
    vc.circle(16.0, 16.0, 10.6, fill="none", stroke=color_hex, stroke_width=0.9, opacity=0.72)
    vc.path("M 11 20.5 L 11 12.2 C 11 11.4 11.7 10.8 12.6 10.8 L 19.4 10.8 C 20.3 10.8 21 11.4 21 12.2 L 21 20.5", stroke=color_hex, stroke_width=1.5)
    vc.line(9.5, 21.2, 22.5, 21.2, stroke=color_hex, stroke_width=1.4)
    vc.line(16.0, 10.8, 16.0, 21.2, stroke=color_hex, stroke_width=1.4)
    vc.line(13.3, 14.5, 18.7, 14.5, stroke=color_hex, stroke_width=1.4)
    VIR.PptxBackend().render_to_slide(slide, vc, x, y, size, size)


def _render_texture_vector(
    slide,
    tex_id: str,
    tokens: Dict[str, str],
    bx: float,
    by: float,
    bw: float,
    bh: float,
    geo: str = "left",
    school_color: Optional[str] = None,
) -> None:
    """将与 HTML 演示台 100% 同源的精细底纹肌理（含渐变 + 暗角 + 丝绸/月牙/微点云阵）高清铺底。"""
    w_px = max(64, int(round(bw * 4.0 / 3.0)))
    h_px = max(36, int(round(bh * 4.0 / 3.0)))
    col_key = str(school_color or tokens.get("brand_primary") or "blue")
    try:
        png_bytes = SRAS.render_texture_png_bytes(
            str(tex_id or "C2-3A"),
            col_key,
            w_px,
            h_px,
            geo=geo,
            scale=1.5,
        )
        pic = slide.shapes.add_picture(
            io.BytesIO(png_bytes),
            PU.emu(bx),
            PU.emu(by),
            PU.emu(max(1.0, bw)),
            PU.emu(max(1.0, bh)),
        )
        PU.disable_shape_shadow(pic)
    except Exception:
        # 极端兜底：仅当光栅化异常时回退为纯渐变底色
        bg = _add_rect(slide, bx, by, bw, bh, fill=tokens["brand_deep"])
        apply_linear_gradient(
            bg,
            [(0.0, tokens["brand_deep"]), (0.5, tokens["brand_primary"]), (1.0, tokens["brand_deep"])],
            angle_deg=28.0,
        )


# ══════════════════════════════════════════════════════════════════════
# 三、校徽 / 校名锁图绘制（根据校徽、标准字和组合标选择标识）
# ══════════════════════════════════════════════════════════════════════

def _render_brand_lockup(
    slide,
    style: Dict[str, Any],
    tokens: Dict[str, str],
    *,
    x: float,
    y: float,
    h: float,
    on_dark: bool,
    align: str = "left",
    compact: bool = False,
    show_en: bool = True,
    banner: bool = False,
) -> float:
    """绘制校标锁图（按 L1/L2/L3 严格统一），返回实际占用宽度 pt。"""
    tier = str(style.get("cover_tier", "L2"))
    school_zh = str(style.get("school_name", "") or "").strip()
    school_en = str(style.get("school_name_en", "") or "").strip() if show_en else ""
    logo_src, wordmark_src, combined = SS.brand_images(style, on_dark)
    if not (school_zh or school_en or logo_src or wordmark_src):
        return 0.0

    zh_color = "#FFFFFF" if on_dark else tokens["brand_primary"]
    en_color = tokens.get("gold_soft", "#E8CAA0") if on_dark else tokens["ink_muted"]
    gold_hex = tokens.get("gold", "#D3B27E")

    zh_fs = (10.5 if compact else 11.5) if not show_en else (15.5 if not compact else 13.5)
    en_fs = 7.2 if not compact else 6.5

    wm_img = load_pil_image(wordmark_src) if wordmark_src else None
    wm_h = (13.5 if compact else 15.0) if not show_en else (18.5 if not compact else 16.5)
    if banner:
        zh_fs, en_fs, wm_h = 20.25, 7.5, 23.25
    wm_w = 0.0
    if wm_img is not None:
        wm_ar = wm_img.size[0] / max(1, wm_img.size[1])
        wm_w = min(145.0 if show_en else 92.0, wm_h * wm_ar)

    # 计算文字/标准字列宽度
    zh_w = wm_w if wm_img is not None else (_measure_single_line_w(school_zh, zh_fs, bold=True) * 1.12 if school_zh else 0.0)
    en_w = _measure_single_line_w(school_en, en_fs, bold=False) * 1.16 if school_en else 0.0
    txt_w = max(zh_w, en_w) + (6.0 if (zh_w or en_w) else 0.0)

    logo_img = load_pil_image(logo_src) if (tier in ("L1", "L2") and logo_src) else None
    if logo_src and tier in ("L1", "L2") and logo_img is None:
        raise ValueError(f"校标图片加载失败：{logo_src[:100]}")
    if wordmark_src and wm_img is None:
        raise ValueError(f"校名图片加载失败：{wordmark_src[:100]}")
    has_icon_area = tier in ("L1", "L2")
    icon_w = 0.0
    icon_h = min(h, 30.0 if (show_en and not compact) else (22.0 if show_en else (15.5 if compact else 18.0)))
    if banner:
        icon_h = h
    gap = (10.5 if banner else 7.0) if (has_icon_area and txt_w > 0) else 0.0

    if logo_img is not None:
        ar = logo_img.size[0] / max(1, logo_img.size[1])
        if combined:
            lw = min(180.0, icon_h * ar)
            lx = x if align == "left" else (x - lw / 2.0 if align == "center" else x - lw)
            ly = y + (h - icon_h) / 2.0
            add_picture_fitted(slide, logo_src, lx, ly, lw, icon_h, fit="contain")
            return lw
        icon_w = min(icon_h * ar, icon_h * 1.4)
    elif has_icon_area:
        icon_w = icon_h

    # L3 在深底封面/目录带一根细金竖条
    l3_bar = (tier == "L3" and show_en and on_dark)
    bar_w = 2.4 if l3_bar else 0.0
    bar_gap = 8.0 if (l3_bar and txt_w > 0) else 0.0

    total_w = max(10.0, bar_w + bar_gap + icon_w + gap + txt_w)
    if align == "center":
        cur_x = x - total_w / 2.0
    elif align == "right":
        cur_x = x - total_w
    else:
        cur_x = x

    if l3_bar:
        _add_rect(slide, cur_x, y + (h - 19.0) / 2.0, bar_w, 19.0, fill=gold_hex)
        cur_x += bar_w + bar_gap

    if has_icon_area and icon_w > 0:
        iy = y + (h - icon_h) / 2.0
        if logo_img is not None:
            add_picture_fitted(slide, logo_src, cur_x, iy, icon_w, icon_h, fit="contain")
        else:
            _draw_emblem_vector(slide, cur_x, iy, icon_w, zh_color)
        cur_x += icon_w + gap

    center_txt = align == "center" and (banner or not has_icon_area) and not l3_bar
    if wm_img is not None:
        wm_x = (cur_x + max(0.0, (txt_w - wm_w) / 2.0)) if center_txt else cur_x
        if school_en:
            top_y = y + max(0.0, (h - (wm_h + en_fs * 1.25 + 2.0)) / 2.0)
            add_picture_fitted(slide, wordmark_src, wm_x, top_y, wm_w, wm_h, fit="contain")
            PU.add_textbox(
                slide, cur_x, top_y + wm_h + 1.5,
                max(20.0, txt_w + 4.0), en_fs * 1.35,
                school_en,
                font_size_pt=en_fs, color_hex=en_color, bold=False,
                font_family=PU.FONT_SERIF, align="center" if center_txt else "left",
                valign="top", line_height=1.15, word_wrap=False, autofit=True,
            )
        else:
            add_picture_fitted(slide, wordmark_src, wm_x, y + (h - wm_h) / 2.0, wm_w, wm_h, fit="contain")
    elif school_zh:
        if school_en:
            PU.add_textbox(
                slide, cur_x, y + max(0.0, (h - (zh_fs * 1.2 + en_fs * 1.2 + 2.0)) / 2.0),
                max(20.0, txt_w + 4.0), zh_fs * 1.28,
                school_zh,
                font_size_pt=zh_fs, color_hex=zh_color, bold=True,
                font_family=PU.FONT_SERIF, align="center" if center_txt else "left",
                valign="top", line_height=1.15, word_wrap=False, autofit=True,
            )
            PU.add_textbox(
                slide, cur_x, y + max(0.0, (h - (zh_fs * 1.2 + en_fs * 1.2 + 2.0)) / 2.0) + zh_fs * 1.22,
                max(20.0, txt_w + 4.0), en_fs * 1.35,
                school_en,
                font_size_pt=en_fs, color_hex=en_color, bold=False,
                font_family=PU.FONT_SERIF, align="center" if center_txt else "left",
                valign="top", line_height=1.15, word_wrap=False, autofit=True,
            )
        else:
            PU.add_textbox(
                slide, cur_x, y, max(20.0, txt_w + 4.0), h,
                school_zh,
                font_size_pt=zh_fs, color_hex=zh_color, bold=True,
                font_family=PU.FONT_SERIF, align="center" if banner else "left", valign="middle",
                line_height=1.15, word_wrap=False, autofit=True,
            )

    return total_w


# ══════════════════════════════════════════════════════════════════════
# 四、封面页（Cov-1 全幅深色 / Cov-2 纯白纸底+居中横幅）
# ══════════════════════════════════════════════════════════════════════

def render_cover_pptx(slide, deck):
    WX.render_pptx("cover", slide, deck)


def render_toc_pptx(slide, deck):
    WX.render_pptx("toc", slide, deck)


def _render_navbar_pptx(
    slide,
    style: Dict[str, Any],
    tokens: Dict[str, str],
    sections: List[Dict[str, Any]],
    cur_sec_num: Any,
    cur_page_no: int,
) -> float:
    """绘制四档顶部导航条（Nav-1..4），返回精确导航条高度 pt。导航条绝不放页码。"""
    nav_style = int(style.get("nav_style", 1))
    nav_h = NAV_HEIGHTS.get(nav_style, 44.0)
    if not sections:
        sections = [{"n": 1, "title": "正文", "pages": [cur_page_no], "subs": []}]

    cur_idx = 0
    for i, s in enumerate(sections):
        if s.get("n") == cur_sec_num:
            cur_idx = i
            break
    dense = len(sections) >= 6

    # 40 px 白标，距右边缘 15 px，与 HTML 一致。
    brand_w = 31.25
    max_nav_x = SLIDE_W - 11.25 - brand_w - 63.75
    avail_nav_w = max(200.0, max_nav_x - SAFE_X0)

    dark_done_hex = CE.mix_colors("#FFFFFF", tokens["brand_primary"], 0.84)
    dark_idle_hex = CE.mix_colors("#FFFFFF", tokens["brand_primary"], 0.66)

    if nav_style == 1:
        # ── Nav-1：44pt 星轨聚光渐变 + 反白序号徽章 + 下方进度圆点 + 细竖分隔线 ──
        bg = _add_rect(slide, 0.0, 0.0, SLIDE_W, nav_h, fill=tokens["brand_deep"])
        apply_linear_gradient(
            bg,
            [(0.0, tokens["brand_deep"]), (0.50, tokens["brand_primary"]), (0.78, tokens["brand_mid"]), (1.0, tokens["brand_deep"])],
            angle_deg=0.0,
        )
        slide.shapes.add_picture(str(WX.ASSETS / "white.png"), PU.emu(SLIDE_W-11.25-brand_w),
                                 PU.emu(7), PU.emu(brand_w), PU.emu(30))

        fs = 10.2 if dense else 10.0
        gap = 10.0 if dense else 16.0
        # 自适应缩放，避免 6 章长标题越界或撞到校徽
        def calc_s1_widths(f_pt: float, g_pt: float) -> Tuple[List[float], float]:
            ws = []
            for i, s in enumerate(sections):
                num_w = 21.0 if i == cur_idx else 15.0
                tw = _measure_single_line_w(str(s.get("title", "")), f_pt, bold=(i == cur_idx))
                pgs = s.get("pages") or [cur_page_no]
                dots_w = len(pgs) * 4.5 + max(0, len(pgs) - 1) * 5.0
                ws.append(max(num_w + 4.5 + tw + 4.0, dots_w + 4.0))
            tot = sum(ws) + max(0, len(ws) - 1) * (2 * g_pt + 0.75)
            return ws, tot

        item_ws, tot_w = calc_s1_widths(fs, gap)
        while tot_w > avail_nav_w and fs > 8.8:
            gap = max(6.0, gap - 2.0)
            fs = round(fs - 0.5, 1)
            item_ws, tot_w = calc_s1_widths(fs, gap)
        if tot_w > avail_nav_w:
            scale = avail_nav_w / max(1.0, tot_w)
            item_ws = [w * scale for w in item_ws]
            gap *= scale

        if len(sections) > 1 and tot_w < avail_nav_w:
            gap += (avail_nav_w - tot_w) / (2 * (len(sections) - 1))
        cx = SAFE_X0
        for i, (s, iw) in enumerate(zip(sections, item_ws)):
            is_act = (i == cur_idx)
            is_done = (i < cur_idx)
            num_str = f"{int(s.get('n', i + 1)):02d}"
            t_str = str(s.get("title", ""))

            num_w = 20.0 if is_act else 15.0
            title_w = max(20.0, iw - num_w - 4.0)
            if is_act:
                _add_rect(slide, cx, 7.5, num_w, 14.5, fill="#FFFFFF", rx=2.5)
                PU.add_textbox(
                    slide, cx, 7.5, num_w, 14.5, num_str,
                    font_size_pt=min(10.0, fs - 0.5), color_hex=tokens["brand_primary"], bold=True,
                    font_family=PU.FONT_SANS, align="center", valign="middle", line_height=1.0, word_wrap=False, autofit=False,
                )
                PU.add_textbox(
                    slide, cx + num_w + 4.0, 6.5, title_w, 16.5, t_str,
                    font_size_pt=fs, color_hex="#FFFFFF", bold=True,
                    font_family=PU.FONT_SANS, align="left", valign="middle", line_height=1.05, word_wrap=False, autofit=True,
                )
            else:
                col_txt = dark_done_hex if is_done else dark_idle_hex
                PU.add_textbox(
                    slide, cx, 6.5, iw, 16.5, f"{num_str} {t_str}",
                    font_size_pt=fs, color_hex=col_txt, bold=False,
                    font_family=PU.FONT_SANS, align="left", valign="middle", line_height=1.05, word_wrap=False, autofit=True,
                )

            # 下方进度圆点（已讲+当前纯白实心 ●，未讲空心细环 ○）
            pgs = s.get("pages") or [cur_page_no]
            max_dots = min(len(pgs), max(1, int((iw + 4.0) // 7.5)))
            dot_d = 4.5 if len(pgs) <= 8 else 3.8
            dot_gap = 5.0 if len(pgs) <= 8 else 3.5
            dots_total_w = max_dots * dot_d + max(0, max_dots - 1) * dot_gap
            dx = cx + max(0.0, (iw - dots_total_w) / 2.0)
            dy = 29.0
            for d_idx in range(max_dots):
                pg_val = pgs[d_idx]
                filled = (pg_val <= cur_page_no)
                if filled:
                    _add_oval(slide, dx, dy, dot_d, dot_d, fill="#FFFFFF", stroke="#FFFFFF", stroke_w=0.6)
                else:
                    _add_oval(
                        slide, dx, dy, dot_d, dot_d, fill=None,
                        stroke="#FFFFFF", stroke_w=0.85, stroke_alpha=0.82 if is_act else 0.46,
                    )
                dx += dot_d + dot_gap

            cx += iw
            if i < len(sections) - 1:
                sep_x = cx + gap
                PU.add_connector_line(slide, sep_x, 13.0, sep_x, 31.0, "#FFFFFF", width_pt=0.75, alpha=0.24)
                cx += 2 * gap + 0.75
        return nav_h

    if nav_style == 2:
        # ── Nav-2：40pt 浅底 + 当前章实心圆角胶囊 ──
        bg = _add_rect(slide, 0.0, 0.0, SLIDE_W, nav_h, fill=tokens["surface_subtle"])
        sp_tree = slide.shapes._spTree
        sp_tree.remove(bg._element)
        sp_tree.insert(2, bg._element)
        PU.add_connector_line(slide, 0.0, nav_h, SLIDE_W, nav_h, tokens["border_subtle"], width_pt=0.75)

        fs = 10.2 if dense else 10.0
        gap = 3.0 if dense else 6.0
        pad_x = 8.0 if dense else 10.0

        def calc_s2_widths(f_pt: float, g_pt: float, px: float) -> Tuple[List[float], float]:
            ws = []
            for i, s in enumerate(sections):
                lbl = f"{int(s.get('n', i + 1)):02d} {s.get('title', '')}"
                ws.append(_measure_single_line_w(lbl, f_pt, bold=(i == cur_idx)) + 2 * px + 4.0)
            return ws, sum(ws) + max(0, len(ws) - 1) * g_pt

        item_ws, tot_w = calc_s2_widths(fs, gap, pad_x)
        while tot_w > avail_nav_w and fs > 8.8:
            pad_x = max(5.0, pad_x - 1.0)
            gap = max(2.0, gap - 1.0)
            fs = round(fs - 0.5, 1)
            item_ws, tot_w = calc_s2_widths(fs, gap, pad_x)

        cx = SAFE_X0
        pill_h = 22.0
        pill_y = (nav_h - pill_h) / 2.0
        for i, (s, iw) in enumerate(zip(sections, item_ws)):
            is_act = (i == cur_idx)
            is_done = (i < cur_idx)
            lbl = f"{int(s.get('n', i + 1)):02d} {s.get('title', '')}"
            if is_act:
                _add_rect(slide, cx, pill_y, iw, pill_h, fill=tokens["brand_primary"], rx=pill_h / 2.0)
                PU.add_textbox(
                    slide, cx, pill_y, iw, pill_h, lbl,
                    font_size_pt=fs, color_hex="#FFFFFF", bold=True,
                    font_family=PU.FONT_SANS, align="center", valign="middle", line_height=1.05, word_wrap=False, autofit=True,
                )
            else:
                col_txt = tokens["ink_secondary"] if is_done else tokens["ink_muted"]
                PU.add_textbox(
                    slide, cx, pill_y, iw, pill_h, lbl,
                    font_size_pt=fs, color_hex=col_txt, bold=False,
                    font_family=PU.FONT_SANS, align="center", valign="middle", line_height=1.05, word_wrap=False, autofit=True,
                )
            cx += iw + gap
        return nav_h

    if nav_style == 3:
        # ── Nav-3：38pt 融底透明 + 底部细灰线 + 当前章 2pt 品牌下划线 ──
        PU.add_connector_line(slide, 0.0, nav_h, SLIDE_W, nav_h, tokens["border_subtle"], width_pt=0.75)

        fs = 10.2 if dense else 10.0
        gap = 14.0 if dense else 24.0

        def calc_s3_widths(f_pt: float, g_pt: float) -> Tuple[List[float], float]:
            ws = []
            for i, s in enumerate(sections):
                lbl = f"{int(s.get('n', i + 1)):02d} {s.get('title', '')}"
                ws.append(_measure_single_line_w(lbl, f_pt, bold=(i == cur_idx)) + 6.0)
            return ws, sum(ws) + max(0, len(ws) - 1) * g_pt

        item_ws, tot_w = calc_s3_widths(fs, gap)
        while tot_w > avail_nav_w and fs > 8.8:
            gap = max(8.0, gap - 3.0)
            fs = round(fs - 0.5, 1)
            item_ws, tot_w = calc_s3_widths(fs, gap)

        cx = SAFE_X0
        for i, (s, iw) in enumerate(zip(sections, item_ws)):
            is_act = (i == cur_idx)
            is_done = (i < cur_idx)
            num_str = f"{int(s.get('n', i + 1)):02d}"
            t_str = str(s.get("title", ""))
            col_txt = tokens["brand_primary"] if is_act else (tokens["ink_secondary"] if is_done else tokens["ink_muted"])
            runs = [[
                {"text": num_str + " ", "font_pt": max(9.0, fs - 1.0), "bold": is_act, "color": col_txt, "family": PU.FONT_SERIF, "baseline": 0},
                {"text": t_str, "font_pt": fs, "bold": is_act, "color": col_txt, "family": PU.FONT_SANS, "baseline": 0},
            ]]
            PU.add_textbox(
                slide, cx, 4.0, iw, nav_h - 8.0, "",
                font_size_pt=fs, color_hex=col_txt, align="left", valign="middle",
                line_height=1.05, word_wrap=False, autofit=True, paragraphs_runs=runs,
            )
            if is_act:
                _add_rect(slide, cx, nav_h - 2.0, iw - 4.0, 2.0, fill=tokens["brand_primary"])
            cx += iw + gap
        return nav_h

    # ── Nav-4：49pt 双层阶梯（上 29pt 聚光渐变一级两位补零章号 + 下 20pt 浅灰二级小节去前导零 1.1/1.2） ──
    top_h, sub_h = 29.0, 20.0
    bg_top = _add_rect(slide, 0.0, 0.0, SLIDE_W, top_h, fill=tokens["brand_deep"])
    apply_linear_gradient(
        bg_top,
        [(0.0, tokens["brand_deep"]), (0.50, tokens["brand_primary"]), (0.78, tokens["brand_mid"]), (1.0, tokens["brand_deep"])],
        angle_deg=0.0,
    )
    sp_tree = slide.shapes._spTree
    sp_tree.remove(bg_top._element)
    sp_tree.insert(2, bg_top._element)

    _add_rect(slide, 0.0, top_h, SLIDE_W, sub_h, fill=tokens["surface_subtle"])
    PU.add_connector_line(slide, 0.0, nav_h, SLIDE_W, nav_h, tokens["border_subtle"], width_pt=0.75)

    # 上层一级章（两位补零 01 02，无竖线、无底条）
    fs1 = 10.0 if dense else 11.0
    gap1 = 12.0 if dense else 22.0

    def calc_s4_l1(f_pt: float, g_pt: float) -> Tuple[List[float], float]:
        ws = []
        for i, s in enumerate(sections):
            lbl = f"{int(s.get('n', i + 1)):02d} {s.get('title', '')}"
            ws.append(_measure_single_line_w(lbl, f_pt, bold=(i == cur_idx)) + 4.0)
        return ws, sum(ws) + max(0, len(ws) - 1) * g_pt

    w1s, tot1 = calc_s4_l1(fs1, gap1)
    while tot1 > avail_nav_w and fs1 > 8.5:
        gap1 = max(7.0, gap1 - 3.0)
        fs1 = round(fs1 - 0.5, 1)
        w1s, tot1 = calc_s4_l1(fs1, gap1)

    cx = SAFE_X0
    for i, (s, iw) in enumerate(zip(sections, w1s)):
        is_act = (i == cur_idx)
        is_done = (i < cur_idx)
        lbl = f"{int(s.get('n', i + 1)):02d} {s.get('title', '')}"
        col_txt = "#FFFFFF" if is_act else (dark_done_hex if is_done else dark_idle_hex)
        PU.add_textbox(
            slide, cx, 3.0, iw, top_h - 6.0, lbl,
            font_size_pt=fs1, color_hex=col_txt, bold=is_act,
            font_family=PU.FONT_SANS, align="left", valign="middle", line_height=1.05, word_wrap=False, autofit=True,
        )
        cx += iw + gap1

    # 下层二级小节（严格去前导零：1.1、1.2、2.1…）
    cur_sec = sections[cur_idx]
    sec_no_clean = str(int(cur_sec.get("n", cur_idx + 1)))  # 绝不补零！
    subs = cur_sec.get("subs") or [{"t": "核心内容", "page": cur_page_no}]
    fs2 = 10.0
    gap2 = 10.0

    def calc_s4_l2(f_pt: float, g_pt: float) -> Tuple[List[float], float]:
        ws = []
        for idx_s, sb in enumerate(subs):
            lbl = f"{sec_no_clean}.{idx_s + 1} {sb.get('t', '')}"
            ws.append(_measure_single_line_w(lbl, f_pt, bold=(sb.get("page") == cur_page_no)) + 4.0)
        return ws, sum(ws) + max(0, len(ws) - 1) * (2 * g_pt + 0.75)

    w2s, tot2 = calc_s4_l2(fs2, gap2)
    while tot2 > SAFE_W and fs2 > 8.0:
        gap2 = max(4.0, gap2 - 2.0)
        fs2 = round(fs2 - 0.5, 1)
        w2s, tot2 = calc_s4_l2(fs2, gap2)

    sx = SAFE_X0
    for idx_s, (sb, sw) in enumerate(zip(subs, w2s)):
        sb_pg = sb.get("page", -1)
        is_act = (sb_pg == cur_page_no)
        is_done = (sb_pg > 0 and sb_pg < cur_page_no)
        col_txt = tokens["brand_primary"] if is_act else (tokens["ink_secondary"] if is_done else tokens["ink_muted"])
        lbl = f"{sec_no_clean}.{idx_s + 1} {sb.get('t', '')}"
        PU.add_textbox(
            slide, sx, top_h + 1.5, min(sw, SAFE_X1 - sx), sub_h - 3.0, lbl,
            font_size_pt=fs2, color_hex=col_txt, bold=is_act,
            font_family=PU.FONT_SANS, align="left", valign="middle", line_height=1.05, word_wrap=False, autofit=True,
        )
        sx += sw
        if idx_s < len(subs) - 1 and sx + gap2 < SAFE_X1 - 8.0:
            sep_x = sx + gap2
            PU.add_connector_line(slide, sep_x, top_h + 5.5, sep_x, top_h + 14.5, tokens["border_strong"], width_pt=0.75)
            sx += 2 * gap2 + 0.75

    return nav_h


def render_content_shell_pptx(slide, deck: Dict[str, Any], slide_spec: Dict[str, Any]) -> None:
    """绘制正文页完整母版外壳：顶部导航条（Nav-1..4）+ 单行主标题（Hdr-1/2）+ 纯中性灰页脚（Ftr-1/2）。"""
    meta = deck.get("meta", {})
    style = deck.get("style", {})
    tokens = CE.get_w1_base_tokens(style.get("school_color", "blue"))
    sections = deck.get("sections") or []
    slides = deck.get("slides") or []
    total_pages = max(1, len(slides))
    cur_page = int(slide_spec.get("page", 1))
    cur_sec = slide_spec.get("sec")
    title_style = int(style.get("title_style", 1))
    foot_style = int(style.get("foot_style", 0))
    lang = style.get("language", "zh")

    slide.shapes.add_picture(str(WX.ASSETS / "body.jpg"), 0, 0, PU.emu(SLIDE_W), PU.emu(SLIDE_H))
    nav_h = _render_navbar_pptx(slide, style, tokens, sections, cur_sec, cur_page)

    # 2. 正文单行主标题区（Hdr-1 醒目色条 / Hdr-2 双轨底线）
    y_title = nav_h + GAP_TOP
    title_text = LE.strip_html(str(slide_spec.get("title", "") or "")).replace("\n", " ").strip()

    if title_style == 3:
        # Hdr-2 双轨底线：左齐 x=42 标题 + 通栏底线 + 左前 2 栏 132.67pt 品牌粗段
        t_fs = SS.compute_slide_title_pt(title_text, title_style)
        PU.add_textbox(
            slide, SAFE_X0, y_title, SAFE_W, 31.6, title_text,
            font_size_pt=t_fs, color_hex=tokens["ink_primary"], bold=True,
            font_family=PU.FONT_SERIF, align="left", valign="middle",
            line_height=1.24, word_wrap=False, autofit=True,
        )
        y_rule = y_title + 41.1
        PU.add_connector_line(slide, SAFE_X0, y_rule, SAFE_X1, y_rule, tokens["border_subtle"], width_pt=1.0)
        _add_rect(slide, SAFE_X0, y_rule - 1.75, 132.67, 2.75, fill=tokens["brand_primary"])
    else:
        # Hdr-1（默认 title_style==1）醒目色条：x=42, w=5.5, h=25.5 圆角柱 + x=56 思源宋体 Bold + 底细线
        _add_rect(slide, SAFE_X0, y_title + 3.0, 5.5, 25.5, fill=tokens["brand_primary"], rx=1.0)
        t_fs = SS.compute_slide_title_pt(title_text, title_style)
        PU.add_textbox(
            slide, 56.0, y_title, 862.0, 31.6, title_text,
            font_size_pt=t_fs, color_hex=tokens["ink_primary"], bold=True,
            font_family=PU.FONT_SERIF, align="left", valign="middle",
            line_height=1.24, word_wrap=False, autofit=True,
        )
        y_rule = y_title + 40.6
        PU.add_connector_line(slide, SAFE_X0, y_rule, SAFE_X1, y_rule, tokens["border_subtle"], width_pt=0.75)

    # 3. 极简页脚区（严格纯中性黑灰，绝对禁止品牌彩色与校徽！）
    footer_left = str(meta.get("footer_left") or "").strip()
    presenter = str(meta.get("presenter", "") or "").strip()
    pres_prefix = "Presenter: " if lang == "en" else "汇报人："

    if foot_style == 1:
        # Ftr-2 浅灰底色通栏（#EFF1F5）
        _add_rect(slide, 0.0, FOOTER_Y, SLIDE_W, FOOTER_H, fill="#EFF1F5")
        PU.add_connector_line(slide, 0.0, FOOTER_Y, SLIDE_W, FOOTER_Y, "#DCE0E7", width_pt=0.75)
        txt_col = "#505862"
        cur_pg_col = "#111315"
        cur_pg_bold = True
        tot_pg_col = "#505862"
    else:
        # Ftr-1（默认 foot_style==0）纯白底 + 版心顶线
        PU.add_connector_line(slide, SAFE_X0, FOOTER_Y, SAFE_X1, FOOTER_Y, "#DCE0E7", width_pt=0.75)
        txt_col = "#68717D"
        cur_pg_col = "#68717D"
        cur_pg_bold = False
        tot_pg_col = "#68717D"

    left_runs: List[Dict[str, Any]] = []
    if footer_left:
        left_runs.append({"text": footer_left, "font_pt": 10.0, "bold": False, "color": txt_col, "family": PU.FONT_SANS, "baseline": 0})
    if presenter:
        if left_runs:
            left_runs.append({"text": " ｜ ", "font_pt": 10.0, "bold": False, "color": "#ADB5C2", "family": PU.FONT_SANS, "baseline": 0})
        left_runs.append({"text": f"{pres_prefix}{presenter}", "font_pt": 10.0, "bold": False, "color": txt_col, "family": PU.FONT_SANS, "baseline": 0})
    if left_runs:
        PU.add_textbox(
            slide, SAFE_X0, FOOTER_Y + 3.0, 700.0, FOOTER_H - 6.0, "",
            font_size_pt=10.0, color_hex=txt_col, align="left", valign="middle",
            line_height=1.2, word_wrap=False, autofit=True, paragraphs_runs=[left_runs],
        )

    pg_runs = [[
        {"text": f"{cur_page:02d}", "font_pt": 10.0, "bold": cur_pg_bold, "color": cur_pg_col, "family": PU.FONT_SANS, "baseline": 0},
        {"text": " / ", "font_pt": 10.0, "bold": False, "color": "#ADB5C2", "family": PU.FONT_SANS, "baseline": 0},
        {"text": f"{total_pages:02d}", "font_pt": 10.0, "bold": False, "color": tot_pg_col, "family": PU.FONT_SANS, "baseline": 0},
    ]]
    PU.add_textbox(
        slide, 760.0, FOOTER_Y + 3.0, SAFE_X1 - 760.0, FOOTER_H - 6.0, "",
        font_size_pt=10.0, color_hex=txt_col, align="right", valign="middle",
        line_height=1.2, word_wrap=False, autofit=False, paragraphs_runs=pg_runs,
    )


# ══════════════════════════════════════════════════════════════════════
# 七、封底页（End-1 B6 纯白极简 / End-2 B1 全幅深色 / End-3 B4 横幅同构）
# ══════════════════════════════════════════════════════════════════════

def render_backcover_pptx(slide, deck):
    WX.render_pptx("backcover", slide, deck)
