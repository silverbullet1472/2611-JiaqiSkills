# -*- coding: utf-8 -*-
"""中国高校 PPT Skill · 多源文档摄取器（PDF / Word / Markdown / Excel / 混合分发）。

职责边界：
  1. `parse_pdf()`：保留全文、页码和目录，按需回到原页查看、取图；
  2. `parse_docx()`：用 `python-docx` 提取标题层级、段落、表格与内嵌高清图；
  3. `parse_markdown()` / `parse_markdown_text()`：解析分页稿或普通文档的标题、分页块、图片引用与表格；
  4. `parse_excel()`：用 `openpyxl` 按工作表保留原始行、公式和数字格式；
  5. `ingest_inputs()`：统一混合入口分发器。
"""
from __future__ import annotations

from contextlib import closing
import hashlib
import io
import pathlib
import re
from typing import Any, Dict, List, Optional, Tuple

import openpyxl
import pymupdf
from docx import Document
from docx.text.paragraph import Paragraph
from PIL import Image

from v2_runtime.ingest.asset_collector import assess_and_crop_watermark
from v2_runtime.ingest.unpack_pptx import unpack_pptx

# Markdown 分页块标题识别
_SLIDE_HEADING_RE = re.compile(
    r"^(#{2,3})\s*(?:第\s*(\d+)\s*页|Slide\s*(\d+)|P\s*0?(\d+))\s*(?:[｜|:：\-—]\s*(.*))?$",
    re.IGNORECASE,
)
_MD_IMAGE_RE = re.compile(r'!\[([^\]]*)\]\((<[^>]+>|[^)\s]+)(?:\s+"[^"]*")?\)')
_INLINE_LOCAL_IMG_RE = re.compile(
    r"`((?!https?://)[^`\n]+\.(?:png|jpe?g|webp|svg|bmp))`",
    re.IGNORECASE,
)
_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_SLIDE_FIELD_RE = re.compile(
    r"^(?:[-*+]\s+)?(?:\*\*)?(章节归属|主标题|演讲备注|页面内容|写什么|核心内容|配套素材|配什么|"
    r"设计批注|来源|出处|原文出处|数据来源|参考来源|主要参考来源|核心数据口径说明)"
    r"(?:\*\*\s*[：:]|[：:]\*\*|\s*[：:])\s*(.*)$"
)
_MATERIAL_PREFIX_RE = re.compile(r"^(已有|自绘|需补|无)(?=$|[\s｜|：:，,（(])")
_TOC_ITEM_RE = re.compile(r"^\s*[-*]\s*\*\*(\d{2})\s+([^*\n]+)\*\*")

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".svg"}
_SUPPORTED_DOC_EXTS = {".pdf", ".docx", ".md", ".markdown", ".txt", ".xlsx", ".xlsm", ".pptx"}


def parse_pdf(
    pdf_path: str | pathlib.Path,
    out_assets_dir: str | pathlib.Path,
    dpi: Optional[int] = None,
    max_figures: Optional[int] = None,
) -> Dict[str, Any]:
    """保留源文件、分页文本和目录。兼容旧调用参数，摄取阶段不预裁图片。"""
    src = pathlib.Path(pdf_path)
    if not src.exists():
        raise FileNotFoundError(f"PDF 文件不存在: {src}")

    doc = pymupdf.open(str(src))
    try:
        page_count = len(doc)
        raw_meta = doc.metadata or {}
        toc = [
            {"level": int(item[0]), "title": str(item[1]).strip(), "page": int(item[2])}
            for item in (doc.get_toc() or [])
        ]

        pages = []
        for page in doc:
            text = page.get_text("text") or ""
            pages.append({"page": page.number + 1, "text": text, "char_count": len(text)})

        full_text = "\n\n".join(p["text"] for p in pages)
        first_excerpt = " ".join(pages[0]["text"][:1200].split()) if pages else ""
        top_toc = [t["title"] for t in toc if t["level"] <= 2][:20]

        return {
            "source_path": str(src),
            "file_type": "pdf",
            "page_count": page_count,
            "metadata": {
                "title": raw_meta.get("title", ""),
                "author": raw_meta.get("author", ""),
                "subject": raw_meta.get("subject", ""),
            },
            "toc": toc,
            "pages": pages,
            "full_text": full_text,
            "summary": {
                "title": raw_meta.get("title") or (pages[0]["text"].splitlines()[0].strip() if pages and pages[0]["text"].splitlines() else src.stem),
                "page_count": page_count,
                "total_chars": len(full_text),
                "top_headings": top_toc,
                "first_page_excerpt": first_excerpt,
                "figures_extracted": 0,
            },
            "first_page_image": "",
            "images": [],
        }
    finally:
        doc.close()


