# -*- coding: utf-8 -*-
"""v2 档位 2 · 通用 DOM + 受限 SVG 原生混合 PPTX 编译器公开入口。"""
from __future__ import annotations

from v2_runtime.render_pptx.group_utils import wrap_shapes_in_group
from v2_runtime.render_pptx.hybrid_compiler import export_v2_native_pptx
from v2_runtime.render_pptx.svg_to_vector import (
    render_svg_entry_to_slide,
    svg_entry_to_vector_canvas,
)

__all__ = [
    "export_v2_native_pptx",
    "wrap_shapes_in_group",
    "svg_entry_to_vector_canvas",
    "render_svg_entry_to_slide",
]
