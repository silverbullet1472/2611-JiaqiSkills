# -*- coding: utf-8 -*-
"""原生可编辑 PPTX 底层 OOXML 工具集（Wave 0 冻结底座）。

核心保障：
  1. 绝对 pt 行距（<a:spcPts>）+ 显式东亚/西文字体（Noto Sans SC / Noto Serif SC）+ <a:normAutofit/> 防溢兜底；
  2. 完整 SVG Path（含 M/L/H/V/C/S/Q/T/A/Z）到原生 OOXML <a:custGeom> 精确编译（椭圆弧转三次贝塞尔）；
  3. 原生三线表 / 斑马表精细单元格边框（四边独立 <a:lnL/R/T/B>）；
  4. 学术公式原生可编辑文本/上下标排版（彻底避开 PowerPoint 中 plain_omml 渲染空白坑）；
  5. PowerPoint 静态 TTF 字体嵌入（.fntdata + embeddedFontLst 严格遵守 ECMA-376 子节点顺序，并带异常平滑回退开关）。
"""
from __future__ import annotations

import html as html_mod
import io
import math
import pathlib
import re
import zipfile
from typing import Any, Dict, List, Optional, Sequence, Tuple
from xml.etree import ElementTree as ET

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import nsdecls, qn
from pptx.util import Emu, Pt

from v2_runtime.core.speech import format_slide_notes

EMU_PER_PT = 12700
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

FONT_SANS = "Noto Sans SC"
FONT_SERIF = "Noto Serif SC"


def pt(val: float) -> Any:
    return Pt(float(val))


def emu(pt_val: float) -> int:
    return int(round(float(pt_val) * EMU_PER_PT))


