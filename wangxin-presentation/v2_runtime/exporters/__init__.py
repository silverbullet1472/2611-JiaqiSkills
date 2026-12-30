# -*- coding: utf-8 -*-
"""中国高校 PPT Skill v2 · 同源四件套统一导出调度包（`v2_runtime/exporters`）。

统一导出接口：
  1. `capture_v2_slides_png`：复用 `v1` 无头 Edge 浏览器发现、本地回环静态字体服务与并发抓拍核心，
     基于 `render_v2_deck_html` + `?slide=N&capture=1` 抓取 `3840×2160`（4K）/ `2560×1440`（2K）
     / `1920×1080` 零铬件像素级高清 PNG；
  2. `export_v2_image_pptx`：出口 ③ 4K 全图防乱版 `.pptx`（显式写入 `autoCompressPictures="0"` +
     同源演讲者备注）；
  3. `export_v2_word_script`：出口 ④ Word 图文对照逐页演讲稿（复用 `v1` `export_word_script` 内核与
     共享抓拍 PNG，保持纯净无高频 Q&A）；
  4. `export_all_four_v2`：四件套同源总调度——先执行 `audit_deck_v2` 双层硬门禁（未通过直接阻断且
     零文件落盘），再单次共享 Edge 抓拍并按需产出 `html` / `native_pptx` / `image_pptx` / `word`
     及 `export_manifest.json`。
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import math
import pathlib
import re
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from PIL import Image

from v2_runtime.core import env_check as EC
from v2_runtime.core import font_manager as FM
from v2_runtime.core import schema_v2 as SC2
from v2_runtime.core.speech import extract_slide_speech_fields, format_slide_notes as format_slide_notes_v2
from v2_runtime.exporters import image_pptx as V2_IMG
from v2_runtime.exporters import word_script as V2_WORD
from v2_runtime.render_html import export_html_deck as EHD2
from v2_runtime.render_pptx import pptx_utils as PU

ALL_EXPORT_FORMATS: Tuple[str, ...] = ("html", "native_pptx", "image_pptx", "word")
DEFAULT_CAPTURE_WIDTH = 3840
DEFAULT_CAPTURE_HEIGHT = 2160
IMAGE_RES_PRESETS: Dict[str, Tuple[int, int]] = {
    "4k": (3840, 2160),
    "2k": (2560, 1440),
    "1080p": (1920, 1080),
}
_SAFE_NAME_RE = re.compile(r"[^0-9A-Za-z\u4e00-\u9fff._-]+")


def safe_filename_slug(name: str, fallback: str = "academic_ppt") -> str:
    """将演示文稿标题清洗为跨平台安全文件名主干。"""
    cleaned = _SAFE_NAME_RE.sub("_", (name or "").strip()).strip("._")
    return cleaned[:64] if cleaned else fallback


def normalize_export_formats(formats: Optional[Union[str, Sequence[str]]]) -> List[str]:
    """规范化导出格式列表，支持 `'all'` 或逗号分隔字符串或序列。"""
    if formats is None:
        return list(ALL_EXPORT_FORMATS)
    if isinstance(formats, str):
        raw_items = [x.strip() for x in formats.split(",") if x.strip()]
    else:
        raw_items = []
        for item in formats:
            for part in str(item or "").split(","):
                part = part.strip()
                if part:
                    raw_items.append(part)
    out: List[str] = []
    for raw in raw_items:
        tok = raw.lower()
        if tok == "all":
            for f in ALL_EXPORT_FORMATS:
                if f not in out:
                    out.append(f)
            continue
        if tok not in ALL_EXPORT_FORMATS:
            raise ValueError(
                f"不支持的导出格式: {raw!r}（可选: {', '.join(ALL_EXPORT_FORMATS)} 或 all）"
            )
        if tok not in out:
            out.append(tok)
    return out or list(ALL_EXPORT_FORMATS)


def to_v1_compat_deck(norm_v2_deck: Dict[str, Any]) -> Dict[str, Any]:
    """将规范化后的 v2 deck 映射为 `v1` Word 演讲稿内核兼容结构（不修改原对象）。"""
    compat = copy.deepcopy(norm_v2_deck)
    v1_slides: List[Dict[str, Any]] = []
    for idx, sl in enumerate(compat.get("slides") or [], start=1):
        sl_copy = dict(sl)
        sl_copy["page"] = int(sl_copy.get("page") or idx)
        sl_copy["kind"] = str(sl_copy.get("type") or sl_copy.get("kind") or "content")
        sl_copy["speech"] = extract_slide_speech_fields(sl_copy)
        v1_slides.append(sl_copy)
    compat["slides"] = v1_slides
    return compat


def _run_gate_or_raise(deck: Dict[str, Any], base_dir: Optional[Union[str, pathlib.Path]]) -> Dict[str, Any]:
    """运行双层硬门禁；未通过时抛出结构化 `RuntimeError`。"""
    from v2_runtime.audit import audit_deck_v2

    report = audit_deck_v2(deck, base_dir=base_dir)
    if not report.get("ok"):
        raise RuntimeError(EHD2.format_hard_errors_summary(report))
    return report


def capture_v2_slides_png(
    deck: Dict[str, Any],
    out_dir: Union[str, pathlib.Path],
    *,
    width: int = DEFAULT_CAPTURE_WIDTH,
    height: int = DEFAULT_CAPTURE_HEIGHT,
    workers: int = 4,
    base_dir: Optional[Union[str, pathlib.Path]] = None,
    nav_style: Optional[int] = None,
) -> List[pathlib.Path]:
    """使用本机无头 Edge 基于 `render_v2_deck_html` 并发抓取每页纯净 PNG（默认 4K 3840×2160）。"""
    norm_deck = SC2.normalize_deck_v2(deck)
    slides = norm_deck.get("slides") or []
    if not slides:
        raise ValueError("演示文稿没有任何幻灯片，无法抓拍 PNG")

    browser_path = EC.find_browser_executable()
    if not browser_path:
        raise RuntimeError("未检测到本机 Edge 或 Chrome 浏览器，无法执行无头抓拍")

    target_dir = pathlib.Path(out_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    w_int = int(width)
    h_int = int(height)
    if w_int % 1280 == 0 and h_int % 720 == 0 and (w_int // 1280) == (h_int // 720):
        scale_factor = float(w_int // 1280)
    else:
        scale_factor = float(max(1, math.ceil(max(w_int / 1280.0, h_int / 720.0))))

    font_cache_dir = FM.get_font_cache_dir()
    shared_font_css = V2_IMG.build_shared_font_css(norm_deck, use_local_http_fonts=True)

    deck_html = EHD2.render_v2_deck_html(
        norm_deck,
        base_dir=base_dir,
        inline_media=True,
        embed_woff2=False,
        font_css=shared_font_css,
        nav_style=nav_style,
    )

    # 先在同一磁盘抓取整套新图，避免失败时误读或提前删除上一次的成页。
    with tempfile.TemporaryDirectory(prefix="v2_ppt_edge_capture_") as tmp_root_str, \
            tempfile.TemporaryDirectory(dir=target_dir, prefix=".capture-") as staging:
        tmp_root = pathlib.Path(tmp_root_str)
        html_dir = tmp_root / "slides"
        html_dir.mkdir(parents=True, exist_ok=True)
        profiles_dir = tmp_root / "profiles"
        profiles_dir.mkdir(parents=True, exist_ok=True)

        (html_dir / "deck.html").write_text(deck_html, encoding="utf-8")

        max_workers = max(1, min(int(workers), len(slides), 8))
        with V2_IMG.LocalStageServer(html_dir, font_cache_dir) as base_url:
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                futures = []
                for idx, sl in enumerate(slides):
                    page_no = int(sl["page"])
                    png_path = pathlib.Path(staging) / f"slide_{page_no:03d}.png"
                    prof_dir = profiles_dir / f"p_{idx:03d}"
                    prof_dir.mkdir(parents=True, exist_ok=True)
                    url = f"{base_url}/slides/deck.html?slide={page_no}&capture=1"
                    fut = pool.submit(
                        V2_IMG.capture_single_slide_edge,
                        browser_path,
                        url,
                        png_path,
                        prof_dir,
                        w_int,
                        h_int,
                        scale_factor,
                    )
                    futures.append(fut)
                ordered_pngs = [fut.result() for fut in futures]

        return [path.replace(target_dir / path.name) for path in ordered_pngs]


def export_v2_image_pptx(
    deck: Dict[str, Any],
    output_path: Union[str, pathlib.Path],
    *,
    slide_pngs: Optional[Sequence[Union[str, pathlib.Path]]] = None,
    width: int = DEFAULT_CAPTURE_WIDTH,
    height: int = DEFAULT_CAPTURE_HEIGHT,
    base_dir: Optional[Union[str, pathlib.Path]] = None,
    workers: int = 4,
    skip_gate: bool = False,
) -> Dict[str, Any]:
    """导出 v2 出口 ③：高清全图防乱版 `.pptx`（默认 4K 3840×2160 + `autoCompressPictures="0"` + 演讲备注）。"""
    norm_deck = SC2.normalize_deck_v2(deck)
    slides = norm_deck.get("slides") or []
    if not slides:
        raise ValueError("演示文稿没有任何幻灯片，无法导出全图防乱版 PPTX")

    if not skip_gate:
        _run_gate_or_raise(deck, base_dir=base_dir)

    tmp_ctx: Optional[tempfile.TemporaryDirectory] = None
    try:
        if slide_pngs is not None:
            png_paths = [pathlib.Path(p).resolve() for p in slide_pngs]
            if len(png_paths) != len(slides) or not all(p.exists() for p in png_paths):
                raise ValueError(
                    f"传入的 slide_pngs 数量或文件无效（期望 {len(slides)} 张，实际有效 {sum(p.exists() for p in png_paths)} 张）"
                )
        else:
            tmp_ctx = tempfile.TemporaryDirectory(prefix="v2_img_pptx_pngs_")
            png_paths = capture_v2_slides_png(
                norm_deck,
                tmp_ctx.name,
                width=int(width),
                height=int(height),
                workers=workers,
                base_dir=base_dir,
            )

        prs = PU.create_widescreen_prs()
        prs.element.set("autoCompressPictures", "0")
        slide_w = PU.emu(960.0)
        slide_h = PU.emu(540.0)

        actual_res = f"{int(width)}x{int(height)}"
        for idx, (sl, png_p) in enumerate(zip(slides, png_paths)):
            if idx == 0:
                with Image.open(png_p) as im0:
                    actual_res = f"{im0.width}x{im0.height}"
            slide = PU.add_blank_slide(prs)
            slide.shapes.add_picture(str(png_p), 0, 0, width=slide_w, height=slide_h)
            PU.set_speech_notes(slide, sl)

        out_path = pathlib.Path(output_path).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        prs.save(str(out_path))

        return {
            "ok": True,
            "path": str(out_path),
            "output_path": str(out_path),
            "slides": len(prs.slides),
            "slide_count": len(prs.slides),
            "resolution": actual_res,
            "auto_compress_pictures": "0",
            "file_size_bytes": out_path.stat().st_size,
        }
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


def export_v2_word_script(
    deck: Dict[str, Any],
    output_path: Union[str, pathlib.Path],
    *,
    slide_pngs: Optional[Sequence[Union[str, pathlib.Path]]] = None,
    base_dir: Optional[Union[str, pathlib.Path]] = None,
    workers: int = 4,
    width: int = DEFAULT_CAPTURE_WIDTH,
    height: int = DEFAULT_CAPTURE_HEIGHT,
    skip_gate: bool = False,
) -> Dict[str, Any]:
    """导出 v2 出口 ④：Word 图文对照逐页演讲稿（复用 `v1` 排版内核与共享缩略图 PNG）。"""
    norm_deck = SC2.normalize_deck_v2(deck)
    slides = norm_deck.get("slides") or []
    if not slides:
        raise ValueError("演示文稿没有任何幻灯片，无法导出 Word 演讲稿")

    if not skip_gate:
        _run_gate_or_raise(deck, base_dir=base_dir)

    tmp_ctx: Optional[tempfile.TemporaryDirectory] = None
    try:
        if slide_pngs is not None:
            png_paths = [pathlib.Path(p).resolve() for p in slide_pngs]
            if len(png_paths) != len(slides) or not all(p.exists() for p in png_paths):
                raise ValueError("传入的 slide_pngs 数量与页数不符或文件不存在")
        else:
            tmp_ctx = tempfile.TemporaryDirectory(prefix="v2_word_pngs_")
            png_paths = capture_v2_slides_png(
                norm_deck,
                tmp_ctx.name,
                width=int(width),
                height=int(height),
                workers=workers,
                base_dir=base_dir,
            )

        v1_deck = to_v1_compat_deck(norm_deck)
        return V2_WORD.export_word_script(
            v1_deck,
            output_path,
            slide_pngs=png_paths,
            base_dir=base_dir,
            workers=workers,
        )
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


def export_all_four_v2(
    deck: Dict[str, Any],
    output_dir: Union[str, pathlib.Path],
    formats: Union[str, Sequence[str]] = ("all",),
    *,
    base_dir: Optional[Union[str, pathlib.Path]] = None,
    embed_fonts: Optional[bool] = None,
    image_res: str = "4k",
    workers: int = 4,
    skip_gate: bool = False,
) -> Dict[str, Any]:
    """从同一份 v2 `deck.json` 确定性导出同源四件套并生成 `export_manifest.json`。

    硬门禁铁律：
      - Step 1：除非 `skip_gate=True`，否则先运行 `audit_deck_v2`。若 `not audit["ok"]`，
        立即返回 `{"ok": False, "audit": audit, "files": {}}` 且 **不产出任何输出文件**。
      - Step 2：仅当需要 `image_pptx` 或 `word` 时执行一次共享无头 Edge 抓拍。
      - Step 3：逐项生成所选格式并写入 `export_manifest.json`（含路径、体积、耗时与软告警）。
    """
    t_total_start = time.perf_counter()
    norm_deck = SC2.normalize_deck_v2(deck)
    if embed_fonts is not None:
        norm_deck["style"]["embed_fonts"] = bool(embed_fonts)

    selected = normalize_export_formats(formats)
    img_w, img_h = IMAGE_RES_PRESETS.get(str(image_res or "4k").lower(), IMAGE_RES_PRESETS["4k"])

    # Step 1: 强制双层硬门禁（未通过零产物输出）
    audit_report: Optional[Dict[str, Any]] = None
    if not skip_gate:
        from v2_runtime.audit import audit_deck_v2

        audit_report = audit_deck_v2(deck, base_dir=base_dir)
        if not audit_report.get("ok"):
            return {
                "ok": False,
                "blocked_by_gate": True,
                "error": EHD2.format_hard_errors_summary(audit_report),
                "audit": audit_report,
                "files": {},
                "artifacts": {},
                "formats": selected,
                "slide_count": len(norm_deck.get("slides") or []),
                "total_elapsed_sec": round(time.perf_counter() - t_total_start, 3),
            }

    out_dir = pathlib.Path(output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = safe_filename_slug(str(norm_deck["meta"].get("title") or "学术汇报"), fallback="academic_ppt")

    file_targets = {
        "html": out_dir / f"{stem}_演示台.html",
        "native_pptx": out_dir / f"{stem}_可编辑版.pptx",
        "image_pptx": out_dir / f"{stem}_全图防乱版.pptx",
        "word": out_dir / f"{stem}_逐页演讲稿.docx",
    }

    # Step 2: 共享单次无头 Edge 抓拍
    needs_png = ("image_pptx" in selected) or ("word" in selected)
    shared_pngs: Optional[List[pathlib.Path]] = None
    edge_capture_count = 0
    edge_capture_sec = 0.0
    edge_capture_error: Optional[str] = None

    tmp_png_ctx: Optional[tempfile.TemporaryDirectory] = None
    try:
        if needs_png:
            tmp_png_ctx = tempfile.TemporaryDirectory(prefix="v2_shared_pngs_")
            t_cap = time.perf_counter()
            try:
                shared_pngs = capture_v2_slides_png(
                    norm_deck,
                    tmp_png_ctx.name,
                    width=img_w,
                    height=img_h,
                    workers=workers,
                    base_dir=base_dir,
                )
                edge_capture_count = 1
            except Exception as exc:
                edge_capture_error = str(exc)
            finally:
                edge_capture_sec = round(time.perf_counter() - t_cap, 3)

        # Step 3: 逐项导出所选产物
        artifacts: Dict[str, Dict[str, Any]] = {}
        files_map: Dict[str, str] = {}
        all_ok = True

        for fmt in selected:
            t0 = time.perf_counter()
            target = file_targets[fmt]
            try:
                if fmt == "html":
                    use_woff2 = (
                        bool(norm_deck["style"].get("embed_fonts", True))
                        if embed_fonts is None
                        else bool(embed_fonts)
                    )
                    res = EHD2.export_v2_html_deck(
                        norm_deck,
                        target,
                        base_dir=base_dir,
                        skip_gate=True,
                        embed_woff2=use_woff2,
                    )
                    entry = dict(res)
                elif fmt == "native_pptx":
                    from v2_runtime.render_pptx import export_v2_native_pptx

                    res = export_v2_native_pptx(
                        norm_deck,
                        target,
                        base_dir=base_dir,
                        embed_fonts=embed_fonts,
                        skip_gate=True,
                    )
                    p = pathlib.Path(res.get("path", target)).resolve()
                    entry = dict(res)
                    entry["path"] = str(p)
                    entry["output_path"] = str(p)
                    entry["file_size_bytes"] = p.stat().st_size if p.exists() else 0
                elif fmt == "image_pptx":
                    if edge_capture_error is not None or shared_pngs is None:
                        raise RuntimeError(edge_capture_error or "无头 Edge 抓拍未产出 PNG")
                    res = export_v2_image_pptx(
                        norm_deck,
                        target,
                        slide_pngs=shared_pngs,
                        width=img_w,
                        height=img_h,
                        base_dir=base_dir,
                        workers=workers,
                        skip_gate=True,
                    )
                    entry = dict(res)
                elif fmt == "word":
                    if edge_capture_error is not None or shared_pngs is None:
                        raise RuntimeError(edge_capture_error or "无头 Edge 抓拍未产出缩略图 PNG")
                    res = export_v2_word_script(
                        norm_deck,
                        target,
                        slide_pngs=shared_pngs,
                        base_dir=base_dir,
                        workers=workers,
                        skip_gate=True,
                    )
                    entry = dict(res)
                else:
                    raise ValueError(f"未知导出格式: {fmt}")

                entry["elapsed_sec"] = round(time.perf_counter() - t0, 3)
                if entry.get("ok", True):
                    files_map[fmt] = str(entry.get("path") or entry.get("output_path") or target)
                else:
                    all_ok = False
                artifacts[fmt] = entry
            except Exception as exc:
                all_ok = False
                artifacts[fmt] = {
                    "ok": False,
                    "path": str(target),
                    "output_path": str(target),
                    "error": str(exc),
                    "elapsed_sec": round(time.perf_counter() - t0, 3),
                }
    finally:
        if tmp_png_ctx is not None:
            tmp_png_ctx.cleanup()

    # 成页预览允许讲稿留空，导出时集中提示缺稿页。
    if audit_report:
        missing = audit_report.get("metrics", {}).get("speech", {}).get("missing_pages")
        if missing:
            audit_report.setdefault("soft_warnings", []).append({
                "code": "MISSING_SPEECH", "pages": missing,
                "message": "以下页面没有讲稿：" + "、".join(map(str, missing)),
            })

    audit_summary = (
        {
            "ok": bool(audit_report.get("ok")),
            "hard_error_count": len(audit_report.get("hard_errors") or []),
            "soft_warning_count": len(audit_report.get("soft_warnings") or []),
            "hard_errors": list(audit_report.get("hard_errors") or []),
            "soft_warnings": list(audit_report.get("soft_warnings") or []),
            "metrics": dict(audit_report.get("metrics") or {}),
        }
        if audit_report is not None
        else {"ok": True, "skipped": True, "hard_errors": [], "soft_warnings": [], "metrics": {}}
    )

    manifest: Dict[str, Any] = {
        "ok": all_ok,
        "schema_version": SC2.SCHEMA_VERSION,
        "title": str(norm_deck["meta"].get("title") or ""),
        "slug": stem,
        "output_dir": str(out_dir),
        "formats": selected,
        "image_res": str(image_res or "4k").lower(),
        "slide_count": len(norm_deck.get("slides") or []),
        "edge_capture_count": edge_capture_count,
        "edge_capture_sec": edge_capture_sec,
        "total_elapsed_sec": round(time.perf_counter() - t_total_start, 3),
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "files": files_map,
        "artifacts": artifacts,
        "audit": audit_summary,
    }

    manifest_path = out_dir / "export_manifest.json"
    manifest["manifest_path"] = str(manifest_path)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


__all__ = [
    "ALL_EXPORT_FORMATS",
    "DEFAULT_CAPTURE_HEIGHT",
    "DEFAULT_CAPTURE_WIDTH",
    "IMAGE_RES_PRESETS",
    "safe_filename_slug",
    "normalize_export_formats",
    "format_slide_notes_v2",
    "to_v1_compat_deck",
    "capture_v2_slides_png",
    "export_v2_image_pptx",
    "export_v2_word_script",
    "export_all_four_v2",
]
