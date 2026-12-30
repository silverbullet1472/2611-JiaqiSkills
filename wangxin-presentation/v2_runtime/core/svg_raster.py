# -*- coding: utf-8 -*-
"""高精 SVG 离线光栅化与同源底纹背景图合成器（零浏览器启动、零额外依赖）。

基于已安装的 `pymupdf`（MuPDF）与 `Pillow`，提供两条高保真资产通道：
  1. 任意外部多色 SVG（品牌 Logo、国旗、校徽等，支持 `<style>` CSS 类、`rgba()`、`1em`、`xlink:href` `<use>`）
     毫秒级转为高 DPI 透明 RGBA PNG（通过 `pix.tobytes("png")` 保证纯正非预乘 Alpha，无黑边）；
  2. 封面 / 目录 / 封底三套底纹肌理（弦光月牙 / 鎏金双绸 / 几何云阵）直接复用 `core.shell_spec.build_texture_svg`，
     与精确渐变+暗角层合成高清背景 PNG 铺入 PPTX 最底层，与 HTML 演示台 100% 一致且零卡顿。
"""
from __future__ import annotations

import base64
import hashlib
import io
import math
import pathlib
import re
from functools import lru_cache
from typing import Dict, List, Optional, Sequence, Tuple

import pymupdf
from PIL import Image

from v2_runtime.core import color_engine as CE
from v2_runtime.shell import shell_spec as SS

_SVG_DATA_URI_RE = re.compile(r"^data:image/svg\+xml(?:;charset=[^;,]+)?(;base64)?,(.+)$", re.IGNORECASE | re.DOTALL)


def normalize_svg_for_mupdf(svg_text: str, css_vars: Optional[Dict[str, str]] = None) -> str:
    """将现代 SVG（含 CSS 变量、`<style>` 类、`rgba()`、`1em` 宽高）规范化为 MuPDF 100% 精准渲染的 SVG 1.1。"""
    s = str(svg_text or "").strip()
    if not s:
        return ""

    if css_vars:
        s = re.sub(
            r"var\((--[a-zA-Z0-9_-]+)(?:\s*,\s*([^)]+))?\)",
            lambda m: css_vars.get(m.group(1), (m.group(2) or "#000000").strip()),
            s,
        )

    # 1. 展开 <style> 内的 .class { prop: val; } 规则到对应元素的行内属性
    style_blocks = re.findall(r"<style[^>]*>(.*?)</style>", s, flags=re.IGNORECASE | re.DOTALL)
    cls_styles: Dict[str, Dict[str, str]] = {}
    for blk in style_blocks:
        for m in re.finditer(r"\.([a-zA-Z0-9_-]+)\s*\{([^}]*)\}", blk):
            cname = m.group(1)
            decls = cls_styles.setdefault(cname, {})
            for pair in m.group(2).split(";"):
                if ":" in pair:
                    k, v = pair.split(":", 1)
                    decls[k.strip()] = v.strip()
    if cls_styles:
        def _repl_cls(m: re.Match) -> str:
            full = m.group(0)
            cnames = m.group(1).split()
            extra = []
            for cn in cnames:
                for k, v in cls_styles.get(cn, {}).items():
                    if k in ("fill", "fill-rule", "fill-opacity", "stroke", "stroke-width", "opacity", "stroke-opacity"):
                        extra.append(f'{k}="{v}"')
            return full + (" " + " ".join(extra) if extra else "")

        s = re.sub(r'class="([^"]+)"', _repl_cls, s)
        s = re.sub(r"<style[^>]*>.*?</style>", "", s, flags=re.IGNORECASE | re.DOTALL)

    # 1.5 将行内 style="fill:...;fill-rule:evenodd;..." 展开为显式 XML 属性（修复 MuPDF 忽略 style 内 fill-rule:evenodd 的问题）
    _promote_props = (
        "fill", "fill-rule", "fill-opacity",
        "stroke", "stroke-width", "stroke-opacity", "stroke-linecap", "stroke-linejoin",
        "opacity", "stop-color", "stop-opacity",
    )

    def _promote_inline_style(m: re.Match) -> str:
        raw_style = m.group(1)
        attrs: List[str] = []
        leftover: List[str] = []
        for seg in raw_style.split(";"):
            seg_s = seg.strip()
            if not seg_s or ":" not in seg_s:
                continue
            k, v = seg_s.split(":", 1)
            kl = k.strip().lower()
            vs = v.strip()
            if kl in _promote_props and vs:
                attrs.append(f'{kl}="{vs}"')
            else:
                leftover.append(seg_s)
        parts = []
        if attrs:
            parts.append(" ".join(attrs))
        if leftover:
            parts.append(f'style="{";".join(leftover)}"')
        return " ".join(parts)

    s = re.sub(r'\bstyle\s*=\s*"([^"]*)"', _promote_inline_style, s, flags=re.IGNORECASE)

    # 2. 将 rgba(r,g,b,a) 拆为 SVG 1.1 标准 #RRGGBB + *-opacity
    def _rgba_attr(m: re.Match) -> str:
        attr = m.group(1)
        r, g, b = int(m.group(2)), int(m.group(3)), int(m.group(4))
        a = float(m.group(5))
        hx = f"#{max(0, min(255, r)):02X}{max(0, min(255, g)):02X}{max(0, min(255, b)):02X}"
        op_attr = "stop-opacity" if attr == "stop-color" else f"{attr}-opacity"
        return f'{attr}="{hx}" {op_attr}="{a:.3f}"'

    s = re.sub(
        r'(fill|stroke|stop-color)\s*=\s*"rgba\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([0-9.]+)\s*\)"',
        _rgba_attr,
        s,
        flags=re.IGNORECASE,
    )

    # 3. 保证根 <svg> 有合法数值 width / height（修复 width="1em" 或缺失宽高导致的缩放异常）
    m_vb = re.search(r'viewBox="([^"]+)"', s)
    if m_vb:
        nums = [float(x) for x in re.split(r"[\s,]+", m_vb.group(1).strip()) if x]
        if len(nums) == 4 and nums[2] > 0 and nums[3] > 0:
            vbw, vbh = nums[2], nums[3]

            def _fix_svg_tag(mt: re.Match) -> str:
                tag = mt.group(0)
                if not re.search(r'\bwidth="\d+(?:\.\d+)?(?:px)?"', tag):
                    tag = re.sub(r'\s+width="[^"]*"', "", tag)
                    tag = tag[:-1] + f' width="{vbw:g}">'
                if not re.search(r'\bheight="\d+(?:\.\d+)?(?:px)?"', tag):
                    tag = re.sub(r'\s+height="[^"]*"', "", tag)
                    tag = tag[:-1] + f' height="{vbh:g}">'
                return tag

            s = re.sub(r"<svg\b[^>]*>", _fix_svg_tag, s, count=1, flags=re.IGNORECASE)

    return s


