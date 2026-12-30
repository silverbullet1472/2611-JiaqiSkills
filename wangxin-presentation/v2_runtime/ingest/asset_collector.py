# -*- coding: utf-8 -*-
"""中国高校 PPT Skill · 五类视觉素材解析、116 校标准色索引与水印分级裁切模块。

职责边界：
  1. `resolve_university_assets()`：查询 `resources/university_assets_index.json`（116 校标准色与英文校名），
     并从单一本地品牌资产库目录 `DEFAULT_BRAND_REPO_DIR` 的 `manifest.json` 解析已清洗好的校徽与校园封面图，
     无校徽时记录为 L3；
  2. `extract_dominant_brand_color()`：从用户自带校徽/图像提取非中性主品牌色并通过 WCAG AA 校验；
  3. `assess_and_crop_watermark()`：水印分级处理——全图平铺/主体压字拒收，边角窄条角标（≤8%）安全裁切
     并校验裁后清晰度（≥600px 宽）与构图比例无损；
  4. `decide_cover_tier()`：按实景照与校徽就绪情况记录 L1 / L2 / L3 素材档位。
"""
from __future__ import annotations

import colorsys
import json
import math
import pathlib
import re
import shutil
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageOps

from v2_runtime.core import RESOURCES_DIR, color_engine as CE

DEFAULT_BRAND_REPO_DIR = RESOURCES_DIR / "brands"
_SVG_HEX_RE = re.compile(r"#([0-9A-Fa-f]{6}|[0-9A-Fa-f]{3})\b")
_SVG_RGB_RE = re.compile(r"rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)")


def _is_neutral_rgb(r: int, g: int, b: int) -> bool:
    """判断颜色是否属于黑白灰等中性色（排除于品牌主色提取之外）。"""
    h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
    if s < 0.16:
        return True
    if v < 0.10:
        return True
    if v > 0.96 and s < 0.28:
        return True
    return False


def classify_color_family(hex_color: str) -> str:
    """将任意 6 位 Hex 映射到 W1 四大基础色系之一（red / blue / green / purple）。"""
    r, g, b = CE.hex_to_rgb(hex_color)
    h, s, _ = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
    if s < 0.12:
        return "blue"
    deg = h * 360.0
    if deg < 52.0 or deg >= 322.0:
        return "red"
    if deg < 172.0:
        return "green"
    if deg < 258.0:
        return "blue"
    return "purple"


def _lookup_university_fuzzy(school_name: str) -> Optional[Dict[str, Any]]:
    """保留旧建库工具入口，仅接受准确校名。"""
    return CE.lookup_university(school_name)


def decide_cover_tier(
    cover_photo: Optional[str | pathlib.Path],
    school_logo: Optional[str | pathlib.Path],
) -> str:
    """L1 有实景和校徽，L2 有校徽无实景，L3 无校徽。封面与目录单独按最终选图排版。"""
    has_photo = bool(cover_photo and str(cover_photo).strip())
    has_logo = bool(school_logo and str(school_logo).strip())
    if has_photo and has_logo:
        return "L1"
    if has_logo:
        return "L2"
    return "L3"


