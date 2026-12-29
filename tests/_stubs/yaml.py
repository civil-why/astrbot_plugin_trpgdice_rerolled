"""极简 YAML 子集解析器（**仅开发机验证用**，不要在生产环境依赖它）。

开发机（WorkBuddy 自带 Python）没有 pyyaml，而 ``core/packs.py`` 等模块需要
``import yaml``。本文件只覆盖本插件数据文件实际用到的写法：

- 整行 / 行尾注释（``#``，引号内的 ``#`` 不算）
- 缩进块映射 ``key: value`` / ``key:`` + 缩进子块
- 缩进块序列 ``- item``
- flow 映射 ``{a: 1, b: [1, 2]}`` 与 flow 序列 ``[1, 2]``
- 标量：int / float / bool / null / 引号字符串 / 裸字符串

**不支持**：锚点、多文档、块标量（``|`` / ``>``）、序列里的映射项（``- key: value``）、
复杂键、标签。AstrBot 环境里有真 pyyaml，本文件不会被用到。

用法（只在缺 pyyaml 时手动指定，不要写进测试文件里，避免影响其它用例）::

    PYTHONPATH=tests/_stubs python -m unittest discover -s tests -p "test_packs.py"
"""

from __future__ import annotations

import re
from typing import Any, List, Tuple

_INT_RE = re.compile(r"^[+-]?\d+$")
_FLOAT_RE = re.compile(r"^[+-]?(\d+\.\d*|\.\d+)([eE][+-]?\d+)?$")


def _strip_comment(line: str) -> str:
    out = []
    quote = ""
    for char in line:
        if quote:
            out.append(char)
            if char == quote:
                quote = ""
            continue
        if char in ("'", '"'):
            quote = char
            out.append(char)
            continue
        if char == "#":
            break
        out.append(char)
    return "".join(out).rstrip()


def _scalar(token: str) -> Any:
    token = token.strip()
    if not token:
        return None
    if len(token) >= 2 and token[0] == token[-1] and token[0] in ("'", '"'):
        return token[1:-1]
    lowered = token.lower()
    if lowered in ("true", "yes", "on"):
        return True
    if lowered in ("false", "no", "off"):
        return False
    if lowered in ("null", "~", "none"):
        return None
    if _INT_RE.match(token):
        return int(token)
    if _FLOAT_RE.match(token):
        return float(token)
    return token


def _split_flow(text: str) -> List[str]:
    """按顶层逗号切分 flow 内容（忽略括号与引号内的逗号）。"""
    parts: List[str] = []
    buf: List[str] = []
    depth = 0
    quote = ""
    for char in text:
        if quote:
            buf.append(char)
            if char == quote:
                quote = ""
            continue
        if char in ("'", '"'):
            quote = char
            buf.append(char)
            continue
        if char in "[{":
            depth += 1
        elif char in "]}":
            depth -= 1
        if char == "," and depth == 0:
            parts.append("".join(buf))
            buf = []
            continue
        buf.append(char)
    tail = "".join(buf)
    if tail.strip():
        parts.append(tail)
    return [part.strip() for part in parts if part.strip()]


def _value(token: str) -> Any:
    token = token.strip()
    if token.startswith("{") and token.endswith("}"):
        result = {}
        for part in _split_flow(token[1:-1]):
            key, _, raw = part.partition(":")
            result[_key(key)] = _value(raw)
        return result
    if token.startswith("[") and token.endswith("]"):
        return [_value(part) for part in _split_flow(token[1:-1])]
    return _scalar(token)


def _key(token: str) -> Any:
    token = token.strip()
    if len(token) >= 2 and token[0] == token[-1] and token[0] in ("'", '"'):
        return token[1:-1]
    if _INT_RE.match(token):
        return int(token)
    return token


def _parse_block(lines: List[Tuple[int, str]], index: int, indent: int) -> Tuple[Any, int]:
    if index < len(lines) and lines[index][1].startswith("- "):
        return _parse_sequence(lines, index, indent)
    return _parse_mapping(lines, index, indent)


def _parse_sequence(lines: List[Tuple[int, str]], index: int, indent: int) -> Tuple[List[Any], int]:
    items: List[Any] = []
    while index < len(lines):
        line_indent, content = lines[index]
        if line_indent != indent or not content.startswith("- "):
            break
        body = content[2:].strip()
        index += 1
        if body:
            items.append(_value(body))
            continue
        if index < len(lines) and lines[index][0] > indent:
            value, index = _parse_block(lines, index, lines[index][0])
            items.append(value)
        else:
            items.append(None)
    return items, index


def _parse_mapping(lines: List[Tuple[int, str]], index: int, indent: int) -> Tuple[dict, int]:
    result: dict = {}
    while index < len(lines):
        line_indent, content = lines[index]
        if line_indent != indent or content.startswith("- "):
            break
        key_raw, sep, rest = content.partition(":")
        if not sep:
            break
        key = _key(key_raw)
        rest = rest.strip()
        index += 1
        if rest:
            result[key] = _value(rest)
            continue
        if index < len(lines) and lines[index][0] > indent:
            result[key], index = _parse_block(lines, index, lines[index][0])
        elif index < len(lines) and lines[index][0] == indent and lines[index][1].startswith("- "):
            result[key], index = _parse_sequence(lines, index, indent)
        else:
            result[key] = None
    return result, index


def safe_load(stream: Any) -> Any:
    """解析 YAML 文本 / 文件对象，返回 dict / list / 标量 / None。"""
    text = stream.read() if hasattr(stream, "read") else str(stream or "")
    lines: List[Tuple[int, str]] = []
    for raw in text.splitlines():
        cleaned = _strip_comment(raw)
        if not cleaned.strip():
            continue
        if cleaned.strip() in ("---", "..."):
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        lines.append((indent, cleaned.strip()))

    if not lines:
        return None
    value, _ = _parse_block(lines, 0, lines[0][0])
    return value


def safe_dump(data: Any, stream: Any = None, **kwargs: Any) -> str:
    """极简 dump（测试里用不到完整语义，只保证能往返简单结构）。"""
    import json

    text = json.dumps(data, ensure_ascii=False, indent=2)
    if stream is not None:
        stream.write(text)
        return ""
    return text
