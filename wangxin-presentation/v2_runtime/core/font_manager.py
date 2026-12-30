# -*- coding: utf-8 -*-
"""跨端思源/Noto 字体全链路管理器（三级查找 / 本地 VF.ttf 静态实例化 / 常用字∪已用字裁剪 / WOFF2 生成）。

策略（严格对齐定稿规格书第四节）：
  1. 缓存目录：`~/.linping-uni-ppt/fonts/`（可用环境变量 LINPING_UNI_PPT_FONT_DIR 覆盖）；
  2. 4 个核心静态 TTF：
       - sans_regular:  NotoSansSC-Regular.ttf  (family="Noto Sans SC", wght=400)
       - sans_bold:     NotoSansSC-Bold.ttf     (family="Noto Sans SC", wght=700)
       - serif_regular: NotoSerifSC-Regular.ttf (family="Noto Serif SC", wght=400)
       - serif_bold:    NotoSerifSC-Bold.ttf    (family="Noto Serif SC", wght=700)
  3. 三级查找：
       - Tier 1：检测本机系统/用户字体目录中的 `NotoSansSC-VF.ttf` / `NotoSerifSC-VF.ttf`（或现成静态 TTF），
         本地免联网通过 `fontTools.varLib.instancer` 实例化为静态 400/700 TTF，修正 name/OS2/head 表与 fsType=0；
       - Tier 2：本机无字体且允许联网时，从 Google Fonts 开源镜像拉取一次缓存；
       - Tier 3：彻底断网且无本地字体时，返回 available=False 平滑降级，绝不阻塞导出；
  4. 消费方式：
       - PPTX 可编辑嵌入：`subset_for_pptx(used_chars)` 优先复用预裁「常用字表」子集缓存；遇生僻字时自动生成并集子集；
       - HTML 离线演示台：`subset_for_html_woff2(used_chars)` 仅按本份 PPT 实有字符实时裁剪为 WOFF2 字节。
"""
from __future__ import annotations

import base64
import hashlib
import io
import os
import pathlib
import urllib.request
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from v2_runtime.core import RESOURCES_DIR as CONFIG_DIR

FONT_SPECS: Dict[str, Dict[str, Any]] = {
    "sans_regular": {
        "filename": "NotoSansSC-Regular.ttf",
        "family": "Noto Sans SC",
        "subfamily": "Regular",
        "weight": 400,
        "vf_names": ["NotoSansSC-VF.ttf", "NotoSansCJKsc-VF.ttf"],
        "static_names": ["NotoSansSC-Regular.ttf", "Noto Sans SC.ttf"],
        "download_url": "https://raw.githubusercontent.com/google/fonts/main/ofl/notosanssc/NotoSansSC%5Bwght%5D.ttf",
    },
    "sans_bold": {
        "filename": "NotoSansSC-Bold.ttf",
        "family": "Noto Sans SC",
        "subfamily": "Bold",
        "weight": 700,
        "vf_names": ["NotoSansSC-VF.ttf", "NotoSansCJKsc-VF.ttf"],
        "static_names": ["NotoSansSC-Bold.ttf"],
        "download_url": "https://raw.githubusercontent.com/google/fonts/main/ofl/notosanssc/NotoSansSC%5Bwght%5D.ttf",
    },
    "serif_regular": {
        "filename": "NotoSerifSC-Regular.ttf",
        "family": "Noto Serif SC",
        "subfamily": "Regular",
        "weight": 400,
        "vf_names": ["NotoSerifSC-VF.ttf", "NotoSerifCJKsc-VF.ttf"],
        "static_names": ["NotoSerifSC-Regular.ttf"],
        "download_url": "https://raw.githubusercontent.com/google/fonts/main/ofl/notoserifsc/NotoSerifSC%5Bwght%5D.ttf",
    },
    "serif_bold": {
        "filename": "NotoSerifSC-Bold.ttf",
        "family": "Noto Serif SC",
        "subfamily": "Bold",
        "weight": 700,
        "vf_names": ["NotoSerifSC-VF.ttf", "NotoSerifCJKsc-VF.ttf"],
        "static_names": ["NotoSerifSC-Bold.ttf"],
        "download_url": "https://raw.githubusercontent.com/google/fonts/main/ofl/notoserifsc/NotoSerifSC%5Bwght%5D.ttf",
    },
}


def get_font_cache_dir() -> pathlib.Path:
    env = os.environ.get("LINPING_UNI_PPT_FONT_DIR") or os.environ.get("ACADEMIC_PPT_FONT_DIR")
    if env:
        d = pathlib.Path(env)
    else:
        primary = pathlib.Path.home() / ".linping-uni-ppt" / "fonts"
        legacy = pathlib.Path.home() / ".academic-ppt-skill" / "fonts"
        if not primary.exists() and legacy.exists() and any(legacy.glob("*.ttf")):
            d = legacy
        else:
            d = primary
    d.mkdir(parents=True, exist_ok=True)
    return d