def rgb_color(hex_str: str) -> RGBColor:
    s = hex_str.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    return RGBColor(int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def clean_hex(hex_str: str) -> str:
    s = hex_str.strip().lstrip("#").upper()
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    return s


def create_widescreen_prs() -> Presentation:
    """创建标准 16:9（960×540 pt / 13.333×7.5 in）空白演示文稿，并显式关闭 PowerPoint 自动图片压缩。"""
    prs = Presentation()
    prs.slide_width = emu(960.0)
    prs.slide_height = emu(540.0)
    prs.element.set("autoCompressPictures", "0")
    return prs


def add_blank_slide(prs: Presentation):
    """添加纯白空白幻灯片。"""
    blank_layout = prs.slide_layouts[6]
    slide = prs.slides.add_slide(blank_layout)
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    return slide


def set_speech_notes(slide, spec: Dict[str, Any]) -> None:
    """两种 PPTX 均写入完整讲词和翻页过渡语。"""
    set_slide_notes(slide, format_slide_notes(spec))


def set_slide_notes(slide, notes_text: str) -> None:
    text = (notes_text or "").strip()
    if text:
        slide.notes_slide.notes_text_frame.text = text


# ══════════════════════════════════════════════════════════════════════
# 一、形状填充、描边、透明度与圆角
# ══════════════════════════════════════════════════════════════════════

def _apply_alpha_to_srgb(srgb_elem, alpha: float) -> None:
    if alpha >= 0.999:
        return
    val = max(0, min(100000, int(round(alpha * 100000))))
    for old in list(srgb_elem.findall(qn("a:alpha"))):
        srgb_elem.remove(old)
    a_el = etree.SubElement(srgb_elem, qn("a:alpha"))
    a_el.set("val", str(val))


def set_shape_fill(shape, hex_color: Optional[str], alpha: float = 1.0) -> None:
    if not hex_color or hex_color.lower() in ("none", "transparent"):
        shape.fill.background()
        return
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb_color(hex_color)
    if alpha < 0.999:
        spPr = shape._element.spPr
        solid = spPr.find(qn("a:solidFill"))
        if solid is not None:
            srgb = solid.find(qn("a:srgbClr"))
            if srgb is not None:
                _apply_alpha_to_srgb(srgb, alpha)


def _dash_to_prst(dash: Optional[str]) -> Optional[str]:
    if not dash or dash == "none":
        return None
    d = str(dash).strip().lower()
    if d in ("solid", "0"):
        return None
    if d in ("dot", "dotted") or d.startswith("1 ") or d.startswith("2 "):
        return "sysDot"
    if d in ("dash", "dashed"):
        return "dash"
    return "dash"


def set_shape_line(
    shape,
    hex_color: Optional[str],
    width_pt: float = 0.75,
    dash: Optional[str] = None,
    alpha: float = 1.0,
    cap: str = "flat",
    join: str = "round",
) -> None:
    if not hex_color or hex_color.lower() in ("none", "transparent") or width_pt <= 0:
        shape.line.fill.background()
        return
    shape.line.color.rgb = rgb_color(hex_color)
    shape.line.width = pt(width_pt)
    ln = shape._element.spPr.find(qn("a:ln"))
    if ln is not None:
        if cap == "round":
            ln.set("cap", "rnd")
        elif cap == "square":
            ln.set("cap", "sq")
        if alpha < 0.999:
            solid = ln.find(qn("a:solidFill"))
            if solid is not None:
                srgb = solid.find(qn("a:srgbClr"))
                if srgb is not None:
                    _apply_alpha_to_srgb(srgb, alpha)
        prst = _dash_to_prst(dash)
        if prst:
            for old in list(ln.findall(qn("a:prstDash"))):
                ln.remove(old)
            pd = etree.SubElement(ln, qn("a:prstDash"))
            pd.set("val", prst)
        if join == "round":
            for old in list(ln.findall(qn("a:round"))):
                ln.remove(old)
            etree.SubElement(ln, qn("a:round"))


def set_rounded_rect_radius(shape, radius_pt: float, w_pt: float, h_pt: float) -> None:
    short_side = max(1.0, min(float(w_pt), float(h_pt)))
    adj = max(0.0, min(0.5, float(radius_pt) / short_side))
    if len(shape.adjustments) > 0:
        shape.adjustments[0] = adj


def disable_shape_shadow(shape) -> None:
    spPr = shape._element.spPr
    for old in list(spPr.findall(qn("a:effectLst"))):
        spPr.remove(old)
    etree.SubElement(spPr, qn("a:effectLst"))


# ══════════════════════════════════════════════════════════════════════
# 二、富文本解析与绝对 pt 行距文本框（含 normAutofit）
# ══════════════════════════════════════════════════════════════════════

_RICH_TOKEN_RE = re.compile(r"(<br\s*/?>|</?(?:b|strong|i|em|small|sub|sup|span)\b[^>]*>)", re.IGNORECASE)


def parse_inline_html_runs(
    html_text: str,
    base_font_pt: float,
    base_color_hex: str,
    base_bold: bool = False,
    base_family: str = FONT_SANS,
) -> List[List[Dict[str, Any]]]:
    """将含简单内联标签（<b>/<i>/<small>/<sub>/<sup>/<br>）的文本拆分为按段分组的 Run 列表。"""
    text = str(html_text or "")
    paragraphs: List[List[Dict[str, Any]]] = [[]]
    bold_depth = 1 if base_bold else 0
    italic_depth = 0
    small_depth = 0
    sub_depth = 0
    sup_depth = 0
    color_stack: List[str] = [base_color_hex]

    for seg in _RICH_TOKEN_RE.split(text):
        if not seg:
            continue
        low = seg.lower()
        if low.startswith("<br"):
            paragraphs.append([])
        elif low in ("<b>", "<strong>") or low.startswith("<b ") or low.startswith("<strong "):
            bold_depth += 1
        elif low in ("</b>", "</strong>"):
            bold_depth = max(0, bold_depth - 1)
        elif low in ("<i>", "<em>"):
            italic_depth += 1
        elif low in ("</i>", "</em>"):
            italic_depth = max(0, italic_depth - 1)
        elif low.startswith("<small"):
            small_depth += 1
        elif low == "</small>":
            small_depth = max(0, small_depth - 1)
        elif low.startswith("<sub"):
            sub_depth += 1
        elif low == "</sub>":
            sub_depth = max(0, sub_depth - 1)
        elif low.startswith("<sup"):
            sup_depth += 1
        elif low == "</sup>":
            sup_depth = max(0, sup_depth - 1)
        elif low.startswith("<span"):
            m_col = re.search(r"color\s*:\s*(#[0-9A-Fa-f]{3,6})", seg)
            color_stack.append(m_col.group(1) if m_col else color_stack[-1])
        elif low == "</span>":
            if len(color_stack) > 1:
                color_stack.pop()
        else:
            decoded = html_mod.unescape(seg)
            lines = decoded.split("\n")
            for idx, ln in enumerate(lines):
                if idx > 0:
                    paragraphs.append([])
                if ln:
                    fs = base_font_pt * (0.68 if small_depth > 0 else 1.0)
                    baseline = -25000 if sub_depth > 0 else (30000 if sup_depth > 0 else 0)
                    paragraphs[-1].append({
                        "text": ln,
                        "font_pt": fs,
                        "bold": bold_depth > 0,
                        "italic": italic_depth > 0,
                        "color": color_stack[-1],
                        "family": base_family,
                        "baseline": baseline,
                    })
    return paragraphs


def apply_run_style(
    run,
    font_size_pt: float,
    color_hex: str,
    bold: bool = False,
    italic: bool = False,
    font_family: str = FONT_SANS,
    baseline: int = 0,
) -> None:
    run.font.size = pt(font_size_pt)
    run.font.bold = bool(bold)
    run.font.italic = bool(italic)
    run.font.color.rgb = rgb_color(color_hex)
    run.font.name = font_family

    rPr = run._r.get_or_add_rPr()
    if baseline:
        rPr.set("baseline", str(int(baseline)))
    # 显式写入 latin / ea / cs，避免中文在 PowerPoint 中退回宋体/等线
    for tag in ("a:latin", "a:ea", "a:cs"):
        el = rPr.find(qn(tag))
        if el is None:
            el = etree.SubElement(rPr, qn(tag))
        el.set("typeface", font_family)


def set_paragraph_spacing_pts(
    paragraph,
    line_spacing_pt: float,
    space_before_pt: float = 0.0,
    space_after_pt: float = 0.0,
) -> None:
    """严格写死绝对 pt 行距（<a:spcPts>），杜绝不同版本 Office 相对倍距膨胀。"""
    pPr = paragraph._p.get_or_add_pPr()
    for tag in ("a:lnSpc", "a:spcBef", "a:spcAft"):
        for old in list(pPr.findall(qn(tag))):
            pPr.remove(old)

    lnSpc = etree.SubElement(pPr, qn("a:lnSpc"))
    spcPts = etree.SubElement(lnSpc, qn("a:spcPts"))
    spcPts.set("val", str(max(600, int(round(line_spacing_pt * 100)))))

    if space_before_pt > 0:
        sb = etree.SubElement(pPr, qn("a:spcBef"))
        sbp = etree.SubElement(sb, qn("a:spcPts"))
        sbp.set("val", str(int(round(space_before_pt * 100))))
    if space_after_pt > 0:
        sa = etree.SubElement(pPr, qn("a:spcAft"))
        sap = etree.SubElement(sa, qn("a:spcPts"))
        sap.set("val", str(int(round(space_after_pt * 100))))


def set_body_autofit(text_frame, norm_autofit: bool = True, font_scale_pct: Optional[int] = None) -> None:
    """设置文本框 <a:normAutofit/> 兜底（轻度防溢出，不撑破外框）。"""
    bodyPr = text_frame._txBody.bodyPr
    for tag in ("a:noAutofit", "a:normAutofit", "a:spAutoFit"):
        for old in list(bodyPr.findall(qn(tag))):
            bodyPr.remove(old)
    if norm_autofit:
        nf = etree.SubElement(bodyPr, qn("a:normAutofit"))
        if font_scale_pct is not None:
            nf.set("fontScale", str(int(font_scale_pct * 1000)))
    else:
        etree.SubElement(bodyPr, qn("a:noAutofit"))


_ALIGN_MAP = {
    "left": PP_ALIGN.LEFT,
    "start": PP_ALIGN.LEFT,
    "center": PP_ALIGN.CENTER,
    "middle": PP_ALIGN.CENTER,
    "right": PP_ALIGN.RIGHT,
    "end": PP_ALIGN.RIGHT,
    "justify": PP_ALIGN.JUSTIFY,
}

_VALIGN_MAP = {
    "top": MSO_ANCHOR.TOP,
    "middle": MSO_ANCHOR.MIDDLE,
    "center": MSO_ANCHOR.MIDDLE,
    "bottom": MSO_ANCHOR.BOTTOM,
}


def add_textbox(
    slide,
    x_pt: float,
    y_pt: float,
    w_pt: float,
    h_pt: float,
    text: str = "",
    *,
    font_size_pt: float = 12.0,
    color_hex: str = "#111315",
    bold: bool = False,
    italic: bool = False,
    font_family: str = FONT_SANS,
    align: str = "left",
    valign: str = "top",
    line_spacing_pt: Optional[float] = None,
    line_height: float = 1.42,
    space_after_pt: float = 0.0,
    margins: Tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0),
    word_wrap: bool = True,
    autofit: bool = True,
    rotate: float = 0.0,
    parse_html: bool = True,
    paragraphs_runs: Optional[List[List[Dict[str, Any]]]] = None,
):
    """创建原生可编辑文本框：绝对 pt 行距 + 显式思源字体 + 内联富文本 + normAutofit。"""
    w_safe = max(2.0, float(w_pt))
    h_safe = max(2.0, float(h_pt))
    tb = slide.shapes.add_textbox(emu(x_pt), emu(y_pt), emu(w_safe), emu(h_safe))
    if abs(rotate) > 0.01:
        tb.rotation = float(rotate)

    tf = tb.text_frame
    tf.word_wrap = bool(word_wrap)
    tf.vertical_anchor = _VALIGN_MAP.get(valign, MSO_ANCHOR.TOP)
    ml, mt, mr, mb = margins
    tf.margin_left = emu(ml)
    tf.margin_top = emu(mt)
    tf.margin_right = emu(mr)
    tf.margin_bottom = emu(mb)

    eff_lsp = float(line_spacing_pt) if line_spacing_pt is not None else round(font_size_pt * line_height, 2)
    pp_align = _ALIGN_MAP.get(align, PP_ALIGN.LEFT)

    if paragraphs_runs is None:
        if parse_html and ("<" in str(text) or "&" in str(text)):
            paragraphs_runs = parse_inline_html_runs(text, font_size_pt, color_hex, bold, font_family)
        else:
            lines = str(text or "").split("\n")
            paragraphs_runs = [
                [{
                    "text": ln,
                    "font_pt": font_size_pt,
                    "bold": bold,
                    "italic": italic,
                    "color": color_hex,
                    "family": font_family,
                    "baseline": 0,
                }]
                for ln in lines
            ]

    for p_idx, runs in enumerate(paragraphs_runs):
        p = tf.paragraphs[0] if p_idx == 0 else tf.add_paragraph()
        p.alignment = pp_align
        set_paragraph_spacing_pts(p, eff_lsp, space_after_pt=space_after_pt if p_idx < len(paragraphs_runs) - 1 else 0.0)
        if not runs:
            r = p.add_run()
            r.text = ""
            apply_run_style(r, font_size_pt, color_hex, bold=bold, italic=italic, font_family=font_family)
            continue
        for rspec in runs:
            r = p.add_run()
            r.text = str(rspec.get("text", ""))
            apply_run_style(
                r,
                font_size_pt=float(rspec.get("font_pt", font_size_pt)),
                color_hex=str(rspec.get("color", color_hex)),
                bold=bool(rspec.get("bold", bold)),
                italic=bool(rspec.get("italic", italic)),
                font_family=str(rspec.get("family", font_family)),
                baseline=int(rspec.get("baseline", 0)),
            )

    set_body_autofit(tf, norm_autofit=autofit)
    return tb


