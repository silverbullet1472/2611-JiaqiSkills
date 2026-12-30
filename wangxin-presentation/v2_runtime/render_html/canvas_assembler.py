# -*- coding: utf-8 -*-
"""将自由画布 HTML 和页内 CSS 安全地装入固定外壳。"""
from __future__ import annotations

import contextlib
from html.parser import HTMLParser
import re
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from v2_runtime.core import schema_v2 as SC2

MediaResolver = Callable[[str], str]

_CSS_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)

# 危险标签/事件清理（禁止在自由画布注入可执行脚本）
_DANGEROUS_RE = re.compile(
    r"<\s*(script|iframe|object|embed)\b[^>]*>.*?<\s*/\s*\1\s*>|"
    r"<\s*(script|iframe|object|embed)\b[^>]*/?>|"
    r"\bon[a-z]+\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+)|"
    r"javascript\s*:",
    re.IGNORECASE | re.DOTALL,
)


class _PlaceholderCheck(HTMLParser):
    def handle_starttag(self, tag, attrs):
        for name, _ in attrs:
            if name in ("data-tool", "data-icon"):
                raise ValueError(f"不支持旧占位符 {name}，请用 HTML 或内联 SVG 实现该处内容。")


def reject_legacy_placeholders(body_html: str) -> None:
    """防止已停用的占位符在导出时变成空白。"""
    if re.search(r"data-(?:tool|icon)\b", body_html, re.I):
        parser = _PlaceholderCheck()
        parser.feed(body_html)
        parser.close()


def sanitize_body_html(raw_html: str) -> str:
    """清除脚本与内联事件处理器，保留自由画布 HTML 与受限 SVG。"""
    if not raw_html:
        return ""
    return _DANGEROUS_RE.sub("", str(raw_html))


def scope_slide_css(raw_css: str, scope_class: str) -> str:
    """为页级 `body_css` 的每个选择器自动添加 `.fc-scope-pXX` 前缀，阻止污染固定外壳。"""
    css = _CSS_COMMENT_RE.sub("", raw_css or "").strip()
    if not css:
        return ""
    prefix = f".{scope_class.lstrip('.')}"

    def _scope_block(text: str) -> str:
        out: List[str] = []
        i = 0
        n = len(text)
        while i < n:
            while i < n and text[i].isspace():
                i += 1
            if i >= n:
                break
            brace = text.find("{", i)
            if brace < 0:
                break
            prelude = text[i:brace].strip()
            depth = 1
            j = brace + 1
            while j < n and depth > 0:
                if text[j] == "{":
                    depth += 1
                elif text[j] == "}":
                    depth -= 1
                j += 1
            inner = text[brace + 1 : j - 1]
            if prelude.startswith("@keyframes") or prelude.startswith("@font-face"):
                out.append(f"{prelude}{{{inner}}}")
            elif prelude.startswith("@"):
                out.append(f"{prelude}{{{_scope_block(inner)}}}")
            else:
                sels = []
                for sel in prelude.split(","):
                    s = sel.strip()
                    if not s:
                        continue
                    if s.startswith(prefix):
                        sels.append(s)
                    elif s in (":root", "html", "body"):
                        sels.append(prefix)
                    else:
                        sels.append(f"{prefix} {s}")
                if sels:
                    out.append(f"{', '.join(sels)}{{{inner}}}")
            i = j
        return "\n".join(out)

    return _scope_block(css)


def get_v2_canvas_base_css() -> str:
    """仅提供外壳字阶和正文安全区，页面样式由 body_css 定义。"""
    return """
/* ── v2 等宽字族中文兜底（防止代码/伪代码中的中文注释在 Windows 下回落至新宋体） ── */
:root,
.slide-stage-root {
  --font-mono: ui-monospace, SFMono-Regular, Menlo, Consolas, "Noto Sans SC", "Source Han Sans SC", "思源黑体 CN", "Source Han Sans CN", "PingFang SC", "Microsoft YaHei", monospace;
}

/* ── v2 正文页单行主标题统一使用思源黑体并定死 24pt（保持 31.6pt 盒高） ── */
.slide .title {
  font-family: var(--font-sans);
  font-size: 24pt;
  line-height: 1.317;
  font-variant-numeric: tabular-nums;
}
.slide.t1 .title::before {
  height: 24pt;
}

/* ── v2 外壳顶部导航条（Nav-1）定死 10pt · 纯灰页脚（Ftr-2）定死 9pt ── */
.nav-s1 .nb-title {
  font-size: 10pt;
}
.slide .ft {
  font-size: 9pt;
}

/* ── v2 自由画布安全区容器（876pt × 384pt，标准舞台 368pt） ── */
.ct.le-mode > .fc-canvas {
  position: relative;
  width: 100%;
  height: 100%;
  box-sizing: border-box;
  overflow: hidden;
  font-family: var(--font-sans);
  font-size: 13pt;
  line-height: 1.5;
  color: var(--ink-body);
}
.fc-canvas, .fc-canvas * {
  box-sizing: border-box;
}
"""


def compute_v2_slide_title_pt(title: str, title_style: int = 1) -> float:
    """v2 正文页单行主标题双端统一字号（锁定 Hdr-1，上限 24pt）。"""
    from v2_runtime.shell import shell_spec as SS
    return SS.fit_title_font_pt(title, 860.0, (24.0, 22.5, 21.0, 19.5, 18.0), max_lines=1, bold=True)


@contextlib.contextmanager
def patch_v2_shell_title_sizes(SS: Any) -> Iterator[None]:
    """只在正文渲染时调整标题字号，退出后恢复。"""
    orig_slide = SS.compute_slide_title_pt
    SS.compute_slide_title_pt = compute_v2_slide_title_pt
    try:
        yield
    finally:
        SS.compute_slide_title_pt = orig_slide


def render_v2_slide_html(
    deck: Dict[str, Any],
    slide: Dict[str, Any],
    *,
    nav_style: Optional[int] = None,
    media_resolver: Optional[MediaResolver] = None,
) -> Tuple[str, str]:
    """渲染单页 HTML，返回 `(slide_html, scoped_css)`。"""
    from v2_runtime.shell import shell_html as SR
    from v2_runtime.shell import shell_spec as SS
    raw_style = deck.get("style") or {}
    locked_style = dict(raw_style)
    locked_style.update(SC2.V2_LOCKED_SHELL_STYLE)
    locked_style["toc_show_page_nums"] = bool(raw_style.get("toc_show_page_nums", True))
    eff_deck = dict(deck)
    eff_deck["style"] = locked_style

    stype = str(slide.get("type") or "content")
    if stype == "cover":
        return SR.render_cover_slide(eff_deck, media_resolver=media_resolver), ""
    if stype == "toc":
        return SR.render_toc_slide(eff_deck, media_resolver=media_resolver), ""
    if stype == "backcover":
        return SR.render_backcover_slide(eff_deck, media_resolver=media_resolver), ""

    page_no = int(slide.get("page") or 1)
    scope_cls = f"fc-scope-p{page_no:02d}"

    body = sanitize_body_html(slide.get("body_html") or "")
    reject_legacy_placeholders(body)
    wrapped_body = f'<div class="fc-canvas {scope_cls}" data-fc-page="{page_no}">{body}</div>'
    scoped_css = scope_slide_css(str(slide.get("body_css") or ""), scope_cls)

    with patch_v2_shell_title_sizes(SS):
        slide_html = SR.render_content_shell(
            eff_deck,
            slide,
            wrapped_body,
            nav_style=1,
            media_resolver=media_resolver,
        )
    return slide_html, scoped_css
