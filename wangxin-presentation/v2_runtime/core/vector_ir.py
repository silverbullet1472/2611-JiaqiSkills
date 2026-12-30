# -*- coding: utf-8 -*-
"""将固定外壳与正文 SVG 的几何图元转换为 PowerPoint 原生形状和文本框。"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from pptx.enum.shapes import MSO_SHAPE

from v2_runtime.core import color_engine as CE
from v2_runtime.core import layout_engine as LE
from v2_runtime.render_pptx import pptx_utils as PU


@dataclass
class VectorCanvas:
    """坐标原点在左上角的声明式矢量画布（逻辑单位为 pt）。"""
    width: float = 876.0
    height: float = 326.0
    primitives: List[Dict[str, Any]] = field(default_factory=list)

    def rect(
        self,
        x: float, y: float, w: float, h: float,
        *,
        fill: str = "none",
        stroke: str = "none",
        stroke_width: float = 0.75,
        rx: float = 0.0,
        opacity: float = 1.0,
        dash: Optional[str] = None,
    ) -> "VectorCanvas":
        self.primitives.append({
            "op": "rect",
            "x": float(x), "y": float(y), "w": float(w), "h": float(h),
            "fill": fill, "stroke": stroke, "stroke_width": float(stroke_width),
            "rx": float(rx), "opacity": float(opacity), "dash": dash,
        })
        return self

    def circle(
        self,
        cx: float, cy: float, r: float,
        *,
        fill: str = "none",
        stroke: str = "none",
        stroke_width: float = 0.75,
        opacity: float = 1.0,
        dash: Optional[str] = None,
    ) -> "VectorCanvas":
        self.primitives.append({
            "op": "circle",
            "cx": float(cx), "cy": float(cy), "r": float(r),
            "fill": fill, "stroke": stroke, "stroke_width": float(stroke_width),
            "opacity": float(opacity), "dash": dash,
        })
        return self

    def ellipse(
        self,
        cx: float, cy: float, rx: float, ry: float,
        *,
        fill: str = "none",
        stroke: str = "none",
        stroke_width: float = 0.75,
        opacity: float = 1.0,
        dash: Optional[str] = None,
    ) -> "VectorCanvas":
        self.primitives.append({
            "op": "ellipse",
            "cx": float(cx), "cy": float(cy), "rx": float(rx), "ry": float(ry),
            "fill": fill, "stroke": stroke, "stroke_width": float(stroke_width),
            "opacity": float(opacity), "dash": dash,
        })
        return self

    def line(
        self,
        x1: float, y1: float, x2: float, y2: float,
        *,
        stroke: str = "border.subtle",
        stroke_width: float = 1.0,
        dash: Optional[str] = None,
        opacity: float = 1.0,
        arrow_start: bool = False,
        arrow_end: bool = False,
    ) -> "VectorCanvas":
        self.primitives.append({
            "op": "line",
            "x1": float(x1), "y1": float(y1), "x2": float(x2), "y2": float(y2),
            "stroke": stroke, "stroke_width": float(stroke_width),
            "dash": dash, "opacity": float(opacity),
            "arrow_start": bool(arrow_start), "arrow_end": bool(arrow_end),
        })
        return self

    def polyline(
        self,
        points: Sequence[Tuple[float, float]],
        *,
        stroke: str = "brand.primary",
        stroke_width: float = 1.5,
        fill: str = "none",
        dash: Optional[str] = None,
        opacity: float = 1.0,
        arrow_end: bool = False,
        linecap: str = "round",
        linejoin: str = "round",
    ) -> "VectorCanvas":
        pts = [(float(px), float(py)) for px, py in points]
        if len(pts) < 2:
            return self
        self.primitives.append({
            "op": "polyline",
            "points": pts,
            "stroke": stroke, "stroke_width": float(stroke_width),
            "fill": fill, "dash": dash, "opacity": float(opacity),
            "arrow_end": bool(arrow_end), "linecap": linecap, "linejoin": linejoin,
        })
        return self

    def polygon(
        self,
        points: Sequence[Tuple[float, float]],
        *,
        fill: str = "brand.primary",
        stroke: str = "none",
        stroke_width: float = 0.0,
        opacity: float = 1.0,
    ) -> "VectorCanvas":
        pts = [(float(px), float(py)) for px, py in points]
        if len(pts) < 3:
            return self
        self.primitives.append({
            "op": "polygon",
            "points": pts,
            "fill": fill, "stroke": stroke,
            "stroke_width": float(stroke_width), "opacity": float(opacity),
        })
        return self

    def path(
        self,
        d: str,
        *,
        fill: str = "none",
        stroke: str = "none",
        stroke_width: float = 1.0,
        opacity: float = 1.0,
        dash: Optional[str] = None,
        linecap: str = "round",
        linejoin: str = "round",
    ) -> "VectorCanvas":
        self.primitives.append({
            "op": "path",
            "d": str(d),
            "fill": fill, "stroke": stroke, "stroke_width": float(stroke_width),
            "opacity": float(opacity), "dash": dash,
            "linecap": linecap, "linejoin": linejoin,
        })
        return self

    def text(
        self,
        x: float, y: float, content: str,
        *,
        font_size: float = 11.0,
        weight: int = 400,
        color: str = "ink.body",
        family: str = "sans",
        align: str = "left",
        valign: str = "baseline",
        max_width: Optional[float] = None,
        line_height: float = 1.38,
        rotate: float = 0.0,
        opacity: float = 1.0,
    ) -> "VectorCanvas":
        self.primitives.append({
            "op": "text",
            "x": float(x), "y": float(y), "content": str(content if content is not None else ""),
            "font_size": float(font_size), "weight": int(weight),
            "color": color, "family": family, "align": align, "valign": valign,
            "max_width": float(max_width) if max_width is not None else None,
            "line_height": float(line_height), "rotate": float(rotate), "opacity": float(opacity),
        })
        return self


class PptxBackend:
    """将 VectorCanvas 100% 编译为原生可编辑 PowerPoint 形状与文本框。"""

    def __init__(
        self,
        theme_key: str = "blue",
        tone: str = "vibrant",
    ):
        self.theme_key = theme_key
        self.tone = tone

    def render_to_slide(
        self,
        slide,
        canvas: VectorCanvas,
        box_x: float,
        box_y: float,
        box_w: float,
        box_h: float,
    ) -> None:
        """在指定幻灯片目标矩形内等比缩放渲染 VectorCanvas（匹配 SVG preserveAspectRatio='xMidYMid meet'）。"""
        avail_h = max(1.0, box_h)
        cw = max(1.0, float(canvas.width))
        ch = max(1.0, float(canvas.height))
        scale = min(box_w / cw, avail_h / ch)
        off_x = box_x + (box_w - cw * scale) / 2.0
        off_y = box_y + (avail_h - ch * scale) / 2.0

        def mx(vx: float) -> float:
            return off_x + vx * scale

        def my(vy: float) -> float:
            return off_y + vy * scale

        def ms(v: float) -> float:
            return v * scale

        def col(tok: Optional[str]) -> Optional[str]:
            return CE.resolve_token_for_pptx(tok, self.theme_key, self.tone)

        for prim in canvas.primitives:
            op = prim["op"]
            if op == "rect":
                rw, rh = ms(prim["w"]), ms(prim["h"])
                if rw < 0.2 or rh < 0.2:
                    continue
                rx = ms(prim["rx"])
                st = MSO_SHAPE.ROUNDED_RECTANGLE if rx > 0.3 else MSO_SHAPE.RECTANGLE
                shp = slide.shapes.add_shape(st, PU.emu(mx(prim["x"])), PU.emu(my(prim["y"])), PU.emu(rw), PU.emu(rh))
                if rx > 0.3:
                    PU.set_rounded_rect_radius(shp, rx, rw, rh)
                PU.set_shape_fill(shp, col(prim["fill"]), alpha=prim["opacity"])
                PU.set_shape_line(shp, col(prim["stroke"]), width_pt=max(0.25, ms(prim["stroke_width"])) if col(prim["stroke"]) and prim["stroke_width"] > 0 else 0, dash=prim.get("dash"), alpha=prim["opacity"])
                PU.disable_shape_shadow(shp)

            elif op == "circle":
                r = ms(prim["r"])
                if r < 0.2:
                    continue
                shp = slide.shapes.add_shape(MSO_SHAPE.OVAL, PU.emu(mx(prim["cx"]) - r), PU.emu(my(prim["cy"]) - r), PU.emu(2 * r), PU.emu(2 * r))
                PU.set_shape_fill(shp, col(prim["fill"]), alpha=prim["opacity"])
                PU.set_shape_line(shp, col(prim["stroke"]), width_pt=max(0.25, ms(prim["stroke_width"])) if col(prim["stroke"]) and prim["stroke_width"] > 0 else 0, dash=prim.get("dash"), alpha=prim["opacity"])
                PU.disable_shape_shadow(shp)

            elif op == "ellipse":
                rx, ry = ms(prim["rx"]), ms(prim["ry"])
                if rx < 0.2 or ry < 0.2:
                    continue
                shp = slide.shapes.add_shape(MSO_SHAPE.OVAL, PU.emu(mx(prim["cx"]) - rx), PU.emu(my(prim["cy"]) - ry), PU.emu(2 * rx), PU.emu(2 * ry))
                PU.set_shape_fill(shp, col(prim["fill"]), alpha=prim["opacity"])
                PU.set_shape_line(shp, col(prim["stroke"]), width_pt=max(0.25, ms(prim["stroke_width"])) if col(prim["stroke"]) and prim["stroke_width"] > 0 else 0, dash=prim.get("dash"), alpha=prim["opacity"])
                PU.disable_shape_shadow(shp)

            elif op == "line":
                sc = col(prim["stroke"])
                if not sc:
                    continue
                PU.add_connector_line(
                    slide,
                    mx(prim["x1"]), my(prim["y1"]), mx(prim["x2"]), my(prim["y2"]),
                    sc, width_pt=max(0.4, ms(prim["stroke_width"])),
                    dash=prim.get("dash"), alpha=prim["opacity"],
                    arrow_start=prim.get("arrow_start", False),
                    arrow_end=prim.get("arrow_end", False),
                )

            elif op == "polyline":
                pts = prim["points"]
                cmds = [("M", mx(pts[0][0]), my(pts[0][1]))]
                for px, py in pts[1:]:
                    cmds.append(("L", mx(px), my(py)))
                PU.add_custom_geom_from_commands(
                    slide, cmds,
                    fill_hex=col(prim["fill"]),
                    stroke_hex=col(prim["stroke"]),
                    stroke_width_pt=max(0.4, ms(prim["stroke_width"])),
                    dash=prim.get("dash"), alpha=prim["opacity"],
                )
                if prim.get("arrow_end") and len(pts) >= 2 and col(prim["stroke"]):
                    self._add_pptx_arrow_poly(slide, mx(pts[-2][0]), my(pts[-2][1]), mx(pts[-1][0]), my(pts[-1][1]), max(4.5, ms(prim["stroke_width"]) * 3.8), col(prim["stroke"]))

            elif op == "polygon":
                pts = prim["points"]
                cmds = [("M", mx(pts[0][0]), my(pts[0][1]))]
                for px, py in pts[1:]:
                    cmds.append(("L", mx(px), my(py)))
                cmds.append(("Z",))
                PU.add_custom_geom_from_commands(
                    slide, cmds,
                    fill_hex=col(prim["fill"]),
                    stroke_hex=col(prim["stroke"]),
                    stroke_width_pt=ms(prim["stroke_width"]) if col(prim["stroke"]) and prim["stroke_width"] > 0 else 0.0,
                    alpha=prim["opacity"],
                )

            elif op == "path":
                raw_cmds = PU.parse_svg_path_to_commands(prim["d"])
                mapped: List[Tuple[Any, ...]] = []
                for c in raw_cmds:
                    if c[0] in ("M", "L"):
                        mapped.append((c[0], mx(c[1]), my(c[2])))
                    elif c[0] == "C":
                        mapped.append(("C", mx(c[1]), my(c[2]), mx(c[3]), my(c[4]), mx(c[5]), my(c[6])))
                    elif c[0] == "Z":
                        mapped.append(("Z",))
                if mapped:
                    PU.add_custom_geom_from_commands(
                        slide, mapped,
                        fill_hex=col(prim["fill"]),
                        stroke_hex=col(prim["stroke"]),
                        stroke_width_pt=max(0.4, ms(prim["stroke_width"])) if col(prim["stroke"]) and prim["stroke_width"] > 0 else 0.0,
                        dash=prim.get("dash"), alpha=prim["opacity"],
                    )

            elif op == "text":
                self._render_text_pptx(slide, prim, mx, my, ms, col)

    def _add_pptx_arrow_poly(self, slide, x1: float, y1: float, x2: float, y2: float, size: float, color_hex: str) -> None:
        ang = math.atan2(y2 - y1, x2 - x1)
        bx, by = x2 - size * math.cos(ang), y2 - size * math.sin(ang)
        wing = size * 0.44
        p1 = (bx - wing * math.sin(ang), by + wing * math.cos(ang))
        p2 = (bx + wing * math.sin(ang), by - wing * math.cos(ang))
        PU.add_custom_geom_from_commands(
            slide, [("M", x2, y2), ("L", p1[0], p1[1]), ("L", p2[0], p2[1]), ("Z",)],
            fill_hex=color_hex, stroke_hex=None,
        )

    def _render_text_pptx(self, slide, prim: Dict[str, Any], mx, my, ms, col_fn) -> None:
        content = prim["content"]
        if not content:
            return
        fs = max(6.5, ms(prim["font_size"]))
        lh = prim["line_height"]
        bold = prim["weight"] >= 600
        fam = PU.FONT_SERIF if prim["family"] == "serif" else PU.FONT_SANS
        color_hex = col_fn(prim["color"]) or "#111315"
        align = prim["align"]
        valign = prim.get("valign", "baseline")

        max_w_raw = prim.get("max_width")
        if max_w_raw:
            box_w = max(20.0, ms(max_w_raw) * 1.04)
            lines = LE.wrap_text_lines(content, fs, box_w, bold=bold, target="pptx")
        else:
            lines = content.split("\n")
            est_w = max(
                sum(LE.char_width_em(ch, bold=bold) for ch in ln) * fs * 1.14
                for ln in lines
            )
            box_w = max(20.0, est_w + 8.0)

        line_h_pt = fs * lh
        box_h = max(line_h_pt * max(1, len(lines)) + 3.0, fs * 1.35)

        px = mx(prim["x"])
        py = my(prim["y"])

        if align in ("center", "middle"):
            tx = px - box_w / 2.0
        elif align in ("right", "end"):
            tx = px - box_w
        else:
            tx = px

        if valign == "top":
            ty = py - fs * 0.08
        elif valign == "middle":
            ty = py - box_h / 2.0
        else:
            # SVG baseline 大约在文本框顶部往下 0.88 * fs 处
            ty = py - fs * 0.92

        PU.add_textbox(
            slide, tx, ty, box_w, box_h, "\n".join(lines),
            font_size_pt=fs, color_hex=color_hex, bold=bold,
            font_family=fam, align=align, valign="top",
            line_spacing_pt=line_h_pt, word_wrap=bool(max_w_raw),
            autofit=True, rotate=prim.get("rotate", 0.0), parse_html=False,
        )

    @staticmethod
    def _ellipse_to_cubic(cx: float, cy: float, rx: float, ry: float) -> List[Tuple[Any, ...]]:
        k = 0.5522847498307936
        kx, ky = rx * k, ry * k
        return [
            ("M", cx + rx, cy),
            ("C", cx + rx, cy + ky, cx + kx, cy + ry, cx, cy + ry),
            ("C", cx - kx, cy + ry, cx - rx, cy + ky, cx - rx, cy),
            ("C", cx - rx, cy - ky, cx - kx, cy - ry, cx, cy - ry),
            ("C", cx + kx, cy - ry, cx + rx, cy - ky, cx + rx, cy),
            ("Z",),
        ]

    @staticmethod
    def _rect_to_cmds(x: float, y: float, w: float, h: float, rx: float) -> List[Tuple[Any, ...]]:
        r = min(rx, w / 2.0, h / 2.0)
        if r <= 0.05:
            return [("M", x, y), ("L", x + w, y), ("L", x + w, y + h), ("L", x, y + h), ("Z",)]
        k = 0.5522847498307936 * r
        return [
            ("M", x + r, y),
            ("L", x + w - r, y),
            ("C", x + w - r + k, y, x + w, y + r - k, x + w, y + r),
            ("L", x + w, y + h - r),
            ("C", x + w, y + h - r + k, x + w - r + k, y + h, x + w - r, y + h),
            ("L", x + r, y + h),
            ("C", x + r - k, y + h, x, y + h - r + k, x, y + h - r),
            ("L", x, y + r),
            ("C", x, y + r - k, x + r - k, y, x + r, y),
            ("Z",),
        ]