def parse_docx(
    docx_path: str | pathlib.Path,
    out_assets_dir: str | pathlib.Path,
) -> Dict[str, Any]:
    """用 `python-docx` 提取 Word 文档的标题层级、段落、表格与内嵌图片。"""
    src = pathlib.Path(docx_path)
    out_dir = pathlib.Path(out_assets_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if not src.exists():
        raise FileNotFoundError(f"Word 文件不存在: {src}")

    doc = Document(str(src))
    headings: List[Dict[str, Any]] = []
    paragraphs: List[Dict[str, Any]] = []

    for p in doc.paragraphs:
        txt = p.text.strip()
        if not txt:
            continue
        style_name = p.style.name if p.style else ""
        lvl = 0
        m = re.match(r"(?:Heading|标题)\s*(\d+)", style_name, re.IGNORECASE)
        if m:
            lvl = int(m.group(1))
        elif style_name.lower() in ("title", "标题"):
            lvl = 1
        if lvl > 0:
            headings.append({"level": lvl, "text": txt, "style": style_name})
        paragraphs.append({"text": txt, "style": style_name, "heading_level": lvl})

    tables: List[Dict[str, Any]] = []
    for idx, tbl in enumerate(doc.tables, start=1):
        rows = [[cell.text.strip().replace("\r\n", "\n") for cell in row.cells] for row in tbl.rows]
        if not rows:
            continue
        tables.append({
            "index": idx,
            "row_count": len(rows),
            "col_count": len(rows[0]),
            "headers": rows[0],
            "rows": rows,
        })

    # 保留文档块顺序，同一图片只存一次，每处引用仍可定位。
    images: List[Dict[str, Any]] = []
    image_by_hash: Dict[str, str] = {}
    body_order = []
    image_errors = []
    table_index = 0
    for block in doc.iter_inner_content():
        is_text = isinstance(block, Paragraph)
        refs = []
        for rid in block._element.xpath(".//a:blip/@r:embed"):
            try:
                blob = doc.part.related_parts[rid].blob
                digest = hashlib.sha256(blob).hexdigest()
                if digest not in image_by_hash:
                    with Image.open(io.BytesIO(blob)) as im:
                        im.load()
                        w, h = im.size
                        fmt = (im.format or "PNG").lower()
                    ext = "jpg" if fmt == "jpeg" else fmt
                    path = out_dir / f"docx_img_{len(images)+1:02d}.{ext}"
                    path.write_bytes(blob)
                    image_by_hash[digest] = str(path)
                    images.append({"path": str(path), "width": w, "height": h, "kind": "embedded_image"})
                refs.append(image_by_hash[digest])
            except (KeyError, OSError, ValueError) as exc:
                image_errors.append({"relationship": rid, "reason": str(exc)})
        if is_text:
            if block.text.strip() or refs:
                body_order.append({"type": "paragraph", "text": block.text.strip(), "image_refs": refs})
        else:
            table_index += 1
            body_order.append({"type": "table", "index": table_index, "image_refs": refs})

    full_text = "\n\n".join(p["text"] for p in paragraphs)
    return {
        "source_path": str(src),
        "file_type": "docx",
        "headings": headings,
        "paragraphs": paragraphs,
        "body_order": body_order,
        "image_errors": image_errors,
        "tables": tables,
        "images": images,
        "full_text": full_text,
    }


def _extract_md_tables(lines: List[str], line_offset: int = 1) -> List[Dict[str, Any]]:
    tables: List[Dict[str, Any]] = []
    i = 0
    n = len(lines)
    while i + 1 < n:
        line = lines[i].strip()
        nxt = lines[i + 1].strip()
        if "|" in line and re.match(r"^\|?[\s:\-]+\|[\s:\-|]+$", nxt):
            headers = [c.strip() for c in line.strip("|").split("|")]
            rows: List[List[str]] = []
            j = i + 2
            while j < n and "|" in lines[j] and lines[j].strip():
                row = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                rows.append(row)
                j += 1
            tables.append({
                "line": line_offset + i,
                "headers": headers,
                "rows": rows,
                "row_count": len(rows),
                "col_count": len(headers),
            })
            i = j
        else:
            i += 1
    return tables


def _classify_slide_kind(title: str) -> str:
    """按页名识别结构页，避免把首尾正文或含“目录”“coverage”的小节排除在质检外。"""
    name = title.strip().lower()
    if re.match(r"^(?:封底|致谢|感谢|问答|back cover\b|q&a\b|thanks?\b|thank you\b)", name):
        return "ending"
    if re.match(r"^(?:封面|cover\b|title slide\b)", name):
        return "cover"
    if re.match(r"^(?:目录|(?:contents|outline|agenda|table of contents)\b)", name):
        return "toc"
    return "content"


def _parse_material(text: str) -> Dict[str, str]:
    """一行一项，保留对象、数量和来源原文。自绘只需已有数据，不进入找图清单。"""
    label = _MATERIAL_PREFIX_RE.match(text)
    if re.search(r"[；;]\s*(?:已有|需补|自绘|无)(?:[｜|：:\s]|$)", text):
        return {"status": "未标明", "method": "", "description": text}
    if label:
        tag = label.group(1)
        description = text[label.end():].lstrip(" ｜|：:，,")
    else:
        # 旧稿允许先写对象，随后在括号或逗号后注明来源或制作方式。
        description = text
        if re.search(r"[（(，,]\s*需补", text):
            tag = "需补"
        elif "自绘" in text or re.search(r"来自表\s*\d", text):
            tag = "自绘"
        elif "材料自带" in text or _MD_IMAGE_RE.search(text) or _INLINE_LOCAL_IMG_RE.search(text):
            tag = "已有"
        else:
            tag = "未标明"
    return {
        "status": "已有" if tag == "自绘" else tag,
        "method": {"自绘": "自绘", "已有": "引用"}.get(tag, ""),
        "description": description,
    }


def _parse_slide_fields(lines: List[str]) -> Dict[str, Any]:
    """拆开正文、素材、出处和备注。缩进子项归属上一个字段，保留原文供回查。"""
    title = section = field = ""
    body: List[str] = []
    materials: List[Dict[str, str]] = []
    notes: List[str] = []
    indent = 0
    multiline = False
    for line in lines:
        text = line.strip()
        if not text or text == "---":
            continue
        level = len(line) - len(line.lstrip())
        match = _SLIDE_FIELD_RE.match(text)
        if match:
            field, value = match.groups()
            indent = level
            multiline = not value
            if field == "章节归属":
                section = value.strip()
                continue
            if field == "主标题":
                title = value.strip()
                continue
            if not value:
                continue
            line = text = value
        elif level < indent or (level == indent and not multiline):
            # 也接收字段名单独顶格、下方列表同样顶格的 Markdown。
            item = re.sub(r"^(?:[-*+]|\d+\.)\s+", "", text).replace("**", "")
            if field not in ("配套素材", "配什么") or not _MATERIAL_PREFIX_RE.match(item):
                field = ""

        if field in ("配套素材", "配什么"):
            item = re.sub(r"^(?:[-*+]|\d+\.)\s+", "", text).replace("**", "")
            materials.append(_parse_material(item.strip()))
        elif field == "演讲备注":
            notes.append(text)
        elif field in ("", "页面内容", "写什么", "核心内容"):
            body.append(line)

    return {
        "title": title,
        "section": section,
        "body_text": "\n".join(body).rstrip(),
        "materials": materials,
        "speech_notes": " ".join(notes),
    }


def parse_markdown_text(md_text: str, base_dir: Optional[str | pathlib.Path] = None) -> Dict[str, Any]:
    """解析 Markdown 分页稿或普通文档的标题、分页块、章节、图片引用与表格。"""
    lines = md_text.lstrip("\ufeff").splitlines()
    headings: List[Dict[str, Any]] = []
    images: List[Dict[str, Any]] = []
    slide_starts: List[Tuple[int, int, str, str, str]] = []
    base = pathlib.Path(base_dir) if base_dir else pathlib.Path(".")
    current_section = ""

    for idx, line in enumerate(lines):
        hm = _MD_HEADING_RE.match(line)
        if hm:
            lvl = len(hm.group(1))
            htxt = hm.group(2).strip()
            headings.append({"level": lvl, "text": htxt, "line": idx + 1})
            sm = _SLIDE_HEADING_RE.match(line)
            if sm:
                num = int(sm.group(2) or sm.group(3) or sm.group(4))
                name = (sm.group(5) or "").strip()
                slide_starts.append((idx, num, htxt, name, current_section))
            elif lvl == 2:
                current_section = "" if re.search(r"元信息|逐页内容稿|附[:：]|^目录$", htxt) else htxt

        refs = [(m.group(1), m.group(2).strip("<>")) for m in _MD_IMAGE_RE.finditer(line)]
        refs.extend(("", m.group(1)) for m in _INLINE_LOCAL_IMG_RE.finditer(line))
        for alt, target in refs:
            remote = target.lower().startswith(("http://", "https://", "data:"))
            images.append({
                "alt": alt.strip(),
                "path": target,
                "line": idx + 1,
                "exists": None if remote else (base / target).is_file(),
            })

    tables = _extract_md_tables(lines, line_offset=1)
    slides: List[Dict[str, Any]] = []
    sections_ordered: List[str] = []
    for i, (start, num, header, name, chapter) in enumerate(slide_starts):
        end = slide_starts[i + 1][0] if i + 1 < len(slide_starts) else len(lines)
        # 二级标题开始下一章或附录，不属于上一页。
        for k in range(start + 1, end):
            if re.match(r"^##\s+", lines[k]):
                end = k
                break
        block = lines[start + 1:end]
        fields = _parse_slide_fields(block)
        kind = _classify_slide_kind(name or fields["title"])
        section = fields["section"] or (chapter if kind == "content" else "")
        if kind == "content" and section and section not in sections_ordered:
            sections_ordered.append(section)
        slides.append({
            **fields,
            "index": num,
            "header": header,
            "title": fields["title"] or name,
            "section": section,
            "kind": kind,
            "raw_text": "\n".join(block).strip(),
            "images": [img for img in images if start + 1 < img["line"] <= end],
            "tables": [tab for tab in tables if start + 1 < tab["line"] <= end],
            "line_start": start + 1,
            "line_end": end,
        })

    # 仅有目录的旧稿仍可读出章节，不能把二级分页标题当成章节。
    if not sections_ordered:
        for ln in lines:
            tm = _TOC_ITEM_RE.match(ln)
            if tm:
                sec_name = f"{tm.group(1)} {tm.group(2).strip()}"
                if sec_name not in sections_ordered:
                    sections_ordered.append(sec_name)
    if not sections_ordered and not slides:
        sections_ordered = [h["text"] for h in headings if h["level"] == 2]

    return {
        "file_type": "markdown",
        "is_storyline": bool(slides),
        "headings": headings,
        "sections": sections_ordered,
        "slides": slides,
        "images": images,
        "tables": tables,
        "full_text": md_text,
    }


def parse_markdown(md_path: str | pathlib.Path) -> Dict[str, Any]:
    """读取并解析本地 Markdown 文件（支持分页稿或普通研究报告）。"""
    src = pathlib.Path(md_path)
    if not src.exists():
        raise FileNotFoundError(f"Markdown 文件不存在: {src}")
    text = src.read_text(encoding="utf-8")
    parsed = parse_markdown_text(text, base_dir=src.parent)
    parsed["source_path"] = str(src)
    return parsed


def _to_json_scalar(val: Any) -> Any:
    if val is None or isinstance(val, (int, float, bool, str)):
        return val
    return str(val)


def parse_excel(xlsx_path: str | pathlib.Path) -> Dict[str, Any]:
    """保留各工作表的原始首行、数据、行号、公式缓存及数字格式。"""
    src = pathlib.Path(xlsx_path)
    if not src.exists():
        raise FileNotFoundError(f"Excel 文件不存在: {src}")

    with closing(openpyxl.load_workbook(src, read_only=True)) as wb, closing(
        openpyxl.load_workbook(src, data_only=True, read_only=True)
    ) as cached:
        sheets: List[Dict[str, Any]] = []
        for name in wb.sheetnames:
            raw_rows = []
            row_numbers = []
            formulas = {}
            formats = {}
            for n, (cells, vals) in enumerate(zip(wb[name].rows, cached[name].values), 1):
                cleaned = []
                for cell, val in zip(cells, vals):
                    if cell.data_type == "f":
                        formulas[cell.coordinate] = {"formula": str(cell.value), "cached": _to_json_scalar(val)}
                        if val is None:
                            val = cell.value
                    if cell.value is not None and cell.number_format not in (None, "General"):
                        formats[cell.coordinate] = cell.number_format
                    cleaned.append(_to_json_scalar(val))
                if any(c is not None and str(c).strip() != "" for c in cleaned):
                    raw_rows.append(cleaned)
                    row_numbers.append(n)

            # 裁剪全空尾部列
            max_col = max(
                (i + 1 for r in raw_rows for i, v in enumerate(r) if v is not None and str(v).strip() != ""),
                default=0,
            )
            trimmed = [r[:max_col] + [None] * max(0, max_col - len(r)) for r in raw_rows]
            headers = [str(h).strip() if h is not None else f"col_{i+1}" for i, h in enumerate(trimmed[0] if trimmed else [])]
            data_rows = trimmed[1:]

            sheets.append({
                "name": name,
                # headers 只用于兼容旧读取方式，保留原始首行与行号供模型判断。
                "first_row": trimmed[0] if trimmed else [],
                "row_numbers": row_numbers,
                "formulas": formulas,
                "number_formats": formats,
                "headers": headers,
                "rows": data_rows,
                "row_count": len(data_rows),
                "col_count": len(headers),
            })

        return {
            "source_path": str(src),
            "file_type": "excel",
            "sheet_count": len(sheets),
            "sheets": sheets,
        }


def ingest_inputs(
    paths: List[str | pathlib.Path],
    out_dir: str | pathlib.Path,
) -> Dict[str, Any]:
    """统一混合多源入口分发器：自动识别 PDF / DOCX / MD / TXT / XLSX / PPTX / 图片与文件夹。"""
    out_root = pathlib.Path(out_dir)
    assets_dir = out_root / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    expanded_files: List[pathlib.Path] = []
    missing_paths: List[str] = []
    input_errors = []

    for raw_p in paths:
        p = pathlib.Path(raw_p)
        if not p.exists():
            missing_paths.append(str(p))
            continue
        if p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and child.suffix.lower() in (_SUPPORTED_DOC_EXTS | _IMAGE_EXTS):
                    expanded_files.append(child)
        else:
            expanded_files.append(p)

    sources: List[Dict[str, Any]] = []
    storylines: List[Dict[str, Any]] = []
    all_images: List[Dict[str, Any]] = []
    all_tables: List[Dict[str, Any]] = []
    template_themes: List[Dict[str, Any]] = []
    counts_by_type: Dict[str, int] = {}

    for idx, fp in enumerate(expanded_files, start=1):
        ext = fp.suffix.lower()
        sub_assets = assets_dir / f"{idx:02d}_{fp.stem[:32]}"

        if ext == ".pdf":
            res = parse_pdf(fp, sub_assets)
            sources.append(res)
            all_images.extend(res["images"])
        elif ext == ".docx":
            res = parse_docx(fp, sub_assets)
            sources.append(res)
            all_images.extend(res["images"])
            all_tables.extend(res["tables"])
        elif ext in (".md", ".markdown"):
            res = parse_markdown(fp)
            sources.append(res)
            if res["is_storyline"]:
                storylines.append(res)
            all_tables.extend(res["tables"])
        elif ext == ".txt":
            txt = fp.read_text(encoding="utf-8", errors="ignore")
            res = {
                "source_path": str(fp),
                "file_type": "txt",
                "full_text": txt,
                "char_count": len(txt),
                "line_count": len(txt.splitlines()),
            }
            sources.append(res)
        elif ext in (".xlsx", ".xlsm"):
            res = parse_excel(fp)
            sources.append(res)
            for sh in res["sheets"]:
                if sh["headers"]:
                    all_tables.append({
                        "source": str(fp),
                        "sheet": sh["name"],
                        "headers": sh["headers"],
                        "rows": sh["rows"],
                    })
        elif ext == ".pptx":
            # 只有显式传入 --template 的文件用于品牌提取。
            res = unpack_pptx(fp, sub_assets, is_template=False)
            sources.append(res)
            all_images.extend(res["images"])
            for sl in res["slides"]:
                all_tables.extend(sl["tables"])
        elif ext in _IMAGE_EXTS:
            if ext == ".svg":
                img_entry = {
                    "path": str(fp),
                    "kind": "vector_asset",
                    "source_path": str(fp),
                    "file_type": "image",
                    "resolution_tier": "vector",
                    "has_alpha": True,
                }
                sources.append(img_entry)
                all_images.append(img_entry)
            else:
                out_clean = assets_dir / f"user_{idx:02d}_{fp.name}"
                wm = assess_and_crop_watermark(
                    fp, out_path=out_clean, min_width=1, min_height=1, review_only=True,
                )
                fw, fh = int(wm["final_size"][0]), int(wm["final_size"][1])
                res_tier = "normal" if (fw >= 600 and fh >= 200) else "small"
                img_entry = {
                    "path": wm["output_path"] or str(fp),
                    "source_path": str(fp),
                    "file_type": "image",
                    "kind": "user_image",
                    "width": fw,
                    "height": fh,
                    "aspect_ratio": wm.get("aspect_ratio", round(fw / float(max(1, fh)), 3) if fh > 0 else 0.0),
                    "has_alpha": bool(wm.get("has_alpha", False)),
                    "resolution_tier": res_tier,
                    "watermark_check": wm,
                }
                sources.append(img_entry)
                if wm["accepted"]:
                    all_images.append(img_entry)
                else:
                    input_errors.append({"path": str(fp), "reason": wm["reason"]})
        else:
            input_errors.append({"path": str(fp), "reason": f"不支持的文件格式 {ext or '（无扩展名）'}"})
            continue

        ftype = sources[-1].get("file_type", ext.lstrip("."))
        counts_by_type[ftype] = counts_by_type.get(ftype, 0) + 1

    return {
        "out_dir": str(out_root),
        "assets_dir": str(assets_dir),
        "sources": sources,
        "storylines": storylines,
        "images": all_images,
        "tables": all_tables,
        "template_themes": template_themes,
        "missing_paths": missing_paths,
        "input_errors": input_errors,
        "summary": {
            "total_sources": len(sources),
            "counts_by_type": counts_by_type,
            "total_images": len(all_images),
            "small_images": sum(1 for img in all_images if img.get("resolution_tier") == "small"),
            "total_tables": len(all_tables),
            "has_storyline": len(storylines) > 0,
        },
    }
