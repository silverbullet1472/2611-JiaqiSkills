# -*- coding: utf-8 -*-
"""受限内联 SVG → `VectorCanvas` → PowerPoint 原生组合形状（`p:grpSp`）编译器。

职责：
  1. 消费 `dom_probe.js` 产出的已解析 SVG 节点（含计算后实体色、累积 CTM 变换矩阵）；
  2. 对自由画布中的内联 SVG，
     精确展开 `rect / circle / ellipse / line / polyline / polygon / path(M/L/H/V/C/S/Q/T/A/Z) / text`
     的嵌套 `transform` 矩阵至 `VectorCanvas`，经 `v1` `PptxBackend` 渲染后编组为原生 `<p:grpSp>`。
"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from v2_runtime.core import palette_v2 as PV2
from v2_runtime.render_pptx import group_utils as GU

_NUM_RE = re.compile(r"[-+]?(?:\d*\.\d+|\d+)(?:[eE][-+]?\d+)?")


def _fmt(v: float) -> str:
    s = f"{float(v):.3f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


def _parse_ctm(raw: Any) -> Tuple[float, float, float, float, float, float]:
    if isinstance(raw, (list, tuple)) and len(raw) == 6:
        try:
            return (
                float(raw[0]),
                float(raw[1]),
                float(raw[2]),
                float(raw[3]),
                float(raw[4]),
                float(raw[5]),
            )
        except (TypeError, ValueError):
            pass
    return (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _apply_ctm(
    x: float,
    y: float,
    ctm: Tuple[float, float, float, float, float, float],
    vx: float,
    vy: float,
) -> Tuple[float, float]:
    a, b, c, d, e, f = ctm
    nx = a * x + c * y + e - vx
    ny = b * x + d * y + f - vy
    return (nx, ny)


def _ctm_scale(ctm: Tuple[float, float, float, float, float, float]) -> float:
    a, b, c, d, _, _ = ctm
    det = abs(a * d - b * c)
    return math.sqrt(det) if det > 1e-8 else 1.0


def _is_axis_aligned_positive(ctm: Tuple[float, float, float, float, float, float]) -> bool:
    a, b, c, d, _, _ = ctm
    return abs(b) < 1e-4 and abs(c) < 1e-4 and a > 1e-6 and d > 1e-6


def _parse_points(points_str: str) -> List[Tuple[float, float]]:
    nums = [float(m.group(0)) for m in _NUM_RE.finditer(points_str or "")]
    pts: List[Tuple[float, float]] = []
    for i in range(0, len(nums) - 1, 2):
        pts.append((nums[i], nums[i + 1]))
    return pts


def _cmds_to_svg_d(
    cmds: Sequence[Tuple[Any, ...]],
    ctm: Tuple[float, float, float, float, float, float],
    vx: float,
    vy: float,
) -> str:
    """将绝对 `M/L/C/Z` 命令序列经 CTM 仿射变换后重新序列化为 SVG `d` 字符串。"""
    parts: List[str] = []
    for cmd in cmds:
        op = cmd[0]
        if op in ("M", "L"):
            nx, ny = _apply_ctm(cmd[1], cmd[2], ctm, vx, vy)
            parts.append(f"{op} {_fmt(nx)} {_fmt(ny)}")
        elif op == "C":
            p1 = _apply_ctm(cmd[1], cmd[2], ctm, vx, vy)
            p2 = _apply_ctm(cmd[3], cmd[4], ctm, vx, vy)
            pe = _apply_ctm(cmd[5], cmd[6], ctm, vx, vy)
            parts.append(
                f"C {_fmt(p1[0])} {_fmt(p1[1])} "
                f"{_fmt(p2[0])} {_fmt(p2[1])} "
                f"{_fmt(pe[0])} {_fmt(pe[1])}"
            )
        elif op == "Z":
            parts.append("Z")
    return " ".join(parts)


def _map_text_anchor(anchor: str) -> str:
    a = (anchor or "start").strip().lower()
    if a == "middle":
        return "center"
    if a == "end":
        return "right"
    return "left"


def _map_dominant_baseline(db: str) -> str:
    b = (db or "auto").strip().lower()
    if b in ("central", "middle", "mathematical"):
        return "middle"
    if b in ("hanging", "text-before-edge", "top"):
        return "top"
    return "baseline"


def svg_entry_to_vector_canvas(
    svg_entry: Dict[str, Any],
    *,
    theme_key: str = "blue",
) -> Tuple[Any, Tuple[float, float, float, float]]:
    """将 `dom_probe.js` 产出的单个 SVG 描述字典转换为 `(VectorCanvas, (xPt, yPt, wPt, hPt))`。"""
    from v2_runtime.core import vector_ir as VIR
    from v2_runtime.render_pptx import pptx_utils as PU
    default_ink = PV2.get_family(theme_key)["semantic"]["ink_title"]

    x_pt = float(svg_entry.get("xPt") or 0.0)
    y_pt = float(svg_entry.get("yPt") or 0.0)
    w_pt = max(0.5, float(svg_entry.get("wPt") or 1.0))
    h_pt = max(0.5, float(svg_entry.get("hPt") or 1.0))

    vb = svg_entry.get("viewBox") or [0.0, 0.0, w_pt, h_pt]
    if len(vb) != 4 or float(vb[2]) <= 0 or float(vb[3]) <= 0:
        vx, vy, vw, vh = 0.0, 0.0, w_pt, h_pt
    else:
        vx, vy, vw, vh = float(vb[0]), float(vb[1]), float(vb[2]), float(vb[3])

    vc = VIR.VectorCanvas(width=vw, height=vh)
    primitives = svg_entry.get("primitives") or []

    for prim in primitives:
        tag = str(prim.get("tag") or "").lower()
        ctm = _parse_ctm(prim.get("ctm"))
        s_len = _ctm_scale(ctm)

        fill = prim.get("fill") or "none"
        stroke = prim.get("stroke") or "none"
        fill_alpha = float(prim.get("fillAlpha") if prim.get("fillAlpha") is not None else 1.0)
        stroke_alpha = float(prim.get("strokeAlpha") if prim.get("strokeAlpha") is not None else 1.0)
        sw = float(prim.get("strokeWidth") or 0.0) * s_len
        dash = prim.get("dash")
        base_op = float(prim.get("opacity") if prim.get("opacity") is not None else 1.0)

        # 若填充与描边同时存在且透明度不同，拆分为先填后描以保真双透明度
        has_fill = fill not in (None, "", "none", "transparent") and fill_alpha > 0.005
        has_stroke = stroke not in (None, "", "none", "transparent") and stroke_alpha > 0.005 and sw > 0.01

        if tag == "rect":
            rx_raw = float(prim.get("rx") or 0.0)
            x0 = float(prim.get("x") or 0.0)
            y0 = float(prim.get("y") or 0.0)
            rw = float(prim.get("width") or 0.0)
            rh = float(prim.get("height") or 0.0)
            if rw <= 0 or rh <= 0:
                continue
            if _is_axis_aligned_positive(ctm):
                nx, ny = _apply_ctm(x0, y0, ctm, vx, vy)
                nw = rw * ctm[0]
                nh = rh * ctm[3]
                nrx = rx_raw * s_len
                if has_fill and has_stroke and abs(fill_alpha - stroke_alpha) > 0.05:
                    vc.rect(nx, ny, nw, nh, fill=fill, stroke="none", rx=nrx, opacity=fill_alpha)
                    vc.rect(nx, ny, nw, nh, fill="none", stroke=stroke, stroke_width=sw, rx=nrx, opacity=stroke_alpha, dash=dash)
                else:
                    op_val = fill_alpha if has_fill else (stroke_alpha if has_stroke else base_op)
                    vc.rect(
                        nx, ny, nw, nh,
                        fill=fill if has_fill else "none",
                        stroke=stroke if has_stroke else "none",
                        stroke_width=sw if has_stroke else 0.0,
                        rx=nrx, opacity=op_val, dash=dash,
                    )
            else:
                cmds = VIR.PptxBackend._rect_to_cmds(x0, y0, rw, rh, rx_raw)
                d_str = _cmds_to_svg_d(cmds, ctm, vx, vy)
                op_val = fill_alpha if has_fill else (stroke_alpha if has_stroke else base_op)
                vc.path(
                    d_str,
                    fill=fill if has_fill else "none",
                    stroke=stroke if has_stroke else "none",
                    stroke_width=sw if has_stroke else 0.0,
                    opacity=op_val, dash=dash,
                )

        elif tag == "circle":
            cx = float(prim.get("cx") or 0.0)
            cy = float(prim.get("cy") or 0.0)
            r = float(prim.get("r") or 0.0)
            if r <= 0:
                continue
            if _is_axis_aligned_positive(ctm) and abs(ctm[0] - ctm[3]) < 1e-4:
                ncx, ncy = _apply_ctm(cx, cy, ctm, vx, vy)
                nr = r * ctm[0]
                if has_fill and has_stroke and abs(fill_alpha - stroke_alpha) > 0.05:
                    vc.circle(ncx, ncy, nr, fill=fill, stroke="none", opacity=fill_alpha)
                    vc.circle(ncx, ncy, nr, fill="none", stroke=stroke, stroke_width=sw, opacity=stroke_alpha, dash=dash)
                else:
                    op_val = fill_alpha if has_fill else (stroke_alpha if has_stroke else base_op)
                    vc.circle(
                        ncx, ncy, nr,
                        fill=fill if has_fill else "none",
                        stroke=stroke if has_stroke else "none",
                        stroke_width=sw if has_stroke else 0.0,
                        opacity=op_val, dash=dash,
                    )
            else:
                cmds = VIR.PptxBackend._ellipse_to_cubic(cx, cy, r, r)
                d_str = _cmds_to_svg_d(cmds, ctm, vx, vy)
                op_val = fill_alpha if has_fill else (stroke_alpha if has_stroke else base_op)
                vc.path(
                    d_str,
                    fill=fill if has_fill else "none",
                    stroke=stroke if has_stroke else "none",
                    stroke_width=sw if has_stroke else 0.0,
                    opacity=op_val, dash=dash,
                )

        elif tag == "ellipse":
            cx = float(prim.get("cx") or 0.0)
            cy = float(prim.get("cy") or 0.0)
            rx = float(prim.get("rx") or 0.0)
            ry = float(prim.get("ry") or 0.0)
            if rx <= 0 or ry <= 0:
                continue
            if _is_axis_aligned_positive(ctm):
                ncx, ncy = _apply_ctm(cx, cy, ctm, vx, vy)
                op_val = fill_alpha if has_fill else (stroke_alpha if has_stroke else base_op)
                vc.ellipse(
                    ncx, ncy, rx * ctm[0], ry * ctm[3],
                    fill=fill if has_fill else "none",
                    stroke=stroke if has_stroke else "none",
                    stroke_width=sw if has_stroke else 0.0,
                    opacity=op_val, dash=dash,
                )
            else:
                cmds = VIR.PptxBackend._ellipse_to_cubic(cx, cy, rx, ry)
                d_str = _cmds_to_svg_d(cmds, ctm, vx, vy)
                op_val = fill_alpha if has_fill else (stroke_alpha if has_stroke else base_op)
                vc.path(
                    d_str,
                    fill=fill if has_fill else "none",
                    stroke=stroke if has_stroke else "none",
                    stroke_width=sw if has_stroke else 0.0,
                    opacity=op_val, dash=dash,
                )

        elif tag == "line":
            if not has_stroke:
                continue
            p1 = _apply_ctm(float(prim.get("x1") or 0.0), float(prim.get("y1") or 0.0), ctm, vx, vy)
            p2 = _apply_ctm(float(prim.get("x2") or 0.0), float(prim.get("y2") or 0.0), ctm, vx, vy)
            vc.line(
                p1[0], p1[1], p2[0], p2[1],
                stroke=stroke, stroke_width=sw, dash=dash, opacity=stroke_alpha,
            )

        elif tag == "polyline":
            pts = [_apply_ctm(px, py, ctm, vx, vy) for px, py in _parse_points(prim.get("points") or "")]
            if len(pts) < 2:
                continue
            op_val = stroke_alpha if has_stroke else (fill_alpha if has_fill else base_op)
            vc.polyline(
                pts,
                stroke=stroke if has_stroke else "none",
                stroke_width=sw if has_stroke else 0.0,
                fill=fill if has_fill else "none",
                dash=dash, opacity=op_val,
            )

        elif tag == "polygon":
            pts = [_apply_ctm(px, py, ctm, vx, vy) for px, py in _parse_points(prim.get("points") or "")]
            if len(pts) < 3:
                continue
            if has_fill and has_stroke and abs(fill_alpha - stroke_alpha) > 0.05:
                vc.polygon(pts, fill=fill, stroke="none", opacity=fill_alpha)
                vc.polygon(pts, fill="none", stroke=stroke, stroke_width=sw, opacity=stroke_alpha)
            else:
                op_val = fill_alpha if has_fill else (stroke_alpha if has_stroke else base_op)
                vc.polygon(
                    pts,
                    fill=fill if has_fill else "none",
                    stroke=stroke if has_stroke else "none",
                    stroke_width=sw if has_stroke else 0.0,
                    opacity=op_val,
                )

        elif tag == "path":
            raw_d = str(prim.get("d") or "").strip()
            if not raw_d:
                continue
            try:
                parsed_cmds = PU.parse_svg_path_to_commands(raw_d)
            except Exception:
                continue
            if not parsed_cmds:
                continue
            d_trans = _cmds_to_svg_d(parsed_cmds, ctm, vx, vy)
            if not d_trans:
                continue
            cap = str(prim.get("linecap") or "round")
            join = str(prim.get("linejoin") or "round")
            if has_fill and has_stroke and abs(fill_alpha - stroke_alpha) > 0.05:
                vc.path(d_trans, fill=fill, stroke="none", opacity=fill_alpha, linecap=cap, linejoin=join)
                vc.path(d_trans, fill="none", stroke=stroke, stroke_width=sw, opacity=stroke_alpha, dash=dash, linecap=cap, linejoin=join)
            else:
                op_val = fill_alpha if has_fill else (stroke_alpha if has_stroke else base_op)
                vc.path(
                    d_trans,
                    fill=fill if has_fill else "none",
                    stroke=stroke if has_stroke else "none",
                    stroke_width=sw if has_stroke else 0.0,
                    opacity=op_val, dash=dash, linecap=cap, linejoin=join,
                )

        elif tag == "text":
            txt = str(prim.get("text") or "").strip()
            if not txt:
                continue
            nx, ny = _apply_ctm(float(prim.get("x") or 0.0), float(prim.get("y") or 0.0), ctm, vx, vy)
            fs_user = max(6.0, float(prim.get("fontSize") or 12.0) * s_len)
            weight = int(prim.get("fontWeight") or 400)
            fam = "serif" if bool(prim.get("isSerif")) else "sans"
            align = _map_text_anchor(str(prim.get("textAnchor") or "start"))
            valign = _map_dominant_baseline(str(prim.get("dominantBaseline") or "auto"))
            rot_deg = math.degrees(math.atan2(ctm[1], ctm[0])) if (abs(ctm[1]) > 1e-4 or ctm[0] < 0) else 0.0
            col_hex = fill if fill not in (None, "", "none", "transparent") else default_ink
            vc.text(
                nx, ny, txt,
                font_size=fs_user,
                weight=weight,
                color=col_hex,
                family=fam,
                align=align,
                valign=valign,
                rotate=rot_deg,
                opacity=fill_alpha if fill_alpha > 0.01 else base_op,
            )

    return vc, (x_pt, y_pt, w_pt, h_pt)


def render_svg_entry_to_slide(
    slide,
    svg_entry: Dict[str, Any],
    *,
    theme_key: str = "blue",
    tone: str = "vibrant",
    group_name: str = "SvgVectorGroup",
) -> Dict[str, int]:
    """将受限内联 SVG 编译并落位到幻灯片，包含多个子图元时自动编组为 `<p:grpSp>`。"""
    from v2_runtime.core import vector_ir as VIR
    vc, (x_pt, y_pt, w_pt, h_pt) = svg_entry_to_vector_canvas(svg_entry, theme_key=theme_key)
    if not vc.primitives:
        return {"shapes": 0, "groups": 0}

    start_count = len(slide.shapes)
    VIR.PptxBackend(theme_key=theme_key, tone=tone).render_to_slide(
        slide, vc, x_pt, y_pt, w_pt, h_pt
    )
    added = len(slide.shapes) - start_count
    if added <= 0:
        return {"shapes": 0, "groups": 0}

    grouped = GU.wrap_shapes_in_group(slide, start_count, group_name=group_name)
    return {
        "shapes": added,
        "groups": 1 if grouped is not None else 0,
    }
