# -*- coding: utf-8 -*-
"""S2 逐页稿质检。只统计页面内容，素材缺口按对象汇总交给后续阶段。"""
from __future__ import annotations

import pathlib
import re
from typing import Any, Dict, List, Optional

from v2_runtime.core import spec
from v2_runtime.core.slide_titles import check_slide_title_length, check_slide_title_numbering
from v2_runtime.ingest.parse_docs import parse_markdown_text

_MD_STRIP_RE = re.compile(r"[*_`>#|]+")
_BULLET_LINE_RE = re.compile(r"^(\s*)(?:[-*+]|(\d+)\.)\s+(.+)$")


def _count_effective_chars(text: str) -> int:
    """估算单页幻灯片实际视觉字数：每个汉字计 1，每个英文词或数字串计 1。"""
    cleaned = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", text)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = _MD_STRIP_RE.sub(" ", cleaned)
    cjk = len(re.findall(r"[\u4e00-\u9fff]", cleaned))
    en_num = len(re.findall(r"[A-Za-z0-9]+(?:[._/%+-][A-Za-z0-9]+)*", cleaned))
    return cjk + en_num


def _count_parallel_points(body_text: str) -> int:
    """估算单页并列要点条目数（区分容器父标题行与实际并列条目，避免过度误报）。"""
    lines = body_text.splitlines()
    items: List[tuple[int, str]] = []
    for ln in lines:
        m = _BULLET_LINE_RE.match(ln)
        if not m:
            continue
        indent = len(m.group(1).replace("\t", "    "))
        content = m.group(3).strip()
        # 跳过纯分组头如 "**核心内容**：" 或 "**三大发现**："
        if re.match(r"^\*\*[^*]+\*\*\s*[：:]\s*$", content):
            continue
        items.append((indent, content))

    if not items:
        return 0

    # 若存在层级嵌套，统计实际承载信息的叶节点条目数；但把紧邻的同类分组小标题不重复计数
    leaf_count = 0
    for idx, (ind, content) in enumerate(items):
        is_group_header = (
            idx + 1 < len(items)
            and items[idx + 1][0] > ind
            and (content.endswith(("：", ":")) or len(_MD_STRIP_RE.sub("", content)) <= 26)
        )
        if not is_group_header:
            leaf_count += 1
    return leaf_count


