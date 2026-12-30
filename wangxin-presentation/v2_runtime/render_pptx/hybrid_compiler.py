# -*- coding: utf-8 -*-
"""v2 档位 2 · 通用 DOM + 受限 SVG 原生混合 PPTX 编译器（`hybrid_compiler.py`）。

导出前执行静态校验和 Edge 排版检查。固定外壳由专用绘制函数生成。
正文按浏览器实测位置转换为原生形状、图片、表格、矢量图组和文本框。
只对显式指定的光栅区及无法原生转换的特效单独抓取 4K 透明图。
"""
from __future__ import annotations

from v2_runtime.core import color_engine as _V2_CE

import base64
import contextlib
from functools import lru_cache
import html as html_mod
import io
import json
import pathlib
import re
import subprocess
import tempfile
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Iterator, List, Optional, Sequence, Set, Tuple, Union

from lxml import etree
from PIL import Image
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Pt

from v2_runtime.core import palette_v2 as PV2
from v2_runtime.core import schema_v2 as SC2
from v2_runtime.render_html import canvas_assembler as CA
from v2_runtime.render_html.export_html_deck import rewrite_html_img_srcs
from v2_runtime.render_pptx import svg_to_vector as SV

SLIDE_W_PT = 960.0
SLIDE_H_PT = 540.0
PT_TO_4K_PX = 4.0  # 960pt * 4 = 3840px, 540pt * 4 = 2160px

_DOM_PROBE_JS_PATH = pathlib.Path(__file__).resolve().parent / "dom_probe.js"

_MIME_MAP = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
    ".bmp": "image/bmp",
}


# ══════════════════════════════════════════════════════════════════════
# 一、临时回环 HTTP 服务（为无头 Edge 提供 HTML / 本地静态 TTF 字体 / 本地图片）
# ══════════════════════════════════════════════════════════════════════


class _ProbeHttpServer:
    """轻量临时回环 HTTP 服务，避免 `file://` CORS 限制并共享本地思源字体与图片。"""

    def __init__(self, font_dir: Optional[pathlib.Path] = None):
        self.pages: Dict[str, bytes] = {}
        self.media_files: Dict[str, pathlib.Path] = {}
        self.url_to_local: Dict[str, pathlib.Path] = {}
        self._media_counter = 0
        self.font_dir = font_dir.resolve() if font_dir and font_dir.exists() else None
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self.base_url: str = ""

    def register_page(self, name: str, html_str: str) -> str:
        clean = name.lstrip("/")
        self.pages[clean] = html_str.encode("utf-8")
        return f"{self.base_url}/{clean}"

    def register_media(self, raw_src: str, base_dir: Optional[pathlib.Path]) -> str:
        """将本地图片路径注册为 `/media/mN.ext` URL；data URI / 外链原样透传。"""
        s = (raw_src or "").strip()
        if not s or s in self.url_to_local or s.startswith(("data:", "http://", "https://")):
            return s
        p = pathlib.Path(s)
        if not p.is_absolute() and base_dir is not None:
            cand = (base_dir / p).resolve()
            if cand.exists() and cand.is_file():
                p = cand
        if not p.exists() or not p.is_file():
            return s
        resolved = p.resolve()
        for existing_key, existing_path in self.media_files.items():
            if existing_path == resolved:
                return f"/media/{existing_key}"
        self._media_counter += 1
        ext = resolved.suffix.lower() or ".bin"
        key = f"m{self._media_counter}{ext}"
        self.media_files[key] = resolved
        url_rel = f"/media/{key}"
        self.url_to_local[url_rel] = resolved
        return url_rel

    def resolve_to_local(self, src: str) -> str:
        """将探针返回的 `/media/...` 或 `http://127.0.0.1:<port>/media/...` 还原为原始本地路径。"""
        s = (src or "").strip()
        if not s:
            return s
        if self.base_url and s.startswith(self.base_url):
            rel = s[len(self.base_url):]
            if rel in self.url_to_local:
                return str(self.url_to_local[rel])
        if s in self.url_to_local:
            return str(self.url_to_local[s])
        return s

    def start(self) -> str:
        server_ref = self

        class _Reusable(ThreadingHTTPServer):
            allow_reuse_address = True
            daemon_threads = True

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:
                return

            def _send(self, data: bytes, ctype: str, status: int = 200) -> None:
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(data)
                self.close_connection = True

            def do_GET(self) -> None:
                path = self.path.split("?", 1)[0]
                if path.startswith("/fonts/") and server_ref.font_dir is not None:
                    fname = path[len("/fonts/"):]
                    if "/" not in fname and "\\" not in fname and ".." not in fname:
                        fp = server_ref.font_dir / fname
                        if fp.exists() and fp.is_file():
                            self._send(fp.read_bytes(), "font/ttf")
                            return
                    self._send(b"Font not found", "text/plain; charset=utf-8", HTTPStatus.NOT_FOUND)
                    return

                if path.startswith("/media/"):
                    key = path[len("/media/"):]
                    fp = server_ref.media_files.get(key)
                    if fp is not None and fp.exists() and fp.is_file():
                        mime = _MIME_MAP.get(fp.suffix.lower(), "application/octet-stream")
                        self._send(fp.read_bytes(), mime)
                        return
                    self._send(b"Media not found", "text/plain; charset=utf-8", HTTPStatus.NOT_FOUND)
                    return

                page_key = path.lstrip("/")
                if page_key in server_ref.pages:
                    self._send(server_ref.pages[page_key], "text/html; charset=utf-8")
                    return

                self._send(b"Not found", "text/plain; charset=utf-8", HTTPStatus.NOT_FOUND)

        self._httpd = _Reusable(("127.0.0.1", 0), Handler)
        port = int(self._httpd.server_address[1])
        self.base_url = f"http://127.0.0.1:{port}"
        self._thread = threading.Thread(
            target=self._httpd.serve_forever,
            kwargs={"poll_interval": 0.08},
            name=f"v2-pptx-probe-{port}",
            daemon=True,
        )
        self._thread.start()
        return self.base_url

    def stop(self) -> None:
        httpd = self._httpd
        if httpd is not None:
            self._httpd = None
            try:
                httpd.shutdown()
            except Exception:
                pass
            try:
                httpd.server_close()
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def __enter__(self) -> "_ProbeHttpServer":
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()


# ══════════════════════════════════════════════════════════════════════
# 二、无头 Edge 单次渲染树探测 & 条件 4K 光栅区抓拍
# ══════════════════════════════════════════════════════════════════════


def _find_edge_executable() -> str:
    from v2_runtime.core import env_check as EC

    found = EC.find_browser_executable()
    if found:
        return found
    raise RuntimeError("未检测到本机 Chromium 内核浏览器（Edge/Chrome/Chromium），无法执行 v2 原生混合 PPTX 布局实测")


def _build_local_font_css() -> Tuple[str, Optional[pathlib.Path]]:
    from v2_runtime.core import font_manager as FM
    try:
        info = FM.ensure_static_fonts(allow_download=False)
        if info.get("partial"):
            css = FM.build_local_http_font_css("/fonts").replace("font-display:swap;", "font-display:block;")
            return css, FM.get_font_cache_dir()
    except Exception:
        pass
    return "", None


