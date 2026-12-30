# -*- coding: utf-8 -*-
"""v2 第一层硬门禁 · 静态规则拦截器（`static_gate.py`）。

职责（在调起无头 Edge 之前实现毫秒级硬拦截，阻断一切破坏固定规范外壳与视觉红线的输入）：
  1. Schema 2.2 基础结构校验（复用 `schema_v2.validate_deck_structure_v2`）；
  2. 命名空间与壳体隔离校验：
     - `body_css` 禁止定义或覆盖外壳保留选择器（`.slide` / `.s1`..`.s4` / `.cov-*` / `.toc-*` / `.nav-*` / `.nb-*` / `.hd` / `.ft` / `.hrule` / `.ct` / `.pg` / `.meta`），除非严格嵌套在 `.fc-*` 或页作用域 `.fc-scope-*` 内部；
     - `body_html` 禁止在自由画布元素上使用外壳保留类名（`slide` / `nav-s1`..`nav-s4` / `ft` / `hd` / `hrule` / `cov-wrap` / `toc-wrap`）；
  3. 视觉红线与内容静态拦截：
     - 毛玻璃 `backdrop-filter` / `-webkit-backdrop-filter` → `FORBIDDEN_BACKDROP_FILTER`；
     - 正文彩色 Emoji Unicode 区间（豁免几何与数学符号）→ `FORBIDDEN_COLOR_EMOJI`；
     - 非白名单裸彩色 Hex → `RAW_COLORED_HEX`。代码和热图沿用子树色域，插画仅放宽标记范围内的 SVG 图形用色。
"""
from __future__ import annotations

from html.parser import HTMLParser
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from v2_runtime.core import schema_v2 as SC2
from v2_runtime.core.slide_titles import (
    check_slide_title_length,
    check_slide_title_numbering,
)
from v2_runtime.render_html.canvas_assembler import reject_legacy_placeholders

# ── 外壳保留类名与选择器定义 ──

RESERVED_HTML_SHELL_CLASSES: Set[str] = {
    "slide",
    "nav-s1",
    "nav-s2",
    "nav-s3",
    "nav-s4",
    "ft",
    "hd",
    "hrule",
    "cov-wrap",
    "toc-wrap",
}

_RESERVED_CSS_CLASS_RE = re.compile(
    r"\.(?:slide(?:-stage-root)?|s[1-4]|cov-[a-zA-Z0-9_-]*|toc-[a-zA-Z0-9_-]*|"
    r"nav-[a-zA-Z0-9_-]*|nb-[a-zA-Z0-9_-]*|hd|ft|hrule|ct|pg|meta)(?![a-zA-Z0-9_-])"
)
_FC_SCOPE_CLASS_RE = re.compile(r"\.fc-[a-zA-Z0-9_-]+")
_CSS_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)

# ── 毛玻璃禁用检测 ──
_BACKDROP_FILTER_RE = re.compile(
    r"(?:^|[^a-zA-Z0-9_-])(?:-webkit-)?backdrop-filter\s*:\s*([^;}\"']+)",
    re.IGNORECASE,
)

# ── 彩色 Hex 白名单与匹配 ──
_DATA_URI_RE = re.compile(
    r"data:image/[a-zA-Z0-9.+-]+;base64,[A-Za-z0-9+/=\s]+",
    re.IGNORECASE,
)
_CSS_URL_RE = re.compile(r"url\s*\([^)]*\)", re.IGNORECASE)
_HEX_COLOR_RE = re.compile(r"(?<![&\w#])#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})(?![0-9a-fA-F])")

SEMANTIC_HEX_WHITELIST: Set[str] = {
    # 四色族 v2 统一正向绿 / 负向红及浅底描边
    "277A55", "E4F5EB", "B2D8C3",
    "A62534", "FFEBEA", "F3BFBE",
    # 四色族 v2 统一发散色九档（蓝红）
    "0B5394", "3D77B6", "85A8D0", "CAD9EB", "F4F5F8",
    "F1CECE", "DA8C8E", "BC4852", "932031",
    # 历史常用正向语义绿
    "15803D", "166534", "16A34A", "22C55E", "DCFCE7", "ECFDF5", "BBF7D0",
    "047857", "059669", "10B981", "14532D", "1B7F4E", "2E7D32",
    # 历史常用负向语义红
    "B91C1C", "991B1B", "DC2626", "EF4444", "FEE2E2", "FEF2F2", "FECACA",
    "C0392B", "B83B2A", "9B2C2C", "7F1D1D", "C62828",
    # 警示琥珀色
    "B45309", "D97706", "F59E0B", "FEF3C7", "FFFBEB", "FDE68A", "92400E",
}

