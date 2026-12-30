# -*- coding: utf-8 -*-
"""出口 ④ · Word 图文对照逐页演讲稿生成器（纯讲稿，绝不附带高频 Q&A）。

版面与内容规格：
  1. 字体与配色：全篇显式设置东亚/西文字体为 `Noto Sans SC`（无思源时 Word/WPS 自动回落雅黑/黑体），
     主标题、章节条与表头取当前学校 `brand_primary`；
  2. 文首封面区 + 总时长汇总表：汇报标题、副标题、汇报人/院系/日期、总页数、总预计时长（分:秒）、
     总讲稿字数与分章节页码/预计时长汇总表；
  3. 逐页图文对照块：每页一个清爽无杂乱外框且禁止跨页腰斩（`cantSplit`）的分块，
     内含复用自出口 ③ 的高清缩略图（缩放至 `960×540` PNG 控制体积兼顾文字清晰度）、
     页码、所属章节、页标题、建议讲解秒数、与出口 ②/③ 100% 同源的自然口语化讲词正文，
     以及单独一行浅标「翻页过渡：…」；
  4. 红线铁律：保持纯粹，绝对不生成任何“高频 Q&A / 答辩提问预案”板块。
"""
from __future__ import annotations

import io
import pathlib
import tempfile
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image

from v2_runtime.core import color_engine as CE
from v2_runtime.core import schema_v2 as SC
from v2_runtime.core.speech import read_slide_speech
from v2_runtime.exporters.image_pptx import (
    DEFAULT_CAPTURE_HEIGHT,
    DEFAULT_CAPTURE_WIDTH,
)

_FONT_PRIMARY = "Noto Sans SC"
_THUMB_SIZE = (960, 540)


def _hex_to_rgb(hex_str: str) -> RGBColor:
    s = (hex_str or "#111315").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    return RGBColor(int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def _clean_hex(hex_str: str) -> str:
    s = (hex_str or "#111315").strip().lstrip("#").upper()
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    return s


def _set_run_font(
    run,
    *,
    size_pt: float,
    color_hex: str,
    bold: bool = False,
    italic: bool = False,
    font_name: str = _FONT_PRIMARY,
) -> None:
    run.font.name = font_name
    run.font.size = Pt(size_pt)
    run.font.bold = bool(bold)
    run.font.italic = bool(italic)
    run.font.color.rgb = _hex_to_rgb(color_hex)

    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:ascii"), font_name)
    rFonts.set(qn("w:hAnsi"), font_name)
    rFonts.set(qn("w:eastAsia"), font_name)
    rFonts.set(qn("w:cs"), font_name)


def _set_style_font(style, font_name: str = _FONT_PRIMARY, size_pt: float = 10.5, color_hex: str = "#2B3036") -> None:
    style.font.name = font_name
    style.font.size = Pt(size_pt)
    style.font.color.rgb = _hex_to_rgb(color_hex)
    rPr = style._element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:ascii"), font_name)
    rFonts.set(qn("w:hAnsi"), font_name)
    rFonts.set(qn("w:eastAsia"), font_name)
    rFonts.set(qn("w:cs"), font_name)


def _set_cell_shading(cell, fill_hex: Optional[str]) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    for old in list(tcPr.findall(qn("w:shd"))):
        tcPr.remove(old)
    if not fill_hex:
        return
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), _clean_hex(fill_hex))
    tcPr.append(shd)