def render_math_formula(
    slide,
    x_pt: float,
    y_pt: float,
    w_pt: float,
    h_pt: float,
    formula_text: str,
    *,
    font_size_pt: float = 17.0,
    color_hex: str = "#111315",
    align: str = "center",
):
    r"""原生可编辑学术公式渲染（使用衬线体 + 真实 OOXML baseline 上下标偏移，彻底规避 plain_omml 空白坑）。

    支持输入：
      - 含 `<sub>`/`<sup>` 的 HTML 公式（如 `Y<sub>it</sub> = α<sub>i</sub> + β · AI<sub>it</sub> + ε<sub>it</sub>`）
      - 简易 LaTeX 风格上下标（如 `Y_{it} = \alpha_i + \beta \cdot AI_{it}`）
    """
    s = str(formula_text or "")
    # 常见 LaTeX 符号平滑转 Unicode（若用户输入轻量 LaTeX）
    latex_map = {
        r"\alpha": "α", r"\beta": "β", r"\gamma": "γ", r"\delta": "δ",
        r"\epsilon": "ε", r"\varepsilon": "ε", r"\theta": "θ", r"\lambda": "λ",
        r"\mu": "μ", r"\sigma": "σ", r"\tau": "τ", r"\phi": "φ", r"\omega": "ω",
        r"\Delta": "Δ", r"\Sigma": "Σ", r"\sum": "∑", r"\prod": "∏",
        r"\cdot": "·", r"\times": "×", r"\pm": "±", r"\leq": "≤", r"\geq": "≥",
        r"\neq": "≠", r"\approx": "≈", r"\in": "∈", r"\rightarrow": "→",
    }
    for k, v in latex_map.items():
        s = s.replace(k, v)
    # 简易 _{...} / ^{...} 转 <sub>/<sup>
    if "<sub" not in s.lower() and "<sup" not in s.lower():
        s = re.sub(r"_\{([^}]+)\}", r"<sub>\1</sub>", s)
        s = re.sub(r"\^\{([^}]+)\}", r"<sup>\1</sup>", s)
        s = re.sub(r"_([A-Za-z0-9]+)", r"<sub>\1</sub>", s)
        s = re.sub(r"\^([A-Za-z0-9*+\-]+)", r"<sup>\1</sup>", s)

    return add_textbox(
        slide, x_pt, y_pt, w_pt, h_pt, s,
        font_size_pt=font_size_pt,
        color_hex=color_hex,
        bold=True,
        font_family=FONT_SERIF,
        align=align,
        valign="middle",
        line_height=1.45,
        parse_html=True,
        autofit=True,
    )


