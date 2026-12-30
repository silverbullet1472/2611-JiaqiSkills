# -*- coding: utf-8 -*-
"""中国高校 PPT Skill · 多源材料摄取与逐页稿质检包（Wave 1 / T1）。"""
from __future__ import annotations

from v2_runtime.ingest.asset_collector import (
    DEFAULT_BRAND_REPO_DIR,
    assess_and_crop_watermark,
    classify_color_family,
    decide_cover_tier,
    extract_dominant_brand_color,
    resolve_university_assets,
)
from v2_runtime.ingest.brand_cleaner import (
    process_campus_photo,
    process_logo,
    process_wordmark,
    split_lockup_to_emblem_and_wordmark,
)
from v2_runtime.ingest.brand_profile import (
    DEFAULT_PROFILES_DIR,
    delete_profile,
    get_default_profile,
    get_profile,
    list_profiles,
    save_profile,
    set_default_profile,
    stage_profile_to_work_dir,
)
from v2_runtime.ingest.parse_docs import (
    ingest_inputs,
    parse_docx,
    parse_excel,
    parse_markdown,
    parse_markdown_text,
    parse_pdf,
)
from v2_runtime.ingest.storyline_lint import lint_storyline
from v2_runtime.ingest.unpack_pptx import extract_template_theme, unpack_pptx

__all__ = [
    "parse_pdf",
    "parse_docx",
    "parse_markdown",
    "parse_markdown_text",
    "parse_excel",
    "ingest_inputs",
    "unpack_pptx",
    "extract_template_theme",
    "DEFAULT_BRAND_REPO_DIR",
    "resolve_university_assets",
    "extract_dominant_brand_color",
    "classify_color_family",
    "assess_and_crop_watermark",
    "decide_cover_tier",
    "process_logo",
    "process_wordmark",
    "split_lockup_to_emblem_and_wordmark",
    "process_campus_photo",
    "DEFAULT_PROFILES_DIR",
    "list_profiles",
    "get_default_profile",
    "get_profile",
    "save_profile",
    "set_default_profile",
    "delete_profile",
    "stage_profile_to_work_dir",
    "lint_storyline",
]