EXEMPT_COLOR_DOMAINS: Set[str] = {"code-dark", "heatmap-rdbu"}

_ILLUSTRATION_TAGS = {
    "svg", "g", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "stop",
}

_COLOR_ATTRS: Set[str] = {
    "style", "fill", "stroke", "color", "bgcolor", "stop-color", "flood-color", "lighting-color",
}

# ── 彩色 Emoji Unicode 区间（严格豁免常用几何/学术/数学符号） ──
SAFE_ACADEMIC_SYMBOLS: Set[str] = {
    "→", "←", "↑", "↓", "↔", "⇒", "⇐", "⇔",
    "●", "◐", "○", "◆", "◇", "▲", "△", "▼", "▽", "▪", "▫", "▸", "▹",
    "★", "☆", "☐", "☑", "☒", "✓", "✔", "✗", "✘", "❖", "✦", "✧",
    "≥", "≤", "≠", "≈", "×", "÷", "±", "∞", "∑", "∏", "√", "∫", "∂", "∇",
    "Δ", "σ", "μ", "α", "β", "γ", "λ", "θ", "π", "Ω", "ω", "§", "†", "‡", "※", "·", "•",
}

_EXTRA_COLOR_EMOJI_CODEPOINTS: Set[int] = {
    0x2705,  # ✅
    0x2728,  # ✨
    0x274C,  # ❌
    0x274E,  # ❎
    0x2753,  # ❓
    0x2754,  # ❔
    0x2755,  # ❕
    0x2757,  # ❗
    0x2764,  # ❤
    0x2B50,  # ⭐
    0x2B55,  # ⭕
    0x23F0,  # ⏰
    0x23F3,  # ⏳
}

_STRUCT_FIX_HINTS: Dict[str, str] = {
    "EMPTY_SLIDES": "请至少提供 1 页幻灯片（deck.slides 不能为空）。",
    "INVALID_NAV_STYLE": "v2 导航条仅保留 Nav-1，请将 style.nav_style 设为 1 或省略由系统自动填充。",
    "INVALID_SHELL_STYLE": "网信中心外壳为固定版式，请省略外壳选择字段。",
    "INVALID_SLIDE_TYPE": "请将页面 type 修正为 cover / toc / content / backcover 之一。",
    "MISSING_SLIDE_TITLE": "请为该正文页补充 X.Y 小节标题（去前导零章号.节号 + 半角空格 + 小节名，如 '1.1 研究背景与问题'）。",
    "EMPTY_CONTENT_BODY": "请补充正文页 body_html 或删除多余空页。",
    "UNSUPPORTED_TOOLS": "请按原始数据在 body_html 中直接绘制，再移除 tools。",
}


def is_neutral_hex(h6: str) -> bool:
    """判断 6 位大写 Hex 是否为纯白、纯黑、极轻冷灰或中性灰（通道差 <= 28）。"""
    r, g, b = int(h6[0:2], 16), int(h6[2:4], 16), int(h6[4:6], 16)
    return (max(r, g, b) - min(r, g, b)) <= 28


def _is_whitelisted_hex(raw_hex: str) -> bool:
    raw = raw_hex.upper()
    h6 = "".join(c * 2 for c in raw) if len(raw) == 3 else raw
    if h6 == "FFFFFF":
        return True
    if is_neutral_hex(h6):
        return True
    if h6 in SEMANTIC_HEX_WHITELIST:
        return True
    return False


def _scan_hex_tokens(text: str) -> List[str]:
    """扫描一段 CSS/属性值中的非白名单彩色 Hex（自动忽略 base64 data URI 与 url(...)）。"""
    if not text or "#" not in text:
        return []
    cleaned = _DATA_URI_RE.sub("", text)
    cleaned = _CSS_URL_RE.sub("", cleaned)
    bad: List[str] = []
    for m in _HEX_COLOR_RE.finditer(cleaned):
        raw = m.group(1).upper()
        if _is_whitelisted_hex(raw):
            continue
        tok = f"#{raw}"
        if tok not in bad:
            bad.append(tok)
    return bad


def _iter_css_rules(raw_css: str) -> List[Tuple[str, str]]:
    """迭代解析 CSS 规则为 `(selector_prelude, declaration_body)`（递归进入 @media/@supports）。"""
    css = _CSS_COMMENT_RE.sub("", raw_css or "").strip()
    if not css:
        return []
    rules: List[Tuple[str, str]] = []

    def _walk(text: str) -> None:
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
                pass
            elif prelude.startswith("@"):
                _walk(inner)
            else:
                rules.append((prelude, inner))
            i = j

    _walk(css)
    return rules


