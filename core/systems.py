"""游戏系统模板（对应 REDESIGN.md §3.2 / OPTIMIZATION_AND_ESTIMATE.md E4）。

**薄模板化**（按拍板口径）：模板只承载「规则名 + 大成功/大失败范围 + 属性默认值 +
疯狂表路径 + 检定骰式」，判定分级逻辑仍在 ``component/dice.py``；模板缺失或非法时
一律回落硬编码，v2 输出不变（C5）。

模板示例（``data/systems/coc7.yaml``）::

    name: coc7
    display: "COC 7版"
    default_rule: 2
    rules:
      1: {name: 严格规则, great_success: {fixed: [1, 1]}, great_failure: {fixed: [100, 100]}}
      2: {name: COC7版规则, great_success: {fixed: [1, 1]},
          great_failure: {by_skill: {below: [96, 100], from: [100, 100]}}}
    attributes:
      力量: {roll: "3d6*5"}
    sanity:
      phobias: data/phobias.json
      manias: data/mania.json
    check:
      dice: 1d100

范围写法（``great_success`` / ``great_failure``）：

- ``{fixed: [lo, hi]}``            → ``lo..hi``
- ``{by_skill: {below: [lo, hi], from: [lo, hi]}, threshold: 50}``
- ``{clamp: {base: 5, with_skill: true}}`` → ``1..min(base, 技能值)``

``.sys`` 按群切换当前系统（存统一存储层 kv_config，键 ``system:<群号>``）。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from . import packs
from . import storage

DEFAULT_SYSTEM = "coc7"
_KV_PREFIX = "system:"


@dataclass
class System:
    name: str
    display: str = ""
    description: str = ""
    placeholder: bool = False
    rules: Dict[int, dict] = field(default_factory=dict)
    default_rule: Optional[int] = None
    attributes: Dict[str, Any] = field(default_factory=dict)
    sanity: Dict[str, Any] = field(default_factory=dict)
    check: Dict[str, Any] = field(default_factory=dict)
    path: str = ""
    pack: Optional[str] = None

    @property
    def title(self) -> str:
        return self.display or self.name


_cache: Optional[Dict[str, System]] = None
_errors: List[str] = []


def _parse(path: str, pack: Optional[str] = None) -> Optional[System]:
    ok, data = packs.read_yaml(path)
    if not ok or not isinstance(data, dict):
        return None

    stem = os.path.splitext(os.path.basename(path))[0]
    name = str(data.get("name") or stem).strip() or stem

    rules: Dict[int, dict] = {}
    raw_rules = data.get("rules")
    if isinstance(raw_rules, dict):
        for key, spec in raw_rules.items():
            try:
                rule_id = int(str(key).strip())
            except (TypeError, ValueError):
                continue
            if isinstance(spec, dict):
                rules[rule_id] = spec

    default_rule = data.get("default_rule")
    try:
        default_rule = int(default_rule) if default_rule is not None else None
    except (TypeError, ValueError):
        default_rule = None

    return System(
        name=name,
        display=str(data.get("display") or "").strip(),
        description=str(data.get("description") or "").strip(),
        placeholder=bool(data.get("placeholder", False)),
        rules=rules,
        default_rule=default_rule,
        attributes=data.get("attributes") if isinstance(data.get("attributes"), dict) else {},
        sanity=data.get("sanity") if isinstance(data.get("sanity"), dict) else {},
        check=data.get("check") if isinstance(data.get("check"), dict) else {},
        path=path,
        pack=pack,
    )


def load_all(force: bool = False) -> Dict[str, System]:
    """加载全部系统模板（内置 + 数据包），同名时内置优先。"""
    global _cache, _errors
    if _cache is not None and not force:
        return _cache

    discovery = packs.discover(force=force)
    result: Dict[str, System] = {}
    errors: List[str] = list(discovery.errors)

    for ref in discovery.systems:
        system = _parse(ref.path, ref.pack)
        if system is None:
            errors.append(f"系统模板无法解析：{ref.path}")
            continue
        if system.name in result:
            errors.append(f"系统名重复：{system.name}（已忽略 {ref.path}）")
            continue
        result[system.name] = system

    _cache = result
    _errors = errors
    return result


def reload() -> None:
    """清空缓存（``.pack reload`` 或手工改 YAML 后调用）。"""
    global _cache, _errors
    _cache = None
    _errors = []


def errors() -> List[str]:
    """最近一次加载过程中的错误列表。"""
    load_all()
    return list(_errors)


def get(name: str) -> Optional[System]:
    if not name:
        return None
    return load_all().get(str(name).strip())


def list_systems() -> List[System]:
    return list(load_all().values())


# ----------------- 按群切换 -----------------


def active_name(group_id: Any = None) -> str:
    """本群当前系统名；没有记录 / 记录失效时回落到默认系统。"""
    if not group_id:
        return DEFAULT_SYSTEM
    try:
        value = storage.kv_get(f"{_KV_PREFIX}{group_id}", None)
    except Exception:
        return DEFAULT_SYSTEM
    name = str(value or "").strip()
    if name and name in load_all():
        return name
    return DEFAULT_SYSTEM


def set_active(group_id: Any, name: str) -> bool:
    """把本群系统切换为 ``name``；写入失败返回 False。"""
    if not group_id:
        return False
    return bool(storage.kv_set(f"{_KV_PREFIX}{group_id}", str(name)))


# ----------------- 规则范围求值 -----------------


def _eval_spec(spec: Any, skill: int) -> Optional[range]:
    if isinstance(spec, (list, tuple)) and len(spec) == 2:
        spec = {"fixed": list(spec)}
    if not isinstance(spec, dict):
        return None

    try:
        if "fixed" in spec:
            lo, hi = spec["fixed"][0], spec["fixed"][1]
        elif "by_skill" in spec:
            branches = spec["by_skill"]
            threshold = int(spec.get("threshold", 50))
            branch = branches["from" if skill >= threshold else "below"]
            lo, hi = branch[0], branch[1]
        elif "clamp" in spec:
            clamp = spec["clamp"]
            base = int(clamp.get("base", 5))
            hi = min(base, skill) if clamp.get("with_skill", True) else base
            lo = 1
        else:
            return None
        lo, hi = int(lo), int(hi)
    except (TypeError, ValueError, KeyError, IndexError):
        return None

    if lo < 1 or hi > 100 or lo > hi:
        return None
    return range(lo, hi + 1)


def range_for(system_name: Optional[str], rule: Any, kind: str, skill: int) -> Optional[range]:
    """按模板求某个规则的大成功/大失败范围。

    ``kind`` 取 ``great_success`` / ``great_failure``；模板缺失、规则缺失或写法非法时
    返回 ``None``，调用方（``component/rules.py``）回落硬编码。
    """
    system = get(system_name or DEFAULT_SYSTEM)
    if system is None:
        return None
    try:
        rule_id = int(rule)
    except (TypeError, ValueError):
        return None
    spec = system.rules.get(rule_id)
    if not isinstance(spec, dict):
        return None
    try:
        skill_value = int(skill)
    except (TypeError, ValueError):
        return None
    return _eval_spec(spec.get(kind), skill_value)


def rule_name(system_name: Optional[str], rule: Any) -> str:
    """模板里写的规则名；没有则返回空串。"""
    system = get(system_name or DEFAULT_SYSTEM)
    if system is None:
        return ""
    try:
        spec = system.rules.get(int(rule))
    except (TypeError, ValueError):
        return ""
    if not isinstance(spec, dict):
        return ""
    return str(spec.get("name") or "").strip()
