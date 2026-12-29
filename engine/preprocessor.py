"""表达式预处理：把跑团常用但 ``d20`` 不认识的语法改写/求值成 ``d20`` 能吃的形式。

处理的语法：
  连掷        ``3#1d20``            → 同一表达式掷 3 次（d20 无 # 语法）
  COC 奖惩骰  ``1d100b2`` / ``1d100p1`` → 预求值后替换为整数（十位重骰取 min/max）
  v2 兼容     ``3#b`` / ``3#p``      → 等价 ``3#1d100b1`` / ``3#1d100p1``
  属性引用    ``@力量`` / ``@san``    → 查人物卡后替换为整数
  Fate 骰     ``4dF``               → ``4d3-8``（每颗取值 -1/0/+1，总和分布一致）
  keep/drop   ``10d6k5``→``10d6kh5``、``4d6dl1``→``4d6pl1``、``4d6dh1``→``4d6ph1``
  乘号兼容    ``x`` / ``X``          → ``*``（仅在两个操作数之间，不破坏属性名）
  WoD 成功数  ``8d10>7``（整式）      → 自行求值，输出成功数

不在支持范围（抛 UnsupportedExpression，由调用方回落旧解析器）：
  非 d100 的奖惩骰、``2d100b1`` 这类多颗奖惩骰、``q`` 选择器等。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple

MAX_EXPRESSION_LENGTH = 200
MAX_BONUS_PENALTY = 10


class EngineError(Exception):
    """引擎异常基类。"""


class ExpressionError(EngineError):
    """明确的用户错误（超限 / 属性找不到 / 空表达式），调用方应直接报错而不是回落。"""


class UnsupportedExpression(EngineError):
    """引擎不支持的语法，调用方应回落 v2 旧解析器。"""


@dataclass
class CocBonusPenalty:
    """一处 COC 奖励/惩罚骰占位。"""

    placeholder: str
    kind: str  # "b" 奖励 / "p" 惩罚
    extra: int  # 额外十位骰数量
    faces: int = 100
    count: int = 1

    @property
    def label(self) -> str:
        return f"{self.count}d{self.faces}{self.kind}{self.extra}"


@dataclass
class Prepared:
    """预处理结果。"""

    repeat: int = 1
    template: str = ""
    coc_specs: List[CocBonusPenalty] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    wod: Optional[Tuple[int, int, int]] = None  # (count, faces, threshold)


_REPEAT_RE = re.compile(r"^(\d+)?#(.+)$", re.S)
_WOD_RE = re.compile(r"^(\d*)d(\d+)\s*>\s*(-?\d+)$", re.I)
# v2 兼容的乘号：只在「操作数 x 操作数」的位置替换，
# 避免把属性名里的 x（如 @max_san、@dex）误改成 *
_MUL_RE = re.compile(r"(?<=[\d)])\s*[xX]\s*(?=[\d(@])")
_FATE_RE = re.compile(r"(?<![0-9a-zA-Z])(\d*)dF(?![0-9a-zA-Z])")
# drop 算符紧跟在骰子后面（如 4d6dl1），因此只禁止前面是字母
_DROP_RE = re.compile(r"(?<![a-zA-Z])[dD]([lhLH])(\d+)(?![0-9a-zA-Z])")
_KEEP_RE = re.compile(r"(?<![0-9a-zA-Z])(\d*)d(\d+)[kK](\d+)(?![0-9a-zA-Z])")
_COC_BP_RE = re.compile(r"(?<![0-9a-zA-Z])(\d*)d(\d+)\s*([bpBP])\s*(\d*)(?![0-9a-zA-Z])")
_ATTR_RE = re.compile(r"@([\u4e00-\u9fa5a-zA-Z_][\u4e00-\u9fa5a-zA-Z0-9_]*)")
# 限额校验用：允许后面跟 set 算符/选择器（kh1、ro<3 等）
_DICE_RE = re.compile(r"(?<![0-9a-zA-Z])(\d*)d(\d+)", re.I)


def _apply_multiply(expr: str) -> str:
    """把 v2 兼容的 ``x`` / ``X`` 乘号改写成 ``*``（仅在两个操作数之间）。"""
    return _MUL_RE.sub("*", expr)


def _apply_fate(expr: str, notes: List[str]) -> str:
    def _sub(match: "re.Match") -> str:
        count = int(match.group(1) or 1)
        notes.append(f"{count}dF → {count}d3-{2 * count}")
        return f"{count}d3-{2 * count}"

    return _FATE_RE.sub(_sub, expr)


def _apply_keep_drop(expr: str) -> str:
    # dl1/dh1 → pl1/ph1（d20 的 drop 算符是 p）
    def _drop(match: "re.Match") -> str:
        op = match.group(1).lower()
        return f"p{op}{match.group(2)}"

    expr = _DROP_RE.sub(_drop, expr)

    # v2 的 kN = 保留最高 N 颗 → d20 的 khN
    def _keep(match: "re.Match") -> str:
        return f"{match.group(1)}d{match.group(2)}kh{match.group(3)}"

    return _KEEP_RE.sub(_keep, expr)


def _extract_coc_bp(expr: str) -> Tuple[str, List[CocBonusPenalty]]:
    specs: List[CocBonusPenalty] = []

    def _sub(match: "re.Match") -> str:
        count = int(match.group(1) or 1)
        faces = int(match.group(2))
        kind = match.group(3).lower()
        extra_raw = match.group(4)
        extra = int(extra_raw) if extra_raw else 1

        if faces != 100:
            raise UnsupportedExpression("奖惩骰仅支持 d100")
        if count != 1:
            raise UnsupportedExpression("奖惩骰只支持单颗 d100")
        if not 1 <= extra <= MAX_BONUS_PENALTY:
            raise ExpressionError(f"奖励/惩罚骰数量需在 1~{MAX_BONUS_PENALTY} 之间")

        placeholder = f"__COCBP{len(specs)}__"
        specs.append(CocBonusPenalty(placeholder=placeholder, kind=kind, extra=extra, faces=faces, count=count))
        return placeholder

    return _COC_BP_RE.sub(_sub, expr), specs


def _apply_attrs(expr: str, resolver: Optional[Callable[[str], Optional[int]]]) -> str:
    if "@" not in expr:
        return expr
    if resolver is None:
        raise ExpressionError("当前没有可用的人物卡，无法解析 @属性")

    def _sub(match: "re.Match") -> str:
        name = match.group(1)
        try:
            value = resolver(name)
        except Exception:
            value = None
        if value is None:
            raise ExpressionError(f"未找到属性 @{name}")
        try:
            return str(int(value))
        except (TypeError, ValueError):
            raise ExpressionError(f"属性 @{name} 不是数值")

    return _ATTR_RE.sub(_sub, expr)


def _check_limits(expr: str, max_count: int, max_faces: int) -> None:
    for match in _DICE_RE.finditer(expr):
        count = int(match.group(1) or 1)
        faces = int(match.group(2))
        if not (1 <= count <= max_count and 1 <= faces <= max_faces):
            raise ExpressionError(
                f"骰子个数 1-{max_count}，面数 1-{max_faces}，否则非法！"
            )


def prepare(
    raw: str,
    attr_resolver: Optional[Callable[[str], Optional[int]]] = None,
    *,
    max_count: int = 100,
    max_faces: int = 1000,
    max_repeat: int = 20,
) -> Prepared:
    """把原始表达式预处理成 ``d20`` 可求值的模板。

    Raises:
        ExpressionError: 明确的用户错误。
        UnsupportedExpression: 引擎不支持，应回落旧解析器。
    """
    expr = (raw or "").strip()
    if not expr:
        raise ExpressionError("表达式为空")

    expr = _apply_multiply(expr)

    if len(expr) > MAX_EXPRESSION_LENGTH:
        raise ExpressionError(f"表达式过长（上限 {MAX_EXPRESSION_LENGTH} 字符）")

    repeat = 1
    match_repeat = _REPEAT_RE.match(expr)
    if match_repeat:
        repeat = int(match_repeat.group(1)) if match_repeat.group(1) else 1
        expr = match_repeat.group(2).strip()
        if repeat < 1:
            raise ExpressionError("重复次数必须为正整数")
        if repeat > max_repeat:
            raise ExpressionError(f"重复次数不能超过 {max_repeat} 次")
        # v2 兼容：N#b / N#p
        if expr in ("b", "B"):
            expr = "1d100b1"
        elif expr in ("p", "P"):
            expr = "1d100p1"

    notes: List[str] = []

    # WoD 成功数（仅整式支持）
    match_wod = _WOD_RE.match(expr)
    if match_wod:
        count = int(match_wod.group(1) or 1)
        faces = int(match_wod.group(2))
        threshold = int(match_wod.group(3))
        if not (1 <= count <= max_count and 1 <= faces <= max_faces):
            raise ExpressionError(
                f"骰子个数 1-{max_count}，面数 1-{max_faces}，否则非法！"
            )
        return Prepared(repeat=repeat, wod=(count, faces, threshold))

    expr = _apply_fate(expr, notes)
    expr = _apply_keep_drop(expr)
    expr, coc_specs = _extract_coc_bp(expr)
    expr = _apply_attrs(expr, attr_resolver)
    # 属性已替换成整数，再跑一遍乘号改写（覆盖 `@str x2` 这类写法）
    expr = _apply_multiply(expr)

    if "__COCBP" not in expr:
        _check_limits(expr, max_count, max_faces)
    else:
        # 占位符不影响限额校验：把占位符视作一个整数再校验其余骰子
        _check_limits(re.sub(r"__COCBP\d+__", "1", expr), max_count, max_faces)

    return Prepared(repeat=repeat, template=expr, coc_specs=coc_specs, notes=notes)
