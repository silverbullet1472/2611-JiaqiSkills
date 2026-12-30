# -*- coding: utf-8 -*-
"""外壳字阶、正文可读性与结构约束。"""
from __future__ import annotations

from typing import Dict, Tuple

SHELL_FONT_SIZES: Dict[str, float] = {
    "footer": 9.0,
    "nav": 10.0,
    "slide_title": 24.0,
    "cover_title": 32.0,
}

# 硬底线与 Edge 探测容差
CANVAS_MIN_FONT_PT: float = 11.0
CHART_MIN_FONT_PT: float = 10.0
FOOTER_FONT_PT: float = 9.0
EDGE_FONT_TOL_PT: float = 0.15

# 结构规则常量（供门禁与文档一致性测试共用）
SECTION_COUNT_RANGE: Tuple[int, int] = (3, 6)
SLIDE_TITLE_MAX_CHARS: int = 20
SLIDE_WORDS_SOFT_MAX: int = 300
