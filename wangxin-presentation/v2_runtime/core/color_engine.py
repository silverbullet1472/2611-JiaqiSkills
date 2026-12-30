# -*- coding: utf-8 -*-
"""外壳与原生矢量图形共用的主题色、色彩转换和 116 校索引。"""
from __future__ import annotations

import functools
import json
import re
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

from v2_runtime.core import RESOURCES_DIR as CONFIG_DIR

HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
INK_PRIMARY = "#111315"
INK_ON_DARK = "#FFFFFF"
NEUTRAL_SOLID = "#505862"


# ══════════════════════════════════════════════════════════════════════
# 一、色彩与 WCAG 2.1 数学工具（全实色混白/混黑）
# ══════════════════════════════════════════════════════════════════════

def normalize_hex(h: str) -> str:
    s = (h or "").strip().upper()
    if len(s) == 4 and s.startswith("#"):
        s = "#" + "".join(ch * 2 for ch in s[1:])
    if not HEX_RE.match(s):
        raise ValueError(f"Invalid 6-digit hex color: {h!r}")
    return s


def hex_to_rgb(h: str) -> Tuple[int, int, int]:
    s = normalize_hex(h)[1:]
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


def rgb_to_hex(r: float, g: float, b: float) -> str:
    clamp = lambda x: max(0, min(255, int(round(x))))
    return f"#{clamp(r):02X}{clamp(g):02X}{clamp(b):02X}"


def mix_colors(hex_a: str, hex_b: str, weight_a: float) -> str:
    w = max(0.0, min(1.0, float(weight_a)))
    r1, g1, b1 = hex_to_rgb(hex_a)
    r2, g2, b2 = hex_to_rgb(hex_b)
    return rgb_to_hex(r1 * w + r2 * (1 - w), g1 * w + g2 * (1 - w), b1 * w + b2 * (1 - w))


def mix_white(hex_color: str, keep: float) -> str:
    return mix_colors(hex_color, "#FFFFFF", keep)


def mix_black(hex_color: str, keep: float) -> str:
    return mix_colors(hex_color, "#000000", keep)