def _resolve_from_brand_repo(
    school_name: str,
    repo_dir: Optional[str | pathlib.Path] = None,
) -> Optional[Dict[str, Any]]:
    """从单一本地 116 校品牌资产库目录的 `manifest.json` 查找已清洗成品。"""
    base = pathlib.Path(repo_dir) if repo_dir is not None else DEFAULT_BRAND_REPO_DIR
    manifest_path = base / "manifest.json"
    if not manifest_path.exists():
        return None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    schools = manifest.get("schools")
    if not isinstance(schools, dict):
        return None

    entry = schools.get(school_name)
    if entry is None:
        q_low = (school_name or "").strip().lower()
        for k, v in schools.items():
            if not isinstance(v, dict):
                continue
            if k == school_name or (v.get("name_en") or "").strip().lower() == q_low:
                entry = v
                break
    if not isinstance(entry, dict):
        return None

    def _existing(rel: str) -> str:
        rel_s = (rel or "").strip()
        if not rel_s:
            return ""
        cand = (base / rel_s).resolve()
        return str(cand) if cand.exists() and cand.is_file() else ""

    logo_light = _existing(entry.get("logo_on_light", ""))
    logo_dark = _existing(entry.get("logo_on_dark", ""))
    wordmark_light = _existing(entry.get("wordmark_on_light", ""))
    wordmark_dark = _existing(entry.get("wordmark_on_dark", ""))
    campus = _existing(entry.get("campus_cover", ""))
    return {
        "slug": str(entry.get("slug") or ""),
        "school_logo_on_light": logo_light,
        "school_logo_on_dark": logo_dark,
        "school_logo": logo_light or logo_dark,
        "school_wordmark_on_light": wordmark_light,
        "school_wordmark_on_dark": wordmark_dark,
        "school_wordmark": wordmark_light or wordmark_dark,
        "cover_photo": campus,
        "dark_strategy": str(entry.get("dark_strategy") or ""),
        "wordmark_dark_strategy": str(entry.get("wordmark_dark_strategy") or ""),
        "brand_color": str(entry.get("brand_color") or ""),
        "name_en": str(entry.get("name_en") or ""),
        "repo_dir": str(base),
    }


def resolve_university_assets(
    school_name: str,
    repo_dir: Optional[str | pathlib.Path] = None,
    *,
    allow_network: bool = False,
) -> Dict[str, Any]:
    """查询 116 校标准色与英文校名索引，并从本地品牌资产库解析已清洗校徽与校园封面图。"""
    del allow_network  # 兼容旧调用签名，V2.1 S1 改用本地资产库与本机档案，不拉取 Wikimedia
    hit = _lookup_university_fuzzy(school_name)
    warnings: List[str] = []

    if not hit:
        default_hex = CE.W1_BASE_TOKENS["blue"]["brand_primary"]
        return {
            "found": False,
            "school_name": (school_name or "").strip(),
            "name_en": "",
            "tier": "",
            "family": "blue",
            "color_name": "",
            "ref_hex": default_hex,
            "school_logo": "",
            "school_logo_on_light": "",
            "school_logo_on_dark": "",
            "school_wordmark": "",
            "school_wordmark_on_light": "",
            "school_wordmark_on_dark": "",
            "cover_photo": "",
            "cover_tier": decide_cover_tier("", ""),
            "source": "fallback",
            "warnings": [f"116 校索引未收录 {school_name!r}，默认使用蓝色，可另行提供校色和学校素材。"] if school_name else [],
        }

    canon_name = hit.get("name", school_name)
    family = hit.get("family", "blue")
    raw_hex = hit.get("ref_hex") or CE.W1_BASE_TOKENS.get(family, CE.W1_BASE_TOKENS["blue"])["brand_primary"]
    safe_hex = CE.ensure_white_contrast(raw_hex, min_cr=4.55)

    local_logo = ""
    local_logo_light = ""
    local_logo_dark = ""
    local_wordmark = ""
    local_wordmark_light = ""
    local_wordmark_dark = ""
    local_photo = ""
    dark_strategy = ""
    wordmark_dark_strategy = ""
    source = "index_only"

    repo_hit = _resolve_from_brand_repo(canon_name, repo_dir=repo_dir)
    if repo_hit:
        local_logo_light = repo_hit["school_logo_on_light"]
        local_logo_dark = repo_hit["school_logo_on_dark"]
        local_logo = repo_hit["school_logo"]
        local_wordmark_light = repo_hit["school_wordmark_on_light"]
        local_wordmark_dark = repo_hit["school_wordmark_on_dark"]
        local_wordmark = repo_hit["school_wordmark"]
        local_photo = repo_hit["cover_photo"]
        dark_strategy = repo_hit["dark_strategy"]
        wordmark_dark_strategy = repo_hit["wordmark_dark_strategy"]
        if local_logo or local_wordmark or local_photo:
            source = "local_repo"

    tier = decide_cover_tier(local_photo, local_logo)
    return {
        "found": True,
        "school_name": canon_name,
        "name_en": hit.get("name_en", ""),
        "tier": hit.get("tier", ""),
        "family": family,
        "family_zh": hit.get("family_zh", ""),
        "color_name": hit.get("color_name", ""),
        "ref_hex": safe_hex,
        "raw_ref_hex": raw_hex,
        "school_logo": local_logo,
        "school_logo_on_light": local_logo_light,
        "school_logo_on_dark": local_logo_dark,
        "school_wordmark": local_wordmark,
        "school_wordmark_on_light": local_wordmark_light,
        "school_wordmark_on_dark": local_wordmark_dark,
        "dark_strategy": dark_strategy,
        "wordmark_dark_strategy": wordmark_dark_strategy,
        "cover_photo": local_photo,
        "cover_tier": tier,
        "source": source,
        "warnings": warnings,
    }


