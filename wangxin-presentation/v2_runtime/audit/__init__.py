# -*- coding: utf-8 -*-
"""v2 双层硬门禁统一入口（`v2_runtime/audit`）。

分层架构：
  - Layer 1 (`static_gate.run_static_gate`)：Schema 结构、外壳命名空间隔离、毛玻璃、彩色 Emoji、
    非白名单裸写彩色 Hex 的毫秒级静态硬拦截；
  - Layer 2 (`edge_gate.run_edge_gate`)：本机无头 Microsoft Edge 在固定外壳
    （`Nav-1`）下实测物理字号（含 SVG viewBox 缩放换算）、安全区溢出、
    破图、计算样式毛玻璃与字数提醒；
  - 统一门面 `audit_deck_v2(...)`：所有出口（含离线 HTML 演示台）导出前必须通过的唯一门禁入口。
"""
from __future__ import annotations

import math
import pathlib
from typing import Any, Dict, List, Optional, Sequence, Union

from v2_runtime.audit.edge_gate import classify_first_font_family, run_edge_gate
from v2_runtime.audit.static_gate import run_static_gate
from v2_runtime.core import schema_v2 as SC2
from v2_runtime.core.speech import estimate_speech_seconds, read_slide_speech


def _audit_speech(deck: Dict[str, Any], errors: List[Dict[str, Any]], warnings: List[Dict[str, Any]]) -> Dict[str, Any]:
    """S4 允许空稿。只拦截无法读取的字段，覆盖范围与控时留给 S5 复核。"""
    target = deck["meta"].get("target_minutes")
    try:
        minutes = 0.0 if target is None or target == "" else float(target)
        if isinstance(target, bool) or not math.isfinite(minutes * 60) or minutes < 0:
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        minutes = 0
        errors.append({
            "code": "INVALID_TARGET_MINUTES", "page": 0, "layer": "static",
            "message": "目标时长须为非负分钟数，未指定时可省略 meta.target_minutes。",
        })

    total = estimate = 0
    missing, closing = [], []
    for slide in deck["slides"]:
        page = slide["page"]
        try:
            speech = read_slide_speech(slide)
        except ValueError as exc:
            errors.append({"code": "INVALID_SPEECH", "page": page, "layer": "static", "message": str(exc)})
            continue
        if not speech["text"]:
            missing.append(page)
        if slide["type"] == "backcover" and speech["transition"]:
            closing.append(page)
        seconds = estimate_speech_seconds(speech["text"], speech["transition"])
        estimate += seconds
        total += seconds if speech["seconds"] is None else speech["seconds"]
    remaining = round(minutes * 60) - total if minutes else None
    if remaining is not None and remaining < 0:
        warnings.append({
            "code": "SPEECH_OVER_TARGET", "page": 0,
            "message": f"逐页计划合计 {total} 秒，超过整场目标 {-remaining} 秒。",
            "fix_hint": "按整场限时取舍讲词，给读图和停顿留出时间。只改秒数不会缩短讲解。",
        })
    return {
        "missing_pages": missing,
        "backcover_transition_pages": closing,
        "total_seconds": total,
        "text_estimate_seconds": estimate,
        "target_minutes": minutes or None,
        "remaining_seconds": remaining,
    }


def audit_deck_v2(
    deck: Dict[str, Any],
    *,
    base_dir: Optional[Union[str, pathlib.Path]] = None,
    check_navs: Sequence[int] = (1,),
    run_edge: bool = True,
) -> Dict[str, Any]:
    """执行 v2 双层硬门禁审计并返回标准化报告字典。

    返回值结构：
      {
          "ok": bool,                  # True 当且仅当 len(hard_errors) == 0
          "hard_errors": List[Dict],   # [{code, page, layer, message, fix_hint, detail?}]
          "soft_warnings": List[Dict], # [{code, page, message, actual?, target?}]
          "metrics": Dict[str, Any],   # 页数、导航和问题计数
          "per_slide": List[Dict],     # 逐页静态 + Edge 实测明细
      }
    """
    norm_deck = SC2.normalize_deck_v2(deck)
    # 标准化会强制改写外壳字段，需用原稿核对用户填写的值。
    static_res = run_static_gate(deck)

    hard_errors: List[Dict[str, Any]] = list(static_res.get("hard_errors") or [])
    soft_warnings: List[Dict[str, Any]] = list(static_res.get("soft_warnings") or [])

    per_slide_map: Dict[int, Dict[str, Any]] = {}
    for item in static_res.get("per_slide") or []:
        p = int(item.get("page") or 0)
        per_slide_map[p] = dict(item)

    content_slides = [
        s for s in (norm_deck.get("slides") or []) if str(s.get("type") or "") == "content"
    ]
    metrics: Dict[str, Any] = {
        "total_slides": len(norm_deck.get("slides") or []),
        "content_slides": len(content_slides),
        "checked_navs": [],
        "speech": _audit_speech(norm_deck, hard_errors, soft_warnings),
    }

    if run_edge and content_slides:
        edge_res = run_edge_gate(
            norm_deck,
            base_dir=base_dir,
            check_navs=check_navs,
        )
        hard_errors.extend(edge_res.get("hard_errors") or [])
        soft_warnings.extend(edge_res.get("soft_warnings") or [])
        metrics.update(edge_res.get("metrics") or {})

        for item in edge_res.get("per_slide") or []:
            p = int(item.get("page") or 0)
            if p in per_slide_map:
                per_slide_map[p].update(item)
            else:
                per_slide_map[p] = dict(item)

    metrics["hard_error_count"] = len(hard_errors)
    metrics["soft_warning_count"] = len(soft_warnings)

    per_slide = [per_slide_map[p] for p in sorted(per_slide_map.keys())]
    return {
        "ok": len(hard_errors) == 0,
        "hard_errors": hard_errors,
        "soft_warnings": soft_warnings,
        "metrics": metrics,
        "per_slide": per_slide,
    }


__all__ = [
    "audit_deck_v2",
    "run_static_gate",
    "run_edge_gate",
    "classify_first_font_family",
]
