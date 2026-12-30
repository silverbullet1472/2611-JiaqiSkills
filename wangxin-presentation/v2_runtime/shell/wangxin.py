"""网信中心固定页。HTML 与可编辑 PPTX 共用 960 × 540 pt 的文字框和图片位置。"""
from __future__ import annotations

import base64
import html
import re
from dataclasses import dataclass, replace
from functools import lru_cache

from v2_runtime import V2_SKILL_ROOT
from v2_runtime.core.layout_engine import char_width_em, strip_html
from v2_runtime.core.schema_v2 import WX_UNIT, WX_COLOR

ASSETS = V2_SKILL_ROOT / "assets" / "shell"
INK = "#043F61"
GOLD = "#CBB68A"
NAV_COLORS = [(0, INK), (.50, WX_COLOR), (.78, "#397CA5"), (1, INK)]
NAV_CSS = ", ".join(f"{color} {pos*100:g}%" for pos, color in NAV_COLORS)
BACKGROUNDS = {"cover": "cover.jpg", "toc": "toc.jpg", "backcover": "end.jpg"}


@lru_cache(maxsize=8)
def image_uri(file):
    mime = "png" if file.endswith(".png") else "jpeg"
    data = base64.b64encode((ASSETS / file).read_bytes()).decode("ascii")
    return f"data:image/{mime};base64,{data}"


@dataclass(frozen=True)
class Label:
    text: str
    x: float
    y: float
    w: float
    h: float
    size: float
    color: str = INK
    serif: bool = False
    bold: bool = True
    align: str = "center"
    spacing: float = 0
    badge: bool = False


def plain(value):
    return strip_html(re.sub(r"<br\s*/?>", "\n", str(value or ""), flags=re.I)).strip()


def width_em(text):
    return sum(char_width_em(c, bold=True) for c in text)


def split_title(title, limit):
    """先尊重手工换行。长标题平衡两行，优先在词组或中英文边界断行。"""
    if "\n" in title or width_em(title) <= limit:
        return title
    options = []
    for i in range(1, len(title)):
        a, b = title[:i].rstrip(), title[i:].lstrip()
        if not a or not b or b[0] in "的，。；：、）】》！？":
            continue
        if a[-1].isascii() and b[0].isascii() and title[i-1:i+1].isalnum():
            continue
        weight = abs(width_em(a) - width_em(b))
        if a[-1] in "的与及： " or a[-1].isascii() != b[0].isascii() or title[i].isspace():
            weight -= 2.5
        options.append((weight, a + "\n" + b))
    return min(options)[1] if options else title


def fitted(text, x, y, w, h, size, **kwargs):
    lines = text.splitlines() or [""]
    spacing = kwargs.get("spacing", 0)
    width = max(1, max(width_em(s) + spacing * len(s) for s in lines))
    size = min(size, w / width, h / (len(lines) * 1.27))
    if size < 11:
        raise ValueError(f"外壳文字过长，请缩短或分行：{text[:55]}")
    return Label(text, x, y, w, h, round(size, 2), **kwargs)