def _build_probe_document_html(
    norm_deck: Dict[str, Any],
    content_slides: Sequence[Dict[str, Any]],
    server: _ProbeHttpServer,
    base_dir: Optional[pathlib.Path],
    font_css: str,
    shell_svgs: Dict[str, str],
) -> Tuple[str, Dict[int, Tuple[str, str]]]:
    """构建单次无头 Edge 探测所需的完整 HTML（返回 `(probe_html, {page: (slide_html, scoped_css)})`）。"""
    from v2_runtime.shell import shell_html as SR
    style = norm_deck.get("style") or {}
    theme_css = PV2.build_v2_theme_style_block(style, scope=":root")
    base_css = SR.build_base_slide_css(font_css=font_css)
    v2_css = CA.get_v2_canvas_base_css()

    def _media_resolver(raw: str) -> str:
        return server.register_media(raw, base_dir)

    per_slide_cache: Dict[int, Tuple[str, str]] = {}
    slide_blocks: List[str] = []
    scoped_css_list: List[str] = []

    for sl in content_slides:
        page_no = int(sl.get("page") or 1)
        s_html, s_css = CA.render_v2_slide_html(
            norm_deck, sl, media_resolver=_media_resolver
        )
        s_html = rewrite_html_img_srcs(s_html, _media_resolver)
        per_slide_cache[page_no] = (s_html, s_css)
        if s_css:
            scoped_css_list.append(s_css)
        slide_blocks.append(
            f'<div class="v2-probe-slide" data-page="{page_no}">{s_html}</div>'
        )

    # 固定外壳由 PowerPoint 单独绘制，和正文共用一次浏览器加载。
    shell_images = "".join(
        f'<img hidden data-shell-svg="{key}" src="{html_mod.escape(_media_resolver(src))}">'
        for key, src in shell_svgs.items()
    )
    probe_js = _DOM_PROBE_JS_PATH.read_text(encoding="utf-8")
    doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<title>v2-pptx-dom-probe</title>
<style>
{base_css}
{theme_css}
{v2_css}
{"".join(scoped_css_list)}
html, body {{
  margin: 0;
  padding: 0;
  background: #FFFFFF;
}}
.v2-probe-slide {{
  width: 1280px;
  height: 720px;
  position: relative;
  overflow: hidden;
  margin: 0 0 16px 0;
}}
</style>
</head>
<body>
{shell_images}
{"".join(slide_blocks)}
<script>
{probe_js}
</script>
</body>
</html>
"""
    return doc, per_slide_cache


def _run_edge_dom_probe(
    edge_path: str, probe_url: str, work_dir: pathlib.Path
) -> Tuple[Dict[int, Dict[str, Any]], Dict[str, Optional[str]]]:
    """一次性读取正文渲染树和固定外壳使用的 SVG 图片。"""
    prof_dir = work_dir / "edge_probe_prof"
    prof_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        edge_path,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--disable-extensions",
        "--disable-background-networking",
        "--disable-default-apps",
        "--no-first-run",
        "--disable-logging",
        "--log-level=3",
        "--window-size=1440,900",
        "--virtual-time-budget=12000",
        f"--user-data-dir={prof_dir}",
        "--dump-dom",
        probe_url,
    ]
    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=90,
    )
    marker = '<pre id="v2-dom-probe-result"'
    idx = res.stdout.find(marker)
    if idx < 0:
        raise RuntimeError(
            f"无头 Edge DOM 探针未产出渲染树（rc={res.returncode}）：{res.stderr[:500]}"
        )
    gt = res.stdout.find(">", idx)
    end = res.stdout.find("</pre>", gt)
    if gt < 0 or end < 0:
        raise RuntimeError("无头 Edge DOM 探针输出格式异常，未找到结束标签 </pre>")
    raw_json = html_mod.unescape(res.stdout[gt + 1 : end])
    data = json.loads(raw_json)
    if not data.get("ok"):
        raise RuntimeError(f"可编辑版排版测量失败：{data.get('error')}")
    out: Dict[int, Dict[str, Any]] = {}
    for tree in data.get("slides") or []:
        out[int(tree.get("page") or 0)] = tree
    return out, data["shellImages"]


def _capture_raster_zones_4k(
    edge_path: str,
    norm_deck: Dict[str, Any],
    page_no: int,
    slide_html: str,
    scoped_css: str,
    raster_zones: List[Dict[str, Any]],
    server: _ProbeHttpServer,
    font_css: str,
    work_dir: pathlib.Path,
) -> Dict[str, Tuple[bytes, float, float, float, float]]:
    """仅为含 `rasterZones` 的正文页抓取 4K（3×，`3840×2160`）透明隔离图并精确裁切各光栅区。"""
    if not raster_zones:
        return {}

    from v2_runtime.shell import shell_html as SR
    style = norm_deck.get("style") or {}
    theme_css = PV2.build_v2_theme_style_block(style, scope=":root")
    base_css = SR.build_base_slide_css(font_css=font_css)
    v2_css = CA.get_v2_canvas_base_css()

    # 隔离脚本：仅保留 rasterZones 及其后代可见，其余全部隐去并透明化画布背景
    isolate_js = r"""
(function(){
  const canvas = document.querySelector('.fc-canvas');
  if (!canvas) return;
  const keep = new Set();
  const hasAnc = (el) => {
    let c = el;
    while (c) { if (keep.has(c)) return true; c = c.parentElement; }
    return false;
  };
  const cands = [];
  for (const el of canvas.querySelectorAll('[data-pptx-mode="raster-4k"]')) cands.push(el);
  for (const svg of canvas.querySelectorAll('svg')) {
    if (svg.querySelector('clipPath, mask, filter, foreignObject, linearGradient, radialGradient, pattern')) {
      cands.push(svg);
    }
  }
  for (const el of canvas.querySelectorAll('*')) {
    if (el instanceof SVGElement) continue;
    const cs = getComputedStyle(el);
    const bf = cs.backdropFilter || cs.webkitBackdropFilter || 'none';
    const cp = cs.clipPath || 'none';
    const bgImg = cs.backgroundImage || 'none';
    if ((bf && bf !== 'none') || (cp && cp !== 'none') || bgImg.includes('gradient(')) {
      cands.push(el);
    }
  }
  for (const el of cands) {
    if (hasAnc(el)) continue;
    keep.add(el);
    el.setAttribute('data-v2-rz-visible', '1');
  }
  document.documentElement.classList.add('v2-rz-isolated');
})();
"""

    page_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<title>v2-raster-4k-p{page_no:02d}</title>
<style>
{base_css}
{theme_css}
{v2_css}
{scoped_css}
html, body {{
  margin: 0;
  padding: 0;
  width: 1280px;
  height: 720px;
  overflow: hidden;
  background: transparent !important;
}}
html.v2-rz-isolated body,
html.v2-rz-isolated .slide,
html.v2-rz-isolated .slide .body,
html.v2-rz-isolated .ct,
html.v2-rz-isolated .fc-canvas {{
  background: transparent !important;
}}
html.v2-rz-isolated .slide * {{
  visibility: hidden !important;
}}
html.v2-rz-isolated [data-v2-rz-visible="1"],
html.v2-rz-isolated [data-v2-rz-visible="1"] * {{
  visibility: visible !important;
}}
</style>
</head>
<body>
{slide_html}
<script>
{isolate_js}
</script>
</body>
</html>
"""
    url = server.register_page(f"raster_p{page_no:02d}.html", page_doc)
    png_path = work_dir / f"raster_4k_p{page_no:02d}.png"
    prof_dir = work_dir / f"edge_rz_p{page_no:02d}"
    prof_dir.mkdir(parents=True, exist_ok=True)

    cmd = [
        edge_path,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--disable-extensions",
        "--disable-background-networking",
        "--disable-default-apps",
        "--no-first-run",
        "--disable-logging",
        "--log-level=3",
        "--window-size=1280,720",
        "--force-device-scale-factor=3",
        "--default-background-color=00000000",
        "--hide-scrollbars",
        "--run-all-compositor-stages-before-draw",
        "--virtual-time-budget=4000",
        f"--user-data-dir={prof_dir}",
        f"--screenshot={png_path}",
        url,
    ]
    last_err = ""
    for attempt in range(2):
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        if proc.returncode == 0 and png_path.exists() and png_path.stat().st_size > 0:
            break
        last_err = f"rc={proc.returncode}, stderr={proc.stderr[:300]}"
        time.sleep(0.35)
    else:
        raise RuntimeError(f"P{page_no:02d} 4K 光栅区抓拍失败：{last_err}")

    crops: Dict[str, Tuple[bytes, float, float, float, float]] = {}
    with Image.open(png_path) as full_im:
        full_im.load()
        im_rgba = full_im.convert("RGBA")
        if im_rgba.size != (3840, 2160):
            im_rgba = im_rgba.resize((3840, 2160), Image.Resampling.LANCZOS)

        for idx, rz in enumerate(raster_zones):
            x = float(rz["xPt"])
            y = float(rz["yPt"])
            w = float(rz["wPt"])
            h = float(rz["hPt"])

            # 若带柔和阴影，按非碰撞优先外扩柔和阴影安全边，避免阴影硬截断
            has_shadow = bool(rz.get("hasShadow"))
            pad_candidates = [(18.0, 12.0, 18.0, 26.0), (8.0, 4.0, 8.0, 10.0), (0.0, 0.0, 0.0, 0.0)] if has_shadow else [(1.0, 1.0, 1.0, 1.0), (0.0, 0.0, 0.0, 0.0)]
            pad_l, pad_t, pad_r, pad_b = pad_candidates[-1]
            for cand in pad_candidates:
                cl, ct, cr, cb = cand
                overlaps = False
                for j, other in enumerate(raster_zones):
                    if j == idx:
                        continue
                    ox0, oy0 = float(other["xPt"]), float(other["yPt"])
                    ox1, oy1 = ox0 + float(other["wPt"]), oy0 + float(other["hPt"])
                    if not (x - cl >= ox1 or x + w + cr <= ox0 or y - ct >= oy1 or y + h + cb <= oy0):
                        overlaps = True
                        break
                if not overlaps:
                    pad_l, pad_t, pad_r, pad_b = cl, ct, cr, cb
                    break

            px0 = max(0.0, x - pad_l)
            py0 = max(0.0, y - pad_t)
            px1 = min(SLIDE_W_PT, x + w + pad_r)
            py1 = min(SLIDE_H_PT, y + h + pad_b)
            pw = max(1.0, px1 - px0)
            ph = max(1.0, py1 - py0)

            cx0 = max(0, min(3839, int(round(px0 * PT_TO_4K_PX))))
            cy0 = max(0, min(2159, int(round(py0 * PT_TO_4K_PX))))
            cx1 = max(cx0 + 1, min(3840, int(round(px1 * PT_TO_4K_PX))))
            cy1 = max(cy0 + 1, min(2160, int(round(py1 * PT_TO_4K_PX))))

            sub = im_rgba.crop((cx0, cy0, cx1, cy1))
            buf = io.BytesIO()
            sub.save(buf, format="PNG", optimize=True)
            crops[str(rz["id"])] = (buf.getvalue(), px0, py0, pw, ph)

    return crops


