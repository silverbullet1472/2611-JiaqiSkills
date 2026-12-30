# -*- coding: utf-8 -*-
"""四色族色彩系统 v2（观感优先）OKLCH 生成器。

纯色板生成模块（无看板 HTML 逻辑），与 `palette_redesign/color_system.py` 同源：
  - 四预设族（blue / red / green / purple）的色阶、四族共用极轻冷灰（H=255°, C≤0.004）、语义色、分类色、顺序色、发散色
    与 `palette_v2.json` 逐键逐色完全一致；
  - 支持任意自定义 `#RRGGBB` 校色：以输入色作为 700 锚点，按 OKLCH 色相就近归入四族之一
    （避撞微调扇区：红 [354°,95°) / 绿 [95°,210°) / 蓝 [210°,290°) / 紫 [290°,354°)，低彩度归蓝），
    偏亮锚点（L > 0.515）自动平滑压缩浅阶防倒挂。
"""
from __future__ import annotations

import math
import re
from functools import lru_cache
from typing import Dict, List, Tuple

HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_HEX_SHORT_RE = re.compile(r"^#[0-9A-Fa-f]{3}$")

# ---------------------------------------------------------------- 色彩数学


def _lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _gam(c: float) -> float:
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def normalize_hex(h: str) -> str:
    s = (h or "").strip().upper()
    if _HEX_SHORT_RE.match(s):
        s = "#" + "".join(c * 2 for c in s[1:])
    if not HEX_RE.match(s):
        raise ValueError(f"Invalid 6-digit hex color: {h!r}")
    return s


def hex2rgb(h: str) -> List[float]:
    h = normalize_hex(h).lstrip("#")
    return [int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]


def rgb2hex(rgb) -> str:
    return "#" + "".join(f"{round(max(0, min(1, c)) * 255):02X}" for c in rgb)


def lin2oklab(r: float, g: float, b: float) -> Tuple[float, float, float]:
    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l, m, s = (math.copysign(abs(x) ** (1 / 3), x) for x in (l, m, s))
    return (
        0.2104542553 * l + 0.7936177850 * m - 0.0040720453 * s,
        1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
        0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s,
    )


def oklab2lin(L: float, a: float, b: float) -> Tuple[float, float, float]:
    l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (
        4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
        -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
        -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s,
    )


def hex2oklch(h: str) -> Tuple[float, float, float]:
    L, a, b = lin2oklab(*[_lin(c) for c in hex2rgb(h)])
    return L, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360


def oklch2hex(L: float, C: float, H: float) -> str:
    """超出 sRGB 时二分降彩度。"""
    def inside(c: float):
        a, b = c * math.cos(math.radians(H)), c * math.sin(math.radians(H))
        rgb = oklab2lin(L, a, b)
        return all(-1e-6 <= x <= 1 + 1e-6 for x in rgb), rgb

    ok, rgb = inside(C)
    if not ok:
        lo, hi = 0.0, C
        for _ in range(40):
            mid = (lo + hi) / 2
            if inside(mid)[0]:
                lo = mid
            else:
                hi = mid
        rgb = inside(lo)[1]
    return rgb2hex([_gam(max(0, min(1, x))) for x in rgb])


def mix_oklab(a: str, b: str, t: float) -> str:
    """OKLab 空间混色，t 为 b 的占比。"""
    la = lin2oklab(*[_lin(c) for c in hex2rgb(a)])
    lb = lin2oklab(*[_lin(c) for c in hex2rgb(b)])
    m = [x + (y - x) * t for x, y in zip(la, lb)]
    return rgb2hex([_gam(max(0, min(1, v))) for v in oklab2lin(*m)])


def luminance(h: str) -> float:
    r, g, b = [_lin(c) for c in hex2rgb(h)]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str = "#FFFFFF") -> float:
    la, lb = luminance(a), luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


_DEU = [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.011820, 0.042940, 0.968881]]
_PRO = [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]]


def _lab(h: str, M=None):
    v = [_lin(c) for c in hex2rgb(h)]
    if M:
        v = [max(0, min(1, sum(M[i][j] * v[j] for j in range(3)))) for i in range(3)]
    return lin2oklab(*v)


def delta_e(a: str, b: str, M=None) -> float:
    return 100 * math.dist(_lab(a, M), _lab(b, M))


