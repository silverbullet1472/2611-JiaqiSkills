# -*- coding: utf-8 -*-
"""逐页稿与页面静态校验共用的标题长度和编号规则。"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from v2_runtime.core import spec


def _effective_char_length(text: str) -> Tuple[str, float]:
    """归一化空白后计算等效中文字数（中文/全角计 1，ASCII 计 0.5）。"""
    txt = re.sub(r"\s+", " ", text or "").strip()
    eff_len = sum(0.5 if ord(ch) < 128 else 1.0 for ch in txt if not ch.isspace())
    return txt, eff_len


_SLIDE_TITLE_NUMBER_RE = re.compile(r"^([1-9]\d*)\.([1-9]\d*) +(\S.*)$")


def check_slide_title_length(
    title_text: str,
    page: int,
    *,
    max_effective_chars: float = float(spec.SLIDE_TITLE_MAX_CHARS),
) -> List[Dict[str, Any]]:
    """硬拦截：正文页顶部单行大标题最多 20 字（中文/全角计 1，ASCII 计 0.5）。"""
    txt, eff_len = _effective_char_length(title_text)
    if not txt:
        return []
    if eff_len <= max_effective_chars:
        return []
    return [{
        "code": "SLIDE_TITLE_TOO_LONG",
        "page": page,
        "layer": "static",
        "message": (
            f"第 {page} 页顶部大标题过长（等效 {eff_len:.1f} 字 > 20 字上限）：{txt}"
        ),
        "fix_hint": (
            "正文页顶部单行大标题限定为 'X.Y 小节标题' 且最多 20 字（中文/全角计 1，英文/数字计 0.5）；"
            "请精简小节名称，将本页具体差异化焦点与细节下沉至正文区。"
        ),
        "detail": {"title": txt, "effective_chars": round(eff_len, 1), "limit": max_effective_chars},
    }]


def check_slide_title_numbering(
    title_text: str,
    page: int,
    expected_sec: Optional[int],
    chapter_state: Dict[int, Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """硬拦截：正文页大标题须为 `X.Y 小节标题`（去前导零、半角空格分隔、章内连号且跨页可原样重复）。"""
    plain = re.sub(r"<[^>]+>", "", str(title_text or "")).strip()
    if not plain:
        return []

    m = _SLIDE_TITLE_NUMBER_RE.match(plain)
    if not m:
        return [{
            "code": "INVALID_SLIDE_TITLE_FORMAT",
            "page": page,
            "layer": "static",
            "message": f"第 {page} 页顶部大标题不符合 'X.Y 小节标题' 格式：{plain}",
            "fix_hint": (
                "正文页顶部大标题必须采用 'X.Y 小节标题'（去前导零章号.节号 + 半角空格 + 小节名，如 '1.1 研究背景与问题'），"
                "禁止无编号、前导零（01.1/1.01）、零号（1.0）、漏空格、三级号（1.1.1）或全角点；同小节跨页可原样重复。"
            ),
            "detail": {"title": plain},
        }]

    chap_no = int(m.group(1))
    sub_no = int(m.group(2))
    body_txt = " ".join(m.group(3).split())
    full_norm = f"{chap_no}.{sub_no} {body_txt}"

    if expected_sec is not None and expected_sec > 0 and chap_no != expected_sec:
        return [{
            "code": "INVALID_SLIDE_TITLE_NUMBER",
            "page": page,
            "layer": "static",
            "message": f"第 {page} 页大标题章号 {chap_no}.{sub_no} 与所属章节（第 {expected_sec} 章）不匹配：{plain}",
            "fix_hint": f"请将该页大标题章号修正为 {expected_sec}.Y（与所属章节 {expected_sec} 一致）。",
            "detail": {"title": plain, "chap_no": chap_no, "sub_no": sub_no, "expected_sec": expected_sec},
        }]

    prev = chapter_state.get(chap_no)
    if prev is None:
        chapter_state[chap_no] = {"sub": sub_no, "body": body_txt, "full": full_norm}
        if sub_no != 1:
            return [{
                "code": "INVALID_SLIDE_TITLE_NUMBER",
                "page": page,
                "layer": "static",
                "message": f"第 {page} 页为第 {chap_no} 章首张正文页，节号须从 {chap_no}.1 开始，当前为 {chap_no}.{sub_no}：{plain}",
                "fix_hint": f"章节首张正文页请从 {chap_no}.1 开始编号。",
                "detail": {"title": plain, "chap_no": chap_no, "sub_no": sub_no, "expected_sub": 1},
            }]
        return []

    prev_sub = int(prev["sub"])
    if sub_no == prev_sub:
        if body_txt != prev["body"]:
            return [{
                "code": "INVALID_SLIDE_TITLE_NUMBER",
                "page": page,
                "layer": "static",
                "message": f"第 {page} 页沿用节号 {chap_no}.{sub_no}，但小节名与前页 '{prev['full']}' 不一致：{plain}",
                "fix_hint": (
                    f"同小节跨页请原样重复 '{prev['full']}'；"
                    f"若进入新小节，请递增节号为 '{chap_no}.{prev_sub + 1} ...'。"
                ),
                "detail": {"title": plain, "chap_no": chap_no, "sub_no": sub_no, "prev_title": prev["full"]},
            }]
        return []

    if sub_no == prev_sub + 1:
        chapter_state[chap_no] = {"sub": sub_no, "body": body_txt, "full": full_norm}
        return []

    if sub_no > prev_sub + 1:
        chapter_state[chap_no] = {"sub": sub_no, "body": body_txt, "full": full_norm}
    return [{
        "code": "INVALID_SLIDE_TITLE_NUMBER",
        "page": page,
        "layer": "static",
        "message": f"第 {page} 页大标题节号 {chap_no}.{sub_no} 未接续前页 {chap_no}.{prev_sub}（存在跳号或回退）：{plain}",
        "fix_hint": f"章内小节号须从 1 起连续递增且允许相邻页原样重复；请接续 '{chap_no}.{prev_sub}' 或递增为 '{chap_no}.{prev_sub + 1}'。",
        "detail": {"title": plain, "chap_no": chap_no, "sub_no": sub_no, "prev_sub": prev_sub},
    }]