# ══════════════════════════════════════════════════════════════════════
# 三、原生 OOXML 绘制原语（柔影盒子 / 原生 a:tbl / VectorCanvas 编组 / 文本框）
# ══════════════════════════════════════════════════════════════════════


def _insert_raster_zone(slide, page_no: int, crops: Dict[str, Any], zone_id: str) -> None:
    from v2_runtime.render_pptx import pptx_utils as PU

    crop = crops.get(zone_id)
    if crop is None:
        raise RuntimeError(f"P{page_no:02d} 缺少光栅切片：{zone_id}")
    png_bytes, px, py, pw, ph = crop
    pic = slide.shapes.add_picture(
        io.BytesIO(png_bytes), PU.emu(px), PU.emu(py), PU.emu(pw), PU.emu(ph)
    )
    PU.disable_shape_shadow(pic)


def _apply_soft_card_shadow(shape) -> None:
    """为带阴影的 DOM 盒子写入柔和投影（ECMA-376 `<a:outerShdw>`）。"""
    spPr = shape._element.spPr
    for old in list(spPr.findall(qn("a:effectLst"))):
        spPr.remove(old)
    eff = etree.Element(qn("a:effectLst"))
    shdw = etree.SubElement(eff, qn("a:outerShdw"))
    shdw.set("blurRad", "152400")  # 12pt
    shdw.set("dist", "38100")      # 3pt
    shdw.set("dir", "5400000")     # 90 deg downward
    shdw.set("algn", "ctr")
    shdw.set("rotWithShape", "0")
    srgb = etree.SubElement(shdw, qn("a:srgbClr"))
    srgb.set("val", "111315")
    alpha = etree.SubElement(srgb, qn("a:alpha"))
    alpha.set("val", "9000")       # 9% 轻灰柔影

    # 按 ECMA-376 顺序插入在 scene3d / sp3d / extLst 之前
    insert_idx = len(spPr)
    for idx, child in enumerate(spPr):
        local = str(child.tag).rsplit("}", 1)[-1]
        if local in ("scene3d", "sp3d", "extLst"):
            insert_idx = idx
            break
    spPr.insert(insert_idx, eff)


def _css_border_dash(style: str) -> Optional[str]:
    s = (style or "").lower()
    if s == "dashed":
        return "dash"
    if s == "dotted":
        return "dot"
    return None


def _borders_are_uniform(border: Dict[str, Dict[str, Any]]) -> Tuple[bool, Optional[Dict[str, Any]]]:
    sides = [border.get(k) or {"widthPt": 0, "color": None, "alpha": 0, "style": "none"} for k in ("top", "right", "bottom", "left")]
    first = sides[0]
    for s in sides[1:]:
        if abs(float(s.get("widthPt", 0)) - float(first.get("widthPt", 0))) > 0.08:
            return False, None
        if (s.get("color") or "") != (first.get("color") or ""):
            return False, None
        if (s.get("style") or "none") != (first.get("style") or "none"):
            return False, None
    return True, first


