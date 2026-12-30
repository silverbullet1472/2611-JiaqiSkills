"""固定外壳与原生矢量文字共用的字宽估算和换行。"""
from __future__ import annotations

import re
from typing import List

PPTX_WIDTH_SAFETY = 1.05

_TAG_RE = re.compile(r"</?[A-Za-z][A-Za-z0-9]*(?:\s+[^>]*)?>")
_TOKEN_RE = re.compile(r"[A-Za-z0-9]+(?:[.,:/\-_+%'′’][A-Za-z0-9%]+)*|.", re.DOTALL)
_NO_LINE_START = set("，。、；：？！）】》”’％%.,;:?!)]}·")


def strip_html(text: str) -> str:
    return (
        _TAG_RE.sub("", text or "")
        .replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&nbsp;", " ")
    )


def char_width_em(ch: str, bold: bool = False) -> float:
    o = ord(ch)
    if ch in " \t":
        w = 0.28
    elif ch in "ilI1|!.,:;`'\"·":
        w = 0.34
    elif ch in "—":
        w = 1.02
    elif ch in "–":
        w = 0.62
    elif ch in "()[]{}（）【】-":
        w = 0.56 if o > 127 else 0.40
    elif ch in "，。、；：？！“”‘’《》":
        w = 0.96
    elif 0x4E00 <= o <= 0x9FFF or 0x3000 <= o <= 0x303F or 0xFF00 <= o <= 0xFFEF:
        w = 1.02
    elif ch.isdigit():
        w = 0.62
    elif ch.isupper():
        w = 0.68
    elif o < 128:
        w = 0.54
    else:
        w = 0.92
    return w * (1.04 if bold else 1.0)


def _token_width_pt(tok: str, font_pt: float, bold: bool = False, width_factor: float = 1.0) -> float:
    return sum(char_width_em(ch, bold=bold) for ch in tok) * font_pt * width_factor


def measure_text_lines(
    text: str,
    font_pt: float,
    width_pt: float,
    bold: bool = False,
    target: str = "html",
) -> int:
    """按思源宋黑字宽模拟折行；target='pptx' 时叠加真机字宽安全裕度。"""
    plain = strip_html(text).strip()
    if not plain:
        return 0
    wf = PPTX_WIDTH_SAFETY if target == "pptx" else 1.0
    usable_w = max(width_pt, font_pt * 1.5)
    total_lines = 0
    for para in plain.split("\n"):
        para = para.strip()
        if not para:
            total_lines += 1
            continue
        tokens = _TOKEN_RE.findall(para)
        cur = 0.0
        lines = 1
        for tok in tokens:
            if tok == " " and cur == 0.0:
                continue
            tw = _token_width_pt(tok, font_pt, bold=bold, width_factor=wf)
            if len(tok) == 1 and tok in _NO_LINE_START and cur > 0 and cur + tw <= usable_w + font_pt * 0.65:
                cur += tw
                continue
            if cur + tw > usable_w + 0.5 and cur > 0:
                lines += 1
                if tw > usable_w:
                    extra_lines = int((tw - 0.1) // usable_w)
                    lines += extra_lines
                    cur = tw - extra_lines * usable_w
                else:
                    cur = tw if tok != " " else 0.0
            else:
                cur += tw
        total_lines += lines
    return total_lines


def wrap_text_lines(
    text: str,
    font_pt: float,
    width_pt: float,
    bold: bool = False,
    target: str = "html",
) -> List[str]:
    """将文本按实际字宽切分为多行字符串列表（供 VectorCanvas 多行文本自动折行使用）。"""
    plain = strip_html(text).strip()
    if not plain:
        return []
    wf = PPTX_WIDTH_SAFETY if target == "pptx" else 1.0
    usable_w = max(width_pt, font_pt * 1.5)
    out_lines: List[str] = []
    for para in plain.split("\n"):
        para = para.strip()
        if not para:
            out_lines.append("")
            continue
        tokens = _TOKEN_RE.findall(para)
        cur = 0.0
        buf: List[str] = []
        for tok in tokens:
            if tok == " " and cur == 0.0:
                continue
            tw = _token_width_pt(tok, font_pt, bold=bold, width_factor=wf)
            if len(tok) == 1 and tok in _NO_LINE_START and cur > 0 and cur + tw <= usable_w + font_pt * 0.65:
                buf.append(tok)
                cur += tw
                continue
            if cur + tw > usable_w + 0.5 and cur > 0:
                out_lines.append("".join(buf).rstrip())
                buf = [] if tok == " " else [tok]
                cur = 0.0 if tok == " " else tw
            else:
                buf.append(tok)
                cur += tw
        if buf:
            out_lines.append("".join(buf).rstrip())
    return out_lines