def _system_font_dirs() -> List[pathlib.Path]:
    dirs: List[pathlib.Path] = []
    if os.name == "nt":
        win_dir = pathlib.Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        local_app = os.environ.get("LOCALAPPDATA", "")
        dirs.append(win_dir)
        if local_app:
            dirs.append(pathlib.Path(local_app) / "Microsoft" / "Windows" / "Fonts")
    else:
        dirs.extend([
            pathlib.Path("/usr/share/fonts"),
            pathlib.Path("/usr/local/share/fonts"),
            pathlib.Path.home() / ".local" / "share" / "fonts",
            pathlib.Path("/Library/Fonts"),
            pathlib.Path.home() / "Library" / "Fonts",
        ])
    return [d for d in dirs if d.exists()]


def _find_local_font(candidates: List[str]) -> Optional[pathlib.Path]:
    cand_lower = {c.lower(): c for c in candidates}
    for d in _system_font_dirs():
        for name in candidates:
            p = d / name
            if p.exists():
                return p
        # 兼容子目录查找
        try:
            for p in d.rglob("*.ttf"):
                if p.name.lower() in cand_lower:
                    return p
        except Exception:
            continue
    return None


def _patch_static_font_metadata(ttfont, family: str, subfamily: str, weight: int) -> None:
    """规范化实例化后的静态 TTF 名称表与 OS/2 标志，确保 PowerPoint 精准识别 Regular/Bold 并允许嵌入。"""
    is_bold = weight >= 600
    ps_name = f"{family.replace(' ', '')}-{subfamily}"
    full_name = f"{family} {subfamily}" if is_bold else family

    # 1. OS/2 权重、粗体标志与允许安装级嵌入 fsType=0
    if "OS/2" in ttfont:
        os2 = ttfont["OS/2"]
        os2.usWeightClass = int(weight)
        os2.fsType = 0  # Installable Embedding（消除 PowerPoint 拒嵌限制）
        # fsSelection: bit 5 = BOLD (0x20), bit 6 = REGULAR (0x40)
        sel = int(getattr(os2, "fsSelection", 0))
        sel &= ~(0x01 | 0x20 | 0x40)
        sel |= 0x20 if is_bold else 0x40
        os2.fsSelection = sel

    # 2. head.macStyle: bit 0 = Bold
    if "head" in ttfont:
        ms = int(getattr(ttfont["head"], "macStyle", 0))
        ms = (ms | 0x01) if is_bold else (ms & ~0x01)
        ttfont["head"].macStyle = ms

    # 3. name 表（Windows Unicode BMP platformID=3, platEncID=1, langID=0x409）
    if "name" in ttfont:
        nt = ttfont["name"]
        # 清理旧的 1/2/4/6/16/17 记录避免重复冲突
        nt.names = [r for r in nt.names if r.nameID not in (1, 2, 4, 6, 16, 17)]
        entries = [
            (1, family),
            (2, subfamily),
            (4, full_name),
            (6, ps_name),
            (16, family),
            (17, subfamily),
        ]
        for nid, val in entries:
            nt.setName(val, nid, 3, 1, 0x0409)
            nt.setName(val, nid, 1, 0, 0)


def _instantiate_vf_to_static(vf_path: pathlib.Path, out_path: pathlib.Path, family: str, subfamily: str, weight: int) -> pathlib.Path:
    """免联网将本机可变字体 VF.ttf 实例化为静态 400/700 TTF。"""
    from fontTools.ttLib import TTFont
    from fontTools.varLib import instancer

    tt = TTFont(str(vf_path))
    if "fvar" in tt:
        static_tt = instancer.instantiateVariableFont(tt, {"wght": float(weight)}, inplace=False)
    else:
        static_tt = tt
    _patch_static_font_metadata(static_tt, family, subfamily, weight)
    tmp_path = out_path.with_suffix(".tmp.ttf")
    static_tt.save(str(tmp_path))
    static_tt.close()
    tt.close()
    tmp_path.replace(out_path)
    return out_path


def get_font_status() -> Dict[str, Any]:
    """快速检查当前缓存与本机可用字体状态（不触发实例化或下载）。"""
    cache = get_font_cache_dir()
    cached = {k: (cache / spec["filename"]).exists() for k, spec in FONT_SPECS.items()}
    local_vf = {
        "sans": str(_find_local_font(["NotoSansSC-VF.ttf"]) or ""),
        "serif": str(_find_local_font(["NotoSerifSC-VF.ttf"]) or ""),
    }
    return {
        "cache_dir": str(cache),
        "cached": cached,
        "all_cached": all(cached.values()),
        "local_vf": local_vf,
        "available": all(cached.values()) or bool(local_vf["sans"] and local_vf["serif"]),
    }


