"""人物卡属性同义词（对应 REDESIGN.md §8.3「同义词外置 + 读时归一化」）。

v2 的做法是「写时复制」：保存人物卡时把同义词组内所有键都写成同一个值，
既让卡文件膨胀 3~4 倍，又会出现「改 str 却被 力量 覆盖」的错乱。

v3 改为：
- 读：``resolve_key`` / ``get_value`` 按同义词组归一化，缺哪个键都能读到值；
- 写：``set_value`` 只同步**该卡里已经存在**的同义词键，绝不新增键；
- 同义词表外置到 ``data/synonyms.yaml``，用户可自行增补。
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Tuple

# v2 内置同义词表（作为 YAML 缺失/损坏时的兜底，顺序与 v2 保持一致）
DEFAULT_GROUPS: List[List[str]] = [
    ["力量", "str"],
    ["敏捷", "dex"],
    ["意志", "pow"],
    ["体质", "con"],
    ["外貌", "app"],
    ["教育", "知识", "edu"],
    ["体型", "siz"],
    ["智力", "灵感", "int"],
    ["san", "san值", "理智", "理智值"],
    ["幸运", "运气"],
    ["mp", "魔法"],
    ["hp", "体力", "max_hp"],
    ["max_san"],
    ["计算机", "计算机使用", "电脑"],
    ["会计"],
    ["人类学"],
    ["估价"],
    ["考古学"],
    ["取悦"],
    ["攀爬"],
    ["信用", "信誉", "信用评级"],
    ["克苏鲁", "克苏鲁神话", "cm"],
    ["乔装"],
    ["闪避"],
    ["汽车", "驾驶", "汽车驾驶"],
    ["电气维修"],
    ["电子学"],
    ["话术"],
    ["斗殴"],
    ["手枪"],
    ["急救"],
    ["历史"],
    ["恐吓"],
    ["跳跃"],
    ["拉丁语"],
    ["母语"],
    ["法律"],
    ["图书馆", "图书馆使用"],
    ["聆听"],
    ["开锁", "撬锁", "锁匠"],
    ["机械维修"],
    ["医学"],
    ["博物学", "自然学"],
    ["领航", "导航"],
    ["神秘学"],
    ["重型操作", "重型机械", "操作重型机械", "重型"],
    ["说服"],
    ["精神分析"],
    ["心理学"],
    ["骑术"],
    ["妙手"],
    ["侦查"],
    ["潜行"],
    ["生存"],
    ["游泳"],
    ["投掷"],
    ["追踪"],
    ["驯兽"],
    ["潜水"],
    ["爆破"],
    ["读唇"],
    ["催眠"],
    ["炮术"],
]

_DATA_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    "synonyms.yaml",
)

_groups: Optional[List[List[str]]] = None
_index: Optional[Dict[str, Tuple[str, ...]]] = None


def _normalize_groups(raw: Any) -> List[List[str]]:
    groups: List[List[str]] = []
    if not isinstance(raw, list):
        return groups
    for item in raw:
        if isinstance(item, str):
            item = [item]
        if not isinstance(item, list):
            continue
        keys = [str(key).strip() for key in item if isinstance(key, str) and str(key).strip()]
        if keys:
            groups.append(keys)
    return groups


def _load_groups() -> List[List[str]]:
    try:
        import yaml  # AstrBot 环境自带

        with open(_DATA_PATH, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f)
        if isinstance(raw, dict):
            raw = raw.get("groups")
        groups = _normalize_groups(raw)
        if groups:
            return groups
    except Exception:
        pass
    return [list(group) for group in DEFAULT_GROUPS]


def groups() -> List[List[str]]:
    """返回原始同义词组（未合并）。"""
    global _groups
    if _groups is None:
        _groups = _load_groups()
    return _groups


def _build_index() -> Dict[str, Tuple[str, ...]]:
    """把有交集的同义词组合并成连通分量，避免「电脑」这类跨组重复键产生歧义。"""
    parent: Dict[str, str] = {}
    order: List[str] = []

    def find(key: str) -> str:
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra == rb:
            return
        # 以先出现的键作为代表，保持 v2 的优先级顺序
        if order.index(ra) <= order.index(rb):
            parent[rb] = ra
        else:
            parent[ra] = rb

    for group in groups():
        for key in group:
            if key not in parent:
                parent[key] = key
                order.append(key)
        for key in group[1:]:
            union(group[0], key)

    merged: Dict[str, List[str]] = {}
    for key in order:
        merged.setdefault(find(key), []).append(key)

    return {key: tuple(members) for members in merged.values() for key in members}


def _get_index() -> Dict[str, Tuple[str, ...]]:
    global _index
    if _index is None:
        _index = _build_index()
    return _index


def reload() -> None:
    """重新加载同义词表（修改 data/synonyms.yaml 后调用）。"""
    global _groups, _index
    _groups = None
    _index = None


def synonyms_of(key: str) -> Tuple[str, ...]:
    """返回与 key 同义的全部键（含 key 本身，按优先级排序）。"""
    if not key:
        return ()
    return _get_index().get(str(key), (str(key),))


def resolve_key(attributes: Dict[str, Any], key: str) -> Optional[str]:
    """返回 attributes 中与 key 同义且**实际存在**的键；都不存在返回 None。

    优先返回 key 本身（存在时），否则按同义词优先级返回第一个存在的键。
    """
    if not isinstance(attributes, dict) or not key:
        return None
    if key in attributes:
        return key
    for candidate in synonyms_of(key):
        if candidate in attributes:
            return candidate
    return None


def get_value(attributes: Dict[str, Any], key: str, default: Any = None) -> Any:
    """按同义词归一化读取属性值。"""
    actual = resolve_key(attributes, key)
    if actual is None:
        return default
    return attributes.get(actual, default)


def present_synonyms(attributes: Dict[str, Any], key: str) -> List[str]:
    """返回该卡里与 key 同义且已存在的全部键。"""
    if not isinstance(attributes, dict):
        return []
    return [candidate for candidate in synonyms_of(key) if candidate in attributes]


def set_value(
    attributes: Dict[str, Any],
    key: str,
    value: Any,
    allow_new: bool = False,
) -> Optional[str]:
    """写入属性值，并同步该卡中**已存在**的同义词键。

    Returns:
        实际写入的键名；key 不存在且 allow_new=False 时返回 None。
    """
    if not isinstance(attributes, dict) or not key:
        return None
    actual = resolve_key(attributes, key)
    if actual is None:
        if not allow_new:
            return None
        attributes[key] = value
        return key
    for candidate in present_synonyms(attributes, actual):
        attributes[candidate] = value
    return actual
