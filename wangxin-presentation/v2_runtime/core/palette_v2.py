# -*- coding: utf-8 -*-
"""中国高校 PPT Skill v2 · 四色族色彩系统 v2（观感优先）语义配色引擎（`palette_v2.py`）。

核心设计原则（观感第一 · 校色锚定 700）：
  1. **唯一用户决策 = 高校主色**（blue / red / green / purple 四预设，或任意自定义 `#RRGGBB`）；
     色值由 `palette_oklch.py` 按 OKLCH 统一亮度尺生成，四预设与 `palette_v2.json` 逐色相等。
  2. **正文封顶 700**：校色原样作为 700，正文用色最深到 700（`brand.deep` 作为历史别名改指 700）；
     800 / 900（`shell_strong` / `shell_deep`）只用于封面与章节页等外壳。
  3. **白字规则**：OKLCH 亮度 `L <= 0.75`（对应四族 400 及更深）一律放白字，300 及更浅放灰 900；
     不再使用 WCAG 自动黑化/白字判断（`ensure_white_contrast` 已退出配色流程）。
  4. **单轨多系列出场策略（面积-色度分轨）**：
     - 点线轨无焦点：`categorical`（`brand.primary` → `series.2` → `series.3` → `series.4` → `brand.light`），第 6 类起并入 `series.muted`（灰 500）；
     - 面积轨无焦点：`brand.primary` → `brand.mid` → `brand.light` → `data.context.fill`（灰 300），5+ 起其余用 `data.context.fill`；
     - 有焦点：`hero`（默认 `brand.primary`，若校色已占主数据时 `focus_use_accent=True` 用 `accent.primary`），其余退居四族共用极轻冷灰；
     - 结构图解实色槽：`700 / 600 / 500 / 灰 700`（全部放白字，不再使用 deep）。
  5. **四族统一状态色与发散色**：正绿 `#277A55` / 负红 `#A62534` 不让位（靠 ▲▼ 区分），发散色统一蓝红九档。
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from v2_runtime.core import palette_oklch as PO

HEX_RE = PO.HEX_RE
_VAR_RE = re.compile(r"^var\(\s*(--[a-zA-Z0-9_-]+)(?:\s*,\s*([^)]+))?\s*\)$")

# ══════════════════════════════════════════════════════════════════════
# 一、基础色彩工具（白字规则改用 OKLCH L <= 0.75）
# ══════════════════════════════════════════════════════════════════════

INK_PRIMARY = "#161719"
INK_ON_DARK = "#FFFFFF"

DIVERGING = list(PO.DIVERGING)
PRESET_FAMILIES = PO.PRESET_FAMILIES
get_family = PO.get_family


def ripple_colors(theme_key: str) -> Tuple[str, ...]:
    """沿用 05 定稿的明度层次，将渐变与弦线一起转到目标学校的色相。"""
    _, ref_c, ref_h = PO.hex2oklch("#8B0012")
    _, c, h = PO.hex2oklch(get_family(theme_key)["ramp"]["700"])
    colors = []
    for sample in ("#AE0F28", "#910519", "#530416", "#FFC2C2", "#FD6271"):
        light, chroma, hue = PO.hex2oklch(sample)
        colors.append(PO.oklch2hex(light, chroma * min(1, c / ref_c), hue + h - ref_h))
    return tuple(colors)


def normalize_hex(h: str) -> str:
    return PO.normalize_hex(h)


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
    return rgb_to_hex(r1 * w + r2 * (1.0 - w), g1 * w + g2 * (1.0 - w), b1 * w + b2 * (1.0 - w))


def mix_white(hex_color: str, keep: float) -> str:
    return mix_colors(hex_color, "#FFFFFF", keep)


def mix_black(hex_color: str, keep: float) -> str:
    return mix_colors(hex_color, "#000000", keep)


def relative_luminance(hex_color: str) -> float:
    return PO.luminance(hex_color)


def contrast_ratio(hex_a: str, hex_b: str) -> float:
    return PO.contrast(hex_a, hex_b)


def ensure_white_contrast(hex_color: str, min_cr: float = 4.55) -> str:
    """历史兼容保留；v2 色彩系统已退出 WCAG 强行压暗流程，直接返回规范化原色。"""
    _ = min_cr
    return normalize_hex(hex_color)


def auto_on_fill(bg_hex: str, dark_ink: str = INK_PRIMARY, light_ink: str = INK_ON_DARK) -> str:
    """v2 白字规则：OKLCH 亮度 L <= 0.75（400 及更深）放白字，300 及更浅放灰 900。"""
    L, _, _ = PO.hex2oklch(normalize_hex(bg_hex))
    return light_ink if L <= PO.WHITE_TEXT_OKLCH_L else dark_ink


# ══════════════════════════════════════════════════════════════════════
# 二、四色族 v2 语义 Token 清册（含旧 26 键别名 + 新增语义）
# ══════════════════════════════════════════════════════════════════════

TOKEN_LAYERS: List[Dict[str, Any]] = [
    {
        "id": "L1",
        "title": "L1 表面与线框",
        "subtitle": "6 色 · 四族共用极轻冷灰",
        "keys": [
            ("surface_page", "纯白画布底"),
            ("surface_card", "轻灰功能卡（灰50）"),
            ("surface_subtle", "微底纹/斑马纹（灰100）"),
            ("border_subtle", "弱细线（灰200）"),
            ("border_default", "卡片描边（灰300）"),
            ("border_strong", "坐标轴线（灰500）"),
        ],
    },
    {
        "id": "L2",
        "title": "L2 中性墨阶（极轻冷灰）",
        "subtitle": "5 色 · 全部正文",
        "keys": [
            ("ink_primary", "主标题墨（灰900）"),
            ("ink_body", "正文主体（灰800）"),
            ("ink_secondary", "次级/图注（灰700）"),
            ("ink_muted", "弱辅助字（灰600）"),
            ("ink_on_dark", "深底反白"),
        ],
    },
    {
        "id": "L3",
        "title": "L3 品牌主色阶",
        "subtitle": "7 色 · 正文封顶 700",
        "keys": [
            ("brand_deep", "别名（正文改指 700）"),
            ("brand_primary", "校色锚点（700）"),
            ("brand_mid", "中明度校色（600）"),
            ("brand_light", "浅校色（400·起白字）"),
            ("brand_border", "浅底描边（300）"),
            ("brand_tint", "浅高亮底（100）"),
            ("brand_wash", "极浅底纹（50）"),
        ],
    },
    {
        "id": "L4",
        "title": "L4 焦点辅色",
        "subtitle": "4 色 · ≤ 5%（图字分离）",
        "keys": [
            ("accent_primary", "焦点图形（亮色）"),
            ("accent_ink", "焦点文字（深色）"),
            ("accent_tint", "焦点浅底"),
            ("accent_border", "焦点描边"),
        ],
    },
    {
        "id": "L5",
        "title": "L5 数据系列与对照退灰",
        "subtitle": "5 色 · 降饱和多类与灰阶",
        "keys": [
            ("series_2", "分类第 2 色"),
            ("series_3", "分类第 3 色"),
            ("series_4", "分类第 4 色"),
            ("series_muted", "对照线/第6+类（灰500）"),
            ("data_context_fill", "对照面积（灰300）"),
        ],
    },
    {
        "id": "L6",
        "title": "L6 正负状态色",
        "subtitle": "6 色 · 四族统一（配 ▲▼）",
        "keys": [
            ("positive", "正向松绿 #277A55"),
            ("positive_tint", "正向浅底"),
            ("positive_border", "正向描边"),
            ("negative", "负向正红 #A62534"),
            ("negative_tint", "负向浅底"),
            ("negative_border", "负向描边"),
        ],
    },
    {
        "id": "L7",
        "title": "L7 外壳专用色",
        "subtitle": "6 色 · 封面/章节/折光",
        "keys": [
            ("shell_strong", "封面暗端/章节（800）"),
            ("shell_deep", "最深底（900）"),
            ("shell_mid", "封面渐变过渡"),
            ("shell_peak", "顶栏 78% 折光峰值"),
            ("shell_gold", "深底族金"),
            ("shell_gold_soft", "深底弱金"),
        ],
    },
]

TOKEN_KEYS_26: Tuple[str, ...] = (
    "surface_page", "surface_card", "surface_subtle", "border_subtle", "border_strong",
    "ink_primary", "ink_body", "ink_secondary", "ink_muted", "ink_on_dark",
    "brand_deep", "brand_primary", "brand_mid", "brand_light", "brand_tint", "brand_border",
    "accent_primary", "accent_tint", "accent_border",
    "series_2", "series_3", "series_muted",
    "positive", "positive_tint", "negative", "negative_tint",
)

TOKEN_KEYS_V2: Tuple[str, ...] = tuple(
    k for layer in TOKEN_LAYERS for k, _ in layer["keys"]
)


def _family_to_palette_dict(fam: dict) -> Dict[str, str]:
    r, n, s = fam["ramp"], fam["neutral"], fam["semantic"]
    cats = fam["categorical"]
    return {
        # L1
        "surface_page": s["surface_page"],
        "surface_card": s["surface_card"],
        "surface_subtle": s["surface_sunken"],
        "border_subtle": s["line_subtle"],
        "border_default": s["line_default"],
        "border_strong": s["line_axis"],
        # L2
        "ink_primary": s["ink_title"],
        "ink_body": s["ink_body"],
        "ink_secondary": s["ink_secondary"],
        "ink_muted": s["ink_muted"],
        "ink_on_dark": s["ink_on_brand"],
        # L3（brand_deep 在正文侧改指 700）
        "brand_deep": r["700"],
        "brand_primary": s["brand"],
        "brand_mid": s["brand_mid"],
        "brand_light": s["brand_soft"],
        "brand_border": s["brand_line"],
        "brand_tint": s["brand_tint"],
        "brand_wash": s["brand_wash"],
        # L4
        "accent_primary": s["accent"],
        "accent_ink": s["accent_ink"],
        "accent_tint": s["accent_tint"],
        "accent_border": s["accent_border"],
        # L5
        "series_2": cats[1],
        "series_3": cats[2],
        "series_4": cats[3],
        "series_muted": s["data_context_line"],
        "data_context_fill": s["data_context_fill"],
        # L6
        "positive": s["positive"],
        "positive_tint": s["positive_tint"],
        "positive_border": s["positive_border"],
        "negative": s["negative"],
        "negative_tint": s["negative_tint"],
        "negative_border": s["negative_border"],
        # L7
        "shell_strong": s["shell_strong"],
        "shell_deep": s["shell_deep"],
        "shell_mid": s["shell_mid"],
        "shell_peak": s["shell_peak"],
        "shell_gold": s["shell_gold"],
        "shell_gold_soft": s["shell_gold_soft"],
    }


W1_PALETTES_26: Dict[str, Dict[str, str]] = {
    k: _family_to_palette_dict(PRESET_FAMILIES[k])
    for k in ("blue", "red", "green", "purple")
}


def get_palette_v2(theme_key: str = "blue") -> Dict[str, str]:
    """返回指定校色（blue / red / green / purple 或自定义 #RRGGBB）的完整 v2 语义色字典。"""
    return _family_to_palette_dict(get_family(theme_key))


