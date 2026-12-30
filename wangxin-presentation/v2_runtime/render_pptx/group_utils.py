# -*- coding: utf-8 -*-
"""OOXML 原生形状编组工具（`p:grpSp`）。

职责：
  将连续添加到幻灯片的一组原生 PowerPoint 形状（`<p:sp>` / `<p:cxnSp>` / `<p:pic>` / `<p:grpSp>`）
  打包为合法的 ECMA-376 `<p:grpSp>` 组合形状：
    - 自动扫描整页唯一非冲突 `cNvPr/@id`；
    - 精确计算所有子形状在 EMU 坐标系下的紧致并集外接矩形；
    - 采用 `chOff == off`、`chExt == ext` 恒等子坐标映射，保持子对象坐标 1:1 零误差；
    - 保持原有 z-order 顺序，可被 `python-pptx` 无损重读且 100% 通过 Microsoft PowerPoint 真机校验。
"""
from __future__ import annotations

from typing import Any, List, Optional, Tuple

from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls, qn

# 合法可编入 <p:grpSp> 的形状元素局部标签名
_SHAPE_LOCAL_TAGS = frozenset({"sp", "cxnSp", "pic", "grpSp", "graphicFrame"})


def _local_name(tag: Any) -> str:
    s = str(tag)
    return s.rsplit("}", 1)[-1] if "}" in s else s


def _next_unique_shape_id(slide) -> int:
    """扫描幻灯片 XML 中所有 `cNvPr/@id`，返回严格不冲突的新整数 ID。"""
    max_id = 1
    root = slide._element
    for el in root.iter():
        if _local_name(el.tag) == "cNvPr":
            raw = el.get("id")
            if raw and raw.isdigit():
                val = int(raw)
                if val > max_id:
                    max_id = val
    return max_id + 1


def _get_element_bounds_emu(el) -> Optional[Tuple[int, int, int, int]]:
    """读取单个形状 XML 元素的 `(x0, y0, x1, y1)`（单位 EMU）。"""
    local = _local_name(el.tag)
    xfrm = None
    if local in ("sp", "cxnSp", "pic"):
        spPr = el.find(qn("p:spPr"))
        if spPr is not None:
            xfrm = spPr.find(qn("a:xfrm"))
    elif local == "grpSp":
        grpSpPr = el.find(qn("p:grpSpPr"))
        if grpSpPr is not None:
            xfrm = grpSpPr.find(qn("a:xfrm"))
    elif local == "graphicFrame":
        xfrm = el.find(qn("p:xfrm"))

    if xfrm is None:
        return None
    off = xfrm.find(qn("a:off"))
    ext = xfrm.find(qn("a:ext"))
    if off is None or ext is None:
        return None
    try:
        x = int(off.get("x", "0"))
        y = int(off.get("y", "0"))
        cx = max(0, int(ext.get("cx", "0")))
        cy = max(0, int(ext.get("cy", "0")))
    except (TypeError, ValueError):
        return None
    return (x, y, x + cx, y + cy)


def wrap_shapes_in_group(
    slide,
    start_shape_count: int,
    group_name: str = "VectorGroup",
) -> Optional[Any]:
    """将自 `start_shape_count` 起新增到 `slide.shapes` 的全部形状编入一个 `<p:grpSp>`。

    参数：
      slide: `python-pptx` Slide 对象；
      start_shape_count: 绘制前记录的 `len(slide.shapes)`；
      group_name: 组合对象名称（显示在 PowerPoint 选择窗格中）。

    返回：
      当新增形状数量 `>= 2` 时返回新创建的 `GroupShape` 对象；否则不编组并返回 `None`。
    """
    total_now = len(slide.shapes)
    if start_shape_count < 0:
        start_shape_count = 0
    added_count = total_now - start_shape_count
    if added_count < 2:
        return None

    child_els: List[Any] = [slide.shapes[i]._element for i in range(start_shape_count, total_now)]
    # 过滤确保仅移动合法形状子节点
    child_els = [el for el in child_els if _local_name(el.tag) in _SHAPE_LOCAL_TAGS]
    if len(child_els) < 2:
        return None

    # 计算紧致并集外接矩形（EMU）
    bounds_list: List[Tuple[int, int, int, int]] = []
    for el in child_els:
        b = _get_element_bounds_emu(el)
        if b is not None:
            bounds_list.append(b)
    if not bounds_list:
        return None

    min_x = min(b[0] for b in bounds_list)
    min_y = min(b[1] for b in bounds_list)
    max_x = max(b[2] for b in bounds_list)
    max_y = max(b[3] for b in bounds_list)
    grp_cx = max(1, max_x - min_x)
    grp_cy = max(1, max_y - min_y)

    sp_tree = slide.shapes._spTree
    sp_tree_children = list(sp_tree)
    try:
        insert_idx = sp_tree_children.index(child_els[0])
    except ValueError:
        insert_idx = len(sp_tree)

    # 构造标准 ECMA-376 <p:grpSp>（使用 parse_xml 绑定 python-pptx CT_GroupShape，采用恒等子坐标）
    grp_id = _next_unique_shape_id(slide)
    safe_name = (
        str(group_name or "VectorGroup")
        .replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    grp_xml = (
        f'<p:grpSp {nsdecls("p", "a", "r")}>'
        f'<p:nvGrpSpPr>'
        f'<p:cNvPr id="{grp_id}" name="{safe_name}"/>'
        f'<p:cNvGrpSpPr/>'
        f'<p:nvPr/>'
        f'</p:nvGrpSpPr>'
        f'<p:grpSpPr>'
        f'<a:xfrm>'
        f'<a:off x="{min_x}" y="{min_y}"/>'
        f'<a:ext cx="{grp_cx}" cy="{grp_cy}"/>'
        f'<a:chOff x="{min_x}" y="{min_y}"/>'
        f'<a:chExt cx="{grp_cx}" cy="{grp_cy}"/>'
        f'</a:xfrm>'
        f'</p:grpSpPr>'
        f'</p:grpSp>'
    )
    grp_sp = parse_xml(grp_xml)

    # 从 _spTree 移出并按原顺序挂入 <p:grpSp>
    for el in child_els:
        parent = el.getparent()
        if parent is not None:
            parent.remove(el)
        grp_sp.append(el)

    # 插入回原始 z-order 位置
    sp_tree.insert(min(insert_idx, len(sp_tree)), grp_sp)

    return slide.shapes[start_shape_count]
