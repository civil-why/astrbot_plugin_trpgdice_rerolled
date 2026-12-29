"""
按群独立的骰娘总开关（`.bot off` / `.bot on`）。

作用域：
  - 群聊：以 ``group:<群号>`` 为键，本群开关只影响本群；
  - 私聊：以 ``private:<用户ID>`` 为键，与任何群互不影响。

实现：
  - 状态存放在统一存储层（core.storage 的 kv_config，键 ``bot_state``），
    首次访问时读入内存缓存，切换后写回，重启 AstrBot 依然有效；
  - 未出现过的群默认开启，可用配置 ``bot.default_enabled`` 改默认值；
  - 只拦截本插件自身的指令与日志，不拦截事件，其他插件、LLM 对话照常工作。
"""

from __future__ import annotations

import threading
import time
from typing import Any, Optional

try:  # 插件包内导入
    from ..core import storage
except ImportError:  # 单测把插件目录当作顶层路径时
    from core import storage  # type: ignore

_KV_KEY = "bot_state"

_lock = threading.RLock()
_cache: Optional[dict] = None


def _default_enabled() -> bool:
    """某个群从未切换过开关时的默认状态（配置 bot.default_enabled）。"""
    try:
        from .output import get_config

        return bool(get_config("bot.default_enabled", True))
    except Exception:
        return True


def session_key(event) -> str:
    """取当前会话的开关键：群聊用群号，私聊用用户 ID。"""
    group_id = ""
    try:
        group_id = str(event.get_group_id() or "").strip()
    except Exception:
        group_id = ""
    if group_id:
        return f"group:{group_id}"

    user_id = ""
    try:
        user_id = str(event.get_sender_id() or "").strip()
    except Exception:
        user_id = ""
    return f"private:{user_id}" if user_id else "default"


def _empty_state() -> dict:
    return {"version": 1, "groups": {}, "global_enabled": True}


def _read_state() -> dict:
    state = _empty_state()
    raw = storage.kv_get(_KV_KEY, None)
    if not isinstance(raw, dict):
        return state

    groups = raw.get("groups")
    if not isinstance(groups, dict):
        groups = {}

    for key, item in groups.items():
        if not isinstance(item, dict):
            continue
        state["groups"][str(key)] = {
            "enabled": bool(item.get("enabled", True)),
            "updated_at": item.get("updated_at"),
            "updated_by": item.get("updated_by"),
        }
    # 骰主 .bot off all 写入的全局开关；旧数据没有这个字段时视为开启
    state["global_enabled"] = bool(raw.get("global_enabled", True))
    return state


def _write_state(state: dict) -> bool:
    return storage.kv_set(_KV_KEY, state)


def _load() -> dict:
    global _cache
    if _cache is None:
        _cache = _read_state()
    return _cache


def get_state(key: str) -> dict:
    """返回某个群/会话的开关状态，字段 enabled / updated_at / updated_by。"""
    with _lock:
        item = _load()["groups"].get(key)
        if item is None:
            return {"enabled": _default_enabled(), "updated_at": None, "updated_by": None}
        return dict(item)


def is_globally_disabled() -> bool:
    """骰主是否用 ``.bot off all`` 全局关闭了骰娘。"""
    with _lock:
        return not bool(_load().get("global_enabled", True))


def set_global_enabled(enabled: bool, updated_by: Any = None) -> bool:
    """写入全局开关（``.bot off all`` / ``.bot on all``），返回是否落盘成功。"""
    global _cache
    with _lock:
        state = _load()
        new_state = {
            "version": 1,
            "groups": {key: dict(value) for key, value in state["groups"].items()},
            "global_enabled": bool(enabled),
        }
        ok = _write_state(new_state)
        _cache = new_state
        return ok


def is_enabled(key: str) -> bool:
    """该群/会话是否开启（键由 :func:`session_key` 生成）；全局关闭时一律视为关闭。"""
    if is_globally_disabled():
        return False
    return bool(get_state(key).get("enabled", True))


def set_enabled(key: str, enabled: bool, updated_by: Any = None) -> dict:
    """写入某个群/会话的开关并立即落盘，返回新的状态副本。"""
    global _cache
    with _lock:
        current = _load()
        groups = {k: dict(v) for k, v in current["groups"].items()}
        groups[key] = {
            "enabled": bool(enabled),
            "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "updated_by": str(updated_by) if updated_by else None,
        }
        state = {
            "version": 1,
            "groups": groups,
            "global_enabled": bool(current.get("global_enabled", True)),
        }
        # 落盘失败（只读目录等）时仍然更新内存状态，避免本次操作无效
        _write_state(state)
        _cache = state
        return dict(groups[key])


def reset_cache() -> None:
    """清空内存缓存（手动修改状态后或测试时使用）。"""
    global _cache
    with _lock:
        _cache = None
