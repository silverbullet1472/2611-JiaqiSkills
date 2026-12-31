# -*- coding: utf-8 -*-
"""Schema 2.2。正文由 body_html 和可选的页内 body_css 构成。"""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Tuple


SCHEMA_VERSION = "2.2"
WX_UNIT = "长江水利委员会网络与信息中心"
WX_COLOR = "#07659D"

VALID_SLIDE_TYPES = ("cover", "toc", "content", "backcover")
# v2 唯一锁定固定外壳组合（旧版字段仅供兼容）
V2_LOCKED_SHELL_STYLE: Dict[str, Any] = {
    "cover_scheme": "1",
    "cover_tex": "G2-1",
    "toc_layout": "T4-1",
    "nav_style": 1,        # NAV1 星轨聚光 (44pt)
    "title_style": 1,      # HDR1 醒目色条
    "foot_style": 1,       # FTR2 浅灰底带
    "back_layout": "B6",
}

# 固定规范安全区基准（pt）
SLIDE_W_PT = 960.0
SLIDE_H_PT = 540.0
SAFE_X0_PT = 42.0
SAFE_W_PT = 876.0
# Nav-1 对应的自由画布可用内容区垂直范围（对齐 v1 shell_spec / master_prototypes）
CONTENT_RECT_BY_NAV: Dict[int, Dict[str, float]] = {
    1: {"x": 42.0, "y": 114.0, "w": 876.0, "h": 384.0},  # Nav-1 44pt
}
# 标准设计安全舞台（核心一/二统一 876pt × 368pt，在 Nav-1 384pt 净高下底部自动留 16pt 呼吸余量）
STANDARD_STAGE_W_PT = 876.0
STANDARD_STAGE_H_PT = 368.0


def default_style_config(
    preset: str = "",
    school_name: str = "",
    school_color: Optional[str] = None,
    *,
    cover_photo: str = "",
    school_logo: str = "",
    school_logo_on_dark: str = "",
    school_logo_on_light: str = "",
    school_wordmark: str = "",
    school_wordmark_on_dark: str = "",
    school_wordmark_on_light: str = "",
) -> Dict[str, Any]:
    """保留旧稿入参，网信中心外壳始终读取随包视觉素材。"""
    return {
        **V2_LOCKED_SHELL_STYLE, "school_name": WX_UNIT, "school_name_en": "",
        "school_color": WX_COLOR, "cover_tier": "L1", "toc_show_page_nums": False,
        "language": "zh", "embed_fonts": True,
    }


def normalize_deck_v2(raw_deck: Dict[str, Any]) -> Dict[str, Any]:
    """补全 v2 deck.json 缺省字段并同步页码 1..N 与章节索引，返回全新规范化副本。"""
    deck = copy.deepcopy(raw_deck)
    raw_sv = raw_deck.get("schema_version")
    if raw_sv is not None and str(raw_sv).strip():
        deck["schema_version"] = str(raw_sv).strip()
    else:
        deck["schema_version"] = SCHEMA_VERSION

    meta = deck.setdefault("meta", {})
    meta.setdefault("title", "网信中心工作汇报")
    meta.setdefault("subtitle", "")
    meta.setdefault("badge", "")
    meta.setdefault("presenter", "")
    meta.setdefault("affiliation", "")
    meta.setdefault("date", "")
    meta.setdefault("footer_left", meta.get("affiliation") or "")
    meta.setdefault("target_minutes", 0.0)

    raw_style = deck.get("style") or {}
    style = default_style_config()
    for key in ("language", "embed_fonts", "color_tone"):
        if raw_style.get(key) is not None:
            style[key] = raw_style[key]
    deck["style"] = style

    deck.setdefault("assets", {})

    sections = deck.setdefault("sections", [])
    norm_sections: List[Dict[str, Any]] = []
    for i, sec in enumerate(sections, start=1):
        s = dict(sec) if isinstance(sec, dict) else {"title": str(sec)}
        s["id"] = str(s.get("id") or f"sec{i}")
        s["n"] = int(s.get("n") or i)
        s["num"] = str(s.get("num") or f"{s['n']:02d}")
        s["title"] = str(s.get("title") or s.get("t") or f"第{i}章")
        s.setdefault("desc", "")
        s["pages"] = list(s.get("pages") or [])
        raw_subs = list(s.get("subs") or [])
        norm_subs: List[Dict[str, Any]] = []
        for sub_item in raw_subs:
            if isinstance(sub_item, dict):
                norm_subs.append({
                    "page": int(sub_item.get("page") or 0),
                    "t": str(sub_item.get("t") or sub_item.get("title") or ""),
                })
            elif str(sub_item).strip():
                norm_subs.append({"page": 0, "t": str(sub_item).strip()})
        s["subs"] = norm_subs
        norm_sections.append(s)
    deck["sections"] = norm_sections

    sec_by_id = {s["id"]: s for s in norm_sections}
    sec_by_number = {s["n"]: s["id"] for s in norm_sections}
    for s in norm_sections:
        s["_calc_pages"] = []
        s["_calc_subs"] = []

    slides = deck.setdefault("slides", [])
    norm_slides: List[Dict[str, Any]] = []
    for idx, raw_s in enumerate(slides, start=1):
        sl = dict(raw_s) if isinstance(raw_s, dict) else {}
        sl["page"] = idx
        stype = str(sl.get("type") or "content")
        sl["type"] = stype
        sl["id"] = str(sl.get("id") or f"p{idx:02d}")
        sl.setdefault("title", "")
        sl.setdefault("sub_title", "")
        sl.setdefault("speech", "")
        if not isinstance(sl["speech"], dict):
            sl.setdefault("transition", "")
        if stype == "content":
            sl.setdefault("body_html", "")
            sl.setdefault("body_css", "")
            sec_id = str(sl.get("section_id") or "")
            if not sec_id and sl.get("sec"):
                sec_id = sec_by_number.get(int(sl["sec"]), "")
            sl["section_id"] = sec_id
            if sec_id in sec_by_id:
                sec_obj = sec_by_id[sec_id]
                sl["sec"] = int(sl.get("sec") or sec_obj["n"])
                sub_lbl = str(sl.get("sub") or sl.get("sub_title") or sl.get("title") or "").strip()[:10]
                sl["sub"] = sub_lbl
                sec_obj["_calc_pages"].append(idx)
                if sub_lbl:
                    sec_obj["_calc_subs"].append({"page": idx, "t": sub_lbl})
        norm_slides.append(sl)

    for s in norm_sections:
        if s["_calc_pages"]:
            s["pages"] = s["_calc_pages"]
        if not s["subs"] and s["_calc_subs"]:
            s["subs"] = s["_calc_subs"]
        s.pop("_calc_pages", None)
        s.pop("_calc_subs", None)

    deck["slides"] = norm_slides
    return deck


