#!/usr/bin/env python3
"""带空闲自动退出的轻量本地 HTML 静态预览服务（仅绑定 127.0.0.1）。"""

from __future__ import annotations

import argparse
import functools
import http.server
import sys
import threading
import time
import urllib.parse
from pathlib import Path


class PreviewHTTPServer(http.server.ThreadingHTTPServer):
    # Windows 下 SO_REUSEADDR 允许多个进程重复绑定同一端口，关闭以保证冲突检测可靠
    allow_reuse_address = False
    daemon_threads = True


def make_handler(directory: Path, touch_activity):
    class QuietPreviewHandler(http.server.SimpleHTTPRequestHandler):
        def handle_one_request(self) -> None:
            touch_activity()
            super().handle_one_request()

        def log_message(self, format: str, *args) -> None:
            # 仅在需要排查时查看状态，默认保持输出精简
            pass

    return functools.partial(QuietPreviewHandler, directory=str(directory))


def bind_server(
    host: str,
    start_port: int,
    max_attempts: int,
    handler_cls,
) -> PreviewHTTPServer:
    if start_port == 0:
        return PreviewHTTPServer((host, 0), handler_cls)

    for offset in range(max_attempts):
        port = start_port + offset
        try:
            return PreviewHTTPServer((host, port), handler_cls)
        except OSError:
            continue

    # 指定范围全部占用时回退到系统自动分配端口
    return PreviewHTTPServer((host, 0), handler_cls)


def resolve_target(raw_target: str) -> tuple[Path, str]:
    target = Path(raw_target).expanduser().resolve()
    if not target.exists():
        raise FileNotFoundError(f"目标路径不存在: {target}")
    if target.is_file():
        return target.parent, urllib.parse.quote(target.name)
    return target, ""


def main() -> int:
    parser = argparse.ArgumentParser(
        description="启动仅本机可访问的静态 HTML 预览服务，空闲超时后自动退出。"
    )
    parser.add_argument("target", help="要预览的 HTML 文件或目录路径")
    parser.add_argument(
        "--port",
        type=int,
        default=18765,
        help="起始端口（默认 18765，占用时自动顺延；传 0 由系统随机分配）",
    )
    parser.add_argument(
        "--idle",
        type=int,
        default=10800,
        help="空闲自动退出时间，单位秒（默认 10800，即 3 小时；<=0 表示不自动退出）",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="监听地址（默认 127.0.0.1）",
    )
    args = parser.parse_args()

    try:
        serve_dir, entry = resolve_target(args.target)
    except FileNotFoundError as exc:
        print(f"[preview_html] {exc}", file=sys.stderr, flush=True)
        return 1

    last_activity = [time.monotonic()]
    lock = threading.Lock()

    def touch_activity() -> None:
        with lock:
            last_activity[0] = time.monotonic()

    handler_cls = make_handler(serve_dir, touch_activity)
    server = bind_server(args.host, args.port, 100, handler_cls)
    actual_port = server.server_address[1]
    url = f"http://{args.host}:{actual_port}/{entry}"

    stop_event = threading.Event()

    def watchdog() -> None:
        interval = min(5.0, max(0.2, args.idle / 4.0))
        while not stop_event.wait(interval):
            with lock:
                idle_for = time.monotonic() - last_activity[0]
            if idle_for >= args.idle:
                print(
                    f"[preview_html] 已空闲 {args.idle}s，自动退出 ({url})",
                    flush=True,
                )
                server.shutdown()
                return

    if args.idle > 0:
        threading.Thread(target=watchdog, daemon=True).start()

    print(f"Preview URL: {url}", flush=True)
    print(
        f"Directory: {serve_dir} | Idle timeout: {args.idle}s",
        flush=True,
    )

    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        server.server_close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
