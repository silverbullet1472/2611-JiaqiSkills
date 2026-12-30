# -*- coding: utf-8 -*-
"""运行环境静默体检模块（依赖 / 思源字体缓存 / Edge / PowerPoint 真机探测）。"""
from __future__ import annotations

import importlib
import os
import pathlib
import shutil
import sys
from typing import Any, Dict, List, Optional


EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    "/usr/bin/microsoft-edge",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
]

CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
]

POWERPOINT_CANDIDATES = [
    r"C:\Program Files\Microsoft Office\root\Office16\POWERPNT.EXE",
    r"C:\Program Files (x86)\Microsoft Office\root\Office16\POWERPNT.EXE",
    r"C:\Program Files\Microsoft Office\Office16\POWERPNT.EXE",
]

REQUIRED_PACKAGES = [
    ("pptx", "python-pptx"),
    ("docx", "python-docx"),
    ("pymupdf", "pymupdf"),
    ("PIL", "Pillow"),
    ("fontTools", "fonttools"),
    ("openpyxl", "openpyxl"),
    ("brotli", "brotli"),
    ("numpy", "numpy"),
    ("lxml", "lxml"),
]


def _win_user_browser_candidates(local_appdata: Optional[pathlib.Path] = None) -> List[str]:
    base = local_appdata
    if base is None:
        raw = (os.environ.get("LOCALAPPDATA") or "").strip()
        if raw:
            base = pathlib.Path(raw)
        else:
            base = pathlib.Path.home() / "AppData" / "Local"
    return [
        str(base / "Google" / "Chrome" / "Application" / "chrome.exe"),
        str(base / "Microsoft" / "Edge" / "Application" / "msedge.exe"),
        str(base / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe"),
        str(base / "Chromium" / "Application" / "chrome.exe"),
        r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
    ]


def _find_cached_chromium_executable(
    *,
    home_dir: Optional[pathlib.Path] = None,
    local_appdata: Optional[pathlib.Path] = None,
) -> Optional[str]:
    """探测本机 Playwright / Puppeteer 缓存目录中的完整版 Chromium（跳过 headless_shell）。"""
    home = home_dir or pathlib.Path.home()
    if local_appdata is None:
        raw_local = (os.environ.get("LOCALAPPDATA") or "").strip()
        local_app = pathlib.Path(raw_local) if raw_local else (home / "AppData" / "Local")
    else:
        local_app = local_appdata

    pw_roots = [
        local_app / "ms-playwright",
        home / ".cache" / "ms-playwright",
    ]
    pw_rel_patterns = (
        "chrome-win*/chrome.exe",
        "chrome-mac*/Chromium.app/Contents/MacOS/Chromium",
        "chrome-mac*/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
        "chrome-linux*/chrome",
    )
    candidates: List[pathlib.Path] = []
    for root in pw_roots:
        if not root.is_dir():
            continue
        dirs = sorted(
            (d for d in root.iterdir() if d.is_dir() and d.name.startswith("chromium-")),
            key=lambda p: p.name,
            reverse=True,
        )
        for d in dirs:
            for pat in pw_rel_patterns:
                for hit in sorted(d.glob(pat), reverse=True):
                    if hit.is_file():
                        candidates.append(hit)

    pup_root = home / ".cache" / "puppeteer"
    if pup_root.is_dir():
        for d in sorted(
            (d for d in pup_root.iterdir() if d.is_dir() and d.name.startswith("chrome")),
            key=lambda p: p.name,
            reverse=True,
        ):
            for pat in (
                "**/chrome.exe",
                "**/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
                "**/chrome",
            ):
                for hit in sorted(d.glob(pat), reverse=True):
                    if hit.is_file() and "headless_shell" not in hit.as_posix().lower():
                        candidates.append(hit)

    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return None


def find_browser_executable() -> Optional[str]:
    """查找本机可用 Chromium 内核浏览器（Edge/Chrome/Brave/Chromium 或缓存完整版 Chromium）。"""
    env_path = os.environ.get("LINPING_UNI_PPT_EDGE_PATH") or os.environ.get("ACADEMIC_PPT_EDGE_PATH")
    if env_path and pathlib.Path(env_path).is_file():
        return env_path
    for p in EDGE_CANDIDATES + CHROME_CANDIDATES + _win_user_browser_candidates():
        if pathlib.Path(p).is_file():
            return p
    for cmd in (
        "msedge",
        "microsoft-edge",
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "brave-browser",
    ):
        hit = shutil.which(cmd)
        if hit:
            return hit
    return _find_cached_chromium_executable()


def build_browser_setup_guide(platform: Optional[str] = None) -> Dict[str, Any]:
    """生成面向 Windows / macOS / Linux 的浏览器安装引导与可复制 Agent 提示词。"""
    plat_raw = (platform or sys.platform).lower()
    summary = (
        "未检测到可用的 Chromium 内核浏览器（Microsoft Edge / Google Chrome / Chromium）。"
        "完整排版校验和所有格式的导出（含离线 HTML）都需要浏览器。"
    )
    fallback_option = "可先完成逐页稿，浏览器就绪后再校验成页并导出。"

    if plat_raw.startswith("win"):
        return {
            "platform": "windows",
            "summary": summary,
            "install_options": [
                "前往微软或谷歌官网下载安装 Microsoft Edge 或 Google Chrome（装完默认路径即可自动识别）。",
                "或在 Windows 终端（PowerShell）执行：winget install Google.Chrome",
            ],
            "agent_prompt": (
                "请帮我在 Windows 上安装 Google Chrome 或 Microsoft Edge（任选其一即可），"
                "安装完成后重新运行 cli.py init 检查并继续刚才的 PPT 制作。"
            ),
            "fallback_option": fallback_option,
        }

    if plat_raw == "darwin":
        return {
            "platform": "macos",
            "summary": summary,
            "install_options": [
                "前往官网下载安装 Google Chrome 或 Microsoft Edge 并拖入「应用程序（/Applications）」（Safari 属于 WebKit 内核，不支持无头排版）。",
                "或使用 Homebrew 一键安装：brew install --cask google-chrome",
            ],
            "agent_prompt": (
                "请帮我在 macOS 上安装 Google Chrome（可用官网安装包或执行 brew install --cask google-chrome），"
                "安装完成后重新运行 cli.py init 检查并继续刚才的 PPT 制作。"
            ),
            "fallback_option": fallback_option,
        }

    return {
        "platform": "linux",
        "summary": summary,
        "install_options": [
            "使用系统包管理器安装 Chromium 或 Google Chrome（如 sudo apt install -y chromium-browser）。",
            "或安装 Playwright 完整版 Chromium（playwright install chromium）。",
        ],
        "agent_prompt": (
            "请帮我在当前 Linux 环境中安装 Chromium 或 Google Chrome，"
            "安装完成后重新运行 cli.py init 检查并继续刚才的 PPT 制作。"
        ),
        "fallback_option": fallback_option,
    }


def find_powerpoint_executable() -> Optional[str]:
    """查找本机 Microsoft PowerPoint 可执行路径（用于真机 COM 验收渲染）。"""
    for p in POWERPOINT_CANDIDATES:
        if pathlib.Path(p).exists():
            return p
    return shutil.which("POWERPNT.EXE")


def run_env_check(ensure_fonts: bool = False) -> Dict[str, Any]:
    """静默检查全部运行前提并返回结构化体检报告。"""
    packages: Dict[str, bool] = {}
    missing_pkgs: List[str] = []
    for mod_name, pip_name in REQUIRED_PACKAGES:
        try:
            importlib.import_module(mod_name)
            packages[pip_name] = True
        except Exception:
            packages[pip_name] = False
            missing_pkgs.append(pip_name)

    win32_ok = False
    if sys.platform == "win32":
        try:
            importlib.import_module("win32com.client")
            win32_ok = True
        except Exception:
            win32_ok = False
        packages["pywin32"] = win32_ok

    browser_path = find_browser_executable()
    ppt_path = find_powerpoint_executable()

    font_info: Dict[str, Any] = {"available": False, "source": "unchecked"}
    try:
        from v2_runtime.core import font_manager as FM
        if ensure_fonts:
            font_info = FM.ensure_static_fonts(allow_download=False)
        else:
            font_info = FM.get_font_status()
    except Exception as exc:
        font_info = {"available": False, "error": str(exc)}

    browser_available = bool(browser_path)
    blocking_issues: List[str] = []
    if missing_pkgs:
        blocking_issues.append(f"缺少 Python 依赖包：{', '.join(missing_pkgs)}")
    if not browser_available:
        blocking_issues.append("未检测到可用的 Chromium 内核浏览器（Microsoft Edge / Google Chrome / Chromium）")

    degraded_capabilities: List[str] = []
    available_fallback: List[str] = []
    browser_setup_guide: Optional[Dict[str, Any]] = None
    if not browser_available:
        degraded_capabilities = [
            "无头浏览器排版门禁（cli.py validate 物理字号与画布溢出实测）",
            "离线 HTML 演示台导出（html）",
            "原生可编辑 PPTX 导出（native_pptx 坐标探测与公式/代码抓拍）",
            "4K/2K 全图防乱版 PPTX 导出（image_pptx）",
            "Word 图文逐页演讲稿导出（word，需配图截图）",
        ]
        available_fallback = ["逐页稿撰写与内容确认"]
        browser_setup_guide = build_browser_setup_guide()

    ok = (len(missing_pkgs) == 0) and browser_available
    return {
        "ok": ok,
        "python": sys.executable,
        "python_version": sys.version.split()[0],
        "packages": packages,
        "missing_packages": missing_pkgs,
        "browser_path": browser_path,
        "browser_available": browser_available,
        "blocking_issues": blocking_issues,
        "degraded_capabilities": degraded_capabilities,
        "available_fallback": available_fallback,
        "browser_setup_guide": browser_setup_guide,
        "powerpoint_path": ppt_path,
        "powerpoint_com_available": bool(ppt_path and win32_ok),
        "fonts": font_info,
    }