def decode_svg_source(src: str) -> Optional[str]:
    """从 `.svg` 文件路径、`data:image/svg+xml` Data URI 或原始 `<svg...>` 文本中提取 SVG 源码。"""
    s = (src or "").strip()
    if not s:
        return None
    low = s.lower()
    if low.startswith("<svg") or (low.startswith("<?xml") and "<svg" in low):
        return s
    m = _SVG_DATA_URI_RE.match(s)
    if m:
        is_b64 = bool(m.group(1))
        payload = m.group(2)
        try:
            if is_b64:
                return base64.b64decode(payload).decode("utf-8", errors="ignore")
            import urllib.parse
            return urllib.parse.unquote(payload)
        except Exception:
            return None
    if not s.lower().startswith(("http://", "https://", "data:")):
        p = pathlib.Path(s)
        if p.exists() and p.is_file() and p.suffix.lower() == ".svg":
            try:
                return p.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                return None
    return None


@lru_cache(maxsize=256)
def _rasterize_svg_cached(svg_hash: str, norm_svg: str, target_px: int, max_px: int) -> Optional[bytes]:
    try:
        doc = pymupdf.open(stream=norm_svg.encode("utf-8"), filetype="svg")
        if len(doc) == 0:
            doc.close()
            return None
        page = doc[0]
        rect = page.rect
        rw = max(1.0, float(rect.width))
        rh = max(1.0, float(rect.height))
        # 按短边/长边合理放大，保证小图标（如 24×24）渲染到至少 target_px，同时大图（如国旗 1235×650）不超过 max_px
        scale = float(target_px) / max(rw, rh)
        if max(rw, rh) * scale > max_px:
            scale = float(max_px) / max(rw, rh)
        scale = max(0.1, min(32.0, scale))
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=True)
        # 必须通过 pix.tobytes("png") 导出标准非预乘 RGBA，彻底消除半透明黑边
        png_bytes = pix.tobytes("png")
        doc.close()
        return png_bytes
    except Exception:
        return None


