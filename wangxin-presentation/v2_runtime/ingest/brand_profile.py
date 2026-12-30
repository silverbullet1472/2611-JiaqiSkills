# -*- coding: utf-8 -*-
"""显式 profile 命令使用专版独立档案，材料摄取和渲染不读取这些档案。"""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
import shutil
from datetime import datetime
from typing import Any, Dict, List, Optional

from v2_runtime.core import color_engine as CE
from v2_runtime.ingest.asset_collector import (
    _lookup_university_fuzzy,
    classify_color_family,
    decide_cover_tier,
)
from v2_runtime.ingest.brand_cleaner import process_campus_photo, process_logo, process_wordmark

DEFAULT_PROFILES_DIR = pathlib.Path.home() / ".wangxin-presentation" / "profiles"


def _profiles_root(profiles_dir: Optional[str | pathlib.Path] = None) -> pathlib.Path:
    return pathlib.Path(profiles_dir).expanduser().resolve() if profiles_dir is not None else DEFAULT_PROFILES_DIR


def _profile_id_for_school(school_name: str) -> str:
    clean = (school_name or "").strip()
    hit = _lookup_university_fuzzy(clean)
    if hit and hit.get("rank"):
        return f"u{int(hit['rank']):03d}"
    ascii_part = re.sub(r"[^a-z0-9]+", "-", clean.lower()).strip("-")
    h = hashlib.sha1(clean.encode("utf-8")).hexdigest()[:10]
    return f"{ascii_part[:24]}-{h}" if ascii_part else f"school-{h}"


