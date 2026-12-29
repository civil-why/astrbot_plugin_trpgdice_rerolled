"""内置玩法模块（ext）注册表与按群开关（对应 REDESIGN.md §3.11 L2 / C2）。

按 C2：不做动态代码加载，玩法模块是**内置硬编码**，统一用 ``extensions/base.py``
的 ``ExtBase`` 接口自注册；这里只负责「有哪些模块」与「本群开没开」。

开关状态存统一存储层 kv_config，键 ``ext:<群号>`` → ``{模块名: bool}``；
没有记录的模块用各自的 ``default_enabled``。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from . import storage

_KV_PREFIX = "ext:"


@dataclass
class ExtInfo:
    name: str
    description: str = ""
    commands: Tuple[str, ...] = ()
    default_enabled: bool = True


_registry: Dict[str, ExtInfo] = {}


def register(
    name: str,
    description: str = "",
    commands: Any = (),
    default_enabled: bool = True,
) -> ExtInfo:
    """注册一个内置模块；重复注册同名模块会覆盖。"""
    key = str(name or "").strip()
    if not key:
        raise ValueError("ext 名称不能为空")
    if isinstance(commands, str):
        commands = (commands,)
    info = ExtInfo(
        name=key,
        description=str(description or ""),
        commands=tuple(str(cmd).strip().lower() for cmd in commands if str(cmd).strip()),
        default_enabled=bool(default_enabled),
    )
    _registry[key] = info
    return info


def unregister(name: str) -> None:
    _registry.pop(str(name or "").strip(), None)


def clear_registry() -> None:
    """清空注册表（测试用）。"""
    _registry.clear()


def get(name: str) -> Optional[ExtInfo]:
    return _registry.get(str(name or "").strip())


def list_exts() -> List[ExtInfo]:
    return list(_registry.values())


# ----------------- 按群开关 -----------------


def _kv_key(group_id: Any) -> str:
    return f"{_KV_PREFIX}{group_id or 'global'}"


def state(group_id: Any) -> Dict[str, bool]:
    """本群显式设置过的开关（未设置的模块不在其中）。"""
    raw = storage.kv_get(_kv_key(group_id), None)
    if not isinstance(raw, dict):
        return {}
    return {str(key): bool(value) for key, value in raw.items()}


def is_enabled(name: str, group_id: Any) -> bool:
    """本群该模块是否启用；未知模块一律视为未启用。"""
    info = get(name)
    if info is None:
        return False
    explicit = state(group_id).get(info.name)
    if explicit is None:
        return info.default_enabled
    return bool(explicit)


def set_enabled(name: str, group_id: Any, enabled: bool) -> bool:
    """写入本群开关，返回是否落盘成功。"""
    info = get(name)
    if info is None:
        return False
    current = state(group_id)
    current[info.name] = bool(enabled)
    return bool(storage.kv_set(_kv_key(group_id), current))