def get_palette_26(theme_key: str = "blue") -> Dict[str, str]:
    """兼容入口：返回包含旧 26 键别名及全部 v2 新增语义键的完整色字典。"""
    return get_palette_v2(theme_key)


# ══════════════════════════════════════════════════════════════════════
# 三、单轨多系列出场策略（面积-色度分轨；校色锚定 700）
# ══════════════════════════════════════════════════════════════════════

# 小面积点/线轨：校色 + 3 个降饱和色 + 浅校色（400）；第 6 类起并入 series.muted
DISTINCT_SERIES_TOKENS: Tuple[str, ...] = (
    "brand.primary",
    "series.2",
    "series.3",
    "series.4",
    "brand.light",
)
# 大面积填充轨：700 / 600 / 400 / 灰 300
AREA_SERIES_TOKENS: Tuple[str, ...] = (
    "brand.primary",
    "brand.mid",
    "brand.light",
    "data.context.fill",
)
# 结构图解实色块四槽：700 / 600 / 500 / 灰 700（全员放白字，不再使用 deep）
DIAGRAM_SOLID_SLOTS: Tuple[str, ...] = (
    "brand.primary",
    "brand.mid",
    "ramp.2",
    "slate.dark",
)
MAX_DISTINCT_SERIES = len(DISTINCT_SERIES_TOKENS)
MAX_AREA_SERIES = len(AREA_SERIES_TOKENS)