def _set_cell_borders(
    cell,
    *,
    top: Optional[Tuple[str, int]] = None,
    bottom: Optional[Tuple[str, int]] = None,
    left: Optional[Tuple[str, int]] = None,
    right: Optional[Tuple[str, int]] = None,
) -> None:
    """设置单元格四边边框；每条边传 `(hex_color, sz_eighths_pt)` 或 None 表示无边框。"""
    tcPr = cell._tc.get_or_add_tcPr()
    for old in list(tcPr.findall(qn("w:tcBorders"))):
        tcPr.remove(old)
    tcBorders = OxmlElement("w:tcBorders")
    for side, spec in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        el = OxmlElement(f"w:{side}")
        if spec is None:
            el.set(qn("w:val"), "none")
            el.set(qn("w:sz"), "0")
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), "auto")
        else:
            col_hex, sz = spec
            el.set(qn("w:val"), "single")
            el.set(qn("w:sz"), str(int(sz)))
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), _clean_hex(col_hex))
        tcBorders.append(el)
    tcPr.append(tcBorders)


def _set_cell_margins(cell, top: int = 80, bottom: int = 80, left: int = 120, right: int = 120) -> None:
    """设置单元格内边距（单位 dxa，1pt = 20 dxa）。"""
    tcPr = cell._tc.get_or_add_tcPr()
    for old in list(tcPr.findall(qn("w:tcMar"))):
        tcPr.remove(old)
    tcMar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:w"), str(int(val)))
        el.set(qn("w:type"), "dxa")
        tcMar.append(el)
    tcPr.append(tcMar)


def _clear_table_borders(table) -> None:
    tblPr = table._tbl.tblPr
    for old in list(tblPr.findall(qn("w:tblBorders"))):
        tblPr.remove(old)
    tblBorders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:val"), "none")
        el.set(qn("w:sz"), "0")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "auto")
        tblBorders.append(el)
    tblPr.append(tblBorders)


def _set_table_fixed_layout(table, col_widths_cm: Sequence[float]) -> None:
    tblPr = table._tbl.tblPr
    for old in list(tblPr.findall(qn("w:tblLayout"))):
        tblPr.remove(old)
    tblLayout = OxmlElement("w:tblLayout")
    tblLayout.set(qn("w:type"), "fixed")
    tblPr.append(tblLayout)

    total_dxa = int(round(sum(col_widths_cm) * 566.929))
    for old in list(tblPr.findall(qn("w:tblW"))):
        tblPr.remove(old)
    tblW = OxmlElement("w:tblW")
    tblW.set(qn("w:w"), str(total_dxa))
    tblW.set(qn("w:type"), "dxa")
    tblPr.append(tblW)

    for row in table.rows:
        for cell, w_cm in zip(row.cells, col_widths_cm):
            cell.width = Cm(w_cm)
            tcPr = cell._tc.get_or_add_tcPr()
            for old in list(tcPr.findall(qn("w:tcW"))):
                tcPr.remove(old)
            tcW = OxmlElement("w:tcW")
            tcW.set(qn("w:w"), str(int(round(w_cm * 566.929))))
            tcW.set(qn("w:type"), "dxa")
            tcPr.append(tcW)


def _set_row_cant_split(row) -> None:
    trPr = row._tr.get_or_add_trPr()
    if trPr.find(qn("w:cantSplit")) is None:
        trPr.append(OxmlElement("w:cantSplit"))


def _set_row_tbl_header(row) -> None:
    trPr = row._tr.get_or_add_trPr()
    if trPr.find(qn("w:tblHeader")) is None:
        trPr.append(OxmlElement("w:tblHeader"))


def _set_paragraph_bottom_border(paragraph, color_hex: str, sz: int = 8) -> None:
    pPr = paragraph._p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), str(int(sz)))
    bottom.set(qn("w:space"), "4")
    bottom.set(qn("w:color"), _clean_hex(color_hex))
    pBdr.append(bottom)
    pPr.append(pBdr)


def _set_paragraph_shading(paragraph, fill_hex: str) -> None:
    pPr = paragraph._p.get_or_add_pPr()
    for old in list(pPr.findall(qn("w:shd"))):
        pPr.remove(old)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), _clean_hex(fill_hex))
    pPr.append(shd)