def de_triplet(a: str, b: str):
    return delta_e(a, b), delta_e(a, b, _DEU), delta_e(a, b, _PRO)


def apca_lc(txt: str, bg: str) -> float:
    """APCA 0.0.98G 对比度（Lc 绝对值），只作观感参考。"""
    def y(h: str) -> float:
        r, g, b = hex2rgb(h)
        v = 0.2126729 * r ** 2.4 + 0.7151522 * g ** 2.4 + 0.0721750 * b ** 2.4
        return v if v > 0.022 else v + (0.022 - v) ** 1.414

    yt, yb = y(txt), y(bg)
    if yb > yt:
        s = (yb ** 0.56 - yt ** 0.57) * 1.14
        return 0.0 if s < 0.1 else (s - 0.027) * 100
    s = (yb ** 0.65 - yt ** 0.62) * 1.14
    return 0.0 if s > -0.1 else abs((s + 0.027) * 100)


# ---------------------------------------------------------------- 设计参数（v2：观感优先）

VERSION = "v2"

STEPS = ["50", "100", "200", "300", "400", "500", "600", "700", "800", "900"]

LIGHT_L = {"50": 0.975, "100": 0.945, "200": 0.895, "300": 0.820, "400": 0.705, "500": 0.615}
CHROMA_K = {
    "50": 0.10, "100": 0.22, "200": 0.36, "300": 0.54, "400": 0.76,
    "500": 0.90, "600": 1.04, "700": 1.00, "800": 0.94, "900": 0.82,
}

NEUTRAL_L = {
    "0": 1.000, "25": 0.985, "50": 0.977, "100": 0.953, "200": 0.912, "300": 0.868,
    "400": 0.780, "500": 0.655, "600": 0.517, "700": 0.422, "800": 0.310, "900": 0.205,
}
NEUTRAL_C = {
    "0": 0.000, "25": 0.002, "50": 0.002, "100": 0.003, "200": 0.003, "300": 0.003,
    "400": 0.004, "500": 0.004, "600": 0.004, "700": 0.004, "800": 0.004, "900": 0.003,
}
NEUTRAL_H = 255.0  # 四族共用极轻冷灰（B 方案，C <= 0.004）

# 白字门槛：400 及更深放白字，300 及更浅放深字（OKLCH L <= 0.75）
WHITE_TEXT_FROM = "400"
WHITE_TEXT_OKLCH_L = 0.75

# 四族统一的状态色：正向松绿，负向正红；任何色族都不让位，靠 ▲▼ 区分语义
POSITIVE = {"L": 0.520, "C": 0.100, "H": 160}
NEGATIVE = {"L": 0.480, "C": 0.165, "H": 20}

# 发散色与校色脱钩，四族统一蓝红九档（负 → 正）
_DIV_L = [0.44, 0.56, 0.72, 0.88]
_DIV_BLUE = [oklch2hex(L, C, 252) for L, C in zip(_DIV_L, [0.125, 0.115, 0.070, 0.030])]
_DIV_RED = [oklch2hex(L, C, 18) for L, C in zip(_DIV_L, [0.150, 0.150, 0.095, 0.040])]
DIVERGING: List[str] = _DIV_BLUE + [oklch2hex(0.970, 0.004, 265)] + _DIV_RED[::-1]

# 焦点色：图形用亮色，文字用深色
AMBER = {"name": "琥珀金", "mark": (0.670, 0.145, 68), "ink": (0.545, 0.115, 72), "tint_h": 75}
AZURITE = {"name": "石青", "mark": (0.580, 0.110, 245), "ink": (0.430, 0.120, 250), "tint_h": 245}