def rasterize_svg_to_pil(
    src_or_svg: str,
    *,
    target_px: int = 384,
    max_px: int = 1024,
    css_vars: Optional[Dict[str, str]] = None,
) -> Optional[Image.Image]:
    """将任意 SVG（路径 / Data URI / 源码）高精光栅化为标准 RGBA PIL Image。"""
    raw = decode_svg_source(src_or_svg)
    if not raw:
        return None
    norm = normalize_svg_for_mupdf(raw, css_vars=css_vars)
    if not norm:
        return None
    h = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:20]
    png_bytes = _rasterize_svg_cached(h, norm, int(target_px), int(max_px))
    if not png_bytes:
        return None
    try:
        im = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
        im.load()
        return im
    except Exception:
        return None


def _render_bg_gradient_pil(
    width: int,
    height: int,
    stops: Sequence[Tuple[float, str]],
    *,
    is_radial: bool = False,
    vignette: bool = True,
) -> Image.Image:
    """精确复现 HTML 封面/目录/封底 SVG 背景线性/径向渐变与暗角晕影。"""
    gw = max(64, width // 4)
    gh = max(36, height // 4)
    rgb_stops = [(float(pos), CE.hex_to_rgb(hx)) for pos, hx in stops]

    def sample_stop(t: float) -> Tuple[float, float, float]:
        if t <= rgb_stops[0][0]:
            return rgb_stops[0][1]
        for i in range(len(rgb_stops) - 1):
            p0, c0 = rgb_stops[i]
            p1, c1 = rgb_stops[i + 1]
            if t <= p1:
                u = (t - p0) / max(1e-6, p1 - p0)
                return (
                    c0[0] + (c1[0] - c0[0]) * u,
                    c0[1] + (c1[1] - c0[1]) * u,
                    c0[2] + (c1[2] - c0[2]) * u,
                )
        return rgb_stops[-1][1]

    buf = bytearray(gw * gh * 4)
    idx = 0
    for y in range(gh):
        ny = y / max(1, gh - 1)
        for x in range(gw):
            nx = x / max(1, gw - 1)
            if is_radial:
                t = math.hypot(nx - 0.50, ny - 0.45) / 0.68
            else:
                t = 0.5 * (nx + ny)
            r, g, b = sample_stop(max(0.0, min(1.0, t)))
            if vignette:
                vd = math.hypot(nx - 0.50, ny - 0.50) / 0.74
                if vd > 0.55:
                    va = min(1.0, (vd - 0.55) / 0.45) * 0.26
                    r = r * (1.0 - va) + 8.0 * va
                    g = g * (1.0 - va) + 4.0 * va
                    b = b * (1.0 - va) + 6.0 * va
            buf[idx] = int(max(0, min(255, round(r))))
            buf[idx + 1] = int(max(0, min(255, round(g))))
            buf[idx + 2] = int(max(0, min(255, round(b))))
            buf[idx + 3] = 255
            idx += 4

    small = Image.frombytes("RGBA", (gw, gh), bytes(buf))
    return small.resize((width, height), Image.Resampling.BICUBIC)


@lru_cache(maxsize=64)
def render_texture_png_bytes(
    tex_id: str,
    school_color: str,
    width_px: int,
    height_px: int,
    geo: str = "left",
    scale: float = 1.5,
) -> bytes:
    """生成与 HTML 演示台 100% 同源的封面/目录/封底高清背景底纹 PNG（带缓存复用）。"""
    tokens = CE.get_w1_base_tokens(school_color)
    bp = tokens["brand_primary"]
    bd = tokens["brand_deep"]
    bm = tokens["brand_mid"]
    is_band = geo not in ("left", "split")

    if is_band:
        stops = [(0.0, bm), (0.55, bp), (1.0, bd)]
    else:
        stops = [(0.0, bd), (0.48, bp), (0.82, bm), (1.0, bd)]

    out_w = max(64, int(round(width_px * scale)))
    out_h = max(36, int(round(height_px * scale)))
    base = _render_bg_gradient_pil(out_w, out_h, stops, is_radial=is_band, vignette=True)

    # 复用与 HTML 100% 相同的矢量纹理几何，仅渲染透明前景纹理层
    fg_svg = SS.build_texture_svg(tex_id, int(width_px), int(height_px), geo=geo, uid="tx", include_bg=False)
    norm_fg = normalize_svg_for_mupdf(fg_svg)
    try:
        doc = pymupdf.open(stream=norm_fg.encode("utf-8"), filetype="svg")
        pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=True)
        fg = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGBA")
        doc.close()
        if fg.size != base.size:
            fg = fg.resize(base.size, Image.Resampling.LANCZOS)
        base.alpha_composite(fg)
    except Exception:
        pass

    out_buf = io.BytesIO()
    base.convert("RGB").save(out_buf, format="PNG", optimize=True)
    return out_buf.getvalue()