def get_diagram_slot_tokens(count: int, *, end_with_brand: bool = False) -> List[str]:
    """为结构图解实色块分配 700 / 600 / 500 / 灰 700 四槽（全员白字，不再使用 deep）。"""
    n = max(0, int(count))
    if n == 0:
        return []
    if n == 1:
        return ["brand.primary"]
    if end_with_brand:
        if n == 2:
            return ["ramp.2", "brand.primary"]
        if n == 3:
            return ["slate.dark", "ramp.2", "brand.primary"]
        if n == 4:
            return ["slate.dark", "ramp.2", "brand.mid", "brand.primary"]
        seq = ["slate.dark", "ramp.2", "brand.mid"]
        return [seq[i % len(seq)] for i in range(n - 1)] + ["brand.primary"]
    if n == 2:
        return ["brand.primary", "brand.mid"]
    if n == 3:
        return ["brand.primary", "brand.mid", "ramp.2"]
    if n == 4:
        return list(DIAGRAM_SOLID_SLOTS)
    return [DIAGRAM_SOLID_SLOTS[i % len(DIAGRAM_SOLID_SLOTS)] for i in range(n)]


def get_series_tokens(
    count: int,
    focus_index: Optional[int] = None,
    *,
    mark_kind: str = "point_line",
    focus_use_accent: bool = False,
) -> List[str]:
    """为多系列图表分配语义令牌（面积轨 vs 点线轨）：

    - `mark_kind="area"`：
      - 无焦点：`brand.primary / brand.mid / brand.light / data.context.fill`（2 组取 `primary + light`）；
      - 有焦点：主角 `brand.primary`（或 `accent.primary`），其余退 `data.context.fill`（3 组可配 `series.muted`）。
    - `mark_kind="point_line"`：
      - 无焦点：1–5 组取 `categorical` 顺序（第 6 类起并入 `series.muted`）；
      - 有焦点：主角 `brand.primary`（或 `accent.primary`），其余退 `series.muted` / `ink.secondary` / `ink.muted`。
    """
    if mark_kind not in ("point_line", "area"):
        raise ValueError(f"Invalid mark_kind: {mark_kind!r} (expected 'point_line' or 'area')")

    n = max(0, int(count))
    if n == 0:
        return []
    hero = "accent.primary" if focus_use_accent else "brand.primary"
    if n == 1:
        return [hero if focus_index is not None and int(focus_index) == 0 else "brand.primary"]

    if mark_kind == "area":
        if focus_index is not None and 0 <= int(focus_index) < n:
            hi = int(focus_index)
            n_rest = n - 1
            if n_rest == 1:
                rest_seq = ["data.context.fill"]
            elif n_rest == 2:
                rest_seq = ["data.context.fill", "series.muted"]
            else:
                rest_seq = ["data.context.fill"] * n_rest
            out = [""] * n
            out[hi] = hero
            cursor = 0
            for i in range(n):
                if i == hi:
                    continue
                out[i] = rest_seq[cursor]
                cursor += 1
            return out

        if n == 2:
            return ["brand.primary", "brand.light"]
        if n == 3:
            return ["brand.primary", "brand.mid", "brand.light"]
        if n == 4:
            return list(AREA_SERIES_TOKENS)
        return ["brand.primary", "brand.mid", "brand.light"] + ["data.context.fill"] * (n - 3)

    if focus_index is not None and 0 <= int(focus_index) < n:
        hi = int(focus_index)
        n_rest = n - 1
        if n_rest == 1:
            rest_seq = ["series.muted"]
        elif n_rest == 2:
            rest_seq = ["series.muted", "ink.secondary"]
        elif n_rest == 3:
            rest_seq = ["series.muted", "ink.muted", "ink.secondary"]
        else:
            rest_seq = ["series.muted"] * n_rest
        out = [""] * n
        out[hi] = hero
        cursor = 0
        for i in range(n):
            if i == hi:
                continue
            out[i] = rest_seq[cursor]
            cursor += 1
        return out

    if n <= MAX_DISTINCT_SERIES:
        return list(DISTINCT_SERIES_TOKENS[:n])
    return list(DISTINCT_SERIES_TOKENS) + ["series.muted"] * (n - MAX_DISTINCT_SERIES)


