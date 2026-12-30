# -*- coding: utf-8 -*-
"""v2 离线单文件 HTML 演示台生成器（`export_html_deck.py`）。

核心职责：
  1. `render_v2_deck_html()`：通过 `canvas_assembler.render_v2_slide_html` 渲染全部页面，
     注入 W1 语义变量、基础外壳样式、画布安全区与每页作用域隔离 CSS；
     - `inline_media=True` 时自动将外壳与正文 `<img src>` 本地相对路径编码为 base64 Data URI，
       确保离线 HTML 100% 断网可播；
     - 支持 `?slide=N`（1 基页码）与 `?capture=1`（零 UI 纯净 1280×720 抓拍模式），供无头 Edge
       高保真抓取 4K（3840×2160）或 2K/1080P PNG；
     - 内联双屏演示台、分页讲稿、计时、同步批注与缩略图总览。
  2. `export_v2_html_deck()`：**强制执行双层硬门禁**（`audit_deck_v2`），门禁未通过直接阻断导出并
     抛出结构化 `RuntimeError`（仅内部已通过总门禁的调度器允许显式传 `skip_gate=True`）。
"""
from __future__ import annotations

import base64
import hashlib
import html as html_mod
import json
import mimetypes
import pathlib
import re
from typing import Any, Callable, Dict, List, Optional, Union

from v2_runtime.core import palette_v2 as PV2
from v2_runtime.core import schema_v2 as SC2
from v2_runtime.core.speech import extract_slide_speech_fields
from v2_runtime.render_html import canvas_assembler as CA

MediaResolver = Callable[[str], str]

_MIME_FALLBACK: Dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
    ".bmp": "image/bmp",
}

_IMG_SRC_RE = re.compile(
    r"""(<img\b[^>]*?\bsrc\s*=\s*)(?:"([^"]*)"|'([^']*)')""",
    re.IGNORECASE | re.DOTALL,
)
_EXT_URL_RE = re.compile(
    r"""(?:src|href|action)\s*=\s*["']https?://|url\(\s*["']?https?://""",
    re.IGNORECASE,
)


def make_v2_media_resolver(
    mode: str = "inline",
    base_dir: Optional[Union[str, pathlib.Path]] = None,
) -> MediaResolver:
    """构建 v2 媒体路径解析器（内联为 Data URI 或解析为本地文件 URI）。"""
    base = pathlib.Path(base_dir).resolve() if base_dir else None
    cache: Dict[str, str] = {}

    def resolve(src: str) -> str:
        s = (src or "").strip()
        if not s:
            return ""
        if s in cache:
            return cache[s]
        if s.startswith("data:"):
            cache[s] = s
            return s
        if s.lower().startswith(("http:", "https:", "blob:", "file:")):
            if mode == "inline":
                raise ValueError(f"离线演示需使用本地图片文件：{s[:180]}")
            return s

        p = pathlib.Path(s)
        if not p.is_absolute() and base is not None:
            p = base / p
        if not p.is_file():
            if mode == "inline":
                raise FileNotFoundError(f"图片文件不存在：{p}")
            return s

        if mode == "inline":
            ext = p.suffix.lower()
            mime = _MIME_FALLBACK.get(ext) or mimetypes.guess_type(str(p))[0] or "image/png"
            b64 = base64.b64encode(p.read_bytes()).decode("ascii")
            out = f"data:{mime};base64,{b64}"
            cache[s] = out
            return out

        out = p.resolve().as_uri()
        cache[s] = out
        return out

    return resolve


def rewrite_html_img_srcs(html_str: str, resolver: Optional[MediaResolver]) -> str:
    """将正文 HTML 中的本地 `<img src="...">` 按 resolver 统一改写（内联 Data URI 或本地文件 URI）。"""
    if not html_str or resolver is None or "<img" not in html_str.lower():
        return html_str

    def _sub(m: re.Match) -> str:
        prefix = m.group(1)
        raw_src = m.group(2) if m.group(2) is not None else (m.group(3) or "")
        resolved = resolver(html_mod.unescape(raw_src))
        return f'{prefix}"{html_mod.escape(resolved, quote=True)}"'

    return _IMG_SRC_RE.sub(_sub, html_str)


