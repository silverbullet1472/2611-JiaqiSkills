# -*- coding: utf-8 -*-
"""v2 核心基础设施：路径常量、基础引擎与 Schema 2.2 数据契约。"""
from __future__ import annotations

import pathlib

SKILL_ROOT = pathlib.Path(__file__).resolve().parents[2]
RESOURCES_DIR = SKILL_ROOT / "v2_runtime" / "resources"

__all__ = [
    "SKILL_ROOT",
    "RESOURCES_DIR",
]