# ══════════════════════════════════════════════════════════════════════
# 四、CSS 变量生成（含五色标折光与全外壳覆盖）
# ══════════════════════════════════════════════════════════════════════

_LEGACY_PREFIXES = ("--slot-", "--diag-", "--chart-", "--sem-", "--c-brand-", "--c-slate-", "--c-brand")


def _rgba(hex_color: str, alpha: float) -> str:
    r, g, b = hex_to_rgb(hex_color)
    return f"rgba({r},{g},{b},{alpha:.3f})"


def build_v2_css_vars(theme_key: str = "blue") -> Dict[str, str]:
    """构建四色族 v2 CSS 变量映射（显式覆盖 v1 外壳变量与 --grad-07）。"""
    fam = get_family(theme_key)
    r, n, s = fam["ramp"], fam["neutral"], fam["semantic"]
    p = _family_to_palette_dict(fam)

    out: Dict[str, str] = {}

    # 1. 从 v1 外壳渲染器获取布局/辅助基础变量，剔除遗留多轨前缀
    try:
        from v2_runtime.shell import shell_html as SR
        v1_key = fam["key"] if fam["key"] in ("blue", "red", "green", "purple") else "blue"
        shell_vars = SR.build_theme_css_vars(v1_key, "vibrant")
        for k, v in shell_vars.items():
            if any(k == pfx or k.startswith(pfx) for pfx in _LEGACY_PREFIXES):
                continue
            out[k] = v
    except Exception:
        pass

    # 2. 注入全部 v2 语义 CSS 变量
    for key, val in p.items():
        out["--" + key.replace("_", "-")] = val

    # 3. 补充新语义别名、发散色、ramp 与非焦点淡化变量
    out["--surface-sunken"] = s["surface_sunken"]
    out["--data-context-line"] = s["data_context_line"]
    out["--brand-dim"] = s["brand_dim"]
    out["--brand-light-dim"] = s["brand_soft_dim"]
    out["--muted-dim"] = s["muted_dim"]
    out["--c-brand-deep"] = r["700"]

    div_names = ("n4", "n3", "n2", "n1", "zero", "p1", "p2", "p3", "p4")
    for dn, dhx in zip(div_names, fam["diverging"]):
        out[f"--div-{dn}"] = dhx

    for idx, step in enumerate(("700", "600", "500")):
        out[f"--ramp-{idx}"] = r[step]
    out["--ramp-3"] = n["700"]
    for idx, step in enumerate(("50", "100", "200", "300")):
        out[f"--ramp-soft-{idx}"] = r[step]
    for idx, step in enumerate(("200", "300", "400", "500")):
        out[f"--ramp-border-{idx}"] = r[step]

    # 4. 显式覆盖所有外壳变量（对齐 build_shell_preview.new_pack）
    edge = s["shell_strong"]   # 800
    mid_step = s["shell_mid"]
    peak = s["shell_peak"]
    gold = s["shell_gold"]
    gold_soft = s["shell_gold_soft"]

    out["--cov-primary"] = r["700"]
    out["--cov-deep"] = edge
    out["--cov-mid"] = mid_step
    out["--cov-bright"] = peak
    out["--s3-cov-bright"] = r["600"]
    out["--cov-gold"] = gold
    out["--cover-gold"] = gold
    out["--gold"] = gold
    out["--cover-gold-soft"] = gold_soft
    out["--gold-soft"] = gold_soft
    out["--cov-ink-dark"] = n["900"]
    out["--cov-ink-mid"] = n["700"]
    out["--cov-ink-muted"] = n["600"]

    out["--grad-07"] = (
        f"linear-gradient(90deg, {r['700']} 0%, {r['700']} 46%, "
        f"{r['600']} 66%, {peak} 78%, {r['700']} 100%)"
    )
    out["--s1-tint-0"] = _rgba(edge, 0.95)
    out["--s1-tint-1"] = _rgba(mid_step, 0.84)
    out["--s1-tint-2"] = _rgba(r["600"], 0.48)
    out["--s1-tint-3"] = _rgba(edge, 0.86)
    out["--band-veil-0"] = _rgba(mid_step, 0.72)
    out["--band-veil-1"] = _rgba(edge, 0.94)
    out["--b1-tint-0"] = _rgba(edge, 0.90)
    out["--b1-tint-1"] = _rgba(mid_step, 0.80)
    out["--b1-tint-2"] = _rgba(edge, 0.94)

    return out