def _render_dom_box(slide, box: Dict[str, Any]) -> int:
    """将单个 DOM 盒（卡片/圆标/分隔细线/柔影框）编译为原生 PowerPoint 形状，返回新增形状数。"""
    from v2_runtime.render_pptx import pptx_utils as PU
    x = float(box.get("xPt") or 0.0)
    y = float(box.get("yPt") or 0.0)
    w = max(0.4, float(box.get("wPt") or 0.4))
    h = max(0.4, float(box.get("hPt") or 0.4))
    bg_hex = box.get("bgColor")
    bg_alpha = float(box.get("bgAlpha") or 0.0)
    has_fill = bool(bg_hex) and bg_alpha > 0.01
    radius = float(box.get("radiusPt") or 0.0)
    is_circle = bool(box.get("isCircle"))
    has_shadow = bool(box.get("hasShadow"))
    border = box.get("border") or {}

    uniform, uni_b = _borders_are_uniform(border)
    added = 0

    if uniform:
        bw = float((uni_b or {}).get("widthPt") or 0.0)
        bcol = (uni_b or {}).get("color")
        balpha = float((uni_b or {}).get("alpha") or 1.0)
        bdash = _css_border_dash(str((uni_b or {}).get("style") or "solid"))
        if not has_fill and bw <= 0.05 and not has_shadow:
            return 0

        if is_circle:
            st = MSO_SHAPE.OVAL
        elif radius > 0.25:
            st = MSO_SHAPE.ROUNDED_RECTANGLE
        else:
            st = MSO_SHAPE.RECTANGLE
        shp = slide.shapes.add_shape(st, PU.emu(x), PU.emu(y), PU.emu(w), PU.emu(h))
        if st == MSO_SHAPE.ROUNDED_RECTANGLE:
            PU.set_rounded_rect_radius(shp, radius, w, h)
        PU.set_shape_fill(shp, bg_hex if has_fill else None, alpha=bg_alpha if has_fill else 1.0)
        if bw > 0.05 and bcol:
            PU.set_shape_line(shp, bcol, width_pt=bw, dash=bdash, alpha=balpha)
        else:
            PU.set_shape_line(shp, None, width_pt=0.0)
        if has_shadow:
            _apply_soft_card_shadow(shp)
        else:
            PU.disable_shape_shadow(shp)
        added += 1
        return added

    # 非均匀四边边框
    if has_fill or has_shadow:
        st = MSO_SHAPE.OVAL if is_circle else (MSO_SHAPE.ROUNDED_RECTANGLE if radius > 0.25 else MSO_SHAPE.RECTANGLE)
        shp = slide.shapes.add_shape(st, PU.emu(x), PU.emu(y), PU.emu(w), PU.emu(h))
        if st == MSO_SHAPE.ROUNDED_RECTANGLE:
            PU.set_rounded_rect_radius(shp, radius, w, h)
        PU.set_shape_fill(shp, bg_hex if has_fill else None, alpha=bg_alpha if has_fill else 1.0)
        PU.set_shape_line(shp, None, width_pt=0.0)
        if has_shadow:
            _apply_soft_card_shadow(shp)
        else:
            PU.disable_shape_shadow(shp)
        added += 1

    side_coords = {
        "top": (x, y, x + w, y),
        "bottom": (x, y + h, x + w, y + h),
        "left": (x, y, x, y + h),
        "right": (x + w, y, x + w, y + h),
    }
    for side, (x1, y1, x2, y2) in side_coords.items():
        b = border.get(side) or {}
        bw = float(b.get("widthPt") or 0.0)
        bcol = b.get("color")
        if bw > 0.05 and bcol:
            PU.add_connector_line(
                slide, x1, y1, x2, y2,
                color_hex=bcol,
                width_pt=bw,
                dash=_css_border_dash(str(b.get("style") or "solid")),
                alpha=float(b.get("alpha") or 1.0),
            )
            added += 1
    return added


def _choose_font_family(run: Dict[str, Any]) -> str:
    """按严格首字族结果选择 PowerPoint 思源黑体 / 思源宋体（杜绝 `sans-serif` 子串误判）。"""
    from v2_runtime.render_pptx import pptx_utils as PU
    first_fam = str(run.get("firstFamily") or "").lower()
    if "mono" in first_fam or "consolas" in first_fam or "menlo" in first_fam:
        return PU.FONT_SANS
    if bool(run.get("isSerif")):
        return PU.FONT_SERIF
    return PU.FONT_SANS


def _apply_run_underline(run, underline: bool) -> None:
    if underline:
        rPr = run._r.get_or_add_rPr()
        rPr.set("u", "sng")


def _override_content_title_font_sans(slide, slide_spec: Dict[str, Any]) -> None:
    """将冻结 v1 正文页外壳绘制的单行主标题覆写为思源黑体（`PU.FONT_SANS`）。"""
    from v2_runtime.core import layout_engine as LE
    from v2_runtime.render_pptx import pptx_utils as PU
    title_text = LE.strip_html(str(slide_spec.get("title", "") or "")).replace("\n", " ").strip()
    if not title_text:
        return
    for shp in slide.shapes:
        if not shp.has_text_frame:
            continue
        if shp.text_frame.text.strip() != title_text:
            continue
        for para in shp.text_frame.paragraphs:
            for run in para.runs:
                run.font.name = PU.FONT_SANS
                rPr = run._r.get_or_add_rPr()
                for tag in ("a:latin", "a:ea", "a:cs"):
                    el = rPr.find(qn(tag))
                    if el is None:
                        el = etree.SubElement(rPr, qn(tag))
                    el.set("typeface", PU.FONT_SANS)


def _v2_shell_tokens(theme_key: str) -> Dict[str, str]:
    """生成供冻结 v1 shell_pptx 消费的 v2 外壳令牌字典（暗端=800, 主色=700, 中阶=600, 极轻冷灰与金色）。"""
    fam = PV2.get_family(theme_key)
    r, n, s = fam["ramp"], fam["neutral"], fam["semantic"]
    return {
        "surface_page": s["surface_page"],
        "surface_card": s["surface_card"],
        "surface_subtle": s["surface_sunken"],
        "border_subtle": s["line_subtle"],
        "border_strong": s["line_axis"],
        "ink_primary": s["ink_title"],
        "ink_body": s["ink_body"],
        "ink_secondary": s["ink_secondary"],
        "ink_muted": s["ink_muted"],
        "ink_on_dark": s["ink_on_brand"],
        "brand_deep": s["shell_strong"],  # 外壳暗端使用 800
        "brand_primary": r["700"],
        "brand_mid": r["600"],
        "brand_light": r["400"],
        "brand_tint": r["100"],
        "brand_border": r["300"],
        "gold": s["shell_gold"],
        "gold_soft": s["shell_gold_soft"],
    }


@lru_cache(maxsize=64)
def _render_v2_texture_png_bytes(
    tex_id: str,
    school_color: str,
    width_px: int,
    height_px: int,
    geo: str = "left",
    scale: float = 1.5,
) -> bytes:
    """使用四色族 v2 外壳色标合成封面/目录/封底高清底纹 PNG（绕过 v1 缓存）。"""
    import pymupdf  # type: ignore

    from v2_runtime.core import svg_raster as SRAS
    from v2_runtime.shell import shell_spec as SS
    fam = PV2.get_family(school_color)
    r, s = fam["ramp"], fam["semantic"]
    is_band = geo not in ("left", "split")

    if is_band:
        stops = [(0.0, r["600"]), (0.55, s["shell_mid"]), (1.0, s["shell_strong"])]
    else:
        stops = [(0.0, s["shell_strong"]), (0.48, s["shell_mid"]), (0.82, s["shell_peak"]), (1.0, s["shell_strong"])]

    out_w = max(64, int(round(width_px * scale)))
    out_h = max(36, int(round(height_px * scale)))
    base = SRAS._render_bg_gradient_pil(out_w, out_h, stops, is_radial=is_band, vignette=True)

    fg_svg = SS.build_texture_svg(tex_id, int(width_px), int(height_px), geo=geo, uid="tx", include_bg=False)
    norm_fg = SRAS.normalize_svg_for_mupdf(fg_svg)
    try:
        doc = pymupdf.open(stream=norm_fg.encode("utf-8"), filetype="svg")
        pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=True)
        fg = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGBA")
        doc.close()
        if fg.size != base.size:
            fg = fg.resize(base.size, Image.Resampling.LANCZOS)
        base.alpha_composite(fg)
    except Exception:
        pass

    out_buf = io.BytesIO()
    base.convert("RGB").save(out_buf, format="PNG", optimize=True)
    return out_buf.getvalue()