FAMILIES: Dict[str, dict] = {
    "blue": {
        "name": "蓝", "school": "浙江大学", "anchor": "#00468E",
        "hue_light": -5, "hue_dark": 2,
        "accent": AMBER,
        "cats": [("青瓷", 0.580, 0.085, 185), ("陶土", 0.600, 0.090, 45), ("藕荷", 0.560, 0.070, 320)],
        "sheen": (0.13, 1.00, -6),
        "gold": {"name": "香槟金", "L": 0.830, "C": 0.060, "H": 86},
    },
    "red": {
        "name": "红", "school": "北京大学", "anchor": "#A01B24",
        "hue_light": 3, "hue_dark": -1, "light_c": 0.95,
        "accent": AZURITE,
        "cats": [("黛蓝", 0.540, 0.085, 250), ("青瓷", 0.580, 0.080, 185), ("赭金", 0.660, 0.100, 78)],
        "sheen": (0.045, 0.90, 1),  # C 档：强回收，贴近北大红本色（#CE544D）
        "gold": {"name": "赤金", "L": 0.810, "C": 0.090, "H": 76},
    },
    "green": {
        "name": "绿", "school": "中山大学", "anchor": "#016537",
        "hue_light": 4, "hue_dark": 1,
        "accent": AMBER,
        "cats": [("黛蓝", 0.540, 0.095, 250), ("陶土", 0.600, 0.090, 45), ("藕荷", 0.560, 0.070, 320)],
        "sheen": (0.13, 1.00, 4),
        "gold": {"name": "古铜金", "L": 0.800, "C": 0.075, "H": 82},
    },
    "purple": {
        "name": "紫", "school": "清华大学", "anchor": "#681F70",
        "hue_light": -7, "hue_dark": 0, "light_c": 0.85,
        "accent": AMBER,
        "cats": [("青瓷", 0.580, 0.085, 185), ("陶土", 0.600, 0.090, 45), ("黛蓝", 0.540, 0.095, 250)],
        "sheen": (0.13, 1.00, -4),
        "gold": {"name": "浅金", "L": 0.835, "C": 0.065, "H": 88},
    },
}


def build_family(key: str, f: dict) -> dict:
    """按统一亮度尺与色族参数生成完整色板字典。"""
    anchor = normalize_hex(f["anchor"])
    La, Ca, Ha = hex2oklch(anchor)
    bright_anchor = La > 0.515

    if bright_anchor:
        l600 = min(0.84, La + max(0.04, min(0.08, (0.975 - La) * 0.20)))
        l500_floor = min(0.95, l600 + 0.03)
    else:
        l600 = La + 0.10
        l500_floor = LIGHT_L["500"]

    ramp: Dict[str, str] = {}
    for s in STEPS:
        k = CHROMA_K[s]
        if s in LIGHT_L:
            if bright_anchor:
                u = (LIGHT_L[s] - LIGHT_L["500"]) / (LIGHT_L["50"] - LIGHT_L["500"])
                L = l500_floor + u * (LIGHT_L["50"] - l500_floor)
            else:
                L = LIGHT_L[s]
            t = (int(s) - 50) / 450
            H = Ha + f["hue_light"] * (1 - 0.6 * t)
            k *= f.get("light_c", 1.0)
        elif s == "600":
            L, H = l600, Ha + f["hue_light"] * 0.2
        elif s == "700":
            ramp[s] = anchor
            continue
        elif s == "800":
            L, H = max(0.16, La - 0.075), Ha + f["hue_dark"] * 0.5
        else:  # 900
            L, H = max(0.10, La - 0.150), Ha + f["hue_dark"]
        ramp[s] = oklch2hex(L, Ca * k, H % 360)

    neutral = {s: oklch2hex(NEUTRAL_L[s], NEUTRAL_C[s], NEUTRAL_H) for s in NEUTRAL_L}

    acc = f["accent"]
    L6, C6, H6 = hex2oklch(ramp["600"])
    dl, kc, dh = f["sheen"]
    peak_L = min(0.92, L6 + dl) if bright_anchor else (L6 + dl)
    peak = oklch2hex(peak_L, C6 * kc, (H6 + dh) % 360)
    g = f["gold"]
    gold = oklch2hex(g["L"], g["C"], g["H"])

    cats = [anchor] + [oklch2hex(L, C, H) for _, L, C, H in f["cats"]] + [ramp["400"]]
    cat_names = ["校色"] + [n for n, *_ in f["cats"]] + ["浅校色"]

    semantic = {
        # 文字
        "ink_title": neutral["900"], "ink_body": neutral["800"],
        "ink_secondary": neutral["700"], "ink_muted": neutral["600"], "ink_on_brand": "#FFFFFF",
        # 表面与线
        "surface_page": "#FFFFFF", "surface_card": neutral["50"], "surface_sunken": neutral["100"],
        "line_subtle": neutral["200"], "line_default": neutral["300"], "line_axis": neutral["500"],
        # 品牌
        "brand": ramp["700"], "brand_mid": ramp["600"], "brand_soft": ramp["400"],
        "brand_line": ramp["300"], "brand_tint": ramp["100"], "brand_wash": ramp["50"],
        # 外壳
        "shell_strong": ramp["800"], "shell_deep": ramp["900"], "shell_peak": peak, "shell_gold": gold,
        "shell_mid": mix_oklab(ramp["700"], ramp["600"], 0.5),
        "shell_gold_soft": mix_oklab(gold, "#FFFFFF", 0.45),
        # 焦点
        "accent": oklch2hex(*acc["mark"]), "accent_ink": oklch2hex(*acc["ink"]),
        "accent_tint": oklch2hex(0.955, 0.024, acc["tint_h"]),
        "accent_border": oklch2hex(0.850, 0.060, acc["tint_h"]),
        # 状态
        "positive": oklch2hex(POSITIVE["L"], POSITIVE["C"], POSITIVE["H"]),
        "positive_tint": oklch2hex(0.955, 0.022, POSITIVE["H"]),
        "negative": oklch2hex(NEGATIVE["L"], NEGATIVE["C"], NEGATIVE["H"]),
        "negative_tint": oklch2hex(0.955, 0.022, NEGATIVE["H"]),
        "positive_border": oklch2hex(0.850, 0.050, POSITIVE["H"]),
        "negative_border": oklch2hex(0.850, 0.060, NEGATIVE["H"]),
        # 数据
        "data_context_fill": neutral["300"], "data_context_line": neutral["500"],
        # 非焦点淡化（图表 focus_groups）
        "brand_dim": ramp["300"], "brand_soft_dim": ramp["200"], "muted_dim": neutral["300"],
    }

    return {
        "key": key, "name": f["name"], "school": f["school"], "anchor": anchor,
        "accent_name": acc["name"], "gold_name": g["name"],
        "ramp": ramp, "neutral": neutral, "semantic": semantic,
        "categorical": cats, "categorical_names": cat_names,
        "sequential": [ramp[s] for s in ["200", "300", "400", "500", "600", "700", "800"]],
        "diverging": DIVERGING,
        "white_text_from": WHITE_TEXT_FROM,
    }