def build_v2_theme_style_block(style: Dict[str, Any], scope: str = ":root") -> str:
    """生成可直接插入 `<style>` 的 v2 主题 CSS 变量声明块。"""
    theme_key = str((style or {}).get("school_color") or "blue")
    vars_map = build_v2_css_vars(theme_key)
    lines = [f"  {k}: {v};" for k, v in vars_map.items()]
    return f"{scope} {{\n" + "\n".join(lines) + "\n}"


# ══════════════════════════════════════════════════════════════════════
# 五、VectorCanvas 语义令牌解析（双端同源：SVG 用 CSS 变量 / PPTX 用精确 Hex）
# ══════════════════════════════════════════════════════════════════════

STATIC_NEUTRAL_COLORS: Dict[str, str] = {
    "none": "none",
    "transparent": "none",
    "white": "#FFFFFF",
}

TOKEN_TO_CSS_VAR: Dict[str, str] = {
    # L1 表面与线框
    "surface.page": "--surface-page",
    "surface.card": "--surface-card",
    "surface.subtle": "--surface-subtle",
    "surface.sunken": "--surface-sunken",
    "gray.bg": "--surface-card",
    "border.subtle": "--border-subtle",
    "border.default": "--border-default",
    "border.strong": "--border-strong",
    "gray.grid": "--surface-subtle",
    "gray.axis": "--series-muted",
    "gray.line": "--border-strong",
    # L2 四族共用极轻冷灰墨阶
    "black": "--ink-primary",
    "ink.primary": "--ink-primary",
    "ink.body": "--ink-body",
    "ink.secondary": "--ink-secondary",
    "ink.muted": "--ink-muted",
    "ink.on_dark": "--ink-on-dark",
    "gray.tick": "--ink-muted",
    "slate.dark": "--ink-secondary",
    "slate.mid": "--ink-muted",
    "slate.light": "--series-muted",
    # L3 品牌主色阶（brand.deep 别名指 700）
    "brand.deep": "--brand-deep",
    "brand.primary": "--brand-primary",
    "brand.mid": "--brand-mid",
    "brand.light": "--brand-light",
    "brand.tint": "--brand-tint",
    "brand.wash": "--brand-wash",
    "brand.border": "--brand-border",
    "brand.dim": "--brand-dim",
    "brand.light.dim": "--brand-light-dim",
    "muted.dim": "--muted-dim",
    # L4 焦点辅色
    "accent.primary": "--accent-primary",
    "accent.ink": "--accent-ink",
    "accent.tint": "--accent-tint",
    "accent.border": "--accent-border",
    # L5 数据系列与对照退灰
    "series.2": "--series-2",
    "series.3": "--series-3",
    "series.4": "--series-4",
    "series.muted": "--series-muted",
    "data.context.fill": "--data-context-fill",
    "data_context_fill": "--data-context-fill",
    "data.context.line": "--data-context-line",
    "data_context_line": "--data-context-line",
    "gray.bar": "--data-context-fill",
    "gray.ns": "--data-context-fill",
    # L6 正负状态色
    "positive": "--positive",
    "positive.tint": "--positive-tint",
    "positive.border": "--positive-border",
    "negative": "--negative",
    "negative.tint": "--negative-tint",
    "negative.border": "--negative-border",
    # L7 外壳专用
    "shell.strong": "--shell-strong",
    "shell.deep": "--shell-deep",
    "shell.mid": "--shell-mid",
    "shell.peak": "--shell-peak",
    "shell.gold": "--shell-gold",
    "shell.gold.soft": "--shell-gold-soft",
    # 发散色九档
    "div.n4": "--div-n4",
    "div.n3": "--div-n3",
    "div.n2": "--div-n2",
    "div.n1": "--div-n1",
    "div.zero": "--div-zero",
    "div.p1": "--div-p1",
    "div.p2": "--div-p2",
    "div.p3": "--div-p3",
    "div.p4": "--div-p4",
    # 有序阶梯与结构实色槽
    "ramp.0": "--ramp-0",
    "ramp.1": "--ramp-1",
    "ramp.2": "--ramp-2",
    "ramp.3": "--ramp-3",
    "ramp.soft.0": "--ramp-soft-0",
    "ramp.soft.1": "--ramp-soft-1",
    "ramp.soft.2": "--ramp-soft-2",
    "ramp.soft.3": "--ramp-soft-3",
    "ramp.border.0": "--ramp-border-0",
    "ramp.border.1": "--ramp-border-1",
    "ramp.border.2": "--ramp-border-2",
    "ramp.border.3": "--ramp-border-3",
}