@contextlib.contextmanager
def _patch_v2_shell_palette_pptx(theme_key: str, SH: Any, CE: Any, PU: Any) -> Iterator[None]:
    """在调用冻结 v1 shell_pptx 时注入四色族 v2 外壳配色、5 色标折光与底纹，退出后恢复原函数。"""
    fam = PV2.get_family(theme_key)
    r, s = fam["ramp"], fam["semantic"]
    from v2_runtime.shell.wangxin import NAV_COLORS

    orig_get_tokens = CE.get_w1_base_tokens
    orig_apply_grad = SH.apply_linear_gradient
    orig_render_tex = SH._render_texture_vector

    def _v2_get_tokens(sc: str = "blue") -> Dict[str, str]:
        return _v2_shell_tokens(sc or theme_key)

    def _v2_apply_grad(shape, stops: Sequence[Tuple[Any, ...]], angle_deg: float = 0.0) -> None:
        # 顶栏 / TOC-4 底带：v1 传入 4 个 2 元组、angle_deg == 0.0
        if (
            abs(float(angle_deg)) < 1e-6
            and len(stops) == 4
            and all(len(st) == 2 for st in stops)
        ):
            orig_apply_grad(shape, NAV_COLORS, angle_deg=0.0)
            return
        # 封面/封底半透明实景罩层：替换为 shell_strong / shell_mid / r[600]
        if angle_deg in (0.0, 10.0) and any(len(st) >= 3 for st in stops):
            mapped = []
            for st in stops:
                pos = float(st[0])
                alpha = float(st[2]) if len(st) >= 3 and st[2] is not None else 1.0
                if abs(float(angle_deg) - 10.0) < 1e-6:
                    # Cov-1 L1 罩层：0.0=800, 0.44=shell_mid, 0.75=600, 1.0=800
                    col = r["600"] if abs(pos - 0.75) < 0.06 else (s["shell_mid"] if abs(pos - 0.44) < 0.08 else s["shell_strong"])
                else:
                    # Cov-2 / End-2 / End-3 罩层：两端 800，中间 shell_mid
                    col = s["shell_mid"] if abs(pos - 0.50) < 0.1 else s["shell_strong"]
                mapped.append((pos, col, alpha))
            orig_apply_grad(shape, mapped, angle_deg=angle_deg)
            return
        orig_apply_grad(shape, stops, angle_deg=angle_deg)

    def _v2_render_tex(
        slide,
        tex_id: str,
        tokens: Dict[str, str],
        bx: float,
        by: float,
        bw: float,
        bh: float,
        geo: str = "left",
        school_color: Optional[str] = None,
    ) -> None:
        w_px = max(64, int(round(bw * 4.0 / 3.0)))
        h_px = max(36, int(round(bh * 4.0 / 3.0)))
        col_key = str(school_color or theme_key or "blue")
        try:
            png_bytes = _render_v2_texture_png_bytes(str(tex_id or "G2-1"), col_key, w_px, h_px, geo=geo, scale=1.5)
            pic = slide.shapes.add_picture(
                io.BytesIO(png_bytes),
                PU.emu(bx),
                PU.emu(by),
                PU.emu(max(1.0, bw)),
                PU.emu(max(1.0, bh)),
            )
            PU.disable_shape_shadow(pic)
        except Exception:
            bg = SH._add_rect(slide, bx, by, bw, bh, fill=s["shell_strong"])
            orig_apply_grad(bg, [(0.0, s["shell_strong"]), (0.5, s["shell_mid"]), (1.0, s["shell_strong"])], angle_deg=28.0)

    CE.get_w1_base_tokens = _v2_get_tokens
    SH.apply_linear_gradient = _v2_apply_grad
    SH._render_texture_vector = _v2_render_tex
    try:
        yield
    finally:
        CE.get_w1_base_tokens = orig_get_tokens
        SH.apply_linear_gradient = orig_apply_grad
        SH._render_texture_vector = orig_render_tex


def _apply_v2_shell_font_sizes_pptx(slide, nav_style: int, SH: Any, PU: Any, theme_key: str = "blue") -> None:
    """将冻结 v1 外壳的顶部导航（11.5pt→10pt）、页脚（10pt→9pt）与 Hdr-1 竖条（25.5pt→24pt）收拢为 v2.1 定死字阶，并将页脚灰阶同步为极轻冷灰。"""
    from v2_runtime.core import spec as SPEC
    from pptx.dml.color import RGBColor

    nav_h = float(SH.NAV_HEIGHTS.get(int(nav_style), 36.0))
    nav_lim = PU.emu(nav_h)
    foot_lim = PU.emu(float(SH.FOOTER_Y) - 1.0)
    sem = PV2.get_family(theme_key)["semantic"]
    foot_hex_map = {
        "EFF1F5": PU.clean_hex(sem["surface_sunken"]),
        "DCE0E7": PU.clean_hex(sem["line_subtle"]),
        "505862": PU.clean_hex(sem["ink_secondary"]),
        "111315": PU.clean_hex(sem["ink_title"]),
        "68717D": PU.clean_hex(sem["ink_muted"]),
        "ADB5C2": PU.clean_hex(sem["line_axis"]),
    }

    for shp in slide.shapes:
        if (
            abs(shp.left - PU.emu(SH.SAFE_X0)) < PU.emu(1.0)
            and abs(shp.width - PU.emu(5.5)) < PU.emu(0.8)
            and abs(shp.height - PU.emu(25.5)) < PU.emu(0.8)
        ):
            shp.height = PU.emu(24.0)
            shp.top = int(shp.top + PU.emu(0.75))
            continue
        in_foot_geo = shp.top >= foot_lim
        if in_foot_geo:
            for tag in ("a:solidFill",):
                for el in shp._element.xpath(f".//{tag}/a:srgbClr"):
                    val = (el.get("val") or "").upper()
                    if val in foot_hex_map:
                        el.set("val", foot_hex_map[val])
        if not shp.has_text_frame:
            continue
        in_nav = shp.top < nav_lim
        in_foot = in_foot_geo
        if not (in_nav or in_foot):
            continue
        for para in shp.text_frame.paragraphs:
            for run in para.runs:
                if in_foot and run.font.color is not None and getattr(run.font.color, "rgb", None) is not None:
                    cur_hex = str(run.font.color.rgb).upper()
                    if cur_hex in foot_hex_map:
                        nh = foot_hex_map[cur_hex]
                        run.font.color.rgb = RGBColor(int(nh[0:2], 16), int(nh[2:4], 16), int(nh[4:6], 16))
                if run.font.size is None:
                    continue
                pt_val = round(float(run.font.size.pt), 2)
                if in_nav and 11.3 <= pt_val <= 11.7:
                    run.font.size = Pt(SPEC.SHELL_FONT_SIZES["nav"])
                elif in_foot and 9.8 <= pt_val <= 10.2:
                    run.font.size = Pt(SPEC.SHELL_FONT_SIZES["footer"])


def _render_content_shell_pptx_v2(slide, norm_deck: Dict[str, Any], sl: Dict[str, Any], SH: Any) -> None:
    """绘制 v2 正文页唯一固定外壳（Nav-1 + Hdr-1 + Ftr-2），并覆写 v2 定死字阶与四色族配色。"""
    style = norm_deck.get("style") or {}
    theme_key = str(style.get("school_color") or "blue")
    from v2_runtime.shell import shell_spec as SS
    from v2_runtime.render_pptx import pptx_utils as PU
    from v2_runtime.core import color_engine as CE
    with _patch_v2_shell_palette_pptx(theme_key, SH, CE, PU), CA.patch_v2_shell_title_sizes(SS):
        SH.render_content_shell_pptx(slide, norm_deck, sl)
    _apply_v2_shell_font_sizes_pptx(slide, 1, SH, PU, theme_key=theme_key)