def extract_dominant_brand_color(image_path: str | pathlib.Path) -> str:
    """从校徽或品牌图像提取非中性主品牌色，并经 `ensure_white_contrast` 保障 WCAG AA（≥4.55:1）。"""
    path = pathlib.Path(image_path)
    if not path.exists():
        raise FileNotFoundError(f"图像不存在: {path}")

    # 支持矢量 SVG 校徽直接提取主色
    if path.suffix.lower() == ".svg":
        text = path.read_text(encoding="utf-8", errors="ignore")
        counts: Counter[str] = Counter()
        for m in _SVG_HEX_RE.finditer(text):
            try:
                hx = CE.normalize_hex("#" + m.group(1))
                r, g, b = CE.hex_to_rgb(hx)
                if not _is_neutral_rgb(r, g, b):
                    counts[hx] += 1
            except ValueError:
                pass
        for m in _SVG_RGB_RE.finditer(text):
            r, g, b = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if max(r, g, b) <= 255 and not _is_neutral_rgb(r, g, b):
                counts[CE.rgb_to_hex(r, g, b)] += 1
        if counts:
            top_hex = counts.most_common(1)[0][0]
            return CE.ensure_white_contrast(top_hex, min_cr=4.55)
        return CE.W1_BASE_TOKENS["blue"]["brand_primary"]

    with Image.open(path) as im:
        rgba = im.convert("RGBA")
        rgba.thumbnail((160, 160), Image.Resampling.LANCZOS)
        arr = np.asarray(rgba, dtype=np.float32)

    alpha = arr[..., 3]
    mask = alpha >= 128.0
    if not np.any(mask):
        return CE.W1_BASE_TOKENS["blue"]["brand_primary"]

    rgb = arr[..., :3][mask] / 255.0
    cmax = rgb.max(axis=1)
    cmin = rgb.min(axis=1)
    delta = cmax - cmin
    sat = np.where(cmax > 1e-6, delta / np.maximum(cmax, 1e-6), 0.0)
    val = cmax

    # 过滤黑、白、灰等非品牌中性像素
    chromatic = (sat >= 0.18) & (val >= 0.12) & ~((val > 0.96) & (sat < 0.28))
    if not np.any(chromatic):
        # 略微放宽阈值再试一次（应对深蓝/深红低亮高纯校徽）
        chromatic = (sat >= 0.12) & (val >= 0.08) & ~((val > 0.97) & (sat < 0.22))
    if not np.any(chromatic):
        return CE.W1_BASE_TOKENS["blue"]["brand_primary"]

    crgb = rgb[chromatic]
    csat = sat[chromatic]
    cval = val[chromatic]
    cdelta = delta[chromatic]

    # 计算色相角（0..360）并按 24 个色相桶加权聚类
    r_c, g_c, b_c = crgb[:, 0], crgb[:, 1], crgb[:, 2]
    hue = np.zeros_like(cval)
    nz = cdelta > 1e-6
    rm = nz & (cmax[chromatic] == r_c)
    gm = nz & (cmax[chromatic] == g_c) & ~rm
    bm = nz & ~rm & ~gm
    hue[rm] = (60.0 * (((g_c[rm] - b_c[rm]) / cdelta[rm]) % 6.0)) % 360.0
    hue[gm] = (60.0 * (((b_c[gm] - r_c[gm]) / cdelta[gm]) + 2.0)) % 360.0
    hue[bm] = (60.0 * (((r_c[bm] - g_c[bm]) / cdelta[bm]) + 4.0)) % 360.0

    # 权重偏好中高饱和、不过暗也不过曝的像素
    weights = (csat ** 1.4) * (0.45 + 0.55 * (1.0 - np.abs(cval - 0.52)))
    bins = np.floor(hue / 15.0).astype(np.int32) % 24
    bin_weights = np.bincount(bins, weights=weights, minlength=24)
    # 使用 3 桶滑动窗平滑相邻色相边界
    smooth = np.array(
        [bin_weights[(i - 1) % 24] * 0.5 + bin_weights[i] + bin_weights[(i + 1) % 24] * 0.5 for i in range(24)]
    )
    best_bin = int(np.argmax(smooth))
    in_cluster = (bins == best_bin) | (bins == (best_bin - 1) % 24) | (bins == (best_bin + 1) % 24)

    cl_rgb = crgb[in_cluster]
    cl_w = weights[in_cluster]
    w_sum = float(cl_w.sum())
    if w_sum <= 1e-9:
        mean_rgb = crgb.mean(axis=0) * 255.0
    else:
        mean_rgb = (cl_rgb * cl_w[:, None]).sum(axis=0) / w_sum * 255.0

    raw_hex = CE.rgb_to_hex(mean_rgb[0], mean_rgb[1], mean_rgb[2])
    return CE.ensure_white_contrast(raw_hex, min_cr=4.55)