def resolve_token_for_svg_v2(
    color_spec: Optional[str],
    theme_key: str = "blue",
    use_css_vars: bool = True,
) -> str:
    """将 v2 语义颜色令牌解析为 SVG 颜色值（`var(--...)` 或静态 6 位 Hex）。"""
    if not color_spec or color_spec in ("none", "transparent"):
        return "none"
    s = str(color_spec).strip()
    if s in STATIC_NEUTRAL_COLORS:
        return STATIC_NEUTRAL_COLORS[s]
    if s in TOKEN_TO_CSS_VAR:
        css_var = TOKEN_TO_CSS_VAR[s]
        if use_css_vars:
            return f"var({css_var})"
        return build_v2_css_vars(theme_key).get(css_var, INK_PRIMARY)
    m = _VAR_RE.match(s)
    if m:
        css_var = m.group(1)
        if use_css_vars:
            return s
        vmap = build_v2_css_vars(theme_key)
        if css_var in vmap:
            return vmap[css_var]
        if m.group(2):
            return resolve_token_for_svg_v2(m.group(2), theme_key=theme_key, use_css_vars=False)
        return INK_PRIMARY
    if s.startswith("--"):
        if use_css_vars:
            return f"var({s})"
        return build_v2_css_vars(theme_key).get(s, INK_PRIMARY)
    if HEX_RE.match(s) or (len(s) == 4 and s.startswith("#")):
        return normalize_hex(s)
    return s