# ══════════════════════════════════════════════════════════════════════
# 三、原生表格边框与单元格样式
# ══════════════════════════════════════════════════════════════════════

def set_cell_border(
    cell,
    side: str,
    hex_color: Optional[str],
    width_pt: float = 0.75,
) -> None:
    """独立控制单元格某一条边（left / right / top / bottom）的边框颜色与线宽。"""
    tag_map = {"left": "a:lnL", "right": "a:lnR", "top": "a:lnT", "bottom": "a:lnB"}
    ln_tag = tag_map[side]
    tcPr = cell._tc.get_or_add_tcPr()
    for old in list(tcPr.findall(qn(ln_tag))):
        tcPr.remove(old)
    ln = etree.SubElement(tcPr, qn(ln_tag))
    if not hex_color or hex_color.lower() in ("none", "transparent") or width_pt <= 0:
        ln.set("w", "0")
        etree.SubElement(ln, qn("a:noFill"))
        return
    ln.set("w", str(emu(width_pt)))
    ln.set("cap", "flat")
    ln.set("cmpd", "sng")
    ln.set("algn", "ctr")
    sf = etree.SubElement(ln, qn("a:solidFill"))
    srgb = etree.SubElement(sf, qn("a:srgbClr"))
    srgb.set("val", clean_hex(hex_color))


def set_cell_fill(cell, hex_color: Optional[str]) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    for tag in ("a:solidFill", "a:noFill"):
        for old in list(tcPr.findall(qn(tag))):
            tcPr.remove(old)
    if not hex_color or hex_color.lower() in ("none", "transparent"):
        etree.SubElement(tcPr, qn("a:noFill"))
        return
    sf = etree.SubElement(tcPr, qn("a:solidFill"))
    srgb = etree.SubElement(sf, qn("a:srgbClr"))
    srgb.set("val", clean_hex(hex_color))


def style_table_cell(
    cell,
    text: str,
    *,
    font_size_pt: float = 11.5,
    color_hex: str = "#2B3036",
    bold: bool = False,
    font_family: str = FONT_SANS,
    align: str = "left",
    valign: str = "middle",
    fill_hex: Optional[str] = None,
    margins: Tuple[float, float, float, float] = (8.0, 6.0, 8.0, 6.0),
    line_height: float = 1.38,
    borders: Optional[Dict[str, Tuple[Optional[str], float]]] = None,
) -> None:
    set_cell_fill(cell, fill_hex)
    ml, mt, mr, mb = margins
    cell.margin_left = emu(ml)
    cell.margin_top = emu(mt)
    cell.margin_right = emu(mr)
    cell.margin_bottom = emu(mb)
    cell.vertical_anchor = _VALIGN_MAP.get(valign, MSO_ANCHOR.MIDDLE)

    if borders:
        for side, (bcol, bw) in borders.items():
            set_cell_border(cell, side, bcol, bw)
    else:
        for side in ("left", "right", "top", "bottom"):
            set_cell_border(cell, side, None, 0)

    tf = cell.text_frame
    tf.word_wrap = True
    runs_by_p = parse_inline_html_runs(text, font_size_pt, color_hex, bold, font_family)
    pp_align = _ALIGN_MAP.get(align, PP_ALIGN.LEFT)
    lsp = round(font_size_pt * line_height, 2)
    for p_idx, runs in enumerate(runs_by_p):
        p = tf.paragraphs[0] if p_idx == 0 else tf.add_paragraph()
        p.alignment = pp_align
        set_paragraph_spacing_pts(p, lsp)
        for rspec in runs:
            r = p.add_run()
            r.text = str(rspec.get("text", ""))
            apply_run_style(
                r,
                font_size_pt=float(rspec.get("font_pt", font_size_pt)),
                color_hex=str(rspec.get("color", color_hex)),
                bold=bool(rspec.get("bold", bold)),
                italic=bool(rspec.get("italic", False)),
                font_family=str(rspec.get("family", font_family)),
                baseline=int(rspec.get("baseline", 0)),
            )