def _laplacian_abs(gray: np.ndarray) -> np.ndarray:
    """纯 numpy 3x3 离散拉普拉斯幅值，用于检测高反差文字/水印笔画边缘。"""
    p = np.pad(gray, 1, mode="edge")
    lap = (
        4.0 * p[1:-1, 1:-1]
        - p[:-2, 1:-1]
        - p[2:, 1:-1]
        - p[1:-1, :-2]
        - p[1:-1, 2:]
    )
    return np.abs(lap)


def _detect_tiled_or_center_watermark(gray: np.ndarray) -> Tuple[bool, str, Dict[str, float]]:
    """启发式检测全图平铺重复水印或主体压字强水印。

    核心特征：
      1. 全图平铺水印会在中心区域的拉普拉斯高频图中形成显著的二维周期性自相关峰值，
         且 3x3 网格中绝大部分区域均呈现均匀的锐利细笔画密度；
      2. 中心大图压字水印会在低频背景上呈现显著的大面积对角/网格周期能量。
    """
    h, w = gray.shape
    if h < 120 or w < 120:
        return False, "too_small_for_tiled_check", {}

    # 裁剪中心 80% 区域避免受边角角标干扰
    y0, y1 = int(h * 0.10), int(h * 0.90)
    x0, x1 = int(w * 0.10), int(w * 0.90)
    inner = gray[y0:y1, x0:x1]
    lap = _laplacian_abs(inner)

    # 统一归一化到零均值单位方差进行二维自相关（Wiener-Khinchin FFT 实现，毫秒级）
    ih, iw = lap.shape
    # 局部强笔画掩码（过滤微弱噪点，突出文字/线条水印）
    thresh = max(14.0, float(np.percentile(lap, 82)))
    stroke_map = (lap >= thresh).astype(np.float32)

    # 统计 3x3 分块的笔画覆盖均匀度
    gh, gw = ih // 3, iw // 3
    tile_densities = []
    for r in range(3):
        for c in range(3):
            patch = stroke_map[r * gh : (r + 1) * gh, c * gw : (c + 1) * gw]
            tile_densities.append(float(patch.mean()))
    active_tiles = sum(1 for d in tile_densities if d >= 0.015)
    min_tile = min(tile_densities)
    med_tile = float(np.median(tile_densities))
    uniformity = min_tile / max(med_tile, 1e-6)

    # 2D 归一化自相关
    zm = stroke_map - float(stroke_map.mean())
    energy = float((zm * zm).sum())
    if energy < 1e-3:
        return False, "low_edge_energy", {"peak_corr": 0.0, "active_tiles": float(active_tiles)}

    f = np.fft.rfft2(zm)
    ac = np.fft.irfft2(f * np.conj(f), s=zm.shape) / energy
    ac = np.fft.fftshift(ac)
    cy, cx = ih // 2, iw // 2

    # 屏蔽中心原点附近半径（排除单笔画/局部纹理自相关）与最外缘
    yy, xx = np.ogrid[:ih, :iw]
    dist = np.hypot(yy - cy, xx - cx)
    min_lag = max(24.0, min(ih, iw) * 0.08)
    max_lag = min(ih, iw) * 0.45
    ring_mask = (dist >= min_lag) & (dist <= max_lag)

    ring_vals = np.where(ring_mask, ac, 0.0)
    peak_corr = float(ring_vals.max())

    # 统计独立的显著周期峰数量（> 0.14），真正平铺水印具有对称的多峰格子
    strong_peaks = 0
    work = ring_vals.copy()
    supp_r = max(10, int(min(ih, iw) * 0.04))
    for _ in range(8):
        idx = int(np.argmax(work))
        py, px = divmod(idx, iw)
        val = float(work[py, px])
        if val < 0.14:
            break
        strong_peaks += 1
        y_lo, y_hi = max(0, py - supp_r), min(ih, py + supp_r + 1)
        x_lo, x_hi = max(0, px - supp_r), min(iw, px + supp_r + 1)
        work[y_lo:y_hi, x_lo:x_hi] = 0.0

    # 同时检查高频细笔画对图像主体的覆盖率（区分规则百叶窗/砖墙与半透明全图平铺水印）
    # 叠加全图局部方差：平铺水印往往在平缓背景上产生明显周期峰（strong_peaks >= 2 且 peak_corr >= 0.18）
    metrics = {
        "peak_corr": round(peak_corr, 4),
        "strong_peaks": float(strong_peaks),
        "active_tiles": float(active_tiles),
        "uniformity": round(uniformity, 4),
        "med_tile": round(med_tile, 4),
    }

    if peak_corr >= 0.20 and strong_peaks >= 2 and active_tiles >= 7 and uniformity >= 0.35:
        return True, "high_risk_tiled_watermark", metrics
    if peak_corr >= 0.30 and strong_peaks >= 4 and active_tiles >= 6:
        return True, "high_risk_periodic_watermark", metrics

    return False, "clean_interior", metrics