def _render_native_table(slide, tbl_spec: Dict[str, Any]) -> bool:
    """将 DOM `<table>` 编译为 PowerPoint 原生可编辑表格（`a:tbl`）。"""
    from v2_runtime.render_pptx import pptx_utils as PU
    n_rows = int(tbl_spec.get("nRows") or 0)
    n_cols = int(tbl_spec.get("nCols") or 0)
    if n_rows <= 0 or n_cols <= 0:
        return False

    x = float(tbl_spec.get("xPt") or 0.0)
    y = float(tbl_spec.get("yPt") or 0.0)
    w = max(20.0, float(tbl_spec.get("wPt") or 200.0))
    h = max(16.0, float(tbl_spec.get("hPt") or 80.0))

    tbl_shape = slide.shapes.add_table(n_rows, n_cols, PU.emu(x), PU.emu(y), PU.emu(w), PU.emu(h))
    table = tbl_shape.table

    # 清除 PowerPoint 默认蓝色主题表样式，按实测边线与底色渲染
    tbl_pr = table._tbl.tblPr
    if tbl_pr is not None:
        for attr in ("firstRow", "bandRow", "firstCol", "lastCol", "lastRow", "bandCol"):
            tbl_pr.set(attr, "0")
        for old_style in list(tbl_pr.findall(qn("a:tableStyleId"))):
            tbl_pr.remove(old_style)

    col_ws = tbl_spec.get("colWidthsPt") or []
    for c_idx in range(n_cols):
        cw = float(col_ws[c_idx]) if c_idx < len(col_ws) else (w / n_cols)
        table.columns[c_idx].width = PU.emu(max(8.0, cw))

    row_hs = tbl_spec.get("rowHeightsPt") or []
    for r_idx in range(n_rows):
        rh = float(row_hs[r_idx]) if r_idx < len(row_hs) else (h / n_rows)
        table.rows[r_idx].height = PU.emu(max(12.0, rh))

    # 先初始化全部单元格为透明无边框，避免未覆盖格留出默认灰线
    for r_idx in range(n_rows):
        for c_idx in range(n_cols):
            c = table.cell(r_idx, c_idx)
            PU.set_cell_fill(c, None)
            for side in ("left", "right", "top", "bottom"):
                PU.set_cell_border(c, side, None, 0.0)

    # 第一遍：执行单元格合并
    rows_data = tbl_spec.get("rows") or []
    for row_cells in rows_data:
        for rec in row_cells:
            r0 = int(rec.get("row") or 0)
            c0 = int(rec.get("col") or 0)
            rs = max(1, int(rec.get("rowspan") or 1))
            cs = max(1, int(rec.get("colspan") or 1))
            if r0 < 0 or c0 < 0 or r0 + rs > n_rows or c0 + cs > n_cols:
                raise ValueError(f"表格单元格范围越界：第 {r0 + 1} 行、第 {c0 + 1} 列，跨度 {rs}×{cs}")
            if rs > 1 or cs > 1:
                table.cell(r0, c0).merge(table.cell(r0 + rs - 1, c0 + cs - 1))

    align_map = {
        "left": PP_ALIGN.LEFT,
        "center": PP_ALIGN.CENTER,
        "right": PP_ALIGN.RIGHT,
        "justify": PP_ALIGN.JUSTIFY,
    }
    valign_map = {
        "top": MSO_ANCHOR.TOP,
        "middle": MSO_ANCHOR.MIDDLE,
        "bottom": MSO_ANCHOR.BOTTOM,
    }

    # 第二遍：写入每个单元格的底色、独立四边框、内边距与富文本段落
    for row_cells in rows_data:
        for rec in row_cells:
            r0 = int(rec.get("row") or 0)
            c0 = int(rec.get("col") or 0)
            cell = table.cell(r0, c0)

            bg_hex = rec.get("bgColor")
            bg_alpha = float(rec.get("bgAlpha") or 0.0)
            PU.set_cell_fill(cell, bg_hex if (bg_hex and bg_alpha > 0.01) else None)

            borders = rec.get("borders") or {}
            rs = max(1, int(rec.get("rowspan") or 1))
            cs = max(1, int(rec.get("colspan") or 1))
            # 对于合并单元格，外侧边线应写到合并区域的边界格上以保证 PowerPoint 完整显示
            r_end = min(n_rows - 1, r0 + rs - 1)
            c_end = min(n_cols - 1, c0 + cs - 1)
            for side in ("top", "bottom", "left", "right"):
                b = borders.get(side) or {}
                bw = float(b.get("widthPt") or 0.0)
                bcol = b.get("color")
                eff_col = bcol if (bw > 0.05 and bcol) else None
                eff_w = bw if eff_col else 0.0
                if rs == 1 and cs == 1:
                    PU.set_cell_border(cell, side, eff_col, eff_w)
                else:
                    if side == "top":
                        for cc in range(c0, c_end + 1):
                            PU.set_cell_border(table.cell(r0, cc), "top", eff_col, eff_w)
                    elif side == "bottom":
                        for cc in range(c0, c_end + 1):
                            PU.set_cell_border(table.cell(r_end, cc), "bottom", eff_col, eff_w)
                    elif side == "left":
                        for rr in range(r0, r_end + 1):
                            PU.set_cell_border(table.cell(rr, c0), "left", eff_col, eff_w)
                    elif side == "right":
                        for rr in range(r0, r_end + 1):
                            PU.set_cell_border(table.cell(rr, c_end), "right", eff_col, eff_w)

            pad = rec.get("paddingPt") or {}
            # 紧凑表格常显式设零边距。保留零值，避免 PowerPoint 撑高整张表。
            cell.margin_left = PU.emu(min(10.0, float(pad.get("left", 6.0)) * 0.8))
            cell.margin_right = PU.emu(min(10.0, float(pad.get("right", 6.0)) * 0.8))
            cell.margin_top = PU.emu(min(9.0, float(pad.get("top", 4.5)) * 0.75))
            cell.margin_bottom = PU.emu(min(9.0, float(pad.get("bottom", 4.5)) * 0.75))
            cell.vertical_anchor = valign_map.get(str(rec.get("valign") or "middle"), MSO_ANCHOR.MIDDLE)

            tf = cell.text_frame
            tf.word_wrap = True
            paragraphs = rec.get("paragraphs") or []
            if not paragraphs and rec.get("runs"):
                paragraphs = [rec["runs"]]
            pp_align = align_map.get(str(rec.get("align") or "left"), PP_ALIGN.LEFT)

            # 空单元格和合并区占位格没有文本，须写入段末字号，避免 Office 按默认字号撑高行。
            if not paragraphs or rs > 1 or cs > 1:
                size = round(float(rec.get("fontSizePt") or 11.0) * 100)
                for rr in range(r0, r_end + 1):
                    for cc in range(c0, c_end + 1):
                        if paragraphs and (rr, cc) == (r0, c0):
                            continue
                        empty = table.cell(rr, cc).text_frame.paragraphs[0]
                        empty._p.get_or_add_endParaRPr().sz = size

            if not paragraphs:
                p = tf.paragraphs[0]
                p.alignment = pp_align
                continue

            for p_idx, runs in enumerate(paragraphs):
                p = tf.paragraphs[0] if p_idx == 0 else tf.add_paragraph()
                p.alignment = pp_align
                first_fs = float(runs[0].get("fontSizePt") or 11.0) if runs else 11.0
                PU.set_paragraph_spacing_pts(p, round(first_fs * 1.32, 2))
                for rd in runs:
                    r = p.add_run()
                    r.text = str(rd.get("text") or "")
                    PU.apply_run_style(
                        r,
                        font_size_pt=float(rd.get("fontSizePt") or 11.0),
                        color_hex=str(rd.get("color") or "#363A3E"),
                        bold=bool(rd.get("bold")),
                        italic=bool(rd.get("italic")),
                        font_family=_choose_font_family(rd),
                        baseline=int(rd.get("baseline") or 0),
                    )
                    _apply_run_underline(r, bool(rd.get("underline")))
    return True


