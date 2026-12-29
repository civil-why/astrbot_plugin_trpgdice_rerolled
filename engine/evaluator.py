"""表达式求值与骰点过程渲染（基于开源库 ``d20``）。

对外只暴露一个入口 :func:`roll`：

- 返回 ``RollOutcome``：求值成功，或引擎判定为**明确的用户错误**（超限、属性找不到）；
- 返回 ``None``：``d20`` 未安装 / 语法不被支持 / 解析失败 —— 调用方应回落 v2 旧正则解析器。
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

from . import preprocessor
from .preprocessor import ExpressionError, Prepared, UnsupportedExpression

try:  # d20 为可选依赖：缺失时整体回落旧解析器
    import d20  # type: ignore

    ENGINE_AVAILABLE = True
except Exception:  # pragma: no cover - 取决于运行环境
    d20 = None  # type: ignore
    ENGINE_AVAILABLE = False


@dataclass
class RollOutcome:
    """一次求值结果。"""

    total: Optional[int] = None
    detail: str = ""
    is_multi: bool = False
    error: Optional[str] = None


_MARKDOWN_RE = re.compile(r"\*\*|~~|`")


def available() -> bool:
    """表达式引擎是否可用（d20 是否已安装）。"""
    return ENGINE_AVAILABLE


def _clean(text: str) -> str:
    """去掉 d20 默认 Markdown 字符串化带来的 ** ~~ ` 标记。"""
    return _MARKDOWN_RE.sub("", text or "").strip()


def _roll_coc_bp(spec: preprocessor.CocBonusPenalty, rng, labels: Dict[str, str]) -> Tuple[int, str]:
    """COC 奖励/惩罚骰：个位骰一次，十位骰 1+extra 颗，奖励取最小、惩罚取最大。"""
    unit = rng.randint(0, 9)
    tens_list = [rng.randint(0, 9) for _ in range(1 + spec.extra)]
    base = tens_list[0] * 10 + unit

    if spec.kind == "b":
        final_tens = min(tens_list)
        label = labels.get("bonus", "奖励骰")
    else:
        final_tens = max(tens_list)
        label = labels.get("penalty", "惩罚骰")

    value = final_tens * 10 + unit
    if value == 0:  # 00 视为 100
        value = 100

    detail = (
        f"{spec.label} = [D100: {base}, {label}: {', '.join(str(t) for t in tens_list)}] → {value}"
    )
    return value, detail


def _materialize(prepared: Prepared, rng, labels: Dict[str, str]) -> Tuple[str, List[str]]:
    """把占位符替换成本次掷出的整数，返回 (可求值表达式, 附加明细)。"""
    expr = prepared.template
    details: List[str] = []
    for spec in prepared.coc_specs:
        value, detail = _roll_coc_bp(spec, rng, labels)
        expr = expr.replace(spec.placeholder, str(value))
        details.append(detail)
    return expr, details


def _roll_wod(spec: Tuple[int, int, int], rng) -> RollOutcome:
    count, faces, threshold = spec
    rolls = [rng.randint(1, faces) for _ in range(count)]
    successes = sum(1 for value in rolls if value > threshold)
    detail = (
        f"{count}d{faces}>{threshold} = [{', '.join(str(r) for r in rolls)}] → 成功 {successes} 个"
    )
    return RollOutcome(total=successes, detail=detail, is_multi=False)


def roll(
    expression: str,
    attr_resolver: Optional[Callable[[str], Optional[int]]] = None,
    *,
    max_count: int = 100,
    max_faces: int = 1000,
    max_repeat: int = 20,
    labels: Optional[Dict[str, str]] = None,
    rng=None,
) -> Optional[RollOutcome]:
    """求值一个骰子表达式。

    Args:
        expression: 原始表达式。
        attr_resolver: ``@属性`` 解析器，返回数值或 None。
        max_count / max_faces / max_repeat: 限额。
        labels: 奖惩骰明细里的标签（bonus / penalty）。
        rng: 随机源，默认 ``random`` 模块（测试可注入）。

    Returns:
        RollOutcome；引擎不可用或语法不支持时返回 None。
    """
    if not ENGINE_AVAILABLE:
        return None

    labels = labels or {}
    rng = rng or random

    try:
        prepared = preprocessor.prepare(
            expression,
            attr_resolver=attr_resolver,
            max_count=max_count,
            max_faces=max_faces,
            max_repeat=max_repeat,
        )
    except UnsupportedExpression:
        return None
    except ExpressionError as exc:
        return RollOutcome(error=str(exc))
    except preprocessor.EngineError as exc:  # 兜底：其它引擎异常按用户错误处理
        return RollOutcome(error=str(exc))

    if prepared.wod is not None:
        return _roll_wod(prepared.wod, rng)

    lines: List[str] = []
    total: Optional[int] = None

    for _ in range(max(1, prepared.repeat)):
        expr, coc_details = _materialize(prepared, rng, labels)
        try:
            result = d20.roll(expr)
        except Exception as exc:  # noqa: BLE001 - d20 异常类型随版本变化
            too_many = getattr(d20, "TooManyRolls", None)
            if too_many is not None and isinstance(exc, too_many):
                return RollOutcome(error="掷骰次数过多，已中止")
            # 语法/取值错误：交回旧解析器处理（v2 语义兜底）
            return None

        detail = _clean(str(result))
        if coc_details:
            detail = " ｜ ".join(coc_details + [detail])

        try:
            total = int(result.total)
        except (TypeError, ValueError):
            total = None

        lines.append(detail)

    return RollOutcome(
        total=total,
        detail="\n".join(lines),
        is_multi=prepared.repeat > 1,
    )