def _detect_corner_watermark(
    gray: np.ndarray,
    max_crop_ratio: float = 0.08,
) -> Optional[Dict[str, Any]]:
    """检测四角窄条角标（高度 ≤ max_crop_ratio，宽度 ≤ 32%），避免误伤正常图片边角。"""
    h, w = gray.shape
    band_h = max(10, int(round(h * max_crop_ratio)))
    corner_w = max(40, int(round(w * 0.28)))
    if band_h * 3 >= h or corner_w * 2 >= w:
        return None

    lap = _laplacian_abs(gray)
    # 锐利文字/Logo 笔画阈值（边角角标通常具备非常清晰的高反差边缘）
    sharp = (lap >= 26.0).astype(np.float32)

    corners = [
        (
            "bottom_right",
            sharp[h - band_h : h, w - corner_w : w],
            sharp[h - 2 * band_h : h - band_h, w - corner_w : w],
            sharp[h - band_h : h, w - 2 * corner_w : w - corner_w],
            "bottom",
        ),
        (
            "bottom_left",
            sharp[h - band_h : h, 0:corner_w],
            sharp[h - 2 * band_h : h - band_h, 0:corner_w],
            sharp[h - band_h : h, corner_w : 2 * corner_w],
            "bottom",
        ),
        (
            "top_right",
            sharp[0:band_h, w - corner_w : w],
            sharp[band_h : 2 * band_h, w - corner_w : w],
            sharp[0:band_h, w - 2 * corner_w : w - corner_w],
            "top",
        ),
        (
            "top_left",
            sharp[0:band_h, 0:corner_w],
            sharp[band_h : 2 * band_h, 0:corner_w],
            sharp[0:band_h, corner_w : 2 * corner_w],
            "top",
        ),
    ]

    best: Optional[Dict[str, Any]] = None
    best_score = 0.0
    for name, patch, adj_vert, adj_horiz, edge_side in corners:
        c_dens = float(patch.mean())
        v_dens = float(adj_vert.mean())
        h_dens = float(adj_horiz.mean())
        ref_dens = max(v_dens, h_dens, 0.004)
        ratio_v = c_dens / max(v_dens, 0.004)
        ratio_h = c_dens / max(h_dens, 0.004)

        # 角标特征：该角落显著存在高反差锐利笔画，且显著高于正上方/正下方及同侧邻近区域
        if c_dens >= 0.040 and ratio_v >= 2.2 and ratio_h >= 2.0 and (c_dens - ref_dens) >= 0.025:
            score = c_dens * min(ratio_v, ratio_h)
            if score > best_score:
                best_score = score
                # 估算实际角标紧贴边缘所需的最小裁切比例（不超过 max_crop_ratio）
                row_profile = patch.mean(axis=1)
                active_rows = np.where(row_profile >= 0.025)[0]
                if len(active_rows) > 0:
                    if edge_side == "bottom":
                        needed_px = int(band_h - active_rows.min()) + 4
                    else:
                        needed_px = int(active_rows.max() + 1) + 4
                    crop_ratio = min(max_crop_ratio, max(0.03, needed_px / float(h)))
                else:
                    crop_ratio = max_crop_ratio
                best = {
                    "corner": name,
                    "edge": edge_side,
                    "crop_ratio": round(crop_ratio, 4),
                    "corner_density": round(c_dens, 4),
                    "ratio_v": round(ratio_v, 2),
                    "ratio_h": round(ratio_h, 2),
                }
    return best


