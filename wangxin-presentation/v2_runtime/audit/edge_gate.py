# -*- coding: utf-8 -*-
"""v2 第二层硬门禁 · 无头 Edge 正文渲染检查（`edge_gate.py`）。

职责：
  通过本机 Microsoft Edge（`--headless=new --dump-dom`）在固定外壳（`Nav-1`）下渲染
  全部正文页，采集全量计算样式与布局实测数据：

  【硬拦截（Hard Intercepts）】
    1. `FONT_SIZE_TOO_SMALL`：
       - 正文 DOM 与图解 SVG 真实物理字号 `< 10.85pt`（11pt 底线 − 0.15pt 容差）；
       - 已标记的定量统计图表（如 `[data-chart]`）真实物理字号 `< 9.85pt`（10pt 底线 − 0.15pt 容差）；
       - SVG 物理 pt 严格按 `parseFloat(cs.fontSize) * Math.min(rect.width / vbW, rect.height / vbH) * 0.75` 换算；
       - `fix_hint` 固定明确告知：“请通过删字、减条目或拆页解决，严禁通过缩小字号绕过门禁。”
    2. `CANVAS_OVERFLOW`：
       - `.fc-canvas` `scrollHeight > clientHeight + 2` 或 `scrollWidth > clientWidth + 2`；
       - 可见子元素外接矩形超出 `.fc-canvas` 右侧或底边 `> 4px`；
       - 在 `Nav-1`（`876×384pt`，标准舞台 `876×368pt`）下实测零溢出。
    3. `BROKEN_IMAGE`：任意 `<img>` 存在 `!img.complete || img.naturalWidth === 0`。
    4. `FORBIDDEN_BACKDROP_FILTER`：任意元素计算样式 `backdropFilter !== 'none'`。

  对缺失的颜色变量、图表线条与数字标注相交、字数过多给出软提示。
"""
from __future__ import annotations

import html as html_mod
import json
import pathlib
import re
import shutil
import subprocess
import tempfile
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from v2_runtime.core import schema_v2 as SC2
from v2_runtime.core import spec as SPEC
from v2_runtime.render_html import canvas_assembler as CA

EDGE_CANDIDATES: Tuple[str, ...] = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)

FONT_FLOOR_FIX_HINT = "请通过删字、减条目或拆页解决，严禁通过缩小字号绕过门禁。"