def _add_page_number_footer(section, left_label: str, ink_muted: str) -> None:
    footer = section.footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    if left_label:
        r_lbl = p.add_run(f"{left_label}   |   ")
        _set_run_font(r_lbl, size_pt=8.5, color_hex=ink_muted)
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")

    r_pg = p.add_run()
    _set_run_font(r_pg, size_pt=8.5, color_hex=ink_muted)
    r_pg._r.append(fld_begin)
    r_pg._r.append(instr)
    r_pg._r.append(fld_sep)
    r_pg._r.append(fld_end)


def _fmt_mmss(total_sec: int) -> str:
    sec = max(0, int(total_sec))
    return f"{sec // 60:02d}:{sec % 60:02d}"


def _fmt_duration_human(total_sec: int, is_en: bool) -> str:
    sec = max(0, int(total_sec))
    mins, rem = divmod(sec, 60)
    if is_en:
        if mins == 0:
            return f"{rem}s"
        return f"{mins}m {rem:02d}s ({mins:02d}:{rem:02d})"
    if mins == 0:
        return f"{rem} 秒"
    return f"{mins} 分 {rem:02d} 秒（{mins:02d}:{rem:02d}）"


def _fmt_page_range(pages: Sequence[int]) -> str:
    if not pages:
        return "—"
    if len(pages) == 1:
        return f"P{pages[0]:02d}"
    return f"P{min(pages):02d}–P{max(pages):02d}"


def _make_thumbnail_stream(png_path: pathlib.Path, size: Tuple[int, int] = _THUMB_SIZE) -> io.BytesIO:
    """将 3840×2160（4K）幻灯片 PNG 精确 4:1 等比缩放到 960×540 优化 PNG，兼顾清晰度与文档体积。"""
    buf = io.BytesIO()
    with Image.open(png_path) as im:
        im.load()
        rgb = im.convert("RGB")
        if rgb.size != size:
            rgb = rgb.resize(size, Image.Resampling.LANCZOS)
        rgb.save(buf, format="PNG", optimize=True)
    buf.seek(0)
    return buf


def _build_section_summary_rows(norm_deck: Dict[str, Any], is_en: bool) -> List[Dict[str, Any]]:
    slides = norm_deck.get("slides", [])
    sections = norm_deck.get("sections", [])
    rows: List[Dict[str, Any]] = []

    opening = [sl for sl in slides if sl.get("kind") in ("cover", "toc")]
    if opening:
        rows.append({
            "code": "Open" if is_en else "开场",
            "title": "Cover & Contents" if is_en else "封面与目录",
            "pages": [int(sl["page"]) for sl in opening],
            "seconds": sum(int((sl.get("speech") or {}).get("seconds") or 0) for sl in opening),
        })

    assigned_pages: set[int] = {int(sl["page"]) for sl in opening}
    for sec in sections:
        sec_n = int(sec.get("n", 0))
        sec_slides = [sl for sl in slides if sl.get("kind") == "content" and sl.get("sec") == sec_n]
        pages = [int(sl["page"]) for sl in sec_slides]
        assigned_pages.update(pages)
        rows.append({
            "code": f"{sec_n:02d}",
            "title": str(sec.get("title", f"Section {sec_n}")),
            "pages": pages,
            "seconds": sum(int((sl.get("speech") or {}).get("seconds") or 0) for sl in sec_slides),
        })

    unassigned = [
        sl for sl in slides
        if sl.get("kind") == "content" and int(sl["page"]) not in assigned_pages
    ]
    if unassigned:
        rows.append({
            "code": "Other" if is_en else "补充",
            "title": "Additional Slides" if is_en else "其他正文页",
            "pages": [int(sl["page"]) for sl in unassigned],
            "seconds": sum(int((sl.get("speech") or {}).get("seconds") or 0) for sl in unassigned),
        })

    closing = [sl for sl in slides if sl.get("kind") in ("backcover", "back", "end")]
    if closing:
        rows.append({
            "code": "End" if is_en else "结语",
            "title": "Closing & Acknowledgements" if is_en else "封底致谢",
            "pages": [int(sl["page"]) for sl in closing],
            "seconds": sum(int((sl.get("speech") or {}).get("seconds") or 0) for sl in closing),
        })

    return rows


