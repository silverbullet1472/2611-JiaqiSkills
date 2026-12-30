# -*- coding: utf-8 -*-
"""v2 无头 Edge 抓拍公共工具与演讲者备注格式化器（`v2_runtime/exporters/image_pptx.py`）。"""
from __future__ import annotations

import pathlib
import subprocess
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Optional, Tuple

from PIL import Image

from v2_runtime.core import font_manager as FM
from v2_runtime.core.speech import format_slide_notes

DEFAULT_CAPTURE_WIDTH = 3840
DEFAULT_CAPTURE_HEIGHT = 2160
IMAGE_RES_PRESETS: Dict[str, Tuple[int, int]] = {
    "4k": (3840, 2160),
    "2k": (2560, 1440),
}


class LocalStageServer:
    """仅供无头 Edge 抓拍使用的临时回环 HTTP 服务（提供单页 HTML 与缓存静态 TTF 字体）。"""

    def __init__(self, html_dir: pathlib.Path, font_dir: pathlib.Path):
        self.html_dir = html_dir.resolve()
        self.font_dir = font_dir.resolve()
        self._valid_fonts = {spec["filename"] for spec in FM.FONT_SPECS.values()}
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self.port: int = 0

    def start(self) -> str:
        html_dir = self.html_dir
        font_dir = self.font_dir
        valid_fonts = self._valid_fonts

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
                if path.startswith("/fonts/"):
                    fname = path[len("/fonts/"):]
                    fp = font_dir / fname
                    if fname in valid_fonts and fp.exists() and fp.is_file():
                        self._send(fp.read_bytes(), "font/ttf")
                        return
                    self._send(b"Font not found", "text/plain; charset=utf-8", HTTPStatus.NOT_FOUND)
                    return

                if path.startswith("/slides/"):
                    fname = path[len("/slides/"):]
                    if "/" in fname or "\\" in fname or ".." in fname:
                        self._send(b"Forbidden", "text/plain; charset=utf-8", HTTPStatus.FORBIDDEN)
                        return
                    fp = html_dir / fname
                    if fp.exists() and fp.is_file():
                        self._send(fp.read_bytes(), "text/html; charset=utf-8")
                        return

                self._send(b"Not found", "text/plain; charset=utf-8", HTTPStatus.NOT_FOUND)

        self._httpd = _Reusable(("127.0.0.1", 0), Handler)
        self.port = int(self._httpd.server_address[1])
        self._thread = threading.Thread(
            target=self._httpd.serve_forever,
            kwargs={"poll_interval": 0.1},
            name=f"edge-stage-{self.port}",
            daemon=True,
        )
        self._thread.start()
        return f"http://127.0.0.1:{self.port}"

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

    def __enter__(self) -> str:
        return self.start()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()


def build_shared_font_css(norm_deck: Dict[str, Any], use_local_http_fonts: bool) -> str:
    """一次性构建整套幻灯片共享的 `@font-face` CSS（使用 `font-display: block` 防止截图前退回系统字体）。"""
    style = norm_deck.get("style") or {}
    if not style.get("embed_fonts", True):
        return ""

    font_info: Dict[str, Any] = {}
    try:
        font_info = FM.ensure_static_fonts(allow_download=False)
    except Exception:
        font_info = {}

    if use_local_http_fonts and font_info.get("partial"):
        css = FM.build_local_http_font_css("/fonts")
        return css.replace("font-display:swap;", "font-display:block;")

    if font_info.get("partial"):
        css = FM.build_inline_woff2_css(FM.collect_deck_chars(norm_deck), allow_download=False)
        return css.replace("font-display:swap;", "font-display:block;")

    return ""


def capture_single_slide_edge(
    browser_path: str,
    slide_url: str,
    png_path: pathlib.Path,
    profile_dir: pathlib.Path,
    width: int,
    height: int,
    scale_factor: float,
    timeout_sec: int = 45,
) -> pathlib.Path:
    """调用无头 Edge 对单个纯净 16:9 HTML 页面执行高清 PNG 截图并核验像素尺寸。"""
    scale_str = str(int(scale_factor)) if abs(scale_factor - round(scale_factor)) < 1e-6 else f"{scale_factor:.4f}"
    base_flags = [
        browser_path,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--disable-extensions",
        "--disable-background-networking",
        "--disable-default-apps",
        "--disable-crash-reporter",
        "--no-default-browser-check",
        "--no-first-run",
        "--disable-logging",
        "--log-level=3",
        "--window-size=1280,720",
        f"--force-device-scale-factor={scale_str}",
        "--hide-scrollbars",
        "--run-all-compositor-stages-before-draw",
        "--virtual-time-budget=3000",
        f"--screenshot={png_path}",
    ]

    last_err = ""
    for attempt in range(3):
        if png_path.exists():
            try:
                png_path.unlink()
            except OSError:
                pass
        attempt_prof = profile_dir / f"try_{attempt}"
        attempt_prof.mkdir(parents=True, exist_ok=True)
        cmd = [*base_flags, f"--user-data-dir={attempt_prof}", slide_url]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
        )
        if proc.returncode == 0 and png_path.exists() and png_path.stat().st_size > 0:
            break
        last_err = f"rc={proc.returncode}, stderr={proc.stderr[:300]}"
        if attempt < 2:
            time.sleep(0.45 * (attempt + 1))
    else:
        raise RuntimeError(f"无头 Edge 抓拍失败（{slide_url}）：{last_err}")

    with Image.open(png_path) as im:
        im.load()
        if im.size != (width, height):
            resized = im.convert("RGB").resize((width, height), Image.Resampling.LANCZOS)
            resized.save(png_path, format="PNG")
    return png_path


__all__ = [
    "DEFAULT_CAPTURE_HEIGHT",
    "DEFAULT_CAPTURE_WIDTH",
    "IMAGE_RES_PRESETS",
    "LocalStageServer",
    "build_shared_font_css",
    "capture_single_slide_edge",
    "format_slide_notes",
]