_MONO_TOKENS = (
    "monospace", "ui-monospace", "sfmono", "mono", "consolas", "menlo",
    "courier", "fira code", "jetbrains", "cascadia", "source code",
)
_SANS_TOKENS = (
    "sans-serif", "sans", "黑体", "思源黑", "yahei", "微软雅黑", "pingfang", "苹方",
    "helvetica", "arial", "inter", "roboto", "segoe", "dengxian", "等线", "yuanti", "圆体",
    "hiragino", "heiti", "noto sans", "source han sans",
)
_SERIF_TOKENS = (
    "serif", "宋体", "思源宋", "simsun", "songti", "nsimsun", "stsong",
    "fangsong", "仿宋", "kaiti", "楷体", "georgia", "times", "garamond",
    "cambria", "palatino", "baskerville", "didot", "noto serif", "source han serif",
)

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_LATIN_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:[._'\-][A-Za-z0-9]+)*")


def classify_first_font_family(font_family_str: str) -> str:
    """严格仅依据 `font-family` 的首个字族令牌分类为 `'serif' | 'sans' | 'mono'`。

    绝对禁止对完整 `font_family_str` 做 `'serif' in font_family` 判断（会误把 `sans-serif` 判成宋体）。
    """
    raw = str(font_family_str or "").strip()
    if not raw:
        return "sans"
    first = raw.split(",", 1)[0].strip().strip("'\"").strip().lower()
    if not first:
        return "sans"

    # 1. 等宽字体优先
    for tok in _MONO_TOKENS:
        if tok in first:
            return "mono"

    # 2. 无衬线（黑体）必须在衬线（宋体）之前判定，防止 "sans-serif" 被 "serif" 子串误杀
    for tok in _SANS_TOKENS:
        if tok in first:
            return "sans"

    # 3. 衬线（宋体）
    for tok in _SERIF_TOKENS:
        if tok in first:
            return "serif"

    return "sans"


def find_edge_binary() -> str:
    """定位本机可用 Chromium 内核浏览器（Edge/Chrome/Chromium），复用统一探测入口。"""
    from v2_runtime.core import env_check as EC

    found = EC.find_browser_executable()
    if found:
        return found
    raise RuntimeError("未检测到本机 Chromium 内核浏览器（Edge/Chrome/Chromium），无法执行无头排版门禁。")


def _build_local_font_face_css() -> str:
    """若本机缓存有思源宋黑静态字体，则以 file:/// 声明 @font-face（零子集化开销）。"""
    try:
        from v2_runtime.core import font_manager as FM
        cache_dir = pathlib.Path(FM.get_font_cache_dir())
        specs = getattr(FM, "FONT_SPECS", {}) or {}
        rules: List[str] = []
        for _key, spec in specs.items():
            fname = spec.get("filename") or ""
            family = spec.get("family") or ""
            weight = spec.get("weight") or 400
            fpath = cache_dir / fname
            if fname and family and fpath.is_file():
                fmt = "opentype" if fpath.suffix.lower() == ".otf" else "truetype"
                rules.append(
                    f'@font-face{{font-family:"{family}";font-weight:{weight};'
                    f'font-style:normal;font-display:block;src:url("{fpath.as_uri()}") format("{fmt}");}}'
                )
        return "\n".join(rules)
    except Exception:
        return ""


def _make_media_resolver(base_dir: Optional[pathlib.Path]):
    if base_dir is None:
        return None
    root = base_dir.resolve()

    def _resolve(src: str) -> str:
        s = str(src or "").strip()
        if not s:
            return ""
        if re.match(r"^(?:data:|https?:|file:|blob:)", s, re.IGNORECASE):
            return s
        p = pathlib.Path(s)
        if not p.is_absolute():
            p = (root / p).resolve()
        return p.as_uri() if p.exists() else s

    return _resolve


def _count_text_words(text: str) -> int:
    """统计页面正文词/字数（中文按单字计数，英文与数字词组按词计数）。"""
    if not text:
        return 0
    cjk = len(_CJK_RE.findall(text))
    latin = len(_LATIN_WORD_RE.findall(text))
    return cjk + latin


_CHART_MIN = SPEC.CHART_MIN_FONT_PT
_CANVAS_MIN = SPEC.CANVAS_MIN_FONT_PT
_CHART_FLOOR = round(_CHART_MIN - SPEC.EDGE_FONT_TOL_PT, 2)
_CANVAS_FLOOR = round(_CANVAS_MIN - SPEC.EDGE_FONT_TOL_PT, 2)

_EDGE_PROBE_JS = (r"""
<script>
// 缺少颜色变量时，浏览器可能把填色变成黑色，或直接丢掉整条描边。
// 只查直接引用，带回退值的 var() 让浏览器自行处理。变量按所在元素的作用域解析。
function missingPaintVars(canvas, page) {
  const missing = new Map();
  const paints = ['fill', 'stroke', 'color', 'background', 'background-color', 'stop-color'];
  function inspect(el, prop, value) {
    const match = value && value.match(/^\s*var\(\s*(--[\w-]+)\s*\)\s*$/i);
    if (!match || missing.has(match[1])) return;
    const cs = getComputedStyle(el);
    const name = match[1];
    if (cs.getPropertyValue(name) || cs.display === 'none' || cs.visibility !== 'visible') return;
    // 测量结束后只在审计文档中临时补色，交给浏览器判断声明是否已被覆盖。
    const before = cs.getPropertyValue(prop);
    const root = document.documentElement.style;
    try {
      root.setProperty(name, before === 'rgb(1, 1, 1)' ? 'white' : 'rgb(1, 1, 1)');
      if (cs.getPropertyValue(prop) !== before) missing.set(name, {name, property: prop, element: el.localName});
    } finally {
      root.removeProperty(name);
    }
  }
  for (const el of canvas.querySelectorAll('[style], [fill], [stroke], [color], [stop-color]')) {
    if (!(el.style instanceof CSSStyleDeclaration)) continue;
    for (const prop of paints) {
      inspect(el, prop, el.style.getPropertyValue(prop) || el.getAttribute(prop));
    }
  }
  const sheet = document.getElementById('audit-style-' + page)?.sheet;
  for (const rule of sheet?.cssRules || []) {
    if (!(rule instanceof CSSStyleRule) || !rule.style.cssText.includes('var(')) continue;
    const matches = Array.from(canvas.querySelectorAll(rule.selectorText));
    if (canvas.matches(rule.selectorText)) matches.push(canvas);
    for (const el of matches) {
      for (const prop of paints) inspect(el, prop, rule.style.getPropertyValue(prop));
    }
  }
  return Array.from(missing.values());
}

// 按 SVG 视口的 CSS 像素查实际笔画，避免用斜线的矩形包围盒误判。
// 略去字框上下留白和细网格线。遮盖关系、刻意穿插等仍须看成页判断。
function chartLabelCrossings(svg) {
  if (typeof svg.getIntersectionList !== 'function') return [];
  const frame = svg.getBoundingClientRect();
  const hits = [];
  for (const text of svg.querySelectorAll('text')) {
    const label = text.textContent.trim();
    const b = text.getBoundingClientRect();
    if (!/\d/.test(label) || !b.width || !b.height || getComputedStyle(text).visibility !== 'visible') continue;
    const r = svg.createSVGRect();
    r.x = b.left - frame.left;
    r.y = b.top - frame.top + b.height * 0.2;
    r.width = b.width;
    r.height = b.height * 0.6;
    const crossed = Array.from(svg.getIntersectionList(r, null)).some(el => {
      if (!el.matches('line, polyline, path')) return false;
      const cs = getComputedStyle(el);
      const m = el.getScreenCTM();
      return m && cs.stroke !== 'none' && +cs.opacity > 0 && +cs.strokeOpacity > 0 &&
        Math.hypot(m.a, m.b) * parseFloat(cs.strokeWidth) >= 2;
    });
    if (crossed) hits.push(label.slice(0, 36));
  }
  return hits;
}

async function runV2EdgeProbe() {
  try {
    if (document.fonts && document.fonts.ready) {
      await Promise.race([
        document.fonts.ready,
        new Promise(r => setTimeout(r, 2500))
      ]);
    }
  } catch (e) {}

  const PX_TO_PT = 0.75;
  const wraps = Array.from(document.querySelectorAll('.audit-slide-wrap'));
  const results = [];

  for (const wrap of wraps) {
    const page = parseInt(wrap.dataset.auditPage || '0', 10);
    const nav = parseInt(wrap.dataset.auditNav || '1', 10);
    const canvas = wrap.querySelector('.fc-canvas');
    if (!canvas) {
      results.push({ page, nav, missing_canvas: true });
      continue;
    }

    const cRect = canvas.getBoundingClientRect();
    const fontIssues = [];
    const backdropIssues = [];
    const brokenImages = [];
    const protrusions = [];
    const typoSamples = [];
    const textChunks = [];
    const chartCrossings = new Set();
    let minDomPt = 999;
    let minSvgPt = 999;

    // 1. 检查 DOM 文本节点（非 SVG）
    const walker = document.createTreeWalker(canvas, NodeFilter.SHOW_TEXT);
    let tn;
    while ((tn = walker.nextNode())) {
      const txt = (tn.nodeValue || '').trim();
      if (!txt) continue;
      const el = tn.parentElement;
      if (!el) continue;
      if (el.closest('svg, style, script')) continue;
      const cs = getComputedStyle(el);
      if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) continue;
      const r = el.getBoundingClientRect();
      if (r.width === 0 && r.height === 0) continue;

      const pt = parseFloat(cs.fontSize) * PX_TO_PT;
      if (pt < minDomPt) minDomPt = pt;

      const inChart = Boolean(el.closest('[data-chart], [data-chart-id]'));
      const floorPt = inChart ? __CHART_MIN__ : __CANVAS_MIN__;
      const threshold = inChart ? __CHART_FLOOR__ : __CANVAS_FLOOR__;
      if (pt < threshold) {
        fontIssues.push({
          kind: 'dom',
          pt: Number(pt.toFixed(2)),
          floor_pt: floorPt,
          in_chart: inChart,
          text: txt.slice(0, 36),
          tag: el.tagName,
          cls: typeof el.className === 'string' ? el.className : '',
        });
      }

      textChunks.push(txt);
      if (!inChart && !el.closest('[data-color-domain="code-dark"], [data-pptx-mode="raster-4k"]')) {
        typoSamples.push({ pt: Math.round(pt * 2) / 2, font_family: cs.fontFamily });
      }
    }

    // 2. 检查 SVG 文本节点（真实物理 pt 换算：fontSize * Math.min(rect.width/vbW, rect.height/vbH) * 0.75）
    for (const svg of canvas.querySelectorAll('svg')) {
      const sCs = getComputedStyle(svg);
      if (sCs.display === 'none' || sCs.visibility === 'hidden' || parseFloat(sCs.opacity) === 0) continue;
      const rect = svg.getBoundingClientRect();
      const vbAttr = svg.getAttribute('viewBox');
      let vbW = 0, vbH = 0;
      if (vbAttr) {
        const parts = vbAttr.trim().split(/[\s,]+/).map(Number);
        if (parts.length === 4 && parts[2] > 0 && parts[3] > 0) {
          vbW = parts[2];
          vbH = parts[3];
        }
      }
      const hasVbScale = vbW > 0 && vbH > 0 && rect.width > 0 && rect.height > 0;
      const svgScale = hasVbScale ? Math.min(rect.width / vbW, rect.height / vbH) : 1.0;
      const inChart = Boolean(svg.closest('[data-chart], [data-chart-id]'));
      if (inChart) {
        for (const label of chartLabelCrossings(svg)) chartCrossings.add(label);
      }
      const floorPt = inChart ? __CHART_MIN__ : __CANVAS_MIN__;
      const threshold = inChart ? __CHART_FLOOR__ : __CANVAS_FLOOR__;

      function inspectSvgTextNode(nodeEl, textStr) {
        const t = (textStr || '').trim();
        if (!t) return;
        const cs = getComputedStyle(nodeEl);
        if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) return;
        const realPt = hasVbScale
          ? (parseFloat(cs.fontSize) * svgScale * PX_TO_PT)
          : (parseFloat(cs.fontSize) * PX_TO_PT);
        if (realPt < minSvgPt) minSvgPt = realPt;
        if (realPt < threshold) {
          fontIssues.push({
            kind: 'svg',
            pt: Number(realPt.toFixed(2)),
            floor_pt: floorPt,
            in_chart: inChart,
            raw_font_size: nodeEl.getAttribute('font-size') || cs.fontSize,
            svg_scale: Number(svgScale.toFixed(4)),
            text: t.slice(0, 36),
          });
        }
        textChunks.push(t);
      }

      for (const tEl of svg.querySelectorAll('text')) {
        const tspans = Array.from(tEl.querySelectorAll('tspan'));
        if (tspans.length === 0) {
          inspectSvgTextNode(tEl, tEl.textContent);
        } else {
          // 分别检查直接文本节点与各 tspan（避免漏掉 tspan 单独缩字号）
          let directTxt = '';
          for (const child of tEl.childNodes) {
            if (child.nodeType === Node.TEXT_NODE) directTxt += child.nodeValue || '';
          }
          if (directTxt.trim()) inspectSvgTextNode(tEl, directTxt);
          for (const ts of tspans) {
            inspectSvgTextNode(ts, ts.textContent);
          }
        }
      }
    }

    // 3. 检查越界与毛玻璃
    const scrollOvW = Math.max(0, Math.round(canvas.scrollWidth - canvas.clientWidth));
    const scrollOvH = Math.max(0, Math.round(canvas.scrollHeight - canvas.clientHeight));

    for (const el of canvas.querySelectorAll('*')) {
      const isSvgInner = (el instanceof SVGElement) && el.tagName.toLowerCase() !== 'svg';
      if (isSvgInner) continue;
      const tag = el.tagName.toUpperCase();
      if (tag === 'STYLE' || tag === 'SCRIPT') continue;
      const cs = getComputedStyle(el);
      if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) continue;
      const r = el.getBoundingClientRect();
      if (r.width <= 0.5 || r.height <= 0.5) continue;

      // 3a. 放大原件时，显式整块导出的取景框会裁掉框外图像。框本身和文字仍逐个检查。
      let right = r.right, bottom = r.bottom;
      const frame = tag === 'IMG' ? el.parentElement : null;
      if (frame && frame.matches('[data-pptx-mode="raster-4k"]') &&
          el.offsetParent === frame && ['hidden', 'clip'].includes(getComputedStyle(frame).overflow)) {
        const clip = frame.getBoundingClientRect();
        if (r.left < clip.right && r.top < clip.bottom && r.right > clip.left && r.bottom > clip.top) {
          right = Math.min(right, clip.right);
          bottom = Math.min(bottom, clip.bottom);
        }
      }
      const overRight = right - cRect.right;
      const overBottom = bottom - cRect.bottom;
      if (overRight > 4.0 || overBottom > 4.0) {
        if (protrusions.length < 8) {
          protrusions.push({
            tag: el.tagName,
            cls: typeof el.className === 'string' ? el.className : '',
            over_right: Number(Math.max(0, overRight).toFixed(1)),
            over_bottom: Number(Math.max(0, overBottom).toFixed(1)),
          });
        }
      }

      if (el instanceof SVGElement) continue;

      // 3b. 毛玻璃 backdrop-filter
      const bf = cs.backdropFilter || cs.webkitBackdropFilter || 'none';
      if (bf && bf !== 'none') {
        backdropIssues.push({
          tag: el.tagName,
          cls: typeof el.className === 'string' ? el.className : '',
          value: bf,
        });
      }
    }

    // 4. 检查图片加载
    const imgs = Array.from(canvas.querySelectorAll('img'));
    for (const img of imgs) {
      if (!img.complete || img.naturalWidth === 0) {
        brokenImages.push(img.getAttribute('src') || 'broken-img');
      }
    }

    const overflowed = scrollOvW > 2 || scrollOvH > 2 || protrusions.length > 0;

    const distinctPts = Array.from(new Set(typoSamples.map(x => x.pt))).sort((a, b) => a - b);

    results.push({
      page,
      nav,
      canvas_w: Number(cRect.width.toFixed(1)),
      canvas_h: Number(cRect.height.toFixed(1)),
      min_dom_pt: minDomPt === 999 ? null : Number(minDomPt.toFixed(2)),
      min_svg_pt: minSvgPt === 999 ? null : Number(minSvgPt.toFixed(2)),
      font_issues: fontIssues.slice(0, 12),
      font_issue_count: fontIssues.length,
      scroll_overflow_w: scrollOvW,
      scroll_overflow_h: scrollOvH,
      protrusions,
      overflowed,
      broken_images: brokenImages,
      backdrop_issues: backdropIssues.slice(0, 6),
      missing_paints: missingPaintVars(canvas, page),
      chart_crossings: Array.from(chartCrossings).slice(0, 8),
      text_full: textChunks.join(' '),
      typo_samples: typoSamples,
      distinct_pts: distinctPts,
    });
  }

  const pre = document.createElement('pre');
  pre.id = 'v2-edge-audit-report';
  pre.textContent = JSON.stringify({ slides: results });
  document.body.appendChild(pre);
}

window.addEventListener('load', () => {
  runV2EdgeProbe();
});
</script>
""".replace("__CHART_MIN__", str(_CHART_MIN))
   .replace("__CANVAS_MIN__", str(_CANVAS_MIN))
   .replace("__CHART_FLOOR__", str(_CHART_FLOOR))
   .replace("__CANVAS_FLOOR__", str(_CANVAS_FLOOR)))


def _build_edge_harness_html(
    norm_deck: Dict[str, Any],
    *,
    check_navs: Sequence[int],
    base_dir: Optional[pathlib.Path] = None,
) -> Tuple[str, List[Dict[str, Any]]]:
    """构建无头 Edge 实测单文件 HTML（按 `check_navs` 渲染全部正文页）。"""
    from v2_runtime.shell import shell_html as SR
    from v2_runtime.core import palette_v2 as PV2
    style = norm_deck.get("style") or {}
    theme_css = PV2.build_v2_theme_style_block(style, scope=":root")
    font_css = _build_local_font_face_css()
    base_css = SR.build_base_slide_css(font_css=font_css)
    v2_css = CA.get_v2_canvas_base_css()

    media_resolver = _make_media_resolver(base_dir)
    content_slides = [s for s in (norm_deck.get("slides") or []) if str(s.get("type") or "") == "content"]

    scoped_css_by_page: Dict[int, str] = {}
    slide_blocks: List[str] = []
    render_errors: List[Dict[str, Any]] = []

    for nav in check_navs:
        for slide in content_slides:
            page_no = int(slide.get("page") or 0)
            try:
                slide_html, scoped_css = CA.render_v2_slide_html(
                    norm_deck,
                    slide,
                    nav_style=int(nav),
                    media_resolver=media_resolver,
                )
            except Exception as exc:
                render_errors.append({
                    "code": "SLIDE_RENDER_ERROR",
                    "page": page_no,
                    "layer": "edge",
                    "message": f"第 {page_no} 页在 Nav-{nav} 下组装 HTML 失败：{exc}",
                    "fix_hint": "请检查该页 body_html、body_css 和素材路径。",
                })
                continue

            if scoped_css and page_no not in scoped_css_by_page:
                scoped_css_by_page[page_no] = scoped_css

            slide_blocks.append(
                f'<div class="audit-slide-wrap" data-audit-page="{page_no}" data-audit-nav="{int(nav)}">'
                f"{slide_html}"
                f"</div>"
            )

    base_tag = ""
    if base_dir is not None:
        base_uri = base_dir.resolve().as_uri().rstrip("/") + "/"
        base_tag = f'<base href="{html_mod.escape(base_uri, quote=True)}" />'

    page_styles = "\n".join(
        f'<style id="audit-style-{page}">{css}</style>' for page, css in scoped_css_by_page.items()
    )
    doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
{base_tag}
<title>v2-Edge-Audit-Harness</title>
<style>
{base_css}
{theme_css}
{v2_css}
</style>
{page_styles}
<style>
/* 仅改变审计页的几何命中范围，避免数字处于填色区域内就算作压线。 */
.fc-canvas svg :is(line, polyline, path) {{ pointer-events: visibleStroke !important; }}
body {{
  margin: 0;
  padding: 12px;
  background: #ECEEF2;
}}
.audit-slide-wrap {{
  width: 960pt;
  height: 540pt;
  position: relative;
  overflow: hidden;
  margin: 0 0 16pt 0;
  background: #FFFFFF;
}}
</style>
</head>
<body>
{"".join(slide_blocks)}
{_EDGE_PROBE_JS}
</body>
</html>
"""
    return doc, render_errors


def _run_edge_dump_dom(html_content: str, *, timeout: int = 90) -> Dict[str, Any]:
    """将测试 HTML 写入临时目录并调用无头 Edge 提取探针 JSON。"""
    edge = find_edge_binary()
    with tempfile.TemporaryDirectory(prefix="v2_edge_audit_") as tmp_dir:
        html_path = pathlib.Path(tmp_dir) / "audit_harness.html"
        html_path.write_text(html_content, encoding="utf-8")

        cmd = [
            edge,
            "--headless=new",
            f"--user-data-dir={html_path.parent / 'profile'}",
            "--disable-gpu",
            "--window-size=1440,900",
            "--virtual-time-budget=15000",
            "--dump-dom",
            html_path.as_uri(),
        ]
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )

    marker = '<pre id="v2-edge-audit-report">'
    idx = res.stdout.find(marker)
    if idx < 0:
        raise RuntimeError(
            f"无头 Edge 未输出审计探针结果（rc={res.returncode}）：{res.stderr[:500]}"
        )
    end = res.stdout.find("</pre>", idx)
    if end < 0:
        raise RuntimeError("无头 Edge 审计探针输出被截断，未找到 </pre> 结束标记。")
    raw_json = html_mod.unescape(res.stdout[idx + len(marker) : end])
    return json.loads(raw_json)


def run_edge_gate(
    deck: Dict[str, Any],
    *,
    base_dir: Optional[Union[str, pathlib.Path]] = None,
    check_navs: Sequence[int] = (1,),
    timeout: int = 90,
) -> Dict[str, Any]:
    """执行 Layer 2 无头 Edge（唯一 Nav-1 外壳）实测硬门禁与软指标体检。"""
    norm_deck = SC2.normalize_deck_v2(deck)
    nav_list = [1]
    content_slides = [s for s in (norm_deck.get("slides") or []) if str(s.get("type") or "") == "content"]

    if not content_slides:
        return {
            "ok": True,
            "hard_errors": [],
            "soft_warnings": [],
            "metrics": {
                "total_slides": len(norm_deck.get("slides") or []),
                "content_slides": 0,
                "checked_navs": nav_list,
            },
            "per_slide": [],
        }

    base_path = pathlib.Path(base_dir) if base_dir is not None else None
    harness_html, render_errors = _build_edge_harness_html(
        norm_deck,
        check_navs=nav_list,
        base_dir=base_path,
    )

    hard_errors: List[Dict[str, Any]] = list(render_errors)
    soft_warnings: List[Dict[str, Any]] = []

    raw_report = _run_edge_dump_dom(harness_html, timeout=timeout) if len(render_errors) < len(content_slides) * len(nav_list) else {"slides": []}

    # 按 page 聚合各 nav 档位的实测记录
    by_page_nav: Dict[int, Dict[int, Dict[str, Any]]] = {}
    for rec in raw_report.get("slides") or []:
        p = int(rec.get("page") or 0)
        n = int(rec.get("nav") or 1)
        by_page_nav.setdefault(p, {})[n] = rec

    per_slide: List[Dict[str, Any]] = []
    for slide in content_slides:
        page = int(slide.get("page") or 0)
        cmeta = slide.get("canvas_meta") if isinstance(slide.get("canvas_meta"), dict) else {}
        is_list_page = bool(cmeta.get("is_list_page"))
        nav_recs = by_page_nav.get(page) or {}
        if not nav_recs or nav_recs.get(1, {}).get("missing_canvas"):
            if not any(err["page"] == page for err in render_errors):
                hard_errors.append({
                    "code": "SLIDE_RENDER_ERROR", "page": page, "layer": "edge",
                    "message": f"第 {page} 页未取得正文画布的排版测量结果。",
                    "fix_hint": "检查该页 HTML 是否完整，确认浏览器可运行后重试。",
                })
            continue

        # 选定主测量记录（优先 Nav-1，否则取第一个已测档位）
        primary_nav = 1 if 1 in nav_recs else next(iter(nav_recs.keys()))
        primary = nav_recs[primary_nav]

        # ── 1. 字号硬底线（取所有档位中触发最严者，避免重复报错） ──
        font_issues_merged: List[Dict[str, Any]] = []
        min_pt_overall: Optional[float] = None
        for n, rec in nav_recs.items():
            for key in ("min_dom_pt", "min_svg_pt"):
                v = rec.get(key)
                if v is not None and (min_pt_overall is None or float(v) < min_pt_overall):
                    min_pt_overall = float(v)
            if not font_issues_merged and rec.get("font_issues"):
                font_issues_merged = list(rec["font_issues"])

        if font_issues_merged:
            worst = min(font_issues_merged, key=lambda x: float(x.get("pt", 99)))
            hard_errors.append({
                "code": "FONT_SIZE_TOO_SMALL",
                "page": page,
                "layer": "edge",
                "message": (
                    f"第 {page} 页存在低于硬底线的文字：实测 {worst['pt']}pt < 底线 {worst['floor_pt']}pt"
                    f"（{worst['kind'].upper()}：「{worst.get('text', '')}」，共 {len(font_issues_merged)} 处）。"
                ),
                "fix_hint": FONT_FLOOR_FIX_HINT,
                "detail": {"issues": font_issues_merged, "min_measured_pt": min_pt_overall},
            })

        # ── 2. 溢出 / 裁切检查（Nav-1 安全区 876×384pt -> CANVAS_OVERFLOW） ──
        overflow_navs = [n for n in nav_list if n in nav_recs and nav_recs[n].get("overflowed")]
        passed_navs = [n for n in nav_list if n in nav_recs and not nav_recs[n].get("overflowed")]
        if overflow_navs:
            ov_details = {
                f"nav_{n}": {
                    "scroll_overflow_w": nav_recs[n].get("scroll_overflow_w", 0),
                    "scroll_overflow_h": nav_recs[n].get("scroll_overflow_h", 0),
                    "protrusions": nav_recs[n].get("protrusions", []),
                }
                for n in overflow_navs
            }
            first_ov = nav_recs[overflow_navs[0]]
            msg = (
                f"第 {page} 页内容超出安全区（Nav-{overflow_navs[0]}："
                f"scrollOverflowW={first_ov.get('scroll_overflow_w', 0)}px, "
                f"scrollOverflowH={first_ov.get('scroll_overflow_h', 0)}px, "
                f"越界子元素={len(first_ov.get('protrusions') or [])} 个）。"
            )
            hint = "请按 Nav-1 安全区（876×384pt，标准舞台 876×368pt）删字、减条目、缩减多余留白或拆页解决溢出，严禁缩小字号（<11pt）硬塞。"
            hard_errors.append({
                "code": "CANVAS_OVERFLOW",
                "page": page,
                "layer": "edge",
                "message": msg,
                "fix_hint": hint,
                "detail": {"overflow_navs": overflow_navs, "passed_navs": passed_navs, "by_nav": ov_details},
            })

        # ── 3. 破图检查（BROKEN_IMAGE） ──
        broken_imgs = list(primary.get("broken_images") or [])
        if broken_imgs:
            hard_errors.append({
                "code": "BROKEN_IMAGE",
                "page": page,
                "layer": "edge",
                "message": f"第 {page} 页存在无法加载的破图（naturalWidth === 0）：{', '.join(broken_imgs[:4])}",
                "fix_hint": "请检查图片路径是否存在、base_dir 是否正确或改用合法本地图片/data URI。",
                "detail": {"srcs": broken_imgs},
            })

        # ── 4. DOM 计算样式毛玻璃（FORBIDDEN_BACKDROP_FILTER） ──
        bf_issues = list(primary.get("backdrop_issues") or [])
        if bf_issues:
            hard_errors.append({
                "code": "FORBIDDEN_BACKDROP_FILTER",
                "page": page,
                "layer": "edge",
                "message": f"第 {page} 页 DOM 计算样式检测到禁用毛玻璃 backdrop-filter（{bf_issues[0].get('value')}）。",
                "fix_hint": "请移除 backdrop-filter，使用普通背景色。",
                "detail": {"elements": bf_issues},
            })

        # 5. 读图提示不阻断导出，也不自动调整颜色或数据点。
        missing_paints = primary.get("missing_paints") or []
        if missing_paints:
            names = "、".join(item["name"] for item in missing_paints)
            soft_warnings.append({
                "code": "UNRESOLVED_PAINT_VAR", "page": page,
                "message": f"第 {page} 页未找到颜色变量 {names}，可能导致线条消失或颜色改变。",
                "fix_hint": "检查变量名和作用域，使用已定义的主题变量，再核对线条、标记和图例。",
                "detail": {"variables": missing_paints},
            })
        crossings = primary.get("chart_crossings") or []
        if crossings:
            soft_warnings.append({
                "code": "CHART_LABEL_CROSSING", "page": page,
                "message": f"第 {page} 页图表线条可能压住数字标注：{'、'.join(crossings)}。",
                "fix_hint": "看成页核实。若影响读数，挪动标注或用短引线，保持数据点位置不变。",
                "detail": {"labels": crossings},
            })

        # 6. 字数提醒与版面统计
        word_count = _count_text_words(str(primary.get("text_full") or ""))
        if word_count > SPEC.SLIDE_WORDS_SOFT_MAX and not is_list_page:
            soft_warnings.append({
                "code": "SOFT_WORD_COUNT_HIGH",
                "page": page,
                "message": f"第 {page} 页正文约 {word_count} 字，超过建议上限 {SPEC.SLIDE_WORDS_SOFT_MAX} 字（参考文献/致谢/原文对照清单页可标 is_list_page 豁免）。",
                "fix_hint": "请结合实际画面核对可读性，必要时把次要说明移入讲稿。",
                "actual": word_count,
                "target": f"<= {SPEC.SLIDE_WORDS_SOFT_MAX}",
            })

        font_family_buckets: Dict[str, int] = {"sans": 0, "serif": 0, "mono": 0}
        for sample in primary.get("typo_samples") or []:
            fam = classify_first_font_family(str(sample.get("font_family") or ""))
            font_family_buckets[fam] += 1
        distinct_pts = list(primary.get("distinct_pts") or [])

        per_slide.append({
            "page": page,
            "id": str(slide.get("id") or f"p{page:02d}"),
            "is_list_page": is_list_page,
            "checked_navs": sorted(nav_recs.keys()),
            "min_measured_pt": min_pt_overall,
            "overflow_navs": overflow_navs,
            "broken_image_count": len(broken_imgs),
            "word_count": word_count,
            "distinct_pts": distinct_pts,
            "font_tier_count": len(distinct_pts),
            "font_family_buckets": font_family_buckets,
        })

    metrics: Dict[str, Any] = {
        "total_slides": len(norm_deck.get("slides") or []),
        "content_slides": len(content_slides),
        "checked_navs": nav_list,
    }

    return {
        "ok": len(hard_errors) == 0,
        "hard_errors": hard_errors,
        "soft_warnings": soft_warnings,
        "metrics": metrics,
        "per_slide": per_slide,
    }