def assess_and_crop_watermark(
    image_path: str | pathlib.Path,
    out_path: Optional[str | pathlib.Path] = None,
    max_crop_ratio: float = 0.08,
    min_width: int = 600,
    min_height: int = 200,
    *,
    review_only: bool = False,
) -> Dict[str, Any]:
    """水印分级评估与边角安全裁切：
    - review_only 用于用户提供的图片，保留尺寸和解码检查，水印疑点仅提示，不裁图；
    - 全图平铺/主体压字高风险水印 -> 拒收 (`accepted=False`)；
    - 边角轻微窄条角标（≤8% 边宽）-> 安全裁边并校验裁后清晰度（≥min_width×min_height）与比例无损后保留 (`accepted=True, cropped=True`)；
    - 无水印且分辨率合格 -> 原样保留 (`accepted=True, cropped=False`)。
    """
    src = pathlib.Path(image_path)
    if not src.exists():
        return {
            "accepted": False,
            "cropped": False,
            "risk": "missing_file",
            "reason": f"文件不存在: {src}",
            "orig_size": (0, 0),
            "final_size": (0, 0),
            "output_path": "",
        }

    try:
        with Image.open(src) as im:
            im.load()
            # 和浏览器的显示方向一致。仅在内存中换向，保留用户文件的原始字节。
            ImageOps.exif_transpose(im, in_place=True)
            orig_w, orig_h = im.size
            orig_mode = im.mode
            orig_format = im.format or src.suffix.lstrip(".").upper() or "PNG"
            has_alpha = bool(orig_mode in ("RGBA", "LA") or (orig_mode == "P" and "transparency" in im.info))

            if orig_w < min_width or orig_h < min_height:
                return {
                    "accepted": False,
                    "cropped": False,
                    "risk": "low_resolution",
                    "reason": f"原图分辨率过低 ({orig_w}×{orig_h})，低于最低清晰度要求 ({min_width}×{min_height})",
                    "orig_size": (orig_w, orig_h),
                    "final_size": (orig_w, orig_h),
                    "output_path": "",
                }

            # 生成用于检测的灰度图（限宽至 800px 兼顾精度与速度）
            scale = min(1.0, 800.0 / float(orig_w))
            det_w = max(120, int(round(orig_w * scale)))
            det_h = max(120, int(round(orig_h * scale)))
            gray_im = im.convert("L").resize((det_w, det_h), Image.Resampling.BILINEAR)
            gray = np.asarray(gray_im, dtype=np.float32)

            # 周期纹理可能来自真实阵列，边角也可能有图例。用户原图留给选图时复核。
            is_tiled, tiled_reason, tiled_metrics = _detect_tiled_or_center_watermark(gray)
            if is_tiled and not review_only:
                return {
                    "accepted": False,
                    "cropped": False,
                    "risk": "high_tiled_watermark",
                    "reason": f"检测到全图平铺或周期性覆盖水印（{tiled_reason}），已拒收",
                    "metrics": tiled_metrics,
                    "orig_size": (orig_w, orig_h),
                    "final_size": (orig_w, orig_h),
                    "output_path": "",
                }

            # 2. 边角轻微角标检测（≤ max_crop_ratio）
            corner_hit = None if is_tiled else _detect_corner_watermark(gray, max_crop_ratio=max_crop_ratio)
            if corner_hit and not review_only:
                ratio = min(max_crop_ratio, float(corner_hit["crop_ratio"]))
                trim_px = int(math.ceil(orig_h * ratio))
                if corner_hit["edge"] == "bottom":
                    crop_box = (0, 0, orig_w, max(1, orig_h - trim_px))
                else:
                    crop_box = (0, min(orig_h - 1, trim_px), orig_w, orig_h)

                new_w = crop_box[2] - crop_box[0]
                new_h = crop_box[3] - crop_box[1]
                orig_ar = orig_w / float(orig_h)
                new_ar = new_w / float(new_h)
                ar_drift = abs(new_ar - orig_ar) / orig_ar

                if new_w < min_width or new_h < min_height or ar_drift > 0.12:
                    return {
                        "accepted": False,
                        "cropped": False,
                        "risk": "unsafe_crop",
                        "reason": f"裁边后不满足清晰度或比例约束 (尺寸={new_w}×{new_h}, 比例偏移={ar_drift:.1%})",
                        "orig_size": (orig_w, orig_h),
                        "final_size": (new_w, new_h),
                        "output_path": "",
                    }

                cropped_im = im.crop(crop_box)
                target = pathlib.Path(out_path) if out_path else src.with_name(f"{src.stem}_cropped{src.suffix}")
                target.parent.mkdir(parents=True, exist_ok=True)
                save_im = cropped_im
                if target.suffix.lower() in (".jpg", ".jpeg") and save_im.mode not in ("RGB", "L"):
                    save_im = save_im.convert("RGB")
                save_im.save(target)
                return {
                    "accepted": True,
                    "cropped": True,
                    "risk": "corner_watermark",
                    "corner": corner_hit["corner"],
                    "crop_box": crop_box,
                    "crop_ratio": round(trim_px / float(orig_h), 4),
                    "aspect_drift": round(ar_drift, 4),
                    "orig_size": (orig_w, orig_h),
                    "final_size": (new_w, new_h),
                    "has_alpha": has_alpha,
                    "aspect_ratio": round(new_w / float(max(1, new_h)), 3),
                    "output_path": str(target),
                    "reason": f"检测到 {corner_hit['corner']} 边角角标，已安全裁切 {trim_px}px（{trim_px / orig_h:.1%}）并通过清晰度与比例核验",
                    "metrics": {**tiled_metrics, **corner_hit},
                }

            # 3. 原样保留，区分未命中与待复核。
            risk, reason = "clean", "clean"
            if is_tiled:
                risk, reason = "review_tiled", "有重复纹理，选用前核对是否为平铺水印"
            elif corner_hit:
                risk, reason = "review_corner", "边角有标记，选用前核对是否为图例、署名或水印"
            final_path = src
            if out_path:
                target = pathlib.Path(out_path)
                if target.resolve() != src.resolve():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, target)
                final_path = target

            return {
                "accepted": True,
                "cropped": False,
                "risk": risk,
                "orig_size": (orig_w, orig_h),
                "final_size": (orig_w, orig_h),
                "has_alpha": has_alpha,
                "aspect_ratio": round(orig_w / float(max(1, orig_h)), 3),
                "output_path": str(final_path),
                "reason": reason,
                "metrics": tiled_metrics,
                "mode": orig_mode,
                "format": orig_format,
            }
    except Exception as exc:
        return {
            "accepted": False,
            "cropped": False,
            "risk": "decode_error",
            "reason": f"图像解析失败: {exc}",
            "orig_size": (0, 0),
            "final_size": (0, 0),
            "output_path": "",
        }