# ══════════════════════════════════════════════════════════════════════
# 四、直线连接件与 SVG Path → OOXML <a:custGeom> 原生矢量编译
# ══════════════════════════════════════════════════════════════════════

def add_connector_line(
    slide,
    x1_pt: float,
    y1_pt: float,
    x2_pt: float,
    y2_pt: float,
    color_hex: str,
    width_pt: float = 1.0,
    dash: Optional[str] = None,
    alpha: float = 1.0,
    arrow_start: bool = False,
    arrow_end: bool = False,
):
    """绘制原生直线连接件（支持任意方向与箭头端点）。"""
    conn = slide.shapes.add_connector(
        MSO_CONNECTOR.STRAIGHT,
        emu(x1_pt), emu(y1_pt), emu(x2_pt), emu(y2_pt),
    )
    set_shape_line(conn, color_hex, width_pt=width_pt, dash=dash, alpha=alpha, cap="round")
    disable_shape_shadow(conn)
    ln = conn._element.spPr.find(qn("a:ln"))
    if ln is not None:
        if arrow_start:
            he = etree.SubElement(ln, qn("a:headEnd"))
            he.set("type", "triangle")
            he.set("w", "med")
            he.set("len", "med")
        if arrow_end:
            te = etree.SubElement(ln, qn("a:tailEnd"))
            te.set("type", "triangle")
            te.set("w", "med")
            te.set("len", "med")
    return conn


_PATH_TOK_RE = re.compile(r"[MmZzLlHhVvCcSsQqTtAa]|[-+]?(?:\d*\.\d+|\d+)(?:[eE][-+]?\d+)?")


def _arc_to_cubics(
    x1: float, y1: float, rx: float, ry: float, phi_deg: float,
    large_arc: int, sweep: int, x2: float, y2: float,
) -> List[Tuple[float, float, float, float, float, float]]:
    """按 W3C SVG 1.1 F.6.5/F.6.6 将椭圆弧精确转为若干段三次贝塞尔曲线。"""
    if abs(x1 - x2) < 1e-7 and abs(y1 - y2) < 1e-7:
        return []
    rx, ry = abs(rx), abs(ry)
    if rx < 1e-7 or ry < 1e-7:
        return [(x1, y1, x2, y2, x2, y2)]

    phi = math.radians(phi_deg % 360.0)
    cos_p, sin_p = math.cos(phi), math.sin(phi)
    dx2 = (x1 - x2) / 2.0
    dy2 = (y1 - y2) / 2.0
    x1p = cos_p * dx2 + sin_p * dy2
    y1p = -sin_p * dx2 + cos_p * dy2

    lam = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
    if lam > 1.0:
        scale = math.sqrt(lam)
        rx *= scale
        ry *= scale

    num = max(0.0, rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p)
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    coef = math.sqrt(num / den) if den > 1e-12 else 0.0
    if large_arc == sweep:
        coef = -coef
    cxp = coef * (rx * y1p / ry)
    cyp = coef * (-ry * x1p / rx)

    cx = cos_p * cxp - sin_p * cyp + (x1 + x2) / 2.0
    cy = sin_p * cxp + cos_p * cyp + (y1 + y2) / 2.0

    def _angle(ux: float, uy: float, vx: float, vy: float) -> float:
        dot = ux * vx + uy * vy
        mag = math.hypot(ux, uy) * math.hypot(vx, vy)
        if mag < 1e-12:
            return 0.0
        cos_v = max(-1.0, min(1.0, dot / mag))
        ang = math.acos(cos_v)
        return -ang if (ux * vy - uy * vx) < 0 else ang

    vx1, vy1 = (x1p - cxp) / rx, (y1p - cyp) / ry
    vx2, vy2 = (-x1p - cxp) / rx, (-y1p - cyp) / ry
    theta1 = _angle(1.0, 0.0, vx1, vy1)
    dtheta = _angle(vx1, vy1, vx2, vy2)
    if not sweep and dtheta > 0:
        dtheta -= 2.0 * math.pi
    elif sweep and dtheta < 0:
        dtheta += 2.0 * math.pi

    segs = max(1, int(math.ceil(abs(dtheta) / (math.pi / 2.0))))
    dt = dtheta / segs
    cubics: List[Tuple[float, float, float, float, float, float]] = []

    def _map(ux: float, uy: float) -> Tuple[float, float]:
        return (
            cx + cos_p * rx * ux - sin_p * ry * uy,
            cy + sin_p * rx * ux + cos_p * ry * uy,
        )

    for i in range(segs):
        t1 = theta1 + i * dt
        t2 = t1 + dt
        alpha = (4.0 / 3.0) * math.tan(dt / 4.0)
        c1, s1 = math.cos(t1), math.sin(t1)
        c2, s2 = math.cos(t2), math.sin(t2)
        p1 = _map(c1 - alpha * s1, s1 + alpha * c1)
        p2 = _map(c2 + alpha * s2, s2 - alpha * c2)
        pe = _map(c2, s2)
        cubics.append((p1[0], p1[1], p2[0], p2[1], pe[0], pe[1]))
    return cubics


_CMD_RE = re.compile(r"[MmZzLlHhVvCcSsQqTtAa]")
_NUM_RE = re.compile(r"[-+]?(?:\d*\.\d+|\d+)(?:[eE][-+]?\d+)?")
_FLAG_RE = re.compile(r"[01]")


