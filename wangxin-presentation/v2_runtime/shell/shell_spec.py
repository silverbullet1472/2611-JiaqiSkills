# -*- coding: utf-8 -*-
"""继承的 v2 通用外壳辅助函数。网信中心固定页的双端布局见 wangxin.py。"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Sequence, Tuple

from v2_runtime.core import layout_engine as LE


# ══════════════════════════════════════════════════════════════════════
# 一、双端统一字号与元信息计算规则（严格 pt 单位）
# ══════════════════════════════════════════════════════════════════════

COVER_TYPO_PT: Dict[str, Dict[str, float]] = {
    "1": {
        "main_w": 700.0,
        "sub_pt": 15.0,
        "authors_pt": 10.2,
        "dept_pt": 10.5,
        "badge_pt": 9.8,
        "meta_k_pt": 8.6,
        "meta_v_pt": 12.4,
    },
    "3": {
        "main_w": 792.0,
        "sub_pt": 15.75,
        "authors_pt": 11.25,
        "dept_pt": 10.5,
        "badge_pt": 9.5,
        "meta_k_pt": 10.5,
        "meta_v_pt": 15.0,
    },
}

# 定稿左栏为 1280 画布的约 28%，分隔线单独占 3px。
TOC_PANEL_PX = 360
TOC_DIVIDER_PX = 3


def toc_photo_stops(school_color: str) -> Tuple[Tuple[float, str, float], ...]:
    """实景目录的校色蒙层，顶部校标与底部略深，中段保留建筑细节。"""
    from v2_runtime.core.palette_v2 import get_family

    ramp = get_family(school_color)["ramp"]
    return ((0.0, ramp["800"], 0.81), (0.42, ramp["700"], 0.68), (1.0, ramp["800"], 0.87))


# 目录四套版式统一 pt 尺寸表：(row_pad_y_pt, num_fs_pt, title_fs_pt[, square_size_pt])
# 严格等价于原设计系统 1280×720px 表 × 0.75
TOC_SIZES_PT: Dict[str, Dict[int, Tuple[float, ...]]] = {
    "T1-2": {
        3: (28.5, 28.5, 23.25),
        4: (22.5, 25.5, 21.0),
        5: (17.25, 22.5, 18.75),
        6: (13.5, 19.5, 17.25),
    },
    "T1-3": {
        3: (24.0, 33.0, 22.5),
        4: (28.5, 30.0, 20.25),
        5: (21.0, 27.0, 18.75),
        6: (21.0, 27.0, 18.0),
    },
    "T4-1": {
        3: (30.0, 28.5, 23.25),
        4: (22.5, 25.5, 21.0),
        5: (17.25, 22.5, 18.75),
        6: (13.5, 19.5, 17.25),
    },
    "T5-3": {
        3: (19.5, 16.5, 21.0, 34.5),
        4: (22.5, 15.0, 19.5, 31.5),
        5: (16.5, 14.25, 18.0, 30.0),
        6: (16.5, 14.25, 18.0, 30.0),
    },
}

CHART_TITLE_PT = 13.5
CHART_SOURCE_PT = 10.0


def fit_title_font_pt(
    text: str,
    max_w_pt: float,
    candidates: Sequence[float],
    max_lines: int = 2,
    bold: bool = True,
) -> float:
    """按 PowerPoint 实测字宽安全系数计算不超 max_lines 行的最大字号（HTML 与 PPTX 共用）。"""
    clean = re.sub(r"<br\s*/?>", "\n", str(text or ""), flags=re.IGNORECASE)
    clean = LE.strip_html(clean).strip()
    if not clean:
        return float(candidates[0])
    for fs in candidates:
        lines = LE.measure_text_lines(clean, float(fs), float(max_w_pt), bold=bold, target="pptx")
        if lines <= max_lines:
            return float(fs)
    return float(candidates[-1])


def compute_cover_title_pt(title: str, scheme: str) -> float:
    """封面主标题双端统一字号（单位 pt，防孤尾且确保 Cov-1/Cov-2 均稳定收束在 1–2 行内）。"""
    raw_sch = str(scheme or "1").strip()
    sch = "3" if raw_sch in ("3", "Cov-2", "Cov-3", "cov-2", "cov-3") else "1"
    clean = re.sub(r"<br\s*/?>", "\n", str(title or ""), flags=re.IGNORECASE)
    plain = LE.strip_html(clean).strip()
    if sch == "3":
        # Cov-2 居中横幅：宽 792pt（1056px）
        if "\n" not in clean and len(plain) <= 27:
            fs1 = fit_title_font_pt(clean, 792.0, (34.5, 32.0, 30.0, 28.0, 26.5), max_lines=1, bold=True)
            if LE.measure_text_lines(plain, fs1, 792.0, bold=True, target="pptx") <= 1:
                return fs1
        return fit_title_font_pt(clean, 792.0, (34.5, 32.0, 29.5, 26.5, 23.5, 20.5), max_lines=2, bold=True)
    # Cov-1 全幅深色：宽 700pt（933px），≤24 字优先单行防 1–2 字孤尾
    if "\n" not in clean and len(plain) <= 24:
        fs1 = fit_title_font_pt(clean, 700.0, (32.0, 30.0, 28.0, 26.0), max_lines=1, bold=True)
        if LE.measure_text_lines(plain, fs1, 700.0, bold=True, target="pptx") <= 1:
            return fs1
    return fit_title_font_pt(clean, 700.0, (32.0, 30.0, 27.5, 25.0, 22.5), max_lines=2, bold=True)


def compute_back_title_pt(title: str, layout: str) -> float:
    """封底致谢主标题双端统一字号（单位 pt，单行展示）。"""
    lay = str(layout or "B6")
    if lay == "B4":
        return fit_title_font_pt(title, 760.0, (48.0, 42.0, 36.0, 30.0, 26.0), max_lines=1, bold=True)
    return fit_title_font_pt(title, 760.0, (54.0, 44.0, 36.0, 30.0, 26.0), max_lines=1, bold=True)


def compute_slide_title_pt(title: str, title_style: int = 1) -> float:
    """正文页单行主标题双端统一字号（单位 pt）。"""
    max_w = 860.0 if int(title_style) == 1 else 874.0
    return fit_title_font_pt(title, max_w, (25.5, 24.0, 22.5, 21.0, 19.5, 18.0), max_lines=1, bold=True)


def cover_style(style: Dict[str, Any]) -> Dict[str, Any]:
    """只为封面选版，不改其他页面使用的素材档位。"""
    photo = str(style.get("cover_photo") or "").strip()
    logo_key = "school_logo_on_dark" if photo else "school_logo_on_light"
    logo = str(style.get(logo_key) or style.get("school_logo") or "").strip()
    return {
        **style,
        "cover_photo": photo,
        "cover_scheme": "1" if photo else "3",
        "cover_tier": ("L1" if photo else "L2") if logo else "L3",
    }


def water_ripples_svg(school_color: str, *, vertical: bool = False) -> str:
    """05 水纹叠线。横幅按 1280×340 绘制，HTML 和可编辑版共用同一张 SVG。"""
    from v2_runtime.core.palette_v2 import ripple_colors

    center, middle, edge, light, accent = ripple_colors(school_color)
    # 目录沿用同一束曲线，顺时针旋转并铺满竖栏。给两个 SVG 独立的渐变和滤镜 ID。
    frame = (f'width="{TOC_PANEL_PX}" height="720" viewBox="0 0 340 1280" preserveAspectRatio="none"'
             if vertical else 'width="1280" height="340" viewBox="0 0 1280 340"')
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" class="tex-svg" {frame}>',
        '<g transform="translate(340 0) rotate(90)">' if vertical else "",
        '<defs><radialGradient id="ripple-bg" cx=".53" cy=".57" r=".65">',
        f'<stop offset="0" stop-color="{center}"/><stop offset=".58" stop-color="{middle}"/>',
        f'<stop offset="1" stop-color="{edge}"/></radialGradient>',
        '<filter id="ripple-grain" color-interpolation-filters="sRGB">',
        '<feTurbulence type="fractalNoise" baseFrequency=".59" numOctaves="3" stitchTiles="stitch" seed="96"/>',
        '<feColorMatrix type="saturate" values="0"/></filter></defs>',
        '<rect width="1280" height="340" fill="url(#ripple-bg)"/>',
        f'<path d="M-15 113C219 355 382 214 646 357H-15Z" fill="{accent}" opacity=".08"/>',
        f'<path d="M680 -19C990 101 1122 -4 1310 264V-19Z" fill="{accent}" opacity=".084"/>',
        '<g fill="none" stroke-linecap="round">',
    ]
    # 左下两束曲线错开交叠，右上弧线逐渐加深，标题区留空。
    for k in range(32):
        t, y = k / 31, 66 + 8.95 * k
        d = f"M-40 {y:.2f} C211 {y+237-115*t:.2f} 264 {208+308*t:.2f} 695 {353+144*t:.2f}"
        parts.append(f'<path d="{d}" stroke="{light}" stroke-width=".88" opacity=".2"/>')
    for k in range(36):
        t, y = k / 35, 315 - 6.7 * k
        d = f"M-28 {y:.2f} C147 {y-49+181*t:.2f} 235 {415-179*t:.2f} 708 {357+104*t:.2f}"
        parts.append(f'<path d="{d}" stroke="{accent}" stroke-width=".84" opacity=".26"/>')
    for k in range(35):
        t = k / 34
        d = (f"M{587+15*k} -27 C{956+180*t:.2f} {91-70*t:.2f} "
             f"{1080+102*t:.2f} {-8+69*t:.2f} 1312 {217+118*t:.2f}")
        parts.append(f'<path d="{d}" stroke="{light}" stroke-width=".84" opacity="{.11+.13*t:.2f}"/>')
    parts.append('</g><rect width="1280" height="340" opacity=".21" '
                 'style="mix-blend-mode:soft-light" filter="url(#ripple-grain)"/>')
    if vertical:
        parts.append("</g>")
    svg = "".join(parts) + "</svg>"
    return svg.replace("ripple-", "toc-water-") if vertical else svg


def brand_images(style: Dict[str, Any], on_dark: bool) -> Tuple[str, str, bool]:
    """双端使用同一套深浅底素材。是否含校名由制作时看图指定。"""
    suffix = "_on_dark" if on_dark else "_on_light"

    def source(key: str) -> str:
        return str(style.get(key + suffix) or style.get(key) or "").strip()

    logo = "" if style.get("cover_tier") == "L3" else source("school_logo")
    combined = bool(logo) and style.get("logo_includes_name") is True
    return logo, "" if combined else source("school_wordmark"), combined


def build_cover_meta_items(deck: Dict[str, Any]) -> List[Tuple[str, str]]:
    """构造封面底部元信息三列（HTML 与 PPTX 严格同源，避免一端写“汇报场景”一端写“所属单位”）。"""
    meta = deck.get("meta") or {}
    style = deck.get("style") or {}
    lang = str(style.get("language", "zh") or "zh")
    presenter = str(meta.get("presenter", "") or "").strip()
    badge = str(meta.get("badge", "") or "").strip()
    date_str = str(meta.get("date", "") or "").strip()

    # 两种封面均在顶部显示所属单位，实景封面右上角还会显示汇报场景。
    raw = [
        ("Presenter" if lang == "en" else "汇报人", presenter),
        ("Event" if lang == "en" else "汇报场景", "" if style.get("cover_photo") else badge),
        ("Date" if lang == "en" else "汇报日期", date_str),
    ]
    return [(k, v) for k, v in raw if v]


# ══════════════════════════════════════════════════════════════════════
# 二、三套纯矢量底纹肌理唯一生成器（HTML 直接内联，PPTX 同源高清渲染）
# ══════════════════════════════════════════════════════════════════════

def _hash2(ix: int, iy: int) -> float:
    n = math.sin(ix * 127.1 + iy * 311.7) * 43758.5453123
    return n - math.floor(n)


def _smooth_noise(x: float, y: float) -> float:
    ix, iy = math.floor(x), math.floor(y)
    fx, fy = x - ix, y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    h00 = _hash2(ix, iy)
    h10 = _hash2(ix + 1, iy)
    h01 = _hash2(ix, iy + 1)
    h11 = _hash2(ix + 1, iy + 1)
    return h00 + (h10 - h00) * ux + (h01 - h00) * uy + (h00 - h10 - h01 + h11) * ux * uy


def _fbm(x: float, y: float) -> float:
    return (
        0.62 * _smooth_noise(x, y)
        + 0.28 * _smooth_noise(x * 2.03 + 7.1, y * 2.03 + 3.4)
        + 0.10 * _smooth_noise(x * 4.11 + 1.9, y * 4.11 + 9.2)
    )


def _smoothstep(e0: float, e1: float, x: float) -> float:
    t = max(0.0, min(1.0, (x - e0) / (e1 - e0)))
    return t * t * (3.0 - 2.0 * t)


def build_texture_svg(
    tex_id: str,
    width: int,
    height: int,
    geo: str = "left",
    uid: str = "t1",
    *,
    include_bg: bool = True,
) -> str:
    """生成高精纯矢量底纹 SVG（C2-3A 弦光月牙 / C2-2A 鎏金双绸 / G2-1 几何云阵）。

    当 `include_bg=True`（HTML 端默认）时包含背景渐变与暗角层；
    当 `include_bg=False`（PPTX 高清合成通道使用）时仅输出前景透明纹理矢量层。
    """
    W, H = float(width), float(height)
    is_band = geo not in ("left", "split")
    parts: List[str] = []

    if include_bg:
        gid_bg = f"tex_bg_{uid}"
        gid_vig = f"tex_vig_{uid}"
        if is_band:
            bg_def = (
                f'<radialGradient id="{gid_bg}" cx="50%" cy="45%" r="68%">'
                f'<stop offset="0%" stop-color="var(--cov-bright)"/>'
                f'<stop offset="55%" stop-color="var(--cov-mid)"/>'
                f'<stop offset="100%" stop-color="var(--cov-deep)"/>'
                f"</radialGradient>"
            )
        else:
            bg_def = (
                f'<linearGradient id="{gid_bg}" x1="0%" y1="0%" x2="100%" y2="100%">'
                f'<stop offset="0%" stop-color="var(--cov-deep)"/>'
                f'<stop offset="48%" stop-color="var(--cov-mid)"/>'
                f'<stop offset="82%" stop-color="var(--cov-bright)"/>'
                f'<stop offset="100%" stop-color="var(--cov-deep)"/>'
                f"</linearGradient>"
            )

        vig_def = (
            f'<radialGradient id="{gid_vig}" cx="50%" cy="50%" r="74%">'
            f'<stop offset="55%" stop-color="rgba(0,0,0,0)"/>'
            f'<stop offset="100%" stop-color="rgba(8,4,6,0.26)"/>'
            f"</radialGradient>"
        )
        parts.extend([
            f"<defs>{bg_def}{vig_def}</defs>",
            f'<rect width="{width}" height="{height}" fill="url(#{gid_bg})"/>',
            f'<rect width="{width}" height="{height}" fill="url(#{gid_vig})"/>',
        ])

    if tex_id == "C2-2A":
        k = (H / 416.0) if is_band else 1.0
        ribs = (
            [
                {"cnt": 20, "yB": 0.27, "amp": 46 * k, "fr": 1.22, "ph": 0.8, "hw": 70 * k, "rc": 1.38, "ro": -0.22, "tint": "gold"},
                {"cnt": 14, "yB": 0.76, "amp": 40 * k, "fr": 1.42, "ph": 2.35, "hw": 58 * k, "rc": 1.22, "ro": 0.68, "tint": "ivory"},
            ]
            if is_band
            else [
                {"cnt": 24, "yB": 0.35, "amp": 88.0, "fr": 1.12, "ph": 1.1, "hw": 110.0, "rc": 1.38, "ro": -0.3, "tint": "gold"},
                {"cnt": 16, "yB": 0.72, "amp": 64.0, "fr": 1.38, "ph": 2.6, "hw": 82.0, "rc": 1.22, "ro": 0.55, "tint": "ivory"},
            ]
        )
        steps = 44
        for b in ribs:
            cnt = b["cnt"]
            for j in range(cnt):
                fr = j / max(1, cnt - 1)
                u = fr * 2.0 - 1.0
                env = math.sin(fr * math.pi)
                edge = (j == 0 or j == cnt - 1)
                pts = []
                for s in range(steps + 1):
                    t = s / steps
                    th = t * math.pi * b["rc"] + b["ro"]
                    py = (
                        H * b["yB"]
                        + u * b["hw"] * math.cos(th)
                        + 0.14 * b["hw"] * (u * u - 0.5) * math.sin(th)
                        + math.sin(t * math.pi * b["fr"] + b["ph"]) * b["amp"]
                    )
                    pts.append(f"{t * W:.1f},{py:.1f}")
                alpha = min(0.48, (0.28 if edge else (0.055 + 0.18 * (env ** 0.9))))
                col = (
                    f"rgba(232,200,146,{alpha:.3f})"
                    if (b["tint"] == "gold" and (edge or j % 3 != 2))
                    else f"rgba(255,246,232,{alpha * 0.84:.3f})"
                )
                lw = 1.35 if edge else (0.55 + 0.75 * env)
                parts.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="{col}" stroke-width="{lw:.2f}"/>')

    elif tex_id == "G2-1":
        step = 18 if (W * H > 500_000) else 15
        dots: List[str] = []
        plus_d: List[str] = []
        cross_d: List[str] = []
        sq_d: List[str] = []
        x = 9.0
        while x < W:
            y = 9.0
            while y < H:
                nx, ny = x / W, y / H
                if geo == "center":
                    dist = math.hypot(nx - 0.50, (ny - 0.52) * 1.2)
                    top = 1.0 - 0.82 * math.exp(-(((nx - 0.50) / 0.22) ** 2 + ((ny - 0.14) / 0.10) ** 2))
                    bot = 1.0 - 0.72 * math.exp(-(((nx - 0.50) / 0.24) ** 2 + ((ny - 0.89) / 0.08) ** 2))
                    env = (0.14 + 0.82 * _smoothstep(0.22, 0.66, dist)) * top * bot
                elif geo == "band":
                    env = 0.24 + 0.80 * _smoothstep(0.14, 0.54, math.hypot((nx - 0.50) * 1.05, (ny - 0.50) * 1.25))
                else:
                    east = _smoothstep(0.06, 0.88, nx * 0.88 + (1.0 - ny) * 0.22)
                    breath = 0.28 + 0.72 * _smoothstep(0.14, 0.56, math.hypot((nx - 0.30) * 1.05, (ny - 0.46) * 1.35))
                    tl = 1.0 - 0.62 * math.exp(-(((nx - 0.18) / 0.28) ** 2 + ((ny - 0.10) / 0.16) ** 2))
                    bl = 1.0 - 0.50 * math.exp(-(((nx - 0.22) / 0.34) ** 2 + ((ny - 0.90) / 0.22) ** 2))
                    env = min(1.06, (0.42 + 0.64 * east) * breath * tl * bl)
                f = _fbm(nx * 4.1 + 1.3, ny * 3.0 + 0.7) * env
                if f >= 0.16:
                    px, py = round(x) + 0.5, round(y) + 0.5
                    if f < 0.34:
                        dots.append(f"M{px - 0.8:.1f},{py - 0.8:.1f}h1.6v1.6h-1.6z")
                    elif f < 0.48:
                        plus_d.append(f"M{px - 2.6:.1f},{py:.1f}h5.2M{px:.1f},{py - 2.6:.1f}v5.2")
                    elif f < 0.59:
                        cross_d.append(f"M{px - 2.2:.1f},{py - 2.2:.1f}l4.4,4.4M{px + 2.2:.1f},{py - 2.2:.1f}l-4.4,4.4")
                    else:
                        sq_d.append(f"M{px - 3:.1f},{py - 3:.1f}h6v6h-6z")
                y += step
            x += step
        if dots:
            parts.append(f'<path d="{"".join(dots)}" fill="rgba(255,244,228,0.18)"/>')
        if plus_d:
            parts.append(f'<path d="{"".join(plus_d)}" fill="none" stroke="rgba(255,244,228,0.26)" stroke-width="0.9"/>')
        if cross_d:
            parts.append(f'<path d="{"".join(cross_d)}" fill="none" stroke="rgba(255,244,228,0.36)" stroke-width="0.9"/>')
        if sq_d:
            parts.append(f'<path d="{"".join(sq_d)}" fill="none" stroke="rgba(234,206,162,0.46)" stroke-width="1"/>')

    else:
        # C2-3A 弦光月牙（默认经典弦线扇弧）
        def _fan(cnt: int, gold: bool, pt_fn, a_base: float, a_amp: float, l_base: float, l_amp: float) -> None:
            for k in range(cnt):
                u = k / max(1, cnt - 1)
                env = math.sin(u * math.pi)
                a = a_base + a_amp * (env ** 1.05)
                x0, y0, x1, y1, x2, y2 = pt_fn(u)
                col = (
                    f"rgba(232,200,148,{min(0.6, a * 1.36):.3f})"
                    if (gold and k % 3 == 0)
                    else f"rgba(255,246,232,{min(0.5, a * 0.86):.3f})"
                )
                lw = l_base + l_amp * env
                parts.append(
                    f'<path d="M{x0:.1f},{y0:.1f} Q{x1:.1f},{y1:.1f} {x2:.1f},{y2:.1f}" '
                    f'fill="none" stroke="{col}" stroke-width="{lw:.2f}"/>'
                )

        if not is_band:
            _fan(
                36, True,
                lambda u: (
                    W * (0.44 + 0.64 * u), H * (-0.04 + 0.16 * u * u),
                    W * (0.64 + 0.20 * math.sin(u * math.pi * 0.85)), H * (0.48 + 0.14 * (u - 0.5)),
                    W * (1.06 - 0.54 * u), H * (0.34 + 0.72 * u),
                ),
                0.04, 0.19, 0.48, 0.78,
            )
            _fan(
                18, False,
                lambda u: (
                    W * (0.28 + 0.58 * u), H * 1.05,
                    W * (0.78 + 0.10 * math.cos(u * math.pi)), H * (0.80 - 0.10 * u),
                    W * 1.05, H * (0.58 + 0.46 * (1.0 - u)),
                ),
                0.026, 0.12, 0.42, 0.58,
            )
        else:
            _fan(
                32, True,
                lambda u: (
                    W * (0.62 + 0.44 * u), -0.06 * H,
                    W * (0.79 + 0.11 * math.sin(u * math.pi * 0.85)), H * (0.44 + 0.14 * (u - 0.5)),
                    W * (1.06 - 0.40 * u), H * (0.28 + 0.78 * u),
                ),
                0.038, 0.18, 0.46, 0.74,
            )
            _fan(
                16, False,
                lambda u: (
                    W * (-0.06 + 0.36 * u), H * (0.46 + 0.62 * u),
                    W * (0.14 + 0.12 * math.sin(u * math.pi)), H * (0.80 - 0.08 * u),
                    W * (0.20 + 0.34 * u), H * 1.08,
                ),
                0.025, 0.12, 0.40, 0.56,
            )

    dim_attrs = f' width="{width}" height="{height}"' if not include_bg else ""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" class="tex-svg"{dim_attrs} '
        f'viewBox="0 0 {width} {height}" preserveAspectRatio="xMidYMid slice">'
        f'{"".join(parts)}</svg>'
    )