def _selector_targets_shell(selector: str) -> Optional[str]:
    """检查单个 CSS 选择器是否企图命中外壳保留类（若严格嵌套在 `.fc-*` 下则放行）。"""
    # 按组合符（空格 / > / + / ~）拆分为复合选择器片段
    segments = [seg.strip() for seg in re.split(r"[\s>+~]+", selector.strip()) if seg.strip()]
    inside_fc_scope = False
    for seg in segments:
        res_m = _RESERVED_CSS_CLASS_RE.search(seg)
        if res_m and not inside_fc_scope:
            return res_m.group(0)
        if _FC_SCOPE_CLASS_RE.search(seg) and not res_m:
            inside_fc_scope = True
    return None


def check_css_namespace(body_css: str, page: int) -> List[Dict[str, Any]]:
    """校验页级 `body_css` 命名空间，禁止越权覆写固定规范外壳选择器。"""
    errors: List[Dict[str, Any]] = []
    if not body_css or not body_css.strip():
        return errors

    offenders: List[str] = []
    for prelude, _body in _iter_css_rules(body_css):
        for sel in prelude.split(","):
            s = sel.strip()
            if not s:
                continue
            hit = _selector_targets_shell(s)
            if hit:
                desc = f"{s} ({hit})"
                if desc not in offenders:
                    offenders.append(desc)

    if offenders:
        errors.append({
            "code": "SHELL_CSS_NAMESPACE_VIOLATION",
            "page": page,
            "layer": "static",
            "message": f"第 {page} 页 body_css 试图覆盖固定规范外壳保留选择器：{', '.join(offenders[:5])}",
            "fix_hint": "请移除对外壳保留类名（.slide/.s1-.s4/.cov-*/.toc-*/.nav-*/.nb-*/.hd/.ft/.hrule/.ct/.pg/.meta）的样式定义，仅在 .fc-* 自定义命名空间内编写样式。",
            "detail": {"selectors": offenders},
        })
    return errors


_HTML_VOID_TAGS: Set[str] = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}


