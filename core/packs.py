"""L1 数据包加载器（对应 REDESIGN.md §3.11「扩展包兼容机制」）。

只做「数据即扩展」：扫描 ``data/systems``、``data/decks``、``data/packs/<包名>/``，
每个包用 ``pack.yaml`` 声明清单。**不加载任何 Python 代码**——按 C2，L2 动态代码加载已取消，
玩法模块是内置硬编码（见 ``extensions/``），数据包只承载模板 / 牌堆 / 同义词表。

清单格式（``data/packs/<包名>/pack.yaml``）::

    name: my-pack
    version: "1.0"
    author: someone
    description: 一句话说明
    provides:
      systems: [coc7x]
      decks: [mydeck]
    requires:
      systems: [coc7]

包目录里可以放 ``systems/*.yaml``、``decks/*.yaml``、``synonyms.yaml``。

清单本身坏了（缺 name/version、无法解析）的包**整包跳过**，避免半加载状态；
``requires`` 不满足只记 warning，包内容照常加载。
"""

from __future__ import annotations

import importlib
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(PLUGIN_DIR, "data")
SYSTEMS_DIR = os.path.join(DATA_DIR, "systems")
DECKS_DIR = os.path.join(DATA_DIR, "decks")
PACKS_DIR = os.path.join(DATA_DIR, "packs")

YAML_EXTS = (".yaml", ".yml")


def read_yaml(path: str) -> Tuple[bool, Any]:
    """读取 YAML，失败返回 ``(False, None)``，绝不抛异常。"""
    try:
        import yaml  # AstrBot 环境自带

        with open(path, "r", encoding="utf-8") as f:
            return True, yaml.safe_load(f)
    except Exception:
        return False, None


def _str_list(value: Any) -> List[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if isinstance(item, (str, int)) and str(item).strip()]


def _norm_mapping(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


@dataclass
class FileRef:
    """一个数据文件的来源：路径 + 所属数据包（内置为 None）。"""

    path: str
    pack: Optional[str] = None


@dataclass
class PackInfo:
    name: str
    version: str = ""
    author: str = ""
    description: str = ""
    provides: Dict[str, Any] = field(default_factory=dict)
    requires: Dict[str, Any] = field(default_factory=dict)
    path: str = ""
    errors: List[str] = field(default_factory=list)  # 致命：整包跳过
    warnings: List[str] = field(default_factory=list)  # 非致命：照常加载

    @property
    def ok(self) -> bool:
        return not self.errors


@dataclass
class Discovery:
    systems: List[FileRef] = field(default_factory=list)
    decks: List[FileRef] = field(default_factory=list)
    synonyms: List[FileRef] = field(default_factory=list)
    packs: List[PackInfo] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)


_cache: Optional[Discovery] = None


def _list_data_files(directory: str) -> List[str]:
    if not os.path.isdir(directory):
        return []
    result = []
    try:
        for name in sorted(os.listdir(directory)):
            if name.startswith("."):
                continue
            if not name.lower().endswith(YAML_EXTS):
                continue
            path = os.path.join(directory, name)
            if os.path.isfile(path):
                result.append(path)
    except OSError:
        return []
    return result


def _find_manifest(pack_dir: str) -> Optional[str]:
    for name in ("pack.yaml", "pack.yml"):
        path = os.path.join(pack_dir, name)
        if os.path.isfile(path):
            return path
    return None


def load_manifest(pack_dir: str) -> PackInfo:
    """读取并校验一个包的清单；清单坏了返回带 errors 的 PackInfo。"""
    fallback_name = os.path.basename(os.path.normpath(pack_dir))
    info = PackInfo(name=fallback_name, path=pack_dir)

    manifest_path = _find_manifest(pack_dir)
    if not manifest_path:
        info.errors.append("缺少 pack.yaml")
        return info

    ok, data = read_yaml(manifest_path)
    if not ok or not isinstance(data, dict):
        info.errors.append("pack.yaml 无法解析")
        return info

    name = str(data.get("name") or "").strip()
    version = str(data.get("version") or "").strip()
    if not name:
        info.errors.append("pack.yaml 缺少 name")
    if not version:
        info.errors.append("pack.yaml 缺少 version")

    info.name = name or fallback_name
    info.version = version
    info.author = str(data.get("author") or "").strip()
    info.description = str(data.get("description") or "").strip()

    provides = _norm_mapping(data.get("provides"))
    info.provides = {
        "systems": _str_list(provides.get("systems")),
        "decks": _str_list(provides.get("decks")),
        "synonyms": bool(provides.get("synonyms")),
    }
    requires = _norm_mapping(data.get("requires"))
    info.requires = {
        "systems": _str_list(requires.get("systems")),
        "decks": _str_list(requires.get("decks")),
    }
    return info


def discover(force: bool = False) -> Discovery:
    """扫描数据目录，返回发现结果（带缓存；``force=True`` 或 :func:`reload` 后重扫）。"""
    global _cache
    if _cache is not None and not force:
        return _cache

    result = Discovery()

    for path in _list_data_files(SYSTEMS_DIR):
        result.systems.append(FileRef(path))
    for path in _list_data_files(DECKS_DIR):
        result.decks.append(FileRef(path))

    if os.path.isdir(PACKS_DIR):
        try:
            entries = sorted(os.listdir(PACKS_DIR))
        except OSError:
            entries = []
        for entry in entries:
            if entry.startswith("."):
                continue
            pack_dir = os.path.join(PACKS_DIR, entry)
            if not os.path.isdir(pack_dir):
                continue

            info = load_manifest(pack_dir)
            result.packs.append(info)
            if not info.ok:
                result.errors.extend(f"[{info.name}] {err}" for err in info.errors)
                continue

            for path in _list_data_files(os.path.join(pack_dir, "systems")):
                result.systems.append(FileRef(path, info.name))
            for path in _list_data_files(os.path.join(pack_dir, "decks")):
                result.decks.append(FileRef(path, info.name))
            synonyms_path = os.path.join(pack_dir, "synonyms.yaml")
            if os.path.isfile(synonyms_path):
                result.synonyms.append(FileRef(synonyms_path, info.name))

    known_systems = {
        os.path.splitext(os.path.basename(ref.path))[0] for ref in result.systems
    }
    for info in result.packs:
        if not info.ok:
            continue
        for required in info.requires.get("systems", []):
            if required not in known_systems:
                info.warnings.append(f"依赖的系统 {required} 不存在")

    _cache = result
    return result


def reload() -> Discovery:
    """重新扫描数据目录，并让系统模板 / 牌堆 / 同义词表缓存一并失效（``.pack reload``）。"""
    global _cache
    _cache = None

    # 函数内导入，避免与 systems / decks 的循环依赖
    for module_name in ("systems", "decks", "synonyms"):
        try:
            module = importlib.import_module(f".{module_name}", __package__)
            module.reload()
        except Exception:
            pass

    return discover(force=True)