def parse_svg_path_to_commands(d: str) -> List[Tuple[Any, ...]]:
    """将任意 SVG Path 字符串（含紧缩弧标志如 a4 4 0 012.5 5）解析为绝对坐标命令列表。"""
    s = d or ""
    n = len(s)
    pos = 0
    cmds: List[Tuple[Any, ...]] = []
    cx, cy = 0.0, 0.0
    sx, sy = 0.0, 0.0
    last_ctrl_c: Optional[Tuple[float, float]] = None
    last_ctrl_q: Optional[Tuple[float, float]] = None
    cur_cmd = ""

    def skip_ws():
        nonlocal pos
        while pos < n and s[pos] in " \t\r\n,":
            pos += 1

    def has_num() -> bool:
        skip_ws()
        return pos < n and _NUM_RE.match(s, pos) is not None

    def read_num() -> float:
        nonlocal pos
        skip_ws()
        m = _NUM_RE.match(s, pos)
        if not m:
            raise ValueError(f"Expected number at pos {pos} in path: {s[max(0,pos-10):pos+20]!r}")
        pos = m.end()
        return float(m.group(0))

    def read_flag() -> int:
        nonlocal pos
        skip_ws()
        m = _FLAG_RE.match(s, pos)
        if not m:
            raise ValueError(f"Expected arc flag 0/1 at pos {pos} in path: {s[max(0,pos-10):pos+20]!r}")
        pos = m.end()
        return int(m.group(0))

    while pos < n:
        skip_ws()
        if pos >= n:
            break
        if _CMD_RE.match(s, pos):
            cur_cmd = s[pos]
            pos += 1
        elif not cur_cmd:
            break

        if cur_cmd in ("M", "m"):
            first = True
            while has_num():
                x, y = read_num(), read_num()
                if cur_cmd == "m":
                    x += cx
                    y += cy
                if first:
                    cmds.append(("M", x, y))
                    sx, sy = x, y
                    first = False
                else:
                    cmds.append(("L", x, y))
                cx, cy = x, y
                last_ctrl_c = last_ctrl_q = None
            cur_cmd = "L" if cur_cmd == "M" else "l"

        elif cur_cmd in ("L", "l"):
            while has_num():
                x, y = read_num(), read_num()
                if cur_cmd == "l":
                    x += cx
                    y += cy
                cmds.append(("L", x, y))
                cx, cy = x, y
                last_ctrl_c = last_ctrl_q = None

        elif cur_cmd in ("H", "h"):
            while has_num():
                x = read_num()
                if cur_cmd == "h":
                    x += cx
                cmds.append(("L", x, cy))
                cx = x
                last_ctrl_c = last_ctrl_q = None

        elif cur_cmd in ("V", "v"):
            while has_num():
                y = read_num()
                if cur_cmd == "v":
                    y += cy
                cmds.append(("L", cx, y))
                cy = y
                last_ctrl_c = last_ctrl_q = None

        elif cur_cmd in ("C", "c"):
            while has_num():
                x1, y1, x2, y2, x, y = read_num(), read_num(), read_num(), read_num(), read_num(), read_num()
                if cur_cmd == "c":
                    x1 += cx; y1 += cy; x2 += cx; y2 += cy; x += cx; y += cy
                cmds.append(("C", x1, y1, x2, y2, x, y))
                last_ctrl_c = (x2, y2)
                last_ctrl_q = None
                cx, cy = x, y

        elif cur_cmd in ("S", "s"):
            while has_num():
                x2, y2, x, y = read_num(), read_num(), read_num(), read_num()
                if cur_cmd == "s":
                    x2 += cx; y2 += cy; x += cx; y += cy
                if last_ctrl_c is not None:
                    x1 = 2 * cx - last_ctrl_c[0]
                    y1 = 2 * cy - last_ctrl_c[1]
                else:
                    x1, y1 = cx, cy
                cmds.append(("C", x1, y1, x2, y2, x, y))
                last_ctrl_c = (x2, y2)
                last_ctrl_q = None
                cx, cy = x, y

        elif cur_cmd in ("Q", "q"):
            while has_num():
                qx, qy, x, y = read_num(), read_num(), read_num(), read_num()
                if cur_cmd == "q":
                    qx += cx; qy += cy; x += cx; y += cy
                x1 = cx + (2.0 / 3.0) * (qx - cx)
                y1 = cy + (2.0 / 3.0) * (qy - cy)
                x2 = x + (2.0 / 3.0) * (qx - x)
                y2 = y + (2.0 / 3.0) * (qy - y)
                cmds.append(("C", x1, y1, x2, y2, x, y))
                last_ctrl_q = (qx, qy)
                last_ctrl_c = None
                cx, cy = x, y

        elif cur_cmd in ("T", "t"):
            while has_num():
                x, y = read_num(), read_num()
                if cur_cmd == "t":
                    x += cx; y += cy
                if last_ctrl_q is not None:
                    qx = 2 * cx - last_ctrl_q[0]
                    qy = 2 * cy - last_ctrl_q[1]
                else:
                    qx, qy = cx, cy
                x1 = cx + (2.0 / 3.0) * (qx - cx)
                y1 = cy + (2.0 / 3.0) * (qy - cy)
                x2 = x + (2.0 / 3.0) * (qx - x)
                y2 = y + (2.0 / 3.0) * (qy - y)
                cmds.append(("C", x1, y1, x2, y2, x, y))
                last_ctrl_q = (qx, qy)
                last_ctrl_c = None
                cx, cy = x, y

        elif cur_cmd in ("A", "a"):
            while has_num():
                rx, ry, rot = read_num(), read_num(), read_num()
                large_arc, sweep = read_flag(), read_flag()
                x, y = read_num(), read_num()
                if cur_cmd == "a":
                    x += cx; y += cy
                for cub in _arc_to_cubics(cx, cy, rx, ry, rot, large_arc, sweep, x, y):
                    cmds.append(("C", *cub))
                cx, cy = x, y
                last_ctrl_c = last_ctrl_q = None

        elif cur_cmd in ("Z", "z"):
            cmds.append(("Z",))
            cx, cy = sx, sy
            last_ctrl_c = last_ctrl_q = None
            cur_cmd = ""
        else:
            break

    return cmds