def _render_dom_textbox(slide, txt: Dict[str, Any]) -> bool:
    """将 DOM 实测文本块编译为原生可编辑 PowerPoint 文本框（含行内多样式 runs 与防 GDI 折行裕度）。"""
    from v2_runtime.render_pptx import pptx_utils as PU
    paragraphs = txt.get("paragraphs") or []
    if not paragraphs and txt.get("runs"):
        paragraphs = [txt["runs"]]
    if not paragraphs:
        return False

    x_pt = float(txt.get("xPt") or 0.0)
    y_pt = float(txt.get("yPt") or 0.0)
    w_pt = max(6.0, float(txt.get("wPt") or 20.0))
    h_pt = max(8.0, float(txt.get("hPt") or 16.0))

    align_str = str(txt.get("align") or "left").lower()
    valign_str = str(txt.get("valign") or "top").lower()
    is_single = bool(txt.get("isSingleLine"))
    ws = str(txt.get("whiteSpace") or "normal").lower()
    lh_ratio = float(txt.get("lineHeightRatio") or 1.40)

    first_run = paragraphs[0][0] if paragraphs[0] else {}
    font0_pt = float(first_run.get("fontSizePt") or 13.0)

    # 给右侧/居中微幅 GDI 字宽防折行裕度（严守不越过 956pt 右边界）
    extra_w = max(3.5, w_pt * (0.05 if is_single else 0.035))
    if align_str == "center":
        x_pt = max(0.0, x_pt - extra_w / 2.0)
        w_pt = min(SLIDE_W_PT - x_pt - 4.0, w_pt + extra_w)
    elif align_str == "right":
        x_pt = max(0.0, x_pt - extra_w)
        w_pt = min(SLIDE_W_PT - x_pt - 4.0, w_pt + extra_w)
    else:
        w_pt = min(SLIDE_W_PT - x_pt - 4.0, w_pt + extra_w)

    h_box = max(h_pt + 3.0, font0_pt * 1.25)
    if valign_str == "middle":
        y_adj = max(0.0, y_pt)
    else:
        y_adj = max(0.0, y_pt - max(0.0, (lh_ratio - 1.18) * font0_pt * 0.12))

    tb = slide.shapes.add_textbox(PU.emu(x_pt), PU.emu(y_adj), PU.emu(max(4.0, w_pt)), PU.emu(h_box))
    tf = tb.text_frame
    # 单行短标/胶囊/数字防意外换行；其余正文保持 word_wrap=True
    tf.word_wrap = not (is_single and (ws == "nowrap" or (align_str == "center" and w_pt <= 160.0)))
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    tf.vertical_anchor = (
        MSO_ANCHOR.MIDDLE if valign_str == "middle"
        else (MSO_ANCHOR.BOTTOM if valign_str == "bottom" else MSO_ANCHOR.TOP)
    )

    align_map = {
        "left": PP_ALIGN.LEFT,
        "center": PP_ALIGN.CENTER,
        "right": PP_ALIGN.RIGHT,
        "justify": PP_ALIGN.JUSTIFY,
    }
    pp_align = align_map.get(align_str, PP_ALIGN.LEFT)

    for p_idx, runs in enumerate(paragraphs):
        p = tf.paragraphs[0] if p_idx == 0 else tf.add_paragraph()
        p.alignment = pp_align
        p_fs = max((float(rd.get("fontSizePt") or font0_pt) for rd in runs), default=font0_pt)
        eff_lsp = round(p_fs * max(1.06, min(1.58, lh_ratio * 0.96)), 2)
        PU.set_paragraph_spacing_pts(p, eff_lsp)
        for rd in runs:
            r = p.add_run()
            r.text = str(rd.get("text") or "")
            PU.apply_run_style(
                r,
                font_size_pt=round(float(rd.get("fontSizePt") or font0_pt), 2),
                color_hex=str(rd.get("color") or "#363A3E"),
                bold=bool(rd.get("bold")),
                italic=bool(rd.get("italic")),
                font_family=_choose_font_family(rd),
                baseline=int(rd.get("baseline") or 0),
            )
            _apply_run_underline(r, bool(rd.get("underline")))

    PU.set_body_autofit(tf, norm_autofit=True)
    return True


def _collect_v2_used_chars(
    norm_deck: Dict[str, Any],
    render_trees: Dict[int, Dict[str, Any]],
) -> Set[str]:
    """收集整份 v2 deck（含外壳文本 + 自由画布实测 DOM/表格/SVG 文本）已用字符集。"""
    from v2_runtime.core import font_manager as FM
    chars: Set[str] = set()
    try:
        chars.update(FM.collect_deck_chars(norm_deck))
    except Exception:
        pass
    for tree in render_trees.values():
        for txt in tree.get("texts") or []:
            for rd in txt.get("runs") or []:
                chars.update(str(rd.get("text") or ""))
        for tbl in tree.get("tables") or []:
            for row in tbl.get("rows") or []:
                for cell in row:
                    chars.update(str(cell.get("text") or ""))
        for svg in tree.get("svgs") or []:
            for prim in svg.get("primitives") or []:
                if prim.get("tag") == "text":
                    chars.update(str(prim.get("text") or ""))
    return chars


def _enforce_hard_gate(
    deck: Dict[str, Any],
    base_dir: Optional[pathlib.Path],
) -> None:
    """导出时必须通过完整审计，避免在依赖缺失时漏掉排版错误。"""
    from v2_runtime.audit import audit_deck_v2

    report = audit_deck_v2(deck, base_dir=base_dir)
    if not report["ok"]:
        hard_errs = report["hard_errors"]
        details = "; ".join(str(e.get("message") or e) for e in hard_errs[:6])
        raise RuntimeError(
            f"v2 固定规范硬门禁拦截（共 {len(hard_errs)} 项硬错误），拒绝导出原生 PPTX：{details}"
        )


# ══════════════════════════════════════════════════════════════════════
# 四、公共总装入口：export_v2_native_pptx
# ══════════════════════════════════════════════════════════════════════