def export_word_script(
    deck: Dict[str, Any],
    output_path: Union[str, pathlib.Path],
    slide_pngs: Optional[Sequence[Union[str, pathlib.Path]]] = None,
    *,
    base_dir: Optional[Union[str, pathlib.Path]] = None,
    workers: int = 4,
) -> Dict[str, Any]:
    """生成图文对照 Word 逐页演讲稿（出口 ④，保持纯粹，不含高频 Q&A）。

    返回：
      {
        "ok": True,
        "path": str,
        "output_path": str,
        "slides": int,
        "total_seconds": int,
        "total_chars": int,
        "file_size_bytes": int,
      }
    """
    norm_deck = SC.normalize_deck_v2(deck)
    meta = norm_deck["meta"]
    style = norm_deck["style"]
    slides = norm_deck.get("slides", [])
    sections = norm_deck.get("sections", [])
    if not slides:
        raise ValueError("演示文稿没有任何幻灯片，无法导出 Word 演讲稿")

    is_en = style.get("language", "zh") == "en"
    tokens = CE.get_w1_base_tokens(style.get("school_color", "blue"))
    brand_primary = tokens["brand_primary"]
    brand_tint = tokens["brand_tint"]
    brand_border = tokens["brand_border"]
    surface_card = tokens["surface_card"]
    border_subtle = tokens["border_subtle"]
    ink_primary = tokens["ink_primary"]
    ink_body = tokens["ink_body"]
    ink_secondary = tokens["ink_secondary"]
    ink_muted = tokens["ink_muted"]

    # 复用出口 ③ 的 PNG；未传入时通过 v2 抓拍一次
    tmp_png_ctx: Optional[tempfile.TemporaryDirectory] = None
    try:
        if slide_pngs is not None:
            png_paths = [pathlib.Path(p).resolve() for p in slide_pngs]
            if len(png_paths) != len(slides) or not all(p.exists() for p in png_paths):
                raise ValueError("传入的 slide_pngs 数量与页数不符或文件不存在")
        else:
            from v2_runtime.exporters import capture_v2_slides_png

            tmp_png_ctx = tempfile.TemporaryDirectory(prefix="v2_word_fallback_")
            png_paths = capture_v2_slides_png(
                norm_deck,
                tmp_png_ctx.name,
                width=DEFAULT_CAPTURE_WIDTH,
                height=DEFAULT_CAPTURE_HEIGHT,
                workers=workers,
                base_dir=base_dir,
            )

        sec_title_map: Dict[int, str] = {int(s["n"]): f"{int(s['n']):02d} {s.get('title', '')}".strip() for s in sections}

        total_seconds = 0
        total_chars = 0
        for sl in slides:
            sp = sl.get("speech") or {}
            txt = str(sp.get("text", "") or "").strip()
            trans = str(sp.get("transition", "") or "").strip()
            sec = int(sp.get("seconds") or 0)
            total_seconds += max(0, sec)
            total_chars += len(txt) + len(trans)

        # 创建 A4 文档并配置基础东亚字体
        doc = Document()
        page_sec = doc.sections[0]
        page_sec.page_width = Cm(21.0)
        page_sec.page_height = Cm(29.7)
        page_sec.top_margin = Cm(2.0)
        page_sec.bottom_margin = Cm(2.0)
        page_sec.left_margin = Cm(2.1)
        page_sec.right_margin = Cm(2.1)  # 正文可用宽度 16.8 cm

        _set_style_font(doc.styles["Normal"], font_name=_FONT_PRIMARY, size_pt=10.0, color_hex=ink_body)
        footer_label = str(meta.get("footer_left") or "")
        _add_page_number_footer(page_sec, footer_label, ink_muted)

        # ── 1. 文首封面区 ──
        eyebrow_parts = [p for p in (style.get("school_name"), meta.get("badge"), "Presentation Script" if is_en else "逐页演讲稿") if p]
        p_eye = doc.add_paragraph()
        p_eye.paragraph_format.space_before = Pt(0)
        p_eye.paragraph_format.space_after = Pt(4)
        r_eye = p_eye.add_run("  ·  ".join(eyebrow_parts))
        _set_run_font(r_eye, size_pt=9.5, color_hex=brand_primary, bold=True)

        p_title = doc.add_paragraph()
        p_title.paragraph_format.space_before = Pt(0)
        p_title.paragraph_format.space_after = Pt(4)
        p_title.paragraph_format.line_spacing = 1.25
        r_title = p_title.add_run(str(meta.get("title") or ("Academic Presentation" if is_en else "学术汇报演示文稿")))
        _set_run_font(r_title, size_pt=19.0, color_hex=brand_primary, bold=True)

        subtitle = str(meta.get("subtitle") or "").strip()
        if subtitle:
            p_sub = doc.add_paragraph()
            p_sub.paragraph_format.space_before = Pt(0)
            p_sub.paragraph_format.space_after = Pt(6)
            r_sub = p_sub.add_run(subtitle)
            _set_run_font(r_sub, size_pt=11.0, color_hex=ink_secondary)

        meta_items: List[str] = []
        if meta.get("presenter"):
            meta_items.append(f"{'Presenter: ' if is_en else '汇报人：'}{meta['presenter']}")
        if meta.get("affiliation"):
            meta_items.append(f"{'Affiliation: ' if is_en else '单位：'}{meta['affiliation']}")
        if meta.get("date"):
            meta_items.append(f"{'Date: ' if is_en else '日期：'}{meta['date']}")
        if meta_items:
            p_meta = doc.add_paragraph()
            p_meta.paragraph_format.space_before = Pt(0)
            p_meta.paragraph_format.space_after = Pt(6)
            r_meta = p_meta.add_run("   |   ".join(meta_items))
            _set_run_font(r_meta, size_pt=9.5, color_hex=ink_secondary)

        # 总览指标条
        target_min = float(meta.get("target_minutes") or 0.0)
        stat_parts = [
            f"{'Total Slides: ' if is_en else '总页数：'}{len(slides)}{'' if is_en else ' 页'}",
            f"{'Estimated Duration: ' if is_en else '总预计时长：'}{_fmt_duration_human(total_seconds, is_en)}",
            f"{'Script Length: ' if is_en else '讲稿总字数：'}{total_chars}{' chars' if is_en else ' 字'}",
        ]
        if target_min > 0:
            stat_parts.append(f"{'Target: ' if is_en else '目标时长：'}{target_min:.1f}{' min' if is_en else ' 分钟'}")

        p_stat = doc.add_paragraph()
        p_stat.paragraph_format.space_before = Pt(2)
        p_stat.paragraph_format.space_after = Pt(12)
        _set_paragraph_bottom_border(p_stat, brand_primary, sz=12)
        r_stat = p_stat.add_run("    ·    ".join(stat_parts))
        _set_run_font(r_stat, size_pt=9.5, color_hex=ink_primary, bold=True)

        # ── 2. 总时长与分章节汇总表 ──
        p_sum_hd = doc.add_paragraph()
        p_sum_hd.paragraph_format.space_before = Pt(2)
        p_sum_hd.paragraph_format.space_after = Pt(6)
        r_sum_hd = p_sum_hd.add_run("Duration & Section Summary" if is_en else "一、总时长与分章节汇总")
        _set_run_font(r_sum_hd, size_pt=12.5, color_hex=brand_primary, bold=True)

        sum_rows = _build_section_summary_rows(norm_deck, is_en)
        col_widths_sum = [1.9, 7.6, 2.7, 1.8, 2.8]  # 合计 16.8 cm
        tbl_sum = doc.add_table(rows=len(sum_rows) + 2, cols=5)
        tbl_sum.alignment = WD_TABLE_ALIGNMENT.CENTER
        _clear_table_borders(tbl_sum)

        headers_sum = (
            ["Module", "Section Title", "Pages", "Slides", "Est. Time"]
            if is_en
            else ["模块", "章节名称", "页码范围", "页数", "预计时长"]
        )
        hdr_row = tbl_sum.rows[0]
        _set_row_tbl_header(hdr_row)
        _set_row_cant_split(hdr_row)
        for ci, htxt in enumerate(headers_sum):
            cell = hdr_row.cells[ci]
            cell.vertical_anchor = WD_ALIGN_VERTICAL.CENTER
            _set_cell_shading(cell, brand_primary)
            _set_cell_margins(cell, top=90, bottom=90, left=100, right=100)
            _set_cell_borders(cell, top=(brand_primary, 8), bottom=(brand_primary, 8))
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if ci in (0, 2, 3, 4) else WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(htxt)
            _set_run_font(r, size_pt=9.5, color_hex="#FFFFFF", bold=True)

        for r_i, item in enumerate(sum_rows, start=1):
            row = tbl_sum.rows[r_i]
            _set_row_cant_split(row)
            bg = "#FFFFFF" if r_i % 2 == 1 else surface_card
            vals = [
                item["code"],
                item["title"],
                _fmt_page_range(item["pages"]),
                f"{len(item['pages'])}" + ("" if is_en else " 页"),
                _fmt_mmss(item["seconds"]),
            ]
            for ci, val in enumerate(vals):
                cell = row.cells[ci]
                cell.vertical_anchor = WD_ALIGN_VERTICAL.CENTER
                _set_cell_shading(cell, bg)
                _set_cell_margins(cell, top=75, bottom=75, left=100, right=100)
                _set_cell_borders(cell, bottom=(border_subtle, 4))
                p = cell.paragraphs[0]
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER if ci in (0, 2, 3, 4) else WD_ALIGN_PARAGRAPH.LEFT
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(0)
                r = p.add_run(val)
                _set_run_font(
                    r,
                    size_pt=9.2,
                    color_hex=brand_primary if ci == 0 else ink_body,
                    bold=(ci == 0),
                )

        # 合计行
        tot_row = tbl_sum.rows[-1]
        _set_row_cant_split(tot_row)
        tot_vals = [
            "Total" if is_en else "合计",
            f"{len(sections)} Sections" if is_en else f"共 {len(sections)} 个正文章节",
            f"P01–P{len(slides):02d}",
            f"{len(slides)}" + ("" if is_en else " 页"),
            _fmt_mmss(total_seconds),
        ]
        for ci, val in enumerate(tot_vals):
            cell = tot_row.cells[ci]
            cell.vertical_anchor = WD_ALIGN_VERTICAL.CENTER
            _set_cell_shading(cell, brand_tint)
            _set_cell_margins(cell, top=85, bottom=85, left=100, right=100)
            _set_cell_borders(cell, top=(brand_border, 6), bottom=(brand_primary, 10))
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if ci in (0, 2, 3, 4) else WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(val)
            _set_run_font(r, size_pt=9.5, color_hex=brand_primary if ci in (0, 4) else ink_primary, bold=True)

        _set_table_fixed_layout(tbl_sum, col_widths_sum)

        # ── 3. 逐页图文对照演讲稿 ──
        p_body_hd = doc.add_paragraph()
        p_body_hd.paragraph_format.space_before = Pt(14)
        p_body_hd.paragraph_format.space_after = Pt(8)
        r_body_hd = p_body_hd.add_run("Slide-by-Slide Script" if is_en else "二、逐页图文对照演讲稿")
        _set_run_font(r_body_hd, size_pt=12.5, color_hex=brand_primary, bold=True)

        # 每页一个清爽无杂乱外框的两行对照块（行 1：页码+章节+标题+秒数；行 2：左高清缩略图 + 右自然讲词与过渡语）
        col_widths_card = [7.1, 9.7]  # 合计 16.8 cm
        img_width_cm = 6.7

        for idx, (sl, png_p) in enumerate(zip(slides, png_paths)):
            page_no = int(sl.get("page", idx + 1))
            kind = str(sl.get("kind", "content")).lower()
            sec_n = sl.get("sec")
            if kind == "cover":
                sec_label = "Cover" if is_en else "封面"
            elif kind == "toc":
                sec_label = "Contents" if is_en else "目录"
            elif kind in ("backcover", "back", "end"):
                sec_label = "Closing" if is_en else "封底"
            elif sec_n in sec_title_map:
                sec_label = sec_title_map[sec_n]
            else:
                sec_label = "Content" if is_en else "正文"

            slide_title = str(sl.get("title") or sec_label).strip()
            sp = read_slide_speech(sl)
            speech_text = sp["text"]
            speech_trans = str(sp.get("transition", "") or "").strip()
            speech_sec = int(sp.get("seconds") or 0)
            sec_badge = (
                f"~{speech_sec} sec" if is_en else f"约 {speech_sec} 秒"
            ) if speech_sec > 0 else ("—" if is_en else "灵活控时")

            card_tbl = doc.add_table(rows=2, cols=2)
            card_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            _clear_table_borders(card_tbl)

            # 行 0：全宽页眉信息条（合并两列）
            r0 = card_tbl.rows[0]
            _set_row_cant_split(r0)
            hdr_cell = r0.cells[0].merge(r0.cells[1])
            hdr_cell.vertical_anchor = WD_ALIGN_VERTICAL.CENTER
            _set_cell_shading(hdr_cell, surface_card)
            _set_cell_margins(hdr_cell, top=70, bottom=70, left=110, right=110)
            _set_cell_borders(hdr_cell, top=(brand_primary, 8), bottom=(border_subtle, 4))

            p_hd = hdr_cell.paragraphs[0]
            p_hd.paragraph_format.space_before = Pt(0)
            p_hd.paragraph_format.space_after = Pt(0)
            p_hd.paragraph_format.line_spacing = 1.25
            p_hd.paragraph_format.keep_with_next = True

            r_pno = p_hd.add_run(f"P{page_no:02d}")
            _set_run_font(r_pno, size_pt=10.5, color_hex=brand_primary, bold=True)

            if slide_title != sec_label:
                r_sec = p_hd.add_run(f"   [{sec_label}]")
                _set_run_font(r_sec, size_pt=9.2, color_hex=ink_secondary, bold=False)

            r_tt = p_hd.add_run(f"   {slide_title}")
            _set_run_font(r_tt, size_pt=10.2, color_hex=ink_primary, bold=True)

            r_dur = p_hd.add_run(f"   ·   {sec_badge}")
            _set_run_font(r_dur, size_pt=9.0, color_hex=brand_primary, bold=True)

            # 行 1：左栏缩略图 + 右栏讲词与翻页过渡语
            r1 = card_tbl.rows[1]
            _set_row_cant_split(r1)
            c_img = r1.cells[0]
            c_txt = r1.cells[1]
            c_img.vertical_anchor = WD_ALIGN_VERTICAL.TOP
            c_txt.vertical_anchor = WD_ALIGN_VERTICAL.TOP

            _set_cell_margins(c_img, top=110, bottom=110, left=40, right=100)
            _set_cell_margins(c_txt, top=100, bottom=110, left=100, right=60)
            _set_cell_borders(c_img, bottom=(border_subtle, 6))
            _set_cell_borders(c_txt, bottom=(border_subtle, 6))

            # 插入 960×540 高清缩略图
            p_img = c_img.paragraphs[0]
            p_img.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p_img.paragraph_format.space_before = Pt(0)
            p_img.paragraph_format.space_after = Pt(0)
            img_stream = _make_thumbnail_stream(png_p)
            p_img.add_run().add_picture(img_stream, width=Cm(img_width_cm))

            # 讲词的空行用于分段，排印时用段间距，避免空段额外占一行。
            lines = [line for line in speech_text.splitlines() if line.strip()]
            placeholder = "(No narration script for this slide)" if is_en else "（本页暂无预设讲词）"
            for i, line in enumerate(lines or [""]):
                p_sp = c_txt.add_paragraph() if i else c_txt.paragraphs[0]
                p_sp.paragraph_format.space_before = Pt(5 if i else 0)
                p_sp.paragraph_format.space_after = Pt(0)
                p_sp.paragraph_format.line_spacing = 1.15
                if line:
                    _set_run_font(p_sp.add_run(line), size_pt=10.0, color_hex=ink_body)
                else:
                    _set_run_font(p_sp.add_run(placeholder), size_pt=9.5, color_hex=ink_muted, italic=True)

            # 翻页过渡语（单独一行浅色底纹标识）
            if speech_trans:
                p_tr = c_txt.add_paragraph()
                p_tr.paragraph_format.space_before = Pt(4)
                p_tr.paragraph_format.space_after = Pt(0)
                p_tr.paragraph_format.line_spacing = 1.38
                _set_paragraph_shading(p_tr, brand_tint)
                r_tr_lbl = p_tr.add_run("Transition: " if is_en else "翻页过渡：")
                _set_run_font(r_tr_lbl, size_pt=9.2, color_hex=brand_primary, bold=True)
                r_tr_val = p_tr.add_run(speech_trans)
                _set_run_font(r_tr_val, size_pt=9.2, color_hex=ink_secondary)

            # 固定两列宽度（先给行 1 设置精确宽度，再写表宽）
            for cell, w_cm in zip((c_img, c_txt), col_widths_card):
                cell.width = Cm(w_cm)
                tcPr = cell._tc.get_or_add_tcPr()
                for old in list(tcPr.findall(qn("w:tcW"))):
                    tcPr.remove(old)
                tcW = OxmlElement("w:tcW")
                tcW.set(qn("w:w"), str(int(round(w_cm * 566.929))))
                tcW.set(qn("w:type"), "dxa")
                tcPr.append(tcW)
            hdr_cell.width = Cm(sum(col_widths_card))
            tblPr = card_tbl._tbl.tblPr
            for old in list(tblPr.findall(qn("w:tblW"))):
                tblPr.remove(old)
            tblW = OxmlElement("w:tblW")
            tblW.set(qn("w:w"), str(int(round(sum(col_widths_card) * 566.929))))
            tblW.set(qn("w:type"), "dxa")
            tblPr.append(tblW)

            # 相邻表格之间保留分隔段，避免空段再占一整行正文。
            p_gap = doc.add_paragraph()
            p_gap.paragraph_format.line_spacing = Pt(1)
            p_gap.paragraph_format.space_before = Pt(0)
            p_gap.paragraph_format.space_after = Pt(9)

            # 最后一张正文和封底之间尽量不断页，避免致谢单占一张纸。
            if idx == len(slides) - 2 and slides[-1].get("type") == "backcover":
                for p in [p_img, *c_txt.paragraphs, p_gap]:
                    p.paragraph_format.keep_with_next = True

        out_path = pathlib.Path(output_path).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(out_path))

        return {
            "ok": True,
            "path": str(out_path),
            "output_path": str(out_path),
            "slides": len(slides),
            "total_seconds": total_seconds,
            "total_chars": total_chars,
            "file_size_bytes": out_path.stat().st_size,
        }
    finally:
        if tmp_png_ctx is not None:
            tmp_png_ctx.cleanup()