def add_custom_geom_from_commands(
    slide,
    commands: Sequence[Tuple[Any, ...]],
    *,
    fill_hex: Optional[str] = None,
    stroke_hex: Optional[str] = None,
    stroke_width_pt: float = 1.0,
    dash: Optional[str] = None,
    alpha: float = 1.0,
    cap: str = "round",
    join: str = "round",
):
    """由已映射到幻灯片 pt 坐标系的绝对路径命令创建原生 PowerPoint <a:custGeom> 自由矢量形状。"""
    xs: List[float] = []
    ys: List[float] = []
    for c in commands:
        op = c[0]
        if op in ("M", "L"):
            xs.append(c[1]); ys.append(c[2])
        elif op == "C":
            xs.extend((c[1], c[3], c[5]))
            ys.extend((c[2], c[4], c[6]))
    if not xs or not ys:
        return None

    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    w_pt = max_x - min_x
    h_pt = max_y - min_y
    if w_pt < 0.5:
        pad = 0.5
        min_x -= pad
        w_pt = 1.0
    if h_pt < 0.5:
        pad = 0.5
        min_y -= pad
        h_pt = 1.0

    # 创建占位矩形后将 <a:prstGeom> 替换为精确 <a:custGeom>
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, emu(min_x), emu(min_y), emu(w_pt), emu(h_pt))
    spPr = shape._element.spPr
    for old in list(spPr.findall(qn("a:prstGeom"))):
        spPr.remove(old)
    for old in list(spPr.findall(qn("a:custGeom"))):
        spPr.remove(old)

    SCALE = 100000
    cust = etree.Element(qn("a:custGeom"))
    etree.SubElement(cust, qn("a:avLst"))
    etree.SubElement(cust, qn("a:gdLst"))
    etree.SubElement(cust, qn("a:ahLst"))
    etree.SubElement(cust, qn("a:cxnLst"))
    rect = etree.SubElement(cust, qn("a:rect"))
    rect.set("l", "0"); rect.set("t", "0"); rect.set("r", "0"); rect.set("b", "0")
    pathLst = etree.SubElement(cust, qn("a:pathLst"))
    path_el = etree.SubElement(pathLst, qn("a:path"))
    path_el.set("w", str(SCALE))
    path_el.set("h", str(SCALE))
    if not fill_hex or fill_hex.lower() in ("none", "transparent"):
        path_el.set("fill", "none")

    def sx(vx: float) -> str:
        return str(int(round((vx - min_x) / w_pt * SCALE)))

    def sy(vy: float) -> str:
        return str(int(round((vy - min_y) / h_pt * SCALE)))

    for c in commands:
        op = c[0]
        if op == "M":
            mt = etree.SubElement(path_el, qn("a:moveTo"))
            pt_el = etree.SubElement(mt, qn("a:pt"))
            pt_el.set("x", sx(c[1])); pt_el.set("y", sy(c[2]))
        elif op == "L":
            lt = etree.SubElement(path_el, qn("a:lnTo"))
            pt_el = etree.SubElement(lt, qn("a:pt"))
            pt_el.set("x", sx(c[1])); pt_el.set("y", sy(c[2]))
        elif op == "C":
            cb = etree.SubElement(path_el, qn("a:cubicBezTo"))
            for px, py in ((c[1], c[2]), (c[3], c[4]), (c[5], c[6])):
                pt_el = etree.SubElement(cb, qn("a:pt"))
                pt_el.set("x", sx(px)); pt_el.set("y", sy(py))
        elif op == "Z":
            etree.SubElement(path_el, qn("a:close"))

    # 严格插在 <a:xfrm> 之后（符合 ECMA-376 spPr 子节点顺序）
    xfrm = spPr.find(qn("a:xfrm"))
    insert_idx = list(spPr).index(xfrm) + 1 if xfrm is not None else 0
    spPr.insert(insert_idx, cust)

    set_shape_fill(shape, fill_hex, alpha=alpha)
    set_shape_line(shape, stroke_hex, width_pt=stroke_width_pt, dash=dash, alpha=alpha, cap=cap, join=join)
    disable_shape_shadow(shape)
    return shape


# ══════════════════════════════════════════════════════════════════════
# 五、PowerPoint 静态 TTF 字体嵌入（含平滑回退安全开关）
# ══════════════════════════════════════════════════════════════════════

# ECMA-376 p:presentation 子节点严格排序表
_PRES_CHILD_ORDER = [
    "sldMasterIdLst", "notesMasterIdLst", "handoutMasterIdLst",
    "sldIdLst", "sldSz", "notesSz", "smartTags", "embeddedFontLst",
    "custShowLst", "photoAlbum", "custDataLst", "kinsoku",
    "defaultTextStyle", "modifyVerifier", "extLst",
]