def relative_luminance(hex_color: str) -> float:
    r, g, b = hex_to_rgb(hex_color)
    lin = []
    for c in (r / 255.0, g / 255.0, b / 255.0):
        lin.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast_ratio(hex_a: str, hex_b: str) -> float:
    l1, l2 = sorted((relative_luminance(hex_a), relative_luminance(hex_b)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def ensure_white_contrast(hex_color: str, min_cr: float = 4.55) -> str:
    cur = normalize_hex(hex_color)
    if contrast_ratio(cur, INK_ON_DARK) >= min_cr:
        return cur
    lo, hi = 0.0, 1.0
    best = cur
    for _ in range(18):
        mid = (lo + hi) / 2.0
        cand = mix_black(cur, mid)
        if contrast_ratio(cand, INK_ON_DARK) >= min_cr:
            best = cand
            lo = mid
        else:
            hi = mid
    return best


def auto_on_fill(bg_hex: str, dark_ink: str = INK_PRIMARY, light_ink: str = INK_ON_DARK) -> str:
    cr_w = contrast_ratio(bg_hex, light_ink)
    cr_d = contrast_ratio(bg_hex, dark_ink)
    if cr_w >= 4.5 and cr_w >= cr_d * 0.72:
        return light_ink
    return dark_ink if cr_d >= cr_w else light_ink


# ══════════════════════════════════════════════════════════════════════
# 二、色槽数据结构与 W1 四校 27-Token 基座
# ══════════════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class ColorSlot:
    solid: str
    on_solid: str
    soft: str
    on_soft: str
    border: str

    def to_dict(self) -> Dict[str, str]:
        return {
            "solid": self.solid,
            "on_solid": self.on_solid,
            "soft": self.soft,
            "on_soft": self.on_soft,
            "border": self.border,
        }


def make_slot(
    solid_hex: str,
    soft_keep: float = 0.16,
    border_keep: float = 0.36,
    soft_override: Optional[str] = None,
    border_override: Optional[str] = None,
    enforce_aa: bool = True,
    on_solid: Optional[str] = None,
) -> ColorSlot:
    s = ensure_white_contrast(solid_hex, 4.55) if enforce_aa else normalize_hex(solid_hex)
    sf = normalize_hex(soft_override) if soft_override else mix_white(s, soft_keep)
    bd = normalize_hex(border_override) if border_override else mix_white(s, border_keep)
    return ColorSlot(
        solid=s,
        on_solid=normalize_hex(on_solid) if on_solid else INK_ON_DARK,
        soft=sf,
        on_soft=INK_PRIMARY,
        border=bd,
    )


W1_BASE_TOKENS: Dict[str, Dict[str, str]] = {
    "red": {
        "surface_page": "#FFFFFF", "surface_card": "#F7F8FA", "surface_subtle": "#EFF1F5",
        "border_subtle": "#DCE0E7", "border_strong": "#ADB5C2",
        "ink_primary": "#111315", "ink_body": "#2B3036", "ink_secondary": "#505862",
        "ink_muted": "#68717D", "ink_on_dark": "#FFFFFF",
        "brand_deep": "#610E15", "brand_primary": "#A01B24", "brand_mid": "#C7424B",
        "brand_tint": "#FEF0F1", "brand_border": "#F3C4C8",
        "accent_primary": "#00559E", "accent_tint": "#EDF5FC", "accent_border": "#BAD7F2",
        "chart_2": "#00559E", "chart_3": "#007A68", "chart_4": "#A65E00",
        "chart_5": "#DE858B", "chart_muted": "#8E99A8",
        "sem_pos": "#00754A", "sem_pos_tint": "#E6F7F0",
        "sem_neg": "#B8430E", "sem_neg_tint": "#FEF0E8",
        "gold": "#D3B27E", "gold_soft": "#E8CAA0",
    },
    "blue": {
        "surface_page": "#FFFFFF", "surface_card": "#F7F8FA", "surface_subtle": "#EFF1F5",
        "border_subtle": "#DCE0E7", "border_strong": "#ADB5C2",
        "ink_primary": "#111315", "ink_body": "#2B3036", "ink_secondary": "#505862",
        "ink_muted": "#68717D", "ink_on_dark": "#FFFFFF",
        "brand_deep": "#002B5C", "brand_primary": "#00468E", "brand_mid": "#266EB8",
        "brand_tint": "#EDF4FC", "brand_border": "#BDD6F2",
        "accent_primary": "#C04612", "accent_tint": "#F8E3D9", "accent_border": "#E9B59E",
        "chart_2": "#007A74", "chart_3": "#C04612", "chart_4": "#753E99",
        "chart_5": "#6AA4E0", "chart_muted": "#8E99A8",
        "sem_pos": "#00754A", "sem_pos_tint": "#E6F7F0",
        "sem_neg": "#C41E28", "sem_neg_tint": "#FDEBED",
        "gold": "#CBB68A", "gold_soft": "#E4D3AE",
    },
    "green": {
        "surface_page": "#FFFFFF", "surface_card": "#F7F8FA", "surface_subtle": "#EFF1F5",
        "border_subtle": "#DCE0E7", "border_strong": "#ADB5C2",
        "ink_primary": "#111315", "ink_body": "#2B3036", "ink_secondary": "#505862",
        "ink_muted": "#68717D", "ink_on_dark": "#FFFFFF",
        "brand_deep": "#013F22", "brand_primary": "#016537", "brand_mid": "#248C5A",
        "brand_tint": "#E9F7F0", "brand_border": "#B5E1C9",
        "accent_primary": "#B84D0C", "accent_tint": "#F6E3D7", "accent_border": "#E6B79B",
        "chart_2": "#00599E", "chart_3": "#B84D0C", "chart_4": "#734299",
        "chart_5": "#6EC097", "chart_muted": "#8E99A8",
        "sem_pos": "#00786A", "sem_pos_tint": "#E6F7F5",
        "sem_neg": "#C41E28", "sem_neg_tint": "#FDEBED",
        "gold": "#CBB88A", "gold_soft": "#E2D4AE",
    },
    "purple": {
        "surface_page": "#FFFFFF", "surface_card": "#F7F8FA", "surface_subtle": "#EFF1F5",
        "border_subtle": "#DCE0E7", "border_strong": "#ADB5C2",
        "ink_primary": "#111315", "ink_body": "#2B3036", "ink_secondary": "#505862",
        "ink_muted": "#68717D", "ink_on_dark": "#FFFFFF",
        "brand_deep": "#42114A", "brand_primary": "#681F70", "brand_mid": "#8F4498",
        "brand_tint": "#F6EEFA", "brand_border": "#DFC2E6",
        "accent_primary": "#007377", "accent_tint": "#E8F6F7", "accent_border": "#B3DFE0",
        "chart_2": "#007377", "chart_3": "#BA4E0E", "chart_4": "#1F5EA8",
        "chart_5": "#B486BD", "chart_muted": "#8E99A8",
        "sem_pos": "#00754A", "sem_pos_tint": "#E6F7F0",
        "sem_neg": "#C41E28", "sem_neg_tint": "#FDEBED",
        "gold": "#D0B68A", "gold_soft": "#E6D2AE",
    },
}

W1_SCHOOL_PALETTES: Dict[str, Dict[str, Any]] = {
    "red": {
        "brand_deep": "#610E15",
        "brand_primary": "#A01B24",
        "brand_mid": "#C7424B",
        "slots": ["#A01B24", "#00559E", "#007A68", "#A65E00"],
        "sem_pos": "#00754A",
        "sem_neg": "#B8430E",
    },
    "blue": {
        "brand_deep": "#002B5C",
        "brand_primary": "#00468E",
        "brand_mid": "#266EB8",
        "slots": ["#00468E", "#007A74", "#C04612", "#753E99"],
        "sem_pos": "#00754A",
        "sem_neg": "#C41E28",
    },
    "green": {
        "brand_deep": "#013F22",
        "brand_primary": "#016537",
        "brand_mid": "#248C5A",
        "slots": ["#016537", "#00599E", "#B84D0C", "#734299"],
        "sem_pos": "#00786A",
        "sem_neg": "#C41E28",
    },
    "purple": {
        "brand_deep": "#42114A",
        "brand_primary": "#681F70",
        "brand_mid": "#8F4498",
        "slots": ["#681F70", "#007377", "#BA4E0E", "#1F5EA8"],
        "sem_pos": "#00754A",
        "sem_neg": "#C41E28",
    },
}


def _get_school_spec(theme_key: str) -> Dict[str, Any]:
    if theme_key in W1_SCHOOL_PALETTES:
        return W1_SCHOOL_PALETTES[theme_key]
    if HEX_RE.match((theme_key or "").strip()):
        bp = ensure_white_contrast(theme_key, 4.8)
        return {
            "brand_deep": mix_black(bp, 0.62),
            "brand_primary": bp,
            "brand_mid": ensure_white_contrast(mix_white(bp, 0.78), 4.55),
            "slots": [bp, "#007A74", "#B84D0C", "#734299"],
            "sem_pos": "#00754A",
            "sem_neg": "#C41E28",
        }
    raise ValueError(f"Unknown theme_key: {theme_key!r} (expected red/blue/green/purple or #RRGGBB)")


def get_w1_base_tokens(theme_key: str) -> Dict[str, str]:
    """返回完整的 W1 27-Token 基础色字典（支持四校键与自定义 #RRGGBB 动态派生）。"""
    if theme_key in W1_BASE_TOKENS:
        return dict(W1_BASE_TOKENS[theme_key])
    sp = _get_school_spec(theme_key)
    bp = sp["brand_primary"]
    bd = sp["brand_deep"]
    bm = sp["brand_mid"]
    return {
        "surface_page": "#FFFFFF", "surface_card": "#F7F8FA", "surface_subtle": "#EFF1F5",
        "border_subtle": "#DCE0E7", "border_strong": "#ADB5C2",
        "ink_primary": "#111315", "ink_body": "#2B3036", "ink_secondary": "#505862",
        "ink_muted": "#68717D", "ink_on_dark": "#FFFFFF",
        "brand_deep": bd, "brand_primary": bp, "brand_mid": bm,
        "brand_tint": mix_white(bp, 0.08), "brand_border": mix_white(bp, 0.30),
        "accent_primary": sp["slots"][1],
        "accent_tint": mix_white(sp["slots"][1], 0.12),
        "accent_border": mix_white(sp["slots"][1], 0.34),
        "chart_2": sp["slots"][1], "chart_3": sp["slots"][2], "chart_4": sp["slots"][3],
        "chart_5": mix_white(bp, 0.55), "chart_muted": "#8E99A8",
        "sem_pos": sp["sem_pos"], "sem_pos_tint": mix_white(sp["sem_pos"], 0.10),
        "sem_neg": sp["sem_neg"], "sem_neg_tint": mix_white(sp["sem_neg"], 0.10),
        "gold": "#CBB68A", "gold_soft": "#E4D3AE",
    }


def get_school_slots(theme_key: str) -> Dict[str, Any]:
    sp = _get_school_spec(theme_key)
    bp = sp["brand_primary"]
    bd = sp["brand_deep"]
    bm_safe = ensure_white_contrast(sp["brand_mid"], 4.55)

    cat_slots = [make_slot(hx, soft_keep=0.16, border_keep=0.36, enforce_aa=True) for hx in sp["slots"]]

    solid_ramp_hexes = [bd, bp, mix_colors(bp, bm_safe, 0.48), bm_safe]
    soft_ramp_keeps = [0.09, 0.16, 0.24, 0.32]
    border_ramp_keeps = [0.24, 0.34, 0.46, 0.58]
    ordered_ramp = [
        ColorSlot(
            solid=ensure_white_contrast(shx, 4.55),
            on_solid=INK_ON_DARK,
            soft=mix_white(bp, sk),
            on_soft=INK_PRIMARY,
            border=mix_white(bp, bk),
        )
        for shx, sk, bk in zip(solid_ramp_hexes, soft_ramp_keeps, border_ramp_keeps)
    ]

    full_ramp_hexes = [mix_white(bp, 0.14), mix_white(bp, 0.36), mix_white(bp, 0.70), bp]
    full_ramp = [
        ColorSlot(
            solid=hx,
            on_solid=auto_on_fill(hx, dark_ink=bd, light_ink=INK_ON_DARK),
            soft=mix_white(bp, k),
            on_soft=INK_PRIMARY,
            border=mix_white(bp, min(0.65, k + 0.20)),
        )
        for hx, k in zip(full_ramp_hexes, soft_ramp_keeps)
    ]

    semantics = {
        "pos": make_slot(sp["sem_pos"], soft_keep=0.14, border_keep=0.34, enforce_aa=True),
        "neg": make_slot(sp["sem_neg"], soft_keep=0.14, border_keep=0.34, enforce_aa=True),
        "neutral": ColorSlot(
            solid=NEUTRAL_SOLID, on_solid=INK_ON_DARK,
            soft="#EFF1F5", on_soft=INK_PRIMARY, border="#CFD6E0",
        ),
        "muted": ColorSlot(
            solid="#68717D", on_solid=INK_ON_DARK,
            soft="#F3F5F8", on_soft="#505862", border="#DCE0E7",
        ),
    }

    chart_restrained_series = [
        cat_slots[0],
        ColorSlot(solid="#5B6573", on_solid=INK_ON_DARK, soft="#EEF0F4", on_soft=INK_PRIMARY, border="#C9CED6"),
        ColorSlot(solid=bm_safe, on_solid=INK_ON_DARK, soft=mix_white(bp, 0.22), on_soft=INK_PRIMARY, border=mix_white(bp, 0.44)),
        ColorSlot(solid="#8E99A8", on_solid=INK_PRIMARY, soft="#F3F5F8", on_soft=INK_PRIMARY, border="#D5DBE4"),
    ]

    return {
        "brand_deep": bd,
        "brand_primary": bp,
        "brand_mid": bm_safe,
        "slots": cat_slots,
        "ordered_ramp": ordered_ramp,
        "full_ramp": full_ramp,
        "semantics": semantics,
        "chart_restrained_series": chart_restrained_series,
    }


# ══════════════════════════════════════════════════════════════════════
# 三、核心语义配色解析器
# ══════════════════════════════════════════════════════════════════════

VALID_TONES = {"restrained", "vibrant"}


def build_css_var_bundle(theme_key: str) -> Dict[str, Dict[str, str]]:
    """生成该校色在 vibrant 与 restrained 两档下的完整 CSS 变量映射（含 W1 27-Token 与三通道色槽）。"""
    base_toks = get_w1_base_tokens(theme_key)
    pack = get_school_slots(theme_key)
    slots = pack["slots"]
    ramp = pack["ordered_ramp"]
    sems = pack["semantics"]
    chart_rest = pack["chart_restrained_series"]
    bp = pack["brand_primary"]
    bd = pack["brand_deep"]
    bm = pack["brand_mid"]

    common: Dict[str, str] = {}
    for k, v in base_toks.items():
        common["--" + k.replace("_", "-")] = v
    # 图表专用同色明度阶（对齐 V2 统计图规范）
    common["--c-brand"] = bp
    common["--c-brand-72"] = mix_white(bp, 0.72)
    common["--c-brand-50"] = mix_white(bp, 0.50)
    common["--c-brand-34"] = mix_white(bp, 0.34)
    common["--c-brand-18"] = mix_white(bp, 0.18)
    common["--c-brand-08"] = mix_white(bp, 0.08)
    common["--c-slate-dark"] = "#5B6573"
    common["--c-slate-mid"] = "#8C95A2"
    common["--c-slate-light"] = "#AEB5BF"

    for idx, rs in enumerate(ramp):
        common[f"--ramp-solid-{idx}"] = rs.solid
        common[f"--ramp-soft-{idx}"] = rs.soft
        common[f"--ramp-border-{idx}"] = rs.border
    for sk, ss in sems.items():
        common[f"--sem-{sk}-solid"] = ss.solid
        common[f"--sem-{sk}-soft"] = ss.soft
        common[f"--sem-{sk}-border"] = ss.border

    vibrant = dict(common)
    for idx, sl in enumerate(slots):
        vibrant[f"--slot-{idx}-solid"] = sl.solid
        vibrant[f"--slot-{idx}-soft"] = sl.soft
        vibrant[f"--slot-{idx}-border"] = sl.border
        vibrant[f"--chart-series-{idx}"] = sl.solid
    vibrant["--chart-2"] = slots[1].solid
    vibrant["--chart-3"] = slots[2].solid
    vibrant["--chart-4"] = slots[3].solid
    vibrant["--diag-2"] = slots[1].solid
    vibrant["--diag-3"] = slots[2].solid
    vibrant["--diag-4"] = slots[3].solid
    vibrant["--diag-tint-1"] = slots[1].soft
    vibrant["--diag-tint-2"] = slots[2].soft
    vibrant["--diag-tint-3"] = slots[3].soft

    restrained = dict(common)
    s0 = slots[0]
    for idx in range(len(slots)):
        restrained[f"--slot-{idx}-solid"] = s0.solid
        restrained[f"--slot-{idx}-soft"] = s0.soft
        restrained[f"--slot-{idx}-border"] = s0.border
    for idx, cs in enumerate(chart_rest):
        restrained[f"--chart-series-{idx}"] = cs.solid
    restrained["--chart-2"] = chart_rest[1].solid
    restrained["--chart-3"] = chart_rest[2].solid
    restrained["--chart-4"] = chart_rest[3].solid
    restrained["--diag-2"] = bm
    restrained["--diag-3"] = mix_white(bp, 0.62)
    restrained["--diag-4"] = bd
    restrained["--diag-tint-1"] = mix_white(bp, 0.14)
    restrained["--diag-tint-2"] = mix_white(bp, 0.10)
    restrained["--diag-tint-3"] = mix_white(bp, 0.18)

    return {"vibrant": vibrant, "restrained": restrained}


def get_resolved_token_map(theme_key: str, tone: str = "vibrant", diagram_mono: bool = False) -> Dict[str, str]:
    """返回完整语义令牌 → 6 位 Hex 的静态映射（供 PPTX 与静态 SVG 后端消费）。"""
    bundle = build_css_var_bundle(theme_key)[tone]
    toks = dict(bundle)
    if diagram_mono:
        toks["--chart-2"] = bundle["--diag-2"]
        toks["--chart-3"] = bundle["--diag-3"]
        toks["--chart-4"] = bundle["--diag-4"]
        toks["--accent-primary"] = bundle["--diag-2"]
        toks["--accent-tint"] = bundle["--brand-tint"]
        toks["--accent-border"] = bundle["--brand-border"]
    return toks


# 语义短名 → CSS 变量名映射表（Vector IR 统一使用点分语义名，严禁模型裸写 Hex）
SEMANTIC_TOKEN_TO_CSS: Dict[str, str] = {
    "brand.deep": "--brand-deep",
    "brand.primary": "--brand-primary",
    "brand.mid": "--brand-mid",
    "brand.tint": "--brand-tint",
    "brand.border": "--brand-border",
    "accent.primary": "--accent-primary",
    "accent.tint": "--accent-tint",
    "accent.border": "--accent-border",
    "surface.page": "--surface-page",
    "surface.card": "--surface-card",
    "surface.subtle": "--surface-subtle",
    "border.subtle": "--border-subtle",
    "border.strong": "--border-strong",
    "ink.primary": "--ink-primary",
    "ink.body": "--ink-body",
    "ink.secondary": "--ink-secondary",
    "ink.muted": "--ink-muted",
    "ink.on_dark": "--ink-on-dark",
    "gold": "--gold",
    "gold.soft": "--gold-soft",
    # L1 槽位
    "slot.0.solid": "--slot-0-solid", "slot.0.soft": "--slot-0-soft", "slot.0.border": "--slot-0-border",
    "slot.1.solid": "--slot-1-solid", "slot.1.soft": "--slot-1-soft", "slot.1.border": "--slot-1-border",
    "slot.2.solid": "--slot-2-solid", "slot.2.soft": "--slot-2-soft", "slot.2.border": "--slot-2-border",
    "slot.3.solid": "--slot-3-solid", "slot.3.soft": "--slot-3-soft", "slot.3.border": "--slot-3-border",
    # 递进渐变
    "ramp.solid.0": "--ramp-solid-0", "ramp.solid.1": "--ramp-solid-1",
    "ramp.solid.2": "--ramp-solid-2", "ramp.solid.3": "--ramp-solid-3",
    "ramp.soft.0": "--ramp-soft-0", "ramp.soft.1": "--ramp-soft-1",
    "ramp.soft.2": "--ramp-soft-2", "ramp.soft.3": "--ramp-soft-3",
    "ramp.border.0": "--ramp-border-0", "ramp.border.1": "--ramp-border-1",
    "ramp.border.2": "--ramp-border-2", "ramp.border.3": "--ramp-border-3",
    # 语义正负中性
    "sem.pos.solid": "--sem-pos-solid", "sem.pos.soft": "--sem-pos-soft", "sem.pos.border": "--sem-pos-border",
    "sem.neg.solid": "--sem-neg-solid", "sem.neg.soft": "--sem-neg-soft", "sem.neg.border": "--sem-neg-border",
    "sem.neutral.solid": "--sem-neutral-solid", "sem.neutral.soft": "--sem-neutral-soft", "sem.neutral.border": "--sem-neutral-border",
    "sem.muted.solid": "--sem-muted-solid", "sem.muted.soft": "--sem-muted-soft", "sem.muted.border": "--sem-muted-border",
    "sem.pos": "--sem-pos", "sem.pos.tint": "--sem-pos-tint",
    "sem.neg": "--sem-neg", "sem.neg.tint": "--sem-neg-tint",
    # 统计图表通道
    "chart.0": "--chart-series-0", "chart.1": "--chart-series-1",
    "chart.2": "--chart-series-2", "chart.3": "--chart-series-3",
    "chart.series.0": "--chart-series-0", "chart.series.1": "--chart-series-1",
    "chart.series.2": "--chart-series-2", "chart.series.3": "--chart-series-3",
    "chart.5": "--chart-5", "chart.muted": "--chart-muted",
    "chart.brand.100": "--c-brand", "chart.brand.72": "--c-brand-72",
    "chart.brand.50": "--c-brand-50", "chart.brand.34": "--c-brand-34",
    "chart.brand.18": "--c-brand-18", "chart.brand.08": "--c-brand-08",
    # 结构图示通道
    "diag.0": "--brand-primary", "diag.1": "--diag-2", "diag.2": "--diag-3", "diag.3": "--diag-4",
    "diag.tint.0": "--brand-tint", "diag.tint.1": "--diag-tint-1",
    "diag.tint.2": "--diag-tint-2", "diag.tint.3": "--diag-tint-3",
    # 中性石板灰与浅灰阶（图表轴/网格/对照组专用）
    "slate.dark": "--c-slate-dark",
    "slate.mid": "--c-slate-mid",
    "slate.light": "--c-slate-light",
}

STATIC_NEUTRAL_COLORS: Dict[str, str] = {
    "white": "#FFFFFF",
    "black": "#111315",
    "gray.bar": "#C9CED6",
    "gray.ns": "#E2E5EB",
    "gray.grid": "#E5E8EE",
    "gray.bg": "#F1F2F4",
    "gray.line": "#AEB5BF",
    "gray.tick": "#68717D",
    "gray.axis": "#505862",
    "transparent": "none",
    "none": "none",
}

_VAR_RE = re.compile(r"^var\(\s*(--[a-zA-Z0-9_-]+)(?:\s*,\s*([^)]+))?\s*\)$")


def resolve_token_for_svg(color_spec: Optional[str], theme_key: str = "blue", tone: str = "vibrant", use_css_vars: bool = True, diagram_mono: bool = False) -> str:
    """将语义颜色令牌转换为 SVG 颜色属性（CSS 变量或静态 Hex）。"""
    if not color_spec or color_spec in ("none", "transparent"):
        return "none"
    s = color_spec.strip()
    if s in STATIC_NEUTRAL_COLORS:
        return STATIC_NEUTRAL_COLORS[s]
    if s in SEMANTIC_TOKEN_TO_CSS:
        css_var = SEMANTIC_TOKEN_TO_CSS[s]
        if use_css_vars:
            return f"var({css_var})"
        return get_resolved_token_map(theme_key, tone, diagram_mono).get(css_var, "#111315")
    m = _VAR_RE.match(s)
    if m:
        css_var = m.group(1)
        if use_css_vars:
            return s
        toks = get_resolved_token_map(theme_key, tone, diagram_mono)
        if css_var in toks:
            return toks[css_var]
        if m.group(2):
            return resolve_token_for_svg(m.group(2), theme_key, tone, use_css_vars=False, diagram_mono=diagram_mono)
        return "#111315"
    if s.startswith("--"):
        if use_css_vars:
            return f"var({s})"
        return get_resolved_token_map(theme_key, tone, diagram_mono).get(s, "#111315")
    if HEX_RE.match(s) or (len(s) == 4 and s.startswith("#")):
        return normalize_hex(s)
    return s


def resolve_token_for_pptx(color_spec: Optional[str], theme_key: str = "blue", tone: str = "vibrant", diagram_mono: bool = False) -> Optional[str]:
    """将语义颜色令牌解析为精确 6 位 Hex（`none` 返回 `None`），专供原生 PPTX 绘制。"""
    val = resolve_token_for_svg(color_spec, theme_key=theme_key, tone=tone, use_css_vars=False, diagram_mono=diagram_mono)
    if not val or val == "none":
        return None
    if val.startswith("rgba("):
        # 近似混白处理
        nums = [float(x) for x in re.findall(r"[0-9.]+", val)]
        if len(nums) >= 4:
            r, g, b, a = nums[0], nums[1], nums[2], nums[3]
            return rgb_to_hex(r * a + 255 * (1 - a), g * a + 255 * (1 - a), b * a + 255 * (1 - a))
    return normalize_hex(val)


# ══════════════════════════════════════════════════════════════════════
# 五、116 所高校主题色与外置公开资产索引查询
# ══════════════════════════════════════════════════════════════════════

@functools.lru_cache(maxsize=1)
def load_university_index() -> Dict[str, Any]:
    path = CONFIG_DIR / "university_assets_index.json"
    if not path.exists():
        return {"universities": []}
    return json.loads(path.read_text(encoding="utf-8"))


def lookup_university(query: str) -> Optional[Dict[str, Any]]:
    """按中英文校名查找 116 校标准色系、英文校名与参考 Hex。"""
    q = (query or "").strip()
    if not q:
        return None
    q_low = q.lower()
    data = load_university_index()
    unis = data.get("universities", [])
    # 1. 精确匹配中文校名或英文校名（大小写无关）
    for u in unis:
        name = (u.get("name") or "").strip()
        name_en = (u.get("name_en") or "").strip()
        if q == name or (name_en and q_low == name_en.lower()):
            return u
    return None
