"""牌堆（对应 REDESIGN.md §3.4，按拍板做**简版只读**）。

- 牌堆文件：``data/decks/<名称>.yaml``（或数据包里的 ``decks/``），**只读**，
  命令不能新建 / 增删条目——要改牌堆就改文件，然后 ``.pack reload``；
- 每行一条：``items`` / ``cards`` / ``list`` 任选其一，或直接把 YAML 写成顶层列表；
- 不重复抽取：已抽索引按群存进统一存储层 kv_config（键 ``deck_drawn:<群号>``），重启不重置；
- 不做权重 / 多抽模式 / 海豹牌组格式兼容（本次范围外）。

抽取接口返回 ``(是否成功, 错误码, 抽到的条目)``，文案由 handler 组装。
"""

from __future__ import annotations

import os
import random
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from . import packs
from . import storage

MAX_DRAW = 5
_KV_PREFIX = "deck_drawn:"


@dataclass
class Deck:
    name: str
    display: str = ""
    description: str = ""
    items: List[str] = field(default_factory=list)
    path: str = ""
    pack: Optional[str] = None

    @property
    def title(self) -> str:
        return self.display or self.name

    @property
    def size(self) -> int:
        return len(self.items)


_cache: Optional[Dict[str, Deck]] = None
_errors: List[str] = []


def _parse(path: str, pack: Optional[str] = None) -> Optional[Deck]:
    ok, data = packs.read_yaml(path)
    if not ok:
        return None

    meta: Dict[str, Any] = {}
    raw_items: Any = None
    if isinstance(data, list):
        raw_items = data
    elif isinstance(data, dict):
        meta = data
        for key in ("items", "cards", "list"):
            if isinstance(data.get(key), list):
                raw_items = data[key]
                break
    if not isinstance(raw_items, list):
        return None

    items = [
        str(item).strip()
        for item in raw_items
        if isinstance(item, (str, int, float)) and str(item).strip()
    ]
    if not items:
        return None

    stem = os.path.splitext(os.path.basename(path))[0]
    name = str(meta.get("name") or stem).strip() or stem
    return Deck(
        name=name,
        display=str(meta.get("display") or "").strip(),
        description=str(meta.get("description") or "").strip(),
        items=items,
        path=path,
        pack=pack,
    )


def load_all(force: bool = False) -> Dict[str, Deck]:
    """加载全部牌堆（内置 + 数据包），同名时内置优先。"""
    global _cache, _errors
    if _cache is not None and not force:
        return _cache

    discovery = packs.discover(force=force)
    result: Dict[str, Deck] = {}
    errors: List[str] = list(discovery.errors)

    for ref in discovery.decks:
        deck = _parse(ref.path, ref.pack)
        if deck is None:
            errors.append(f"牌堆无法解析或没有条目：{ref.path}")
            continue
        if deck.name in result:
            errors.append(f"牌堆名重复：{deck.name}（已忽略 {ref.path}）")
            continue
        result[deck.name] = deck

    _cache = result
    _errors = errors
    return result


def reload() -> None:
    """清空缓存（``.pack reload`` 或手工改 YAML 后调用）。"""
    global _cache, _errors
    _cache = None
    _errors = []


def errors() -> List[str]:
    load_all()
    return list(_errors)


def get(name: str) -> Optional[Deck]:
    if not name:
        return None
    return load_all().get(str(name).strip())


def list_decks() -> List[Deck]:
    return list(load_all().values())


# ----------------- 已抽索引（按群持久化） -----------------


def _kv_key(group_id: Any) -> str:
    return f"{_KV_PREFIX}{group_id or 'global'}"


def _read_state(group_id: Any) -> Dict[str, List[int]]:
    raw = storage.kv_get(_kv_key(group_id), None)
    if not isinstance(raw, dict):
        return {}
    state: Dict[str, List[int]] = {}
    for name, indices in raw.items():
        if not isinstance(indices, list):
            continue
        cleaned = []
        for index in indices:
            try:
                cleaned.append(int(index))
            except (TypeError, ValueError):
                continue
        state[str(name)] = cleaned
    return state


def drawn(group_id: Any, deck_name: str) -> List[int]:
    """本群该牌堆已抽走的条目下标。"""
    return list(_read_state(group_id).get(str(deck_name), []))


def _write_state(group_id: Any, state: Dict[str, List[int]]) -> bool:
    return bool(storage.kv_set(_kv_key(group_id), state))


def remaining(group_id: Any, deck_name: str) -> List[int]:
    """本群该牌堆还没抽过的条目下标。"""
    deck = get(deck_name)
    if deck is None:
        return []
    used = set(drawn(group_id, deck.name))
    return [index for index in range(deck.size) if index not in used]


def draw(
    deck_name: str,
    group_id: Any,
    count: Any = 1,
    rng: Optional[random.Random] = None,
) -> Tuple[bool, str, List[str]]:
    """不重复抽取。

    返回 ``(ok, 错误码, 条目)``；错误码：``not_found`` / ``bad_count`` /
    ``exhausted`` / ``not_enough`` / ``storage_error``。
    """
    deck = get(deck_name)
    if deck is None:
        return False, "not_found", []

    try:
        count = int(count)
    except (TypeError, ValueError):
        return False, "bad_count", []
    if count < 1 or count > MAX_DRAW:
        return False, "bad_count", []

    state = _read_state(group_id)
    used = set(state.get(deck.name, []))
    available = [index for index in range(deck.size) if index not in used]
    if not available:
        return False, "exhausted", []
    if count > len(available):
        return False, "not_enough", []

    picker = rng or random
    picked = picker.sample(available, count)

    state[deck.name] = sorted(used | set(picked))
    if not _write_state(group_id, state):
        # 落盘失败：本次抽取仍然有效，但不保证重启后不重复
        return True, "storage_error", [deck.items[index] for index in picked]
    return True, "", [deck.items[index] for index in picked]


def reset(deck_name: str, group_id: Any) -> bool:
    """把某个牌堆已抽索引清空（洗回）。"""
    deck = get(deck_name)
    if deck is None:
        return False
    state = _read_state(group_id)
    state.pop(deck.name, None)
    return _write_state(group_id, state)


def reset_all(group_id: Any) -> bool:
    """清空本群全部牌堆的已抽索引。"""
    return _write_state(group_id, {})
