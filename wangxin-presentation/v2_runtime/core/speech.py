"""逐页讲稿。编辑时保留自动估时的选择，展示和导出时才求出秒数。"""
from __future__ import annotations

import re
from typing import Any, Dict


def _number_reading_adjustment(text: str) -> int:
    """中文小数、百分数与千分位数按常用读法补算。普通整数也可能是年份或编号，仍按位计。"""
    adjustment = 0
    for m in re.finditer(r"(?<![A-Za-z0-9_.])(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?([ \t]*[%％])?(?!\d|\.\d)", text):
        integer, decimals, percent = m.groups()
        if not (decimals or percent or "," in integer):
            continue
        adjustment += bool(decimals) + 3 * bool(percent)  # 点、百分之
        digits = integer.replace(",", "")
        if len(digits) <= 4 and not digits.startswith("0"):
            # 十、百、千只读非零位，连续的零只读一个，末尾零不读。十几省略“一”。
            spoken = len(re.sub("0+", "0", digits.rstrip("0"))) + sum(c != "0" for c in digits[:-1])
            adjustment += spoken - len(digits) - int(len(digits) == 2 and digits[0] == "1")
    return adjustment


def estimate_speech_seconds(text: str, transition: str = "") -> int:
    """按实际要读的汉字、数字和英文单词粗估。读数、看图和停顿可手动校准。"""
    spoken = f"{text} {transition}".strip()
    if not spoken:
        return 0
    chars = len(re.findall(r"[\u3400-\u9fff\d]", spoken))
    words = len(re.findall(r"[A-Za-z]+(?:['’-][A-Za-z]+)*", spoken))
    if not words or re.search(r"[\u3400-\u9fff]", spoken):
        chars += _number_reading_adjustment(spoken)
    return max(1, round(60 * (chars / 200 + words / 135)))


def read_slide_speech(slide: Dict[str, Any]) -> Dict[str, Any]:
    """读取新旧稿。嵌套字段优先，包括主动清空的过渡语和改回自动的秒数。"""
    raw = slide.get("speech")
    fields = raw if isinstance(raw, dict) else {"text": raw}
    text = fields.get("text")
    transition = fields.get("transition", slide.get("transition"))
    if any(value is not None and not isinstance(value, str) for value in (text, transition)):
        raise ValueError("讲词和过渡语须为纯文本。")

    seconds = fields.get("seconds", slide.get("speech_seconds"))
    if isinstance(seconds, str):
        seconds = seconds.strip() or None
        if seconds is not None and seconds.isdecimal():
            seconds = int(seconds)
    if isinstance(seconds, float) and seconds.is_integer():
        seconds = int(seconds)
    if seconds is not None and (type(seconds) is not int or seconds < 0):
        raise ValueError("讲解秒数须为非负整数，留空可自动估算。")
    # Office 备注会将段内的回车显示成 _x000D_，在四个出口共用的读取处统一换行。
    return {
        "text": re.sub(r"\r\n?", "\n", (text or "").strip()),
        "transition": re.sub(r"\r\n?", "\n", (transition or "").strip()),
        "seconds": seconds,
    }


def extract_slide_speech_fields(slide: Dict[str, Any]) -> Dict[str, Any]:
    """各导出格式共用讲词、过渡语和预计用时。"""
    speech = read_slide_speech(slide)
    if speech["seconds"] is None:
        speech["seconds"] = estimate_speech_seconds(speech["text"], speech["transition"])
    return speech


def format_slide_notes(slide_spec: Dict[str, Any]) -> str:
    """两种 PPTX 使用相同的演讲者备注。"""
    speech = read_slide_speech(slide_spec)
    body, transition = speech["text"], speech["transition"]
    if body and transition:
        return f"{body}\n\n【翻页过渡】{transition}"
    return body or transition