def export_v2_native_pptx(
    deck: Dict[str, Any],
    output_path: Union[str, pathlib.Path],
    *,
    base_dir: Optional[Union[str, pathlib.Path]] = None,
    embed_fonts: Optional[bool] = None,
    skip_gate: bool = False,
) -> Dict[str, Any]:
    """将 v2 `deck.json` 编译并导出为档位 2 原生可编辑混合 `.pptx`。

    参数：
      deck: `schema_version = "2.2"` 演示文稿数据字典；
      output_path: 目标 `.pptx` 输出路径；
      base_dir: 相对图片资产解析根目录（默认取 `output_path` 所在目录）；
      embed_fonts: 是否嵌入思源宋黑静态子集字体（默认读取 `deck.style.embed_fonts`）；
      skip_gate: 是否跳过双层硬门禁（生产出口必须保持 `False`，仅隔离单测显式放行）。

    返回：
      `{ok, path, slide_count, stats, fonts_embedded, warnings}`。
    """
    from v2_runtime.render_pptx import pptx_utils as PU
    from v2_runtime.shell import shell_pptx as SH
    from v2_runtime.core import font_manager as FM

    norm_deck = SC2.normalize_deck_v2(deck)
    out_path = pathlib.Path(output_path)
    eff_base = pathlib.Path(base_dir).resolve() if base_dir else out_path.resolve().parent
    warnings: List[str] = []

    if not skip_gate:
        _enforce_hard_gate(deck, eff_base)

    style = norm_deck.get("style") or {}
    theme_key = str(style.get("school_color") or "blue")
    tone = str(style.get("color_tone") or "vibrant")

    slides_list = norm_deck.get("slides") or []
    content_slides = [sl for sl in slides_list if str(sl.get("type") or "content").lower() == "content"]

    render_trees: Dict[int, Dict[str, Any]] = {}
    raster_crops_by_page: Dict[int, Dict[str, Tuple[bytes, float, float, float, float]]] = {}
    server_url_to_local: Dict[str, str] = {}

    # ── 阶段 1：单次无头 Edge 渲染树实测 + 条件 4K 光栅区抓拍 ──
    shell_svgs = {}
    if content_slides or shell_svgs:
        edge_path = _find_edge_executable()
        font_css, font_dir = _build_local_font_css()
        with tempfile.TemporaryDirectory(prefix="v2_pptx_probe_") as tmp_str:
            work_dir = pathlib.Path(tmp_str)
            with _ProbeHttpServer(font_dir=font_dir) as server:
                probe_doc, per_slide_html = _build_probe_document_html(
                    norm_deck, content_slides, server, eff_base, font_css, shell_svgs
                )
                probe_url = server.register_page("probe.html", probe_doc)
                render_trees, shell_images = _run_edge_dom_probe(edge_path, probe_url, work_dir)
                if shell_images.keys() != shell_svgs.keys():
                    raise RuntimeError("可编辑版外壳 SVG 图片数量不匹配")
                for field, image in shell_images.items():
                    if image:
                        style[field] = image
                    else:
                        raise RuntimeError(f"外壳 SVG 加载失败，请核对 {field}：{shell_svgs[field][:80]}")

                # 记录 URL → 本地路径映射供后续插入原生图片使用
                for rel_url, lp in server.url_to_local.items():
                    server_url_to_local[rel_url] = str(lp)
                    server_url_to_local[f"{server.base_url}{rel_url}"] = str(lp)

                # 仅对含 rasterZones 的页面触发 4K（3×）隔离抓拍
                for sl in content_slides:
                    pno = int(sl.get("page") or 1)
                    if pno not in render_trees:
                        raise RuntimeError(f"第 {pno} 页缺少可编辑版排版测量结果")
                    tree = render_trees[pno]
                    rz_list = tree.get("rasterZones") or []
                    if rz_list and pno in per_slide_html:
                        s_html, s_css = per_slide_html[pno]
                        raster_crops_by_page[pno] = _capture_raster_zones_4k(
                            edge_path, norm_deck, pno, s_html, s_css, rz_list, server, font_css, work_dir
                        )

    # ── 阶段 2：编译 16:9 原生混合 PowerPoint 演示文稿 ──
    prs = PU.create_widescreen_prs()
    prs.element.set("autoCompressPictures", "0")

    stats: Dict[str, int] = {
        "native_shapes": 0,
        "native_tables": 0,
        "native_groups": 0,
        "raster_4k_zones": 0,
        "textboxes": 0,
        "images": 0,
    }

    prev_base = SH.set_media_base_dir(eff_base)
    try:
        for sl in slides_list:
            slide = PU.add_blank_slide(prs)
            stype = str(sl.get("type") or "content").lower()
            page_no = int(sl.get("page") or 1)

            if stype == "cover":
                with _patch_v2_shell_palette_pptx(theme_key, SH, _V2_CE, PU):
                    SH.render_cover_pptx(slide, norm_deck)
            elif stype == "toc":
                with _patch_v2_shell_palette_pptx(theme_key, SH, _V2_CE, PU):
                    SH.render_toc_pptx(slide, norm_deck)
            elif stype in ("backcover", "back", "end"):
                with _patch_v2_shell_palette_pptx(theme_key, SH, _V2_CE, PU):
                    SH.render_backcover_pptx(slide, norm_deck)
            else:
                # 1. 固定规范外壳（100% 复用 v1 原生外壳编译器，Nav-4 走 v2 定制双层导航）+ 正文页主标题统一覆写思源黑体
                _render_content_shell_pptx_v2(slide, norm_deck, sl, SH)
                _override_content_title_font_sans(slide, sl)

                tree = render_trees[page_no]

                # 2. Layer 1：常规 DOM 盒子（柔和轻卡 / 标题栏卡 / 分隔线 / 圆标 / 柔影）
                # 正 z-index 的浮层背景在图片之后渲染，避免被照片遮挡
                all_boxes = tree.get("boxes") or []
                base_boxes = []
                overlay_boxes = []
                for box in all_boxes:
                    if box.get("aboveImages"):
                        overlay_boxes.append(box)
                    else:
                        base_boxes.append(box)

                for box in base_boxes:
                    stats["native_shapes"] += _render_dom_box(slide, box)

                # 3. Layer 2：DOM <img> 原图装裱
                for im in tree.get("images") or []:
                    raw_src = im["src"]
                    resolved_src = server_url_to_local.get(raw_src, raw_src)
                    fit = "cover" if str(im.get("objectFit") or "contain").lower() == "cover" else "contain"
                    pic = SH.add_picture_fitted(
                        slide,
                        resolved_src,
                        float(im["xPt"]),
                        float(im["yPt"]),
                        float(im["wPt"]),
                        float(im["hPt"]),
                        fit=fit,
                        focal_x=im.get("focalX", 0.5),
                        focal_y=im.get("focalY", 0.5),
                    )
                    if pic is not None:
                        stats["images"] += 1
                    else:
                        raise RuntimeError(f"P{page_no:02d} 图片加载失败：{raw_src[:80]}")

                # 取景框与图片同层，防止盖住指向原件的矢量框、引线与文字。
                page_crops = raster_crops_by_page.get(page_no) or {}
                zones = tree.get("rasterZones") or []
                for zone in zones:
                    if zone.get("imageCrop"):
                        _insert_raster_zone(slide, page_no, page_crops, zone["id"])

                # 3b. Layer 2b：图片浮层角标底块（压在照片之上、Layer 5 文字之下）
                for box in overlay_boxes:
                    stats["native_shapes"] += _render_dom_box(slide, box)

                # 4. Layer 3：原生可编辑 PowerPoint 表格（a:tbl）
                for tbl in tree.get("tables") or []:
                    try:
                        if not _render_native_table(slide, tbl):
                            raise ValueError("表格缺少可用行列")
                    except (IndexError, ValueError) as exc:
                        raise ValueError(f"P{page_no:02d} 表格导出失败：{exc}") from exc
                    stats["native_tables"] += 1

                # 5. Layer 4：内联 SVG → 原生 <p:grpSp>
                for s_idx, svg_entry in enumerate(tree.get("svgs") or []):
                    sv_res = SV.render_svg_entry_to_slide(
                        slide, svg_entry,
                        theme_key=theme_key, tone=tone,
                        group_name=f"Svg_p{page_no:02d}_{s_idx:02d}",
                    )
                    stats["native_shapes"] += sv_res["shapes"]
                    stats["native_groups"] += sv_res["groups"]

                # 6. Layer 5：DOM 文本块 → 原生可编辑 PowerPoint 文本框
                for txt in tree.get("texts") or []:
                    if _render_dom_textbox(slide, txt):
                        stats["textboxes"] += 1

                # 7. Layer 6：4K 透明光栅兜底区
                for zone in zones:
                    if not zone.get("imageCrop"):
                        _insert_raster_zone(slide, page_no, page_crops, zone["id"])
                stats["raster_4k_zones"] += len(zones)

            # 演讲者备注（讲词 + 过渡语）
            PU.set_speech_notes(slide, sl)
    finally:
        SH.set_media_base_dir(prev_base)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))

    # ── 阶段 3：思源宋黑静态子集字体嵌入（平滑降级） ──
    do_embed = bool(style.get("embed_fonts", True)) if embed_fonts is None else bool(embed_fonts)
    fonts_embedded = False
    if do_embed:
        try:
            used_chars = _collect_v2_used_chars(norm_deck, render_trees)
            font_map = FM.subset_for_pptx(used_chars, allow_download=False)
            if font_map:
                embed_res = PU.embed_fonts_in_pptx(out_path, font_map, enabled=True)
                fonts_embedded = bool(embed_res.get("embedded"))
            else:
                warnings.append("本机未检测到可用思源静态字体，已平滑降级为无嵌字 PPTX")
        except Exception as exc:
            warnings.append(f"静态字体嵌入异常，已保留未嵌字可用成品：{exc}")

    return {
        "ok": True,
        "path": str(out_path),
        "slide_count": len(prs.slides),
        "stats": stats,
        "fonts_embedded": fonts_embedded,
        "warnings": warnings,
    }