def ensure_static_fonts(allow_download: bool = True, timeout_sec: int = 20) -> Dict[str, Any]:
    """三级查找并保证 4 个静态思源/Noto TTF 在缓存目录就绪。"""
    cache = get_font_cache_dir()
    resolved: Dict[str, pathlib.Path] = {}
    sources: Dict[str, str] = {}
    errors: List[str] = []

    vf_download_cache: Dict[str, pathlib.Path] = {}

    for key, spec in FONT_SPECS.items():
        target = cache / spec["filename"]
        if target.exists() and target.stat().st_size > 100_000:
            resolved[key] = target
            sources[key] = "cache"
            continue

        # Tier 1: 本机 VF.ttf 实例化（最优，400/700 字重精准）
        vf_hit = _find_local_font(spec["vf_names"])
        if vf_hit:
            try:
                _instantiate_vf_to_static(vf_hit, target, spec["family"], spec["subfamily"], spec["weight"])
                resolved[key] = target
                sources[key] = f"local_vf:{vf_hit.name}"
                continue
            except Exception as exc:
                errors.append(f"{key} VF 实例化失败: {exc}")

        # Tier 1b: 本机现成静态 TTF
        st_hit = _find_local_font(spec["static_names"])
        if st_hit:
            try:
                _instantiate_vf_to_static(st_hit, target, spec["family"], spec["subfamily"], spec["weight"])
                resolved[key] = target
                sources[key] = f"local_static:{st_hit.name}"
                continue
            except Exception as exc:
                errors.append(f"{key} 静态拷贝失败: {exc}")

        # Tier 2: 开源镜像拉取一次并本地实例化
        if allow_download:
            url = spec["download_url"]
            dl_path = vf_download_cache.get(url)
            if not dl_path:
                dl_name = f"_dl_{hashlib.md5(url.encode()).hexdigest()[:8]}.ttf"
                dl_path = cache / dl_name
                if not dl_path.exists():
                    try:
                        req = urllib.request.Request(url, headers={"User-Agent": "linping-uni-ppt/2.2"})
                        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                            dl_path.write_bytes(resp.read())
                    except Exception as exc:
                        errors.append(f"{key} 联网拉取失败: {exc}")
                        dl_path = None
                if dl_path and dl_path.exists():
                    vf_download_cache[url] = dl_path
            if dl_path and dl_path.exists():
                try:
                    _instantiate_vf_to_static(dl_path, target, spec["family"], spec["subfamily"], spec["weight"])
                    resolved[key] = target
                    sources[key] = "mirror_download"
                    continue
                except Exception as exc:
                    errors.append(f"{key} 镜像字体实例化失败: {exc}")

    return {
        "available": len(resolved) == len(FONT_SPECS),
        "partial": len(resolved) > 0,
        "cache_dir": str(cache),
        "paths": {k: str(v) for k, v in resolved.items()},
        "sources": sources,
        "errors": errors,
    }


# ══════════════════════════════════════════════════════════════════════
# 二、常用字表加载、deck 字符提取、PPTX 并集裁剪与 HTML WOFF2 子集
# ══════════════════════════════════════════════════════════════════════

def load_common_chars() -> Set[str]:
    """加载 config/common_chars_zh.txt 常用字与学术符号集合。"""
    p = CONFIG_DIR / "common_chars_zh.txt"
    if not p.exists():
        # 兜底 ASCII
        return set(chr(c) for c in range(32, 127))
    txt = p.read_text(encoding="utf-8")
    return {ch for ch in txt if ch not in ("\r", "\n")}


def collect_deck_chars(deck: Dict[str, Any]) -> Set[str]:
    """递归提取整份 deck.json 中所有字符串里的唯一字符（供精准裁剪用字子集）。"""
    chars: Set[str] = set("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz .,;:!?+-×÷=%()[]{}<>\"'·—–/\\|_@#&*~^")

    def walk(obj: Any) -> None:
        if isinstance(obj, str):
            # 跳过 base64 Data URI，防止把无意义长串扫进字符表
            if obj.startswith("data:") and len(obj) > 120:
                return
            chars.update(obj)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if k in ("src", "cover_photo", "school_logo", "school_logo_on_dark", "school_logo_on_light", "raw_html", "d"):
                    continue
                walk(v)
        elif isinstance(obj, (list, tuple)):
            for it in obj:
                walk(it)

    walk(deck)
    chars.update("目录请批评指正，谢谢！长江水利委员会网络与信息中心")
    return {ch for ch in chars if ord(ch) >= 32}