class _HtmlStaticInspector(HTMLParser):
    """单趟解析正文，采集外壳类名、颜色和可见文字。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.shell_class_hits: List[str] = []
        self.raw_hex_hits: List[str] = []
        self.text_segments: List[str] = []
        self.style_blocks: List[str] = []

        self._tag_stack: List[str] = []
        self._color_stack: List[Tuple[bool, bool, bool]] = [(False, False, False)]
        self._in_style_or_script: int = 0

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        is_void = t in _HTML_VOID_TAGS
        attr_map = {k.lower(): (v or "") for k, v in attrs}

        # 1. 外壳保留类检查
        cls_val = attr_map.get("class", "")
        cls_tokens = [c.strip() for c in cls_val.split() if c.strip()]
        for tok in cls_tokens:
            if tok in RESERVED_HTML_SHELL_CLASSES:
                if tok not in self.shell_class_hits:
                    self.shell_class_hits.append(tok)

        # 2. 代码与热图沿用原有豁免。插画仅从 SVG 或其中的组开启，定量图优先。
        domain = attr_map.get("data-color-domain", "").strip().lower()
        exempt, chart, illustration = self._color_stack[-1]
        exempt = exempt or domain in EXEMPT_COLOR_DOMAINS
        chart = chart or "data-chart" in attr_map or "data-chart-id" in attr_map
        if domain == "illustration" and (t == "svg" or (t == "g" and "svg" in self._tag_stack)):
            illustration = True
        if t == "foreignobject":
            illustration = False
        if not is_void:
            self._color_stack.append((exempt, chart, illustration))

        # 3. 内联颜色属性非白名单 Hex 检查
        if not exempt and not (illustration and not chart and t in _ILLUSTRATION_TAGS):
            for attr_name in _COLOR_ATTRS:
                val = attr_map.get(attr_name, "")
                if val:
                    for hx in _scan_hex_tokens(val):
                        if hx not in self.raw_hex_hits:
                            self.raw_hex_hits.append(hx)

        # 4. 文本上下文栈
        if not is_void:
            self._tag_stack.append(t)
            if t in ("style", "script"):
                self._in_style_or_script += 1

    def handle_startendtag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in _HTML_VOID_TAGS:
            return
        if self._tag_stack:
            popped = self._tag_stack.pop()
            if popped in ("style", "script") and self._in_style_or_script > 0:
                self._in_style_or_script -= 1
            self._color_stack.pop()

    def handle_data(self, data: str) -> None:
        if not data:
            return
        cur_tag = self._tag_stack[-1] if self._tag_stack else ""
        if cur_tag == "style":
            self.style_blocks.append(data)
            return
        if self._in_style_or_script > 0:
            return
        txt = data.strip()
        if not txt:
            return
        self.text_segments.append(txt)


def _format_shell_class_errors(shell_class_hits: List[str], page: int) -> List[Dict[str, Any]]:
    if not shell_class_hits:
        return []
    return [{
        "code": "SHELL_HTML_CLASS_VIOLATION",
        "page": page,
        "layer": "static",
        "message": f"第 {page} 页 body_html 使用了外壳保留类名：{', '.join(shell_class_hits)}",
        "fix_hint": "请将自由画布内的元素类名改为 .fc-* 前缀，严禁复用外壳保留类名（slide/nav-s1..4/ft/hd/hrule/cov-wrap/toc-wrap）。",
        "detail": {"classes": list(shell_class_hits)},
    }]


def check_html_shell_classes(body_html: str, page: int) -> List[Dict[str, Any]]:
    """检查 `body_html` 是否使用了固定规范外壳保留类名。"""
    insp = _HtmlStaticInspector()
    insp.feed(_HTML_COMMENT_RE.sub("", body_html or ""))
    return _format_shell_class_errors(insp.shell_class_hits, page)


def check_forbidden_backdrop_filter(body_html: str, body_css: str, page: int) -> List[Dict[str, Any]]:
    """静态检查 `body_html` 与 `body_css` 中是否出现毛玻璃 `backdrop-filter`。"""
    hits: List[str] = []
    css_clean = _CSS_COMMENT_RE.sub("", body_css or "")
    for m in _BACKDROP_FILTER_RE.finditer(css_clean):
        val = m.group(1).strip().lower()
        if val not in ("none", "initial", "unset"):
            hits.append(m.group(0).strip())

    html_clean = _HTML_COMMENT_RE.sub("", body_html or "")
    for m in _BACKDROP_FILTER_RE.finditer(html_clean):
        val = m.group(1).strip().lower()
        if val not in ("none", "initial", "unset"):
            tok = m.group(0).strip()
            if tok not in hits:
                hits.append(tok)

    if not hits:
        return []
    return [{
        "code": "FORBIDDEN_BACKDROP_FILTER",
        "page": page,
        "layer": "static",
        "message": f"第 {page} 页使用了明确禁用的毛玻璃属性 backdrop-filter（{hits[0]}）。",
        "fix_hint": "请移除 backdrop-filter 和 -webkit-backdrop-filter，使用纯色背景。",
        "detail": {"matches": hits},
    }]


def _is_forbidden_emoji_char(ch: str) -> bool:
    if ch in SAFE_ACADEMIC_SYMBOLS:
        return False
    cp = ord(ch)
    if 0x1F300 <= cp <= 0x1FAFF:
        return True
    if 0x1F000 <= cp <= 0x1F0FF or 0x1F1E0 <= cp <= 0x1F1FF:
        return True
    if 0x2600 <= cp <= 0x26FF:
        return True
    if cp in _EXTRA_COLOR_EMOJI_CODEPOINTS:
        return True
    return False


def check_color_emoji(text: str, page: int) -> List[Dict[str, Any]]:
    """检测正文文本中的彩色 Emoji 字符（自动豁免几何与数学学术符号）。"""
    found: List[str] = []
    for ch in text or "":
        if _is_forbidden_emoji_char(ch):
            if ch not in found:
                found.append(ch)
    if not found:
        return []
    return [{
        "code": "FORBIDDEN_COLOR_EMOJI",
        "page": page,
        "layer": "static",
        "message": f"第 {page} 页正文包含禁止使用的彩色 Emoji：{''.join(found[:8])}",
        "fix_hint": "请删去彩色 Emoji。需要图标时可自绘 SVG 或使用几何符号。",
        "detail": {"emojis": found},
    }]


def _format_raw_hex_errors(insp: _HtmlStaticInspector, body_css: str, page: int) -> List[Dict[str, Any]]:
    bad_hex: List[str] = list(insp.raw_hex_hits)

    # 扫描 body_css 以及 body_html 内嵌 <style> 块的声明值（跳过选择器，防误扫 #id）
    all_css_sources = [body_css or ""] + list(insp.style_blocks)
    for css_src in all_css_sources:
        for _prelude, decl_body in _iter_css_rules(css_src):
            for hx in _scan_hex_tokens(decl_body):
                if hx not in bad_hex:
                    bad_hex.append(hx)

    if not bad_hex:
        return []
    return [{
        "code": "RAW_COLORED_HEX",
        "page": page,
        "layer": "static",
        "message": f"第 {page} 页包含非白名单裸写彩色 Hex：{', '.join(bad_hex[:8])}",
        "fix_hint": '正文、图表和样式表使用主题变量，如 var(--brand-primary)。插画需要固有色时，在 SVG 或其中的 g 上标记 data-color-domain="illustration"，将颜色写在图形的 fill、stroke 等属性中。',
        "detail": {"hex_colors": bad_hex},
    }]


def check_raw_colored_hex(body_html: str, body_css: str, page: int) -> List[Dict[str, Any]]:
    """静态检查 `body_html` 与 `body_css` 中的非白名单裸写彩色 Hex。"""
    insp = _HtmlStaticInspector()
    insp.feed(_HTML_COMMENT_RE.sub("", body_html or ""))
    return _format_raw_hex_errors(insp, body_css, page)


def run_static_gate(deck: Dict[str, Any]) -> Dict[str, Any]:
    """执行 Layer 1 静态硬门禁校验，返回统一格式结果字典。"""
    raw_style = dict(deck.get("style") or {})
    norm_deck = SC2.normalize_deck_v2(deck)
    hard_errors: List[Dict[str, Any]] = []
    soft_warnings: List[Dict[str, Any]] = []
    per_slide: List[Dict[str, Any]] = []

    # 1. Schema 2.2 基础结构校验（基于未覆写的 raw_style 拦截非法外壳参数）
    struct_errs, struct_warns = SC2.validate_deck_structure_v2(norm_deck, raw_style=raw_style)
    for err in struct_errs:
        code = str(err.get("code") or "SCHEMA_ERROR")
        hard_errors.append({
            "code": code,
            "page": int(err.get("page") or 0),
            "layer": "static",
            "message": str(err.get("message") or ""),
            "fix_hint": _STRUCT_FIX_HINTS.get(code, "请按 v2 Schema 规范修正该结构错误。"),
        })
    for warn in struct_warns:
        soft_warnings.append({
            "code": str(warn.get("code") or "SCHEMA_WARNING"),
            "page": int(warn.get("page") or 0),
            "message": str(warn.get("message") or ""),
        })

    has_sections = bool(norm_deck.get("sections"))
    chapter_title_state: Dict[int, Dict[str, Any]] = {}

    # 2. 逐页执行命名空间、壳体隔离与视觉红线静态检查
    for slide in norm_deck.get("slides") or []:
        if str(slide.get("type") or "") != "content":
            continue
        page = int(slide.get("page") or 0)
        body_html = str(slide.get("body_html") or "")
        body_css = str(slide.get("body_css") or "")
        title_text = str(slide.get("title") or "")
        expected_sec: Optional[int] = None
        if has_sections and slide.get("sec") is not None:
            try:
                sec_val = int(slide.get("sec"))
                if sec_val > 0:
                    expected_sec = sec_val
            except (TypeError, ValueError):
                expected_sec = None

        # 复用壳体类名、Hex 和文本节点检查结果
        insp = _HtmlStaticInspector()
        insp.feed(_HTML_COMMENT_RE.sub("", body_html))

        slide_errors: List[Dict[str, Any]] = []
        slide_errors.extend(check_slide_title_length(title_text, page))
        slide_errors.extend(
            check_slide_title_numbering(
                title_text,
                page,
                expected_sec=expected_sec,
                chapter_state=chapter_title_state,
            )
        )
        slide_errors.extend(check_css_namespace(body_css, page))
        slide_errors.extend(_format_shell_class_errors(insp.shell_class_hits, page))
        slide_errors.extend(check_forbidden_backdrop_filter(body_html, body_css, page))
        slide_errors.extend(_format_raw_hex_errors(insp, body_css, page))

        all_visible_text = title_text + "\n" + "\n".join(insp.text_segments)
        slide_errors.extend(check_color_emoji(all_visible_text, page))
        try:
            reject_legacy_placeholders(body_html)
        except ValueError as exc:
            slide_errors.append({
                "code": "UNSUPPORTED_PLACEHOLDER",
                "page": page,
                "layer": "static",
                "message": f"第 {page} 页：{exc}",
                "fix_hint": "请根据原始内容改写为 HTML 或内联 SVG。",
            })

        hard_errors.extend(slide_errors)
        per_slide.append({
            "page": page,
            "id": str(slide.get("id") or f"p{page:02d}"),
            "static_ok": len(slide_errors) == 0,
            "static_error_codes": [e["code"] for e in slide_errors],
        })

    return {
        "ok": len(hard_errors) == 0,
        "hard_errors": hard_errors,
        "soft_warnings": soft_warnings,
        "per_slide": per_slide,
    }