def format_hard_errors_summary(report: Dict[str, Any]) -> str:
    """将门禁硬拦截结果格式化为清晰可读的中文整改摘要。"""
    hard_errors = list(report.get("hard_errors") or [])
    if not hard_errors:
        return "硬门禁校验未通过（未返回具体错误明细）。"
    lines = [f"固定规范硬门禁拦截：共 {len(hard_errors)} 项硬错误，已阻断导出："]
    for idx, err in enumerate(hard_errors[:20], start=1):
        if isinstance(err, dict):
            page = err.get("page")
            pg_lbl = f"P{int(page):02d}" if page else "全局"
            code = str(err.get("code") or "GATE_ERROR")
            msg = str(err.get("message") or err.get("detail") or "")
            hint = str(err.get("hint") or err.get("fix_hint") or "").strip()
            line = f"  {idx}. [{pg_lbl}] {code}: {msg}"
            if hint:
                line += f"（建议：{hint}）"
            lines.append(line)
        else:
            lines.append(f"  {idx}. {err}")
    if len(hard_errors) > 20:
        lines.append(f"  ... 其余 {len(hard_errors) - 20} 项请运行 `cli.py validate` 查看完整报告")
    return "\n".join(lines)


def render_v2_deck_html(
    deck: Dict[str, Any],
    *,
    base_dir: Optional[Union[str, pathlib.Path]] = None,
    inline_media: bool = True,
    embed_woff2: bool = True,
    font_css: Optional[str] = None,
    nav_style: Optional[int] = None,
) -> str:
    """渲染完整的 v2 离线 HTML 演示台文档字符串。

    支持：
      - `?slide=N`（1-based）：直接定位第 N 页；
      - `?capture=1`：零 UI 铬件、1280×720 像素级纯净抓拍模式（专供无头 Edge 4K/2K 截屏）。
    """
    from v2_runtime.shell import shell_html as SR
    from v2_runtime.core import font_manager as FM

    norm = SC2.normalize_deck_v2(deck)
    style = norm["style"]
    meta = norm["meta"]
    slides = norm.get("slides") or []

    if font_css is None:
        resolved_font_css = ""
        if embed_woff2 and style.get("embed_fonts", True):
            try:
                chars = FM.collect_deck_chars(norm)
                resolved_font_css = FM.build_inline_woff2_css(chars, allow_download=False)
            except Exception:
                resolved_font_css = ""
    else:
        resolved_font_css = font_css

    base_css = SR.build_base_slide_css(font_css=resolved_font_css)
    theme_css = PV2.build_v2_theme_style_block(style, scope=":root")
    v2_canvas_css = CA.get_v2_canvas_base_css()

    resolver = make_v2_media_resolver(
        mode="inline" if inline_media else "file",
        base_dir=base_dir,
    )

    slide_blocks: List[str] = []
    scoped_css_list: List[str] = []
    slides_meta: List[Dict[str, Any]] = []

    for idx, sl in enumerate(slides):
        page_no = int(sl.get("page") or (idx + 1))
        try:
            sl_html, sl_css = CA.render_v2_slide_html(
                norm,
                sl,
                nav_style=nav_style,
                media_resolver=resolver,
            )
            if inline_media:
                sl_html = rewrite_html_img_srcs(sl_html, resolver)
        except (ValueError, OSError) as exc:
            raise RuntimeError(f"第 {page_no} 页：{exc}") from exc
        if sl_css:
            scoped_css_list.append(sl_css)

        slide_blocks.append(f'<template class="v2-slide-item" data-page="{page_no}">{sl_html}</template>')
        sp = extract_slide_speech_fields(sl)
        stype = str(sl.get("type") or "content")
        english = style.get("language") == "en"
        default_title = {
            "cover": meta.get("title"),
            "toc": "Contents" if english else "目录",
            "backcover": "Closing" if english else "封底",
        }.get(stype, f"Slide {page_no}" if english else f"第 {page_no} 页")
        slides_meta.append({
            "page": page_no,
            "title": str(sl.get("title") or default_title),
            "speech": sp,
        })

    all_scoped_css = "\n".join(scoped_css_list)
    title = str(meta.get("title") or "学术汇报演示台")
    target = float(meta.get("target_minutes") or 0) or sum(s["speech"]["seconds"] for s in slides_meta) / 60
    payload = {
        "title": title,
        "deckId": hashlib.sha256(json.dumps([slides_meta, target], ensure_ascii=False).encode()).hexdigest()[:16],
        "targetMinutes": target,
        "slides": slides_meta,
    }
    meta_json = json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c")
    player = pathlib.Path(__file__).with_name("player.html").read_text(encoding="utf-8")
    script = pathlib.Path(__file__).with_name("player.js").read_text(encoding="utf-8")
    lang = "en" if style.get("language") == "en" else "zh-CN"
    doc_title = html_mod.escape(title, quote=True)

    return f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<title>{doc_title}</title>
