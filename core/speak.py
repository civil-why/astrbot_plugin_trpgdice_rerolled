"""统一发言出口（对应 REDESIGN.md §5.1「OOC 发言括号规则」，硬需求 C4）。

规则：
- ``kind="game"``：掷骰 / 检定 / 小结 / 高光 / 配图说明等游戏内容，照常写入日志；
- ``kind="ooc"``：骰娘的戏外话（简介、开关确认、报错与用法提示、LLM 闲聊、欢迎语），
  在**存在活跃日志会话**时统一包进（ ），并且**不写入日志**；
- 没有活跃日志会话时，ooc 文本原样输出（避免日常聊天被无谓加括号）。

日志开启期间，骰娘自己的 OOC 闲话不会污染小结 transcript 与后续绘图高光。
"""

from __future__ import annotations

from typing import Any

OOC_OPEN = "（"
OOC_CLOSE = "）"

KIND_GAME = "game"
KIND_OOC = "ooc"


def is_wrapped(text: str) -> bool:
    """文本是否已经被（ ）包裹。"""
    if not isinstance(text, str):
        return False
    stripped = text.strip()
    return len(stripped) >= 2 and stripped.startswith(OOC_OPEN) and stripped.endswith(OOC_CLOSE)


def wrap_ooc(text: str) -> str:
    """把戏外发言包进（ ）；已包裹或空文本原样返回。"""
    if not isinstance(text, str) or not text.strip():
        return text
    if is_wrapped(text):
        return text
    return f"{OOC_OPEN}{text.strip()}{OOC_CLOSE}"


async def say(plugin: Any, event: Any, text: str, kind: str = KIND_OOC, log: bool = True) -> str:
    """统一发言出口：返回最终要发送的文本，并按 kind 决定是否写入日志。

    Args:
        plugin: DicePlugin 实例（需要 ``logger_core`` 与 ``save_log``）。
        event: 当前消息事件。
        text: 原始文本。
        kind: ``game`` 或 ``ooc``。
        log: 是否允许写入日志（game 默认为 True；ooc 恒不写）。
    """
    if text is None:
        return text

    group_id = ""
    try:
        group_id = str(event.get_group_id() or "").strip()
    except Exception:
        group_id = ""

    if kind == KIND_GAME:
        if log:
            try:
                await plugin.save_log(group_id=group_id, content=text)
            except Exception:
                pass
        return text

    # ooc：有活跃日志会话才包括号，且不落盘
    active = False
    if group_id:
        try:
            active = bool(await plugin.logger_core.has_active_session(group_id))
        except Exception:
            active = False

    return wrap_ooc(text) if active else text
