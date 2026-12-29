"""权限体系（对应 REDESIGN.md §3.6，按拍板：骰主 = AstrBot 管理员）。

- **骰主**：``event.is_admin()``（AstrBot 的 ``admins_id``）为真即骰主；
  另可通过配置 ``permission.masters`` 追加（由 main.py 启动时注入，见
  :func:`set_extra_masters`）。
- **黑名单**：按用户 / 群存进统一存储层 kv_config（键 ``blacklist``），
  router 最前端命中即丢弃事件；骰主不受黑名单影响。
- ``.bot on/off``（本群开关）**不受权限限制**，保持群内人人可用；
  只有 ``.bot off all`` / ``.bot on all``、``.black`` 需要骰主。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from . import storage

_KV_KEY = "blacklist"

_USER_KINDS = {"user", "u", "member", "用户", "人"}
_GROUP_KINDS = {"group", "g", "群"}

_extra_masters: List[str] = []
# 黑名单在 router 最前端每条消息都要查一次，这里加内存缓存，避免每条消息打一次 SQLite
_cache: Optional[Dict[str, List[str]]] = None


def set_extra_masters(ids: Any) -> None:
    """注入额外的骰主用户 ID（配置 ``permission.masters``）。"""
    global _extra_masters
    if isinstance(ids, str):
        ids = [ids]
    if not isinstance(ids, (list, tuple, set)):
        _extra_masters = []
        return
    _extra_masters = [str(item).strip() for item in ids if str(item).strip()]


def extra_masters() -> List[str]:
    return list(_extra_masters)


def is_master(event: Any) -> bool:
    """发送者是否是骰主（AstrBot 管理员或额外配置的骰主）。"""
    try:
        if event.is_admin():
            return True
    except Exception:
        pass

    try:
        sender = str(event.get_sender_id() or "").strip()
    except Exception:
        sender = ""
    return bool(sender) and sender in _extra_masters


# ----------------- 黑名单 -----------------


def _empty() -> Dict[str, List[str]]:
    return {"users": [], "groups": []}


def _copy(data: Dict[str, List[str]]) -> Dict[str, List[str]]:
    return {"users": list(data["users"]), "groups": list(data["groups"])}


def reset_cache() -> None:
    """清空内存缓存（手工改库 / 测试时使用）。"""
    global _cache
    _cache = None


def _read() -> Dict[str, List[str]]:
    global _cache
    if _cache is not None:
        return _copy(_cache)

    raw = storage.kv_get(_KV_KEY, None)
    result = _empty()
    if isinstance(raw, dict):
        for key in ("users", "groups"):
            values = raw.get(key)
            if not isinstance(values, list):
                continue
            result[key] = [str(item).strip() for item in values if str(item).strip()]

    _cache = _copy(result)
    return result


def _write(data: Dict[str, List[str]]) -> bool:
    global _cache
    ok = bool(storage.kv_set(_KV_KEY, data))
    if ok:
        _cache = _copy(data)
    return ok


def list_all() -> Dict[str, List[str]]:
    return _read()


def is_blocked(user_id: Any = None, group_id: Any = None) -> bool:
    """该用户或该群是否在黑名单里。"""
    data = _read()
    user = str(user_id or "").strip()
    group = str(group_id or "").strip()
    if user and user in data["users"]:
        return True
    if group and group in data["groups"]:
        return True
    return False


def _bucket(kind: Any) -> str:
    key = str(kind or "").strip().lower()
    if key in _USER_KINDS:
        return "users"
    if key in _GROUP_KINDS:
        return "groups"
    return ""


def bucket(kind: Any) -> str:
    """把用户输入的类型词归一化成 ``users`` / ``groups``；无法识别返回空串。"""
    return _bucket(kind)


def add(kind: Any, value: Any) -> Tuple[bool, str]:
    """加入黑名单，返回 ``(是否成功, 错误码)``。"""
    target_bucket = _bucket(kind)
    target = str(value or "").strip()
    if not target_bucket:
        return False, "bad_kind"
    if not target:
        return False, "bad_value"

    data = _read()
    if target in data[target_bucket]:
        return False, "exists"
    data[target_bucket].append(target)
    if not _write(data):
        return False, "storage_error"
    return True, ""


def remove(kind: Any, value: Any) -> Tuple[bool, str]:
    target_bucket = _bucket(kind)
    target = str(value or "").strip()
    if not target_bucket:
        return False, "bad_kind"
    if not target:
        return False, "bad_value"

    data = _read()
    if target not in data[target_bucket]:
        return False, "missing"
    data[target_bucket].remove(target)
    if not _write(data):
        return False, "storage_error"
    return True, ""