<style id="v2-base-slide-css">
{base_css}
{theme_css}
{v2_canvas_css}
</style>
<style id="v2-scoped-slide-css">
{all_scoped_css}
</style>
{player}
{"".join(slide_blocks)}
<script>
(function() {{
const DECK_DATA = {meta_json};
{script}
}})();
</script>
</body>
</html>
"""


def export_v2_html_deck(
    deck: Dict[str, Any],
    output_path: Union[str, pathlib.Path],
    *,
    base_dir: Optional[Union[str, pathlib.Path]] = None,
    skip_gate: bool = False,
    embed_woff2: bool = True,
) -> Dict[str, Any]:
    """导出 v2 离线单文件 HTML 演示台（出口 ①）。

    强制门禁铁律：除非显式 `skip_gate=True`，否则先运行 `audit_deck_v2`，
    门禁未通过直接抛出 `RuntimeError` 且不写出 HTML 文件。
    """
    norm = SC2.normalize_deck_v2(deck)
    audit_report: Optional[Dict[str, Any]] = None

    if not skip_gate:
        from v2_runtime.audit import audit_deck_v2

        audit_report = audit_deck_v2(deck, base_dir=base_dir)
        if not audit_report.get("ok"):
            raise RuntimeError(format_hard_errors_summary(audit_report))

    html_doc = render_v2_deck_html(
        norm,
        base_dir=base_dir,
        inline_media=True,
        embed_woff2=embed_woff2,
    )

    out_path = pathlib.Path(output_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html_doc, encoding="utf-8")

    woff2_count = html_doc.count("data:font/woff2;base64,")
    ext_urls = len(_EXT_URL_RE.findall(html_doc))
    warnings = []
    if embed_woff2 and norm["style"]["embed_fonts"] and not woff2_count:
        warnings.append("离线 HTML 未能嵌入字体，换机后可能出现换行变化。请检查字体缓存。")

    return {
        "ok": True,
        "path": str(out_path),
        "output_path": str(out_path),
        "slide_count": len(norm.get("slides") or []),
        "slides": len(norm.get("slides") or []),
        "file_size_bytes": out_path.stat().st_size,
        "woff2_embedded": woff2_count > 0,
        "woff2_fonts_count": woff2_count,
        "warnings": warnings,
        "external_urls": ext_urls,
        "audit": audit_report,
    }


__all__ = [
    "extract_slide_speech_fields",
    "format_hard_errors_summary",
    "make_v2_media_resolver",
    "rewrite_html_img_srcs",
    "render_v2_deck_html",
    "export_v2_html_deck",
]
