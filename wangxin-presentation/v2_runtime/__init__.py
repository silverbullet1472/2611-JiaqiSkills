# -*- coding: utf-8 -*-
"""中国高校 PPT Skill v2 运行时命名空间（固定规范 × 自由画布）。"""
from __future__ import annotations

import pathlib

V2_SKILL_ROOT = pathlib.Path(__file__).resolve().parents[1]
VERSION_FILE = V2_SKILL_ROOT / "VERSION"
__version__ = VERSION_FILE.read_text(encoding="utf-8").strip()