def lint_storyline(
    md_text: str,
    base_dir: Optional[str | pathlib.Path] = None,
    language: str = "zh",
) -> Dict[str, Any]:
    """检查工作稿能否交给下一阶段。原材料的宽松读取由 parse_markdown_text 负责。"""
    parsed = parse_markdown_text(md_text, base_dir=base_dir)
    slides = parsed["slides"]
    sections = parsed["sections"]
    blocking_errors: List[Dict[str, Any]] = []
    suggestions: List[Dict[str, Any]] = []
    slides_summary: List[Dict[str, Any]] = []
    gaps: Dict[str, List[int]] = {}
    chapter_state: Dict[int, Dict[str, Any]] = {}

    def add_block(code: str, slide: Optional[int], message: str, excerpt: str = "") -> None:
        blocking_errors.append({"code": code, "slide": slide, "message": message, "excerpt": excerpt[:120]})

    def add_suggest(code: str, slide: Optional[int], message: str, excerpt: str = "") -> None:
        suggestions.append({"code": code, "slide": slide, "message": message, "excerpt": excerpt[:120]})

    content_slide_count = sum(sl["kind"] == "content" for sl in slides)
    sec_count = len(sections)
    min_sections, max_sections = spec.SECTION_COUNT_RANGE
    if not slides:
        add_block("NOT_PAGINATED", None, "尚未分页，请先整理为带有“### 第 1 页｜封面”等分页标题的逐页稿。")
    elif not content_slide_count:
        add_block("NO_CONTENT_SLIDES", None, "未识别到正文页，请检查分页标题。")
    elif not sec_count:
        add_block("MISSING_SLIDE_SECTION", None, "正文页需要所属章节，请核对二级章节标题。")
    elif not min_sections <= sec_count <= max_sections:
        add_suggest("SECTION_COUNT_RANGE", None, f"共 {sec_count} 章，常用 {min_sections}–{max_sections} 章。请查看目录与导航能否完整展示。")

    # 素材说明不计入正文，但仍须核对其中的图片路径。保留行号，便于直接定位。
    for image in parsed["images"]:
        if image["exists"] is False:
            line = image["line"]
            page = next((p["index"] for p in slides if p["line_start"] <= line <= p["line_end"]), None)
            add_block("BROKEN_IMAGE_LINK", page, f"第 {line} 行本地图片不存在：{image['path']}", image["path"])

    for position, sl in enumerate(slides, 1):
        page, kind, title = sl["index"], sl["kind"], sl["title"]
        body = sl["body_text"]
        char_count = _count_effective_chars(body)
        bullet_count = _count_parallel_points(body)
        materials = sl["materials"]
        image_count = len({img["path"] for img in sl["images"]})
        overloaded = False
        if page != position:
            add_block("INVALID_PAGE_NUMBER", page, f"页码应从 1 连续递增，此处应为第 {position} 页。")

        # 封面等页面可省略素材计划，但明确列出的需求也要随全稿汇总。
        for item in materials:
            if item["status"] == "需补" and item["description"]:
                pages = gaps.setdefault(item["description"], [])
                if page not in pages:
                    pages.append(page)

        if kind == "content":
            section = sl["section"]
            expected = sections.index(section) + 1 if section else None
            if not section and sec_count:
                add_block("MISSING_SLIDE_SECTION", page, "请用二级章节标题或章节归属标明该页所属章节。")
            if not title:
                add_block("MISSING_SLIDE_TITLE", page, "正文页缺少 X.Y 小节标题。")
            title_errors = check_slide_title_length(title, page)
            title_errors.extend(check_slide_title_numbering(title, page, expected, chapter_state))
            for error in title_errors:
                add_block(error["code"], page, error["message"], title)

            if not char_count:
                add_block("EMPTY_CONTENT_BODY", page, "请写明本页要传达的信息，图片或演讲备注不能代替页面内容。")
            if not materials:
                add_block("MISSING_MATERIAL_PLAN", page, "请填写配套素材，无须另配素材时写“无”。")
            elif any(
                item["status"] == "未标明"
                or (item["status"] == "无" and (len(materials) > 1 or item["description"]))
                or (item["status"] != "无" and not item["description"])
                for item in materials
            ):
                add_block("INVALID_MATERIAL_PLAN", page, "素材一项一行，写明“已有”或“需补”及对应对象。无须另配素材时单独写“无”。")

            # 内容稿允许保留后续加工所需的依据，不能由字数反推实际画布溢出。
            overloaded = char_count > 380 or bullet_count > 7
            if char_count > spec.SLIDE_WORDS_SOFT_MAX or bullet_count >= 6:
                add_suggest(
                    "SLIDE_PHYSICAL_OVERLOAD" if overloaded else "SLIDE_DENSE", page,
                    f"本页约 {char_count} 字、{bullet_count} 条要点，请核对信息主次。",
                )

            if (0 < char_count < (15 if language == "en" else 40)
                    and len(materials) == 1 and materials[0]["status"] == "无"
                    and not image_count and not sl["tables"]):
                add_suggest("SLIDE_THIN", page, "本页内容较短，请核对是否交代了具体信息。")

        slides_summary.append({
            "slide": page,
            "kind": kind,
            "section": sl["section"],
            "title": title,
            "char_count": char_count,
            "bullet_count": bullet_count,
            "image_count": image_count,
            "materials": materials,
            "has_speech_notes": bool(sl["speech_notes"]),
            "overload": overloaded,
        })

    return {
        "ok": not blocking_errors,
        "is_storyline": bool(slides),
        "language": language,
        "slide_count": len(slides),
        "content_slide_count": content_slide_count,
        "section_count": sec_count,
        "sections": sections,
        "blocking_errors": blocking_errors,
        "suggestions": suggestions,
        "slides_summary": slides_summary,
        "material_gaps": [{"description": desc, "slides": pages} for desc, pages in gaps.items()],
    }