def layout(kind, deck):
    meta = deck["meta"]
    en = deck["style"].get("language") == "en"
    date = plain(meta.get("date"))
    labels, marks, rules = [], [], []
    if kind == "cover":
        marks.append(("blue.png", 594, 29, 34, 32))
        labels.append(Label(WX_UNIT, 636, 28, 282, 34, 17.5, serif=True, spacing=.12))
        title = split_title(plain(meta["title"]), 15)
        sub = plain(meta.get("subtitle"))
        lines = max(1, len(title.splitlines()))
        h = min(130 if sub else 156, 58 * lines)
        top = 267 - h / 2 - (18 if sub else 0)
        labels.append(fitted(title, 352, top, 568, h, 43, color="#FFFFFF", serif=True, spacing=.055))
        if sub:
            labels.append(fitted(sub, 356, top + h + 3, 560, 31, 15, color="#FFFFFF", serif=True))
        # 仅显示稿件实际提供的署名信息。
        info = "　".join(plain(meta.get(k)) for k in ("badge", "affiliation", "authors", "presenter") if meta.get(k))
        if info:
            labels.append(fitted(info, 345, 429, 580, 25, 14, serif=True))
        if date:
            labels.append(fitted(date, 470, 458, 334, 24, 15, serif=True, spacing=.14))
            half = min(169, (width_em(date) + .14 * len(date)) * 7.5) + 13
            rules.extend([(637 - half - 37, 470, 37, 1), (637 + half, 470, 37, 1)])
    elif kind == "toc":
        labels.append(Label("Contents" if en else "目录", 84, 32, 315, 75,
                            39 if en else 64.5, "#0070C0", True, align="left", spacing=.02 if en else .34))
        labels.append(Label("OUTLINE" if en else "PAGE DIRECTORY", 87, 108, 275, 15, 9,
                            "#747E86", align="left", spacing=.30))
        sections = deck["sections"]
        # 长章名先借用左侧留白，尽可能维持 23.25 pt。最下行避开照片斜边。
        longest = max((width_em(plain(sec["title"])) for sec in sections), default=0)
        shift = min(82, max(0, longest * 23.25 - 175))
        step = min(68, 344 / max(1, len(sections)))
        for i, sec in enumerate(sections):
            mid = 305 + (i - (len(sections) - 1) / 2) * step
            side = min(40.5, step * .83)
            # 斜边随高度向左收窄，章名在整列共用同一字号。
            labels.append(Label(str(sec["n"]), 180.5 - shift - side/2, mid-side/2, side, side,
                                min(19.5, side*.54), "#FFFFFF", badge=True))
            labels.append(fitted(plain(sec["title"]), 227 - shift, mid-step*.46, 175 + shift, step*.92, 23.25,
                                 color="#004D86", align="left"))
        if sections:
            fs = min(row.size for row in labels[3::2])
            labels[3::2] = [replace(row, size=fs) for row in labels[3::2]]
    else:
        thanks = plain(meta.get("thank_you")) or ("Thank You" if en else "请批评指正，谢谢！")
        sub = plain(meta.get("thank_you_sub"))
        labels.append(fitted(thanks, 65, 81 if sub else 92, 830, 74, 54, color=WX_COLOR,
                             serif=True, spacing=.085))
        rules.append((451.5, 160 if sub else 184, 57, 2.25))
        if sub:
            labels.append(fitted(sub, 124, 169, 712, 30, 16, color=INK, serif=True, bold=False))
        y = 452 if date else 466
        marks.append(("blue.png", 329, y, 27.3, 26.25))
        labels.append(Label(WX_UNIT, 363, y, 268, 26.25, 16.5, serif=True, spacing=.12))
        if date:
            labels.append(fitted(date, 240, 488, 480, 21, 12, color="#4E6578", bold=False, spacing=.15))
    return labels, marks, rules


def render_html(kind, deck):
    labels, marks, rules = layout(kind, deck)

    def pos(x, y, w, h):
        return f"position:absolute;left:{x}pt;top:{y}pt;width:{w}pt;height:{h}pt;"

    parts = [f'<section data-slide-kind="{kind}" style="position:relative;width:960pt;height:540pt">']
    for name, *rect in [(BACKGROUNDS[kind], 0, 0, 960, 540), *marks]:
        parts.append(f'<img alt="" src="{image_uri(name)}" style="{pos(*rect)}">')
    for rect in rules:
        parts.append(f'<div style="{pos(*rect)}background:{GOLD}"></div>')
    for a in labels:
        family = "serif" if a.serif else "sans"
        style = (pos(a.x, a.y, a.w, a.h) + f"display:grid;align-content:center;text-align:{a.align};"
                 f"font:{700 if a.bold else 400} {a.size}pt/1.32 var(--font-{family});"
                 f"color:{a.color};letter-spacing:{a.spacing}em;white-space:pre;")
        if a.badge:
            style += "background:#0086ce;border-radius:6pt;"
        parts.append(f'<div style="{style}">{html.escape(a.text)}</div>')
    return "".join(parts) + "</section>"


def render_pptx(kind, slide, deck):
    from v2_runtime.render_pptx import pptx_utils as pu
    from v2_runtime.shell.shell_pptx import _add_rect

    labels, marks, rules = layout(kind, deck)
    for name, *rect in [(BACKGROUNDS[kind], 0, 0, 960, 540), *marks]:
        slide.shapes.add_picture(str(ASSETS / name), *(pu.emu(v) for v in rect))
    for rect in rules:
        _add_rect(slide, *rect, fill=GOLD)
    for a in labels:
        if a.badge:
            _add_rect(slide, a.x, a.y, a.w, a.h, fill="#0086CE", rx=6)
        box = pu.add_textbox(slide, a.x, a.y, a.w, a.h, a.text,
                             font_size_pt=a.size, color_hex=a.color, bold=a.bold,
                             font_family=pu.FONT_SERIF if a.serif else pu.FONT_SANS,
                             align=a.align, valign="middle", line_height=1.32,
                             parse_html=False, word_wrap=False)
        if a.spacing:
            for props in box._element.xpath(".//a:rPr"):
                props.set("spc", str(round(100 * a.spacing * a.size)))