PRESET_FAMILIES: Dict[str, dict] = {k: build_family(k, f) for k, f in FAMILIES.items()}
_ANCHOR_TO_KEY: Dict[str, str] = {v["anchor"]: k for k, v in PRESET_FAMILIES.items()}


def resolve_custom_family_key(anchor_hex: str) -> str:
    """按 OKLCH 色相避撞微调扇区将自定义 #RRGGBB 归入四族之一（低彩度归蓝）。"""
    hx = normalize_hex(anchor_hex)
    if hx in _ANCHOR_TO_KEY:
        return _ANCHOR_TO_KEY[hx]
    _, Ca, Ha = hex2oklch(hx)
    if Ca < 0.02:
        return "blue"
    h = Ha % 360.0
    if h >= 354.0 or h < 95.0:
        return "red"
    if h < 210.0:
        return "green"
    if h < 290.0:
        return "blue"
    return "purple"


def build_custom_family(anchor_hex: str) -> dict:
    """以自定义 #RRGGBB 作为 700 锚点，套用对应色族参数生成完整色板。"""
    hx = normalize_hex(anchor_hex)
    if hx in _ANCHOR_TO_KEY:
        return PRESET_FAMILIES[_ANCHOR_TO_KEY[hx]]
    base_key = resolve_custom_family_key(hx)
    base_f = dict(FAMILIES[base_key])
    base_f["anchor"] = hx
    base_f["name"] = f"自定义({base_f['name']}系)"
    base_f["school"] = hx
    return build_family(base_key, base_f)


@lru_cache(maxsize=64)
def get_family(theme_key: str = "blue") -> dict:
    """按预设名（blue / red / green / purple）或自定义 #RRGGBB 返回完整色板；未知回落 blue。"""
    raw = (theme_key or "blue").strip()
    low = raw.lower()
    if low in PRESET_FAMILIES:
        return PRESET_FAMILIES[low]
    if HEX_RE.match(raw) or _HEX_SHORT_RE.match(raw):
        return build_custom_family(raw)
    return PRESET_FAMILIES["blue"]