def embed_fonts_in_pptx(
    pptx_path: pathlib.Path,
    font_families: Dict[str, Dict[str, pathlib.Path]],
    enabled: bool = True,
) -> Dict[str, Any]:
    """将静态 TTF 字体子集以标准 .fntdata 嵌入已保存的 .pptx 文件中。

    参数：
      font_families: {
        "Noto Sans SC": {"regular": Path(...), "bold": Path(...)},
        "Noto Serif SC": {"regular": Path(...), "bold": Path(...)},
      }
      enabled: 安全总开关，False 时直接跳过不做修改。
    返回状态字典（包含 embedded_count / fallback / error）。
    """
    pptx_path = pathlib.Path(pptx_path)
    if not enabled:
        return {"embedded": False, "reason": "disabled_by_config", "embedded_count": 0}
    if not font_families or not pptx_path.exists():
        return {"embedded": False, "reason": "no_fonts_or_file", "embedded_count": 0}

    valid_entries: List[Tuple[str, Dict[str, bytes]]] = []
    for family, styles in font_families.items():
        st_bytes: Dict[str, bytes] = {}
        for style_key in ("regular", "bold", "italic", "boldItalic"):
            p = styles.get(style_key)
            if p and pathlib.Path(p).exists():
                st_bytes[style_key] = pathlib.Path(p).read_bytes()
        if st_bytes:
            valid_entries.append((family, st_bytes))
    if not valid_entries:
        return {"embedded": False, "reason": "no_valid_font_files", "embedded_count": 0}

    raw_bytes = pptx_path.read_bytes()
    try:
        zin = zipfile.ZipFile(io.BytesIO(raw_bytes), "r")
        buf = io.BytesIO()
        zout = zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED)

        # 1. 解析 presentation.xml.rels 计算可用 rId
        rels_xml = etree.fromstring(zin.read("ppt/_rels/presentation.xml.rels"))
        existing_rids = {el.get("Id", "") for el in rels_xml}
        rid_counter = 100

        def next_rid() -> str:
            nonlocal rid_counter
            while f"rId{rid_counter}" in existing_rids:
                rid_counter += 1
            rid = f"rId{rid_counter}"
            existing_rids.add(rid)
            return rid

        font_parts: List[Tuple[str, bytes]] = []
        pres_xml = etree.fromstring(zin.read("ppt/presentation.xml"))
        pres_xml.set("embedTrueTypeFonts", "1")
        pres_xml.set("saveSubsetFonts", "1")

        # 清除可能已有的 embeddedFontLst
        for old in list(pres_xml.findall(qn("p:embeddedFontLst"))):
            pres_xml.remove(old)

        ef_lst = etree.Element(qn("p:embeddedFontLst"))
        font_idx = 1
        rel_ns = rels_xml.tag.split("}")[0].strip("{")

        for family, st_bytes in valid_entries:
            ef = etree.SubElement(ef_lst, qn("p:embeddedFont"))
            f_el = etree.SubElement(ef, qn("p:font"))
            f_el.set("typeface", family)
            f_el.set("pitchFamily", "18" if "Serif" in family else "34")
            f_el.set("charset", "134")

            for style_key in ("regular", "bold", "italic", "boldItalic"):
                if style_key not in st_bytes:
                    continue
                rid = next_rid()
                part_rel = f"fonts/font{font_idx}.fntdata"
                part_zip = f"ppt/{part_rel}"
                font_idx += 1
                font_parts.append((part_zip, st_bytes[style_key]))

                rel_el = etree.SubElement(rels_xml, f"{{{rel_ns}}}Relationship")
                rel_el.set("Id", rid)
                rel_el.set("Type", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/font")
                rel_el.set("Target", part_rel)

                st_el = etree.SubElement(ef, qn(f"p:{style_key}"))
                st_el.set(qn("r:id"), rid)

        # 按 ECMA-376 顺序插入 embeddedFontLst
        target_rank = _PRES_CHILD_ORDER.index("embeddedFontLst")
        insert_pos = len(pres_xml)
        for idx_c, child in enumerate(pres_xml):
            local = child.tag.split("}")[-1]
            if local in _PRES_CHILD_ORDER and _PRES_CHILD_ORDER.index(local) > target_rank:
                insert_pos = idx_c
                break
        pres_xml.insert(insert_pos, ef_lst)

        # 2. 更新 [Content_Types].xml
        ct_xml = etree.fromstring(zin.read("[Content_Types].xml"))
        ct_ns = ct_xml.tag.split("}")[0].strip("{")
        has_fntdata = any(
            el.tag.endswith("Default") and (el.get("Extension") or "").lower() == "fntdata"
            for el in ct_xml
        )
        if not has_fntdata:
            d_el = etree.Element(f"{{{ct_ns}}}Default")
            d_el.set("Extension", "fntdata")
            d_el.set("ContentType", "application/x-fontdata")
            ct_xml.insert(0, d_el)

        # 3. 写回 zip（原样拷贝其他文件，替换 3 个 XML 并追加 font parts）
        replaced = {
            "ppt/presentation.xml": etree.tostring(pres_xml, xml_declaration=True, encoding="UTF-8", standalone=True),
            "ppt/_rels/presentation.xml.rels": etree.tostring(rels_xml, xml_declaration=True, encoding="UTF-8", standalone=True),
            "[Content_Types].xml": etree.tostring(ct_xml, xml_declaration=True, encoding="UTF-8", standalone=True),
        }
        for info in zin.infolist():
            if info.filename in replaced:
                zout.writestr(info.filename, replaced[info.filename])
            else:
                zout.writestr(info, zin.read(info.filename))
        for part_zip, data in font_parts:
            zout.writestr(part_zip, data)

        zin.close()
        zout.close()
        pptx_path.write_bytes(buf.getvalue())
        return {"embedded": True, "embedded_count": len(font_parts), "families": [f for f, _ in valid_entries]}
    except Exception as exc:
        # 异常时无损保留原始未嵌字 PPTX，平滑降级绝不损坏成品
        pptx_path.write_bytes(raw_bytes)
        return {"embedded": False, "fallback": True, "error": str(exc), "embedded_count": 0}