def _read_index(root: pathlib.Path) -> Dict[str, Any]:
    idx_path = root / "index.json"
    if not idx_path.exists():
        return {"version": "1.0", "default_profile": "", "profiles": {}}
    try:
        data = json.loads(idx_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {"version": "1.0", "default_profile": "", "profiles": {}}
        data.setdefault("version", "1.0")
        data.setdefault("default_profile", "")
        if not isinstance(data.get("profiles"), dict):
            data["profiles"] = {}
        return data
    except Exception:
        return {"version": "1.0", "default_profile": "", "profiles": {}}


def _write_index(root: pathlib.Path, idx: Dict[str, Any]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "index.json").write_text(json.dumps(idx, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _hydrate_profile(root: pathlib.Path, pid: str, default_id: str) -> Optional[Dict[str, Any]]:
    pdir = root / pid
    pfile = pdir / "profile.json"
    if not pfile.exists():
        return None
    try:
        meta = json.loads(pfile.read_text(encoding="utf-8"))
    except Exception:
        return None

    def _abs(rel: str) -> str:
        if not rel:
            return ""
        cand = pdir / rel
        return str(cand) if cand.exists() and cand.is_file() else ""

    logo_light = _abs(str(meta.get("logo_on_light_rel") or ""))
    logo_dark = _abs(str(meta.get("logo_on_dark_rel") or ""))
    wm_light = _abs(str(meta.get("wordmark_on_light_rel") or ""))
    wm_dark = _abs(str(meta.get("wordmark_on_dark_rel") or ""))
    campus = _abs(str(meta.get("campus_cover_rel") or ""))
    meta["id"] = pid
    meta["profile_dir"] = str(pdir)
    meta["is_default"] = (pid == default_id)
    meta["school_logo_on_light"] = logo_light
    meta["school_logo_on_dark"] = logo_dark
    meta["school_logo"] = logo_light or logo_dark
    meta["school_wordmark_on_light"] = wm_light
    meta["school_wordmark_on_dark"] = wm_dark
    meta["school_wordmark"] = wm_light or wm_dark
    meta["cover_photo"] = campus
    meta["cover_tier"] = decide_cover_tier(campus, logo_light or logo_dark)
    return meta


def list_profiles(profiles_dir: Optional[str | pathlib.Path] = None) -> Dict[str, Any]:
    """列出本机已建档的全部所属院校及其默认状态。"""
    root = _profiles_root(profiles_dir)
    idx = _read_index(root)
    default_id = str(idx.get("default_profile") or "")
    items: List[Dict[str, Any]] = []
    for pid in idx.get("profiles", {}):
        prof = _hydrate_profile(root, pid, default_id)
        if prof is not None:
            items.append(prof)
    return {
        "profiles_dir": str(root),
        "default_profile": default_id,
        "count": len(items),
        "profiles": items,
    }


def get_default_profile(profiles_dir: Optional[str | pathlib.Path] = None) -> Optional[Dict[str, Any]]:
    """读取本机默认所属院校档案；尚无档案时返回 None。"""
    root = _profiles_root(profiles_dir)
    idx = _read_index(root)
    default_id = str(idx.get("default_profile") or "").strip()
    if default_id:
        prof = _hydrate_profile(root, default_id, default_id)
        if prof is not None:
            return prof
    # 若默认 ID 指向失效但存在其他有效档案，回退第一条
    for pid in idx.get("profiles", {}):
        prof = _hydrate_profile(root, pid, pid)
        if prof is not None:
            return prof
    return None


def get_profile(query: str, profiles_dir: Optional[str | pathlib.Path] = None) -> Optional[Dict[str, Any]]:
    """按档案 ID、中文校名或英文校名查找本机档案。"""
    q = (query or "").strip()
    if not q:
        return None
    q_low = q.lower()
    listing = list_profiles(profiles_dir)
    for prof in listing["profiles"]:
        if prof["id"] == q or prof.get("school_name") == q:
            return prof
        if prof.get("name_en") and prof["name_en"].lower() == q_low:
            return prof
    return None


def set_default_profile(query: str, profiles_dir: Optional[str | pathlib.Path] = None) -> Optional[Dict[str, Any]]:
    """切换本机默认所属院校档案。"""
    root = _profiles_root(profiles_dir)
    prof = get_profile(query, root)
    if prof is None:
        return None
    idx = _read_index(root)
    idx["default_profile"] = prof["id"]
    _write_index(root, idx)
    return _hydrate_profile(root, prof["id"], prof["id"])


def delete_profile(query: str, profiles_dir: Optional[str | pathlib.Path] = None) -> bool:
    """删除指定所属院校档案；若删除的是默认档案，则自动切换至剩余首条或置空。"""
    root = _profiles_root(profiles_dir)
    prof = get_profile(query, root)
    if prof is None:
        return False
    pid = prof["id"]
    pdir = root / pid
    if pdir.exists():
        shutil.rmtree(pdir, ignore_errors=True)
    idx = _read_index(root)
    idx["profiles"].pop(pid, None)
    if idx.get("default_profile") == pid:
        idx["default_profile"] = next(iter(idx["profiles"].keys()), "")
    _write_index(root, idx)
    return True


def _copy_asset_into(src: Optional[str | pathlib.Path], dest_dir: pathlib.Path, stem: str) -> str:
    if not src:
        return ""
    sp = pathlib.Path(src)
    if not sp.exists() or not sp.is_file():
        return ""
    dest = dest_dir / f"{stem}{sp.suffix.lower()}"
    if sp.resolve() != dest.resolve():
        shutil.copy2(sp, dest)
    return dest.name


def save_profile(
    school_name: str,
    *,
    name_en: str = "",
    brand_color: str = "",
    family: str = "",
    logo_raw: Optional[str | pathlib.Path] = None,
    logo_on_light: Optional[str | pathlib.Path] = None,
    logo_on_dark: Optional[str | pathlib.Path] = None,
    wordmark_raw: Optional[str | pathlib.Path] = None,
    wordmark_on_light: Optional[str | pathlib.Path] = None,
    wordmark_on_dark: Optional[str | pathlib.Path] = None,
    campus_raw: Optional[str | pathlib.Path] = None,
    campus_cover: Optional[str | pathlib.Path] = None,
    dark_strategy: str = "",
    wordmark_dark_strategy: str = "",
    source_note: str = "",
    make_default: bool = True,
    profiles_dir: Optional[str | pathlib.Path] = None,
) -> Dict[str, Any]:
    """清洗并保存所属院校品牌资产至本机档案库（首次自动设为默认）。

    支持两种输入：
      - `logo_raw` / `wordmark_raw` / `campus_raw`：原始素材路径，自动调用 `brand_cleaner` 清洗；
      - `logo_on_light` / `logo_on_dark` / `wordmark_on_light` / `wordmark_on_dark` / `campus_cover`：已清洗成品路径，直接拷贝入库。
    """
    clean_name = (school_name or "").strip()
    if not clean_name:
        raise ValueError("school_name 不能为空")

    root = _profiles_root(profiles_dir)
    hit = _lookup_university_fuzzy(clean_name)
    canon_name = hit.get("name", clean_name) if hit else clean_name
    pid = _profile_id_for_school(canon_name)
    pdir = root / pid
    pdir.mkdir(parents=True, exist_ok=True)

    existing = _hydrate_profile(root, pid, "") or {}
    warnings: List[str] = []

    eff_name_en = (name_en or "").strip() or (hit.get("name_en", "") if hit else "") or existing.get("name_en", "")
    eff_color = (brand_color or "").strip()
    if not eff_color and hit and hit.get("ref_hex"):
        eff_color = str(hit["ref_hex"])
    eff_family = (family or "").strip() or (hit.get("family", "") if hit else "") or existing.get("family", "")

    light_rel = str(existing.get("logo_on_light_rel") or "")
    dark_rel = str(existing.get("logo_on_dark_rel") or "")
    wm_light_rel = str(existing.get("wordmark_on_light_rel") or "")
    wm_dark_rel = str(existing.get("wordmark_on_dark_rel") or "")
    campus_rel = str(existing.get("campus_cover_rel") or "")
    eff_dark_strategy = dark_strategy or str(existing.get("dark_strategy") or "")
    eff_wm_dark_strategy = wordmark_dark_strategy or str(existing.get("wordmark_dark_strategy") or "")

    logo_report: Optional[Dict[str, Any]] = None
    if logo_raw:
        logo_report = process_logo(logo_raw, pdir, stem="logo")
        if logo_report.get("accepted"):
            light_rel = pathlib.Path(logo_report["logo_on_light"]).name
            dark_rel = pathlib.Path(logo_report["logo_on_dark"]).name
            eff_dark_strategy = str(logo_report.get("dark_strategy") or "")
            if not eff_color and logo_report.get("brand_color"):
                eff_color = str(logo_report["brand_color"])
            warnings.extend(logo_report.get("warnings") or [])
        else:
            warnings.append(f"校徽清洗未通过（{logo_report.get('reason', 'unknown')}）")
    else:
        if logo_on_light:
            copied = _copy_asset_into(logo_on_light, pdir, "logo_on_light")
            if copied:
                light_rel = copied
        if logo_on_dark:
            copied = _copy_asset_into(logo_on_dark, pdir, "logo_on_dark")
            if copied:
                dark_rel = copied

    wordmark_report: Optional[Dict[str, Any]] = None
    if wordmark_raw:
        wordmark_report = process_wordmark(wordmark_raw, pdir, stem="wordmark")
        if wordmark_report.get("accepted"):
            wm_light_rel = pathlib.Path(wordmark_report["wordmark_on_light"]).name
            wm_dark_rel = pathlib.Path(wordmark_report["wordmark_on_dark"]).name
            eff_wm_dark_strategy = str(wordmark_report.get("dark_strategy") or "")
            warnings.extend(wordmark_report.get("warnings") or [])
        else:
            warnings.append(f"校名标准字清洗未通过（{wordmark_report.get('reason', 'unknown')}）")
    else:
        if wordmark_on_light:
            copied = _copy_asset_into(wordmark_on_light, pdir, "wordmark_on_light")
            if copied:
                wm_light_rel = copied
        if wordmark_on_dark:
            copied = _copy_asset_into(wordmark_on_dark, pdir, "wordmark_on_dark")
            if copied:
                wm_dark_rel = copied

    campus_report: Optional[Dict[str, Any]] = None
    if campus_raw:
        campus_report = process_campus_photo(campus_raw, pdir, stem="campus_cover")
        if campus_report.get("accepted"):
            campus_rel = pathlib.Path(campus_report["output_path"]).name
            info = campus_report.get("watermark_info", {})
            if info.get("risk", "").startswith("review_"):
                warnings.append(info["reason"])
        else:
            warnings.append(f"校园实景清洗未通过（{campus_report.get('reason', 'unknown')}）")
    elif campus_cover:
        copied = _copy_asset_into(campus_cover, pdir, "campus_cover")
        if copied:
            campus_rel = copied

    if not eff_color:
        eff_color = existing.get("brand_color") or CE.W1_BASE_TOKENS["blue"]["brand_primary"]
    try:
        eff_color = CE.ensure_white_contrast(CE.normalize_hex(eff_color), min_cr=4.55)
    except Exception:
        eff_color = CE.W1_BASE_TOKENS["blue"]["brand_primary"]
    if not eff_family:
        eff_family = classify_color_family(eff_color)

    any_logo = light_rel or dark_rel
    cover_tier = decide_cover_tier(campus_rel, any_logo)
    now_str = datetime.now().isoformat(timespec="seconds")

    meta = {
        "version": "1.0",
        "id": pid,
        "school_name": canon_name,
        "name_en": eff_name_en,
        "brand_color": eff_color,
        "family": eff_family,
        "cover_tier": cover_tier,
        "dark_strategy": eff_dark_strategy,
        "wordmark_dark_strategy": eff_wm_dark_strategy,
        "logo_on_light_rel": light_rel,
        "logo_on_dark_rel": dark_rel,
        "wordmark_on_light_rel": wm_light_rel,
        "wordmark_on_dark_rel": wm_dark_rel,
        "campus_cover_rel": campus_rel,
        "source_note": source_note or existing.get("source_note", ""),
        "updated_at": now_str,
    }
    (pdir / "profile.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    idx = _read_index(root)
    if make_default or not idx.get("default_profile"):
        idx["default_profile"] = pid
    idx["profiles"][pid] = {
        "id": pid,
        "school_name": canon_name,
        "name_en": eff_name_en,
        "brand_color": eff_color,
        "family": eff_family,
        "cover_tier": cover_tier,
        "updated_at": now_str,
    }
    _write_index(root, idx)

    prof = _hydrate_profile(root, pid, str(idx.get("default_profile") or "")) or meta
    prof["warnings"] = warnings
    if logo_report is not None:
        prof["logo_report"] = logo_report
    if wordmark_report is not None:
        prof["wordmark_report"] = wordmark_report
    if campus_report is not None:
        prof["campus_report"] = campus_report
    return prof


def stage_profile_to_work_dir(
    profile: Dict[str, Any],
    work_dir: str | pathlib.Path,
) -> Dict[str, Any]:
    """将档案中的校徽与校园封面图拷贝至 `<work_dir>/assets/brand/`，返回相对 `work_dir` 路径。"""
    wdir = pathlib.Path(work_dir).resolve()
    brand_dir = wdir / "assets" / "brand"
    brand_dir.mkdir(parents=True, exist_ok=True)

    def _stage(src: str, stem: str) -> str:
        if not src:
            return ""
        sp = pathlib.Path(src)
        if not sp.exists() or not sp.is_file():
            return ""
        dest = brand_dir / f"{stem}{sp.suffix.lower()}"
        if sp.resolve() != dest.resolve():
            shutil.copy2(sp, dest)
        return dest.relative_to(wdir).as_posix()

    logo_light = _stage(str(profile.get("school_logo_on_light") or ""), "logo_on_light")
    logo_dark = _stage(str(profile.get("school_logo_on_dark") or ""), "logo_on_dark")
    wm_light = _stage(str(profile.get("school_wordmark_on_light") or ""), "wordmark_on_light")
    wm_dark = _stage(str(profile.get("school_wordmark_on_dark") or ""), "wordmark_on_dark")
    campus = _stage(str(profile.get("cover_photo") or ""), "campus_cover")
    any_logo = logo_light or logo_dark
    any_wm = wm_light or wm_dark
    return {
        "school_name": profile.get("school_name", ""),
        "school_name_en": profile.get("name_en", ""),
        "school_color": profile.get("brand_color") or profile.get("ref_hex", ""),
        "color_family": profile.get("family", "blue"),
        "school_logo": any_logo,
        "school_logo_on_light": logo_light,
        "school_logo_on_dark": logo_dark,
        "school_wordmark": any_wm,
        "school_wordmark_on_light": wm_light,
        "school_wordmark_on_dark": wm_dark,
        "cover_photo": campus,
        "cover_tier": decide_cover_tier(campus, any_logo),
        "dark_strategy": profile.get("dark_strategy", ""),
        "wordmark_dark_strategy": profile.get("wordmark_dark_strategy", ""),
        "profile_id": profile.get("id", ""),
    }
