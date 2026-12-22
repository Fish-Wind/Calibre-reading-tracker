"""
core/feature_loader.py — 可插拔玩法加载器。
自动扫描 features/ 目录下的所有模块或包（跳过以下划线 _ 开头的禁用项），
只需实现 register_feature(ctx) 即可自动挂载标签页或工具栏按钮。
"""

from __future__ import annotations

import importlib
import traceback
from pathlib import Path
from typing import Any, List, Tuple


def load_features(ctx: Any, features_dir: Path) -> Tuple[List[str], List[Tuple[str, str]]]:
    """
    返回 (成功加载的模块名列表, 失败的 (模块名, 错误信息) 列表)。
    删除或重命名任意 features/ 子项（如加前缀 _），下次启动即自动卸载该玩法。
    """
    loaded: List[str] = []
    errors: List[Tuple[str, str]] = []
    if not features_dir.exists():
        return loaded, errors

    candidates: List[str] = []
    for entry in sorted(features_dir.iterdir(), key=lambda p: p.name):
        if entry.name.startswith("_") or entry.name.startswith("."):
            continue
        if entry.is_file() and entry.suffix == ".py":
            candidates.append(entry.stem)
        elif entry.is_dir() and (entry / "__init__.py").exists():
            candidates.append(entry.name)

    for mod_name in candidates:
        full_name = f"features.{mod_name}"
        try:
            mod = importlib.import_module(full_name)
            hook = getattr(mod, "register_feature", None)
            if callable(hook):
                hook(ctx)
                loaded.append(mod_name)
        except Exception:
            errors.append((mod_name, traceback.format_exc()))

    return loaded, errors