def validate_deck_structure_v2(
    deck: Dict[str, Any],
    raw_style: Optional[Dict[str, Any]] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """执行 schema 2.2 基础结构校验，返回 `(errors, warnings)`。"""
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    sv = str(deck.get("schema_version") or "").strip()
    if sv != SCHEMA_VERSION:
        errors.append({
            "code": "UNSUPPORTED_SCHEMA_VERSION",
            "page": 0,
            "message": (
                f"当前仅支持 schema_version={SCHEMA_VERSION!r}，检测到 {sv!r}。"
                "纯自由画布的 2.1 稿件可用 tools/migrate_deck_21_to_22.py 转换。"
            ),
        })

    sections = deck.get("sections") or []
    if not (3 <= len(sections) <= 6):
        warnings.append({
            "code": "SECTION_COUNT_RANGE",
            "page": 0,
            "message": f"章节数为 {len(sections)}，建议控制在 3–6 章。",
        })

    slides = deck.get("slides") or []
    if not slides:
        errors.append({
            "code": "EMPTY_SLIDES",
            "page": 0,
            "message": "deck.slides 不能为空。",
        })
        return errors, warnings

    style = raw_style if raw_style is not None else (deck.get("style") or {})
    if "nav_style" in style and style.get("nav_style") is not None:
        raw_nav = style.get("nav_style")
        try:
            nav_ok = int(raw_nav) == 1
        except (TypeError, ValueError):
            nav_ok = False
        if not nav_ok:
            errors.append({
                "code": "INVALID_NAV_STYLE",
                "page": 0,
                "message": f"v2 导航条仅保留 Nav-1（nav_style=1），当前为 {raw_nav!r}。",
            })

    for key, expected in (
        ("title_style", 1),
        ("foot_style", 1),
        ("cover_scheme", "1"),
        ("cover_tex", "G2-1"),
        ("toc_layout", "T4-1"),
        ("back_layout", "B6"),
    ):
        if key not in style or style.get(key) is None:
            continue
        raw_val = style.get(key)
        if isinstance(expected, int):
            try:
                matched = int(raw_val) == expected
            except (TypeError, ValueError):
                matched = False
        else:
            matched = str(raw_val).strip() == expected
        if not matched:
            errors.append({
                "code": "INVALID_SHELL_STYLE",
                "page": 0,
                "message": f"v2 固定外壳字段 {key} 仅允许 {expected!r}，当前为 {raw_val!r}。",
            })

    section_ids = {s["id"] for s in sections}
    for sl in slides:
        pno = int(sl.get("page") or 0)
        stype = str(sl.get("type") or "")
        if stype not in VALID_SLIDE_TYPES:
            errors.append({
                "code": "INVALID_SLIDE_TYPE",
                "page": pno,
                "message": f"不支持的页面类型 {stype!r}（仅允许 {', '.join(VALID_SLIDE_TYPES)}）。",
            })
            continue
        if stype == "content":
            if (sections or sl.get("section_id")) and sl.get("section_id") not in section_ids:
                errors.append({
                    "code": "INVALID_SECTION_ID", "page": pno,
                    "message": f"正文页所属章节不存在，请核对 section_id：{sl.get('section_id')!r}。",
                })
            if not str(sl.get("title") or "").strip():
                errors.append({
                    "code": "MISSING_SLIDE_TITLE",
                    "page": pno,
                    "message": "正文页缺少单行页标题 title。",
                })
            body_html = str(sl.get("body_html") or "").strip()
            if not body_html:
                errors.append({
                    "code": "EMPTY_CONTENT_BODY",
                    "page": pno,
                    "message": "正文页 body_html 为空。",
                })
            if "tools" in sl:
                errors.append({
                    "code": "UNSUPPORTED_TOOLS",
                    "page": pno,
                    "message": "已停用 tools 字段。请将图文直接写入 body_html。",
                })

    return errors, warnings