def resolve_token_hex_v2(color_spec: Optional[str], theme_key: str = "blue") -> Optional[str]:
    """将 v2 语义颜色令牌解析为精确 6 位 Hex（`none` 返回 `None`），供 PPTX 编译器使用。"""
    val = resolve_token_for_svg_v2(color_spec, theme_key=theme_key, use_css_vars=False)
    if not val or val == "none":
        return None
    if val.startswith("rgba("):
        nums = [float(x) for x in re.findall(r"[0-9.]+", val)]
        if len(nums) >= 4:
            r, g, b, a = nums[0], nums[1], nums[2], nums[3]
            return rgb_to_hex(r * a + 255.0 * (1.0 - a), g * a + 255.0 * (1.0 - a), b * a + 255.0 * (1.0 - a))
    return normalize_hex(val)


def export_overview_palette_payload() -> Dict[str, Any]:
    """供总览看板 `SKILL系统总览_v2.html` 展示四色族色彩系统 v2 与 0 AI 实时切换校色。"""
    themes: Dict[str, Any] = {}
    for key in ("blue", "red", "green", "purple"):
        fam = get_family(key)
        themes[key] = {
            "tokens": get_palette_v2(key),
            "css": build_v2_css_vars(key),
            "ramp": fam["ramp"],
            "neutral": fam["neutral"],
            "semantic": fam["semantic"],
            "categorical": fam["categorical"],
            "categorical_names": fam["categorical_names"],
            "sequential": fam["sequential"],
            "diverging": fam["diverging"],
            "shell_gold": fam["semantic"]["shell_gold"],
            "accent_name": fam["accent_name"],
            "gold_name": fam["gold_name"],
        }

    def _tok_under(tokens: List[str]) -> List[str]:
        return [t.replace(".", "_") for t in tokens]

    return {
        "layers": TOKEN_LAYERS,
        "token_keys": list(TOKEN_KEYS_V2),
        "series_rule": {
            "1": _tok_under(get_series_tokens(1)),
            "2": _tok_under(get_series_tokens(2)),
            "3": _tok_under(get_series_tokens(3)),
            "4": _tok_under(get_series_tokens(4)),
            "5": _tok_under(get_series_tokens(5)),
            "6+": _tok_under(get_series_tokens(6)),
            "focus": ["brand_primary", "series_muted", "ink_secondary"],
        },
        "area_rule": {
            "1": _tok_under(get_series_tokens(1, mark_kind="area")),
            "2": _tok_under(get_series_tokens(2, mark_kind="area")),
            "3": _tok_under(get_series_tokens(3, mark_kind="area")),
            "4": _tok_under(get_series_tokens(4, mark_kind="area")),
            "5+": _tok_under(get_series_tokens(5, mark_kind="area")),
            "focus": ["brand_primary", "data_context_fill", "series_muted"],
        },
        "diagram_rule": {
            "2": _tok_under(get_diagram_slot_tokens(2)),
            "3": _tok_under(get_diagram_slot_tokens(3)),
            "4": _tok_under(get_diagram_slot_tokens(4)),
        },
        "themes": themes,
    }