def _run_subsetter(src_ttf: pathlib.Path, chars: Set[str], flavor: Optional[str] = None) -> bytes:
    """调用 fontTools.subset 按字符集合裁剪 TTF 或 WOFF2 字节。"""
    from fontTools.subset import Options, Subsetter
    from fontTools.ttLib import TTFont

    opts = Options()
    opts.flavor = flavor
    opts.layout_features = ["kern", "liga", "tnum"] if flavor == "woff2" else ["*"]
    opts.name_IDs = ["*"]
    opts.notdef_outline = True
    opts.drop_tables += ["DSIG"]
    if flavor == "woff2":
        opts.hinting = False
        opts.desubroutinize = False

    tt = TTFont(str(src_ttf))
    subsetter = Subsetter(options=opts)
    subsetter.populate(text="".join(sorted(chars)))
    subsetter.subset(tt)
    if "OS/2" in tt:
        tt["OS/2"].fsType = 0
    buf = io.BytesIO()
    tt.save(buf)
    tt.close()
    return buf.getvalue()


def subset_for_pptx(
    used_chars: Iterable[str],
    allow_download: bool = False,
) -> Dict[str, Dict[str, pathlib.Path]]:
    """为可编辑 PPTX 生成或复用「常用字表 ∪ 本份已用字」静态 TTF 子集缓存。

    返回适合 `pptx_utils.embed_fonts_in_pptx` 的字典：
      {"Noto Sans SC": {"regular": Path, "bold": Path}, "Noto Serif SC": {"regular": Path, "bold": Path}}
    """
    info = ensure_static_fonts(allow_download=allow_download)
    if not info.get("partial"):
        return {}

    cache = get_font_cache_dir() / "subsets"
    cache.mkdir(parents=True, exist_ok=True)

    common = load_common_chars()
    used_set = set(used_chars)
    extra = sorted(ch for ch in used_set if ch not in common and ord(ch) >= 32)
    target_chars = common | used_set

    # 95% 常规无生僻字场景直接命中 common 缓存（秒嵌）
    if not extra:
        tag = f"common_{len(common)}"
    else:
        ehash = hashlib.sha1("".join(extra).encode("utf-8")).hexdigest()[:10]
        tag = f"union_{len(common)}_{ehash}"

    out: Dict[str, Dict[str, pathlib.Path]] = {}
    for key, spec in FONT_SPECS.items():
        src_str = info["paths"].get(key)
        if not src_str:
            continue
        sub_path = cache / f"{key}_{tag}.ttf"
        if not (sub_path.exists() and sub_path.stat().st_size > 20_000):
            data = _run_subsetter(pathlib.Path(src_str), target_chars, flavor=None)
            tmp = sub_path.with_suffix(".tmp.ttf")
            tmp.write_bytes(data)
            tmp.replace(sub_path)
        fam = spec["family"]
        st_key = "bold" if spec["weight"] >= 600 else "regular"
        out.setdefault(fam, {})[st_key] = sub_path
    return out


def subset_for_html_woff2(
    used_chars: Iterable[str],
    allow_download: bool = False,
) -> Dict[str, bytes]:
    """为离线单文件 HTML 演示台按本份实有字符实时裁剪 4 字重 WOFF2（合计 ~300–450 KB）。"""
    info = ensure_static_fonts(allow_download=allow_download)
    if not info.get("partial"):
        return {}
    chars = set(used_chars) | set("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz %+-.,:;!?()[]/·—–")
    out: Dict[str, bytes] = {}
    for key in FONT_SPECS:
        src_str = info["paths"].get(key)
        if not src_str:
            continue
        out[key] = _run_subsetter(pathlib.Path(src_str), chars, flavor="woff2")
    return out


def build_inline_woff2_css(used_chars: Iterable[str], allow_download: bool = False) -> str:
    """生成可直接嵌入离线单文件 HTML `<style>` 的 @font-face WOFF2 CSS。"""
    woffs = subset_for_html_woff2(used_chars, allow_download=allow_download)
    rules: List[str] = []
    for key, data in woffs.items():
        spec = FONT_SPECS[key]
        b64 = base64.b64encode(data).decode("ascii")
        rules.append(
            "@font-face{"
            f'font-family:"{spec["family"]}";'
            f'font-weight:{spec["weight"]};'
            "font-style:normal;font-display:swap;"
            f'src:url("data:font/woff2;base64,{b64}") format("woff2");'
            "}"
        )
    return "\n".join(rules)


def build_local_http_font_css(url_prefix: str = "/fonts") -> str:
    """生成面向本地排版测量与截图服务的 @font-face CSS（指向 /fonts/<filename> 静态缓存，零安装）。"""
    rules: List[str] = []
    for key, spec in FONT_SPECS.items():
        rules.append(
            "@font-face{"
            f'font-family:"{spec["family"]}";'
            f'font-weight:{spec["weight"]};'
            "font-style:normal;font-display:swap;"
            f'src:url("{url_prefix}/{spec["filename"]}") format("truetype");'
            "}"
        )
    return "\n".join(rules)
