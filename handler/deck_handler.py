"""`.draw` 牌堆指令 Mixin（P2 牌堆，简版只读）。

- ``.draw``                用法提示
- ``.draw list``           列出牌堆与本群剩余张数
- ``.draw <牌堆名> [数量]``  不重复抽取（1~5 张）
- ``.draw reset <牌堆名|all>``  洗回（清空本群已抽索引）

牌堆内容只读：增删条目请改 ``data/decks/*.yaml`` 后 ``.pack reload``。
本群未启用 ``deck`` 模块时（``.ext off deck``）直接提示。
"""

from __future__ import annotations

from ..component import bot_switch

try:  # 插件包内导入
    from ..core import decks, extensions as ext_registry
except ImportError:  # 单测把插件目录当作顶层路径时
    from core import decks, extensions as ext_registry  # type: ignore

_DRAW_USAGE = (
    "[提示] .draw 用法：\n"
    ".draw list              列出牌堆与本群剩余张数\n"
    ".draw <牌堆名> [数量]    不重复抽牌（1~5 张）\n"
    ".draw reset <牌堆名|all> 洗回已抽的牌\n"
    "牌堆内容只读：改 data/decks/*.yaml 后用 .pack reload 生效。"
)

_ERROR_TEXT = {
    "not_found": "[错误] 没有这个牌堆，用 .draw list 看看有哪些。",
    "bad_count": f"[错误] 抽取数量必须是 1~{decks.MAX_DRAW} 的整数。",
    "exhausted": "[提示] 这个牌堆在本群已经抽完了，用 .draw reset <牌堆名> 洗回。",
    "not_enough": "[提示] 剩余的牌不够抽这么多张，先 .draw reset 或减少数量。",
}


class DeckMixin:

    async def draw_command(self, event, rest: str = ""):
        scope = bot_switch.session_key(event)

        if not ext_registry.is_enabled("deck", scope):
            yield event.plain_result(
                await self.say(event, "[提示] 本群未启用牌堆模块，用 .ext on deck 开启。", "ooc")
            )
            return

        parts = (rest or "").split()
        if not parts:
            yield event.plain_result(await self.say(event, _DRAW_USAGE, "ooc"))
            return

        sub = parts[0].lower()
        if sub in ("list", "ls"):
            yield event.plain_result(await self.say(event, self._deck_list_text(scope), "ooc"))
            return

        if sub == "reset":
            target = parts[1].strip() if len(parts) > 1 else ""
            yield event.plain_result(await self.say(event, self._deck_reset_text(scope, target), "ooc"))
            return

        count = parts[1] if len(parts) > 1 else 1
        ok, code, items = decks.draw(parts[0], scope, count)
        if not ok:
            yield event.plain_result(await self.say(event, _ERROR_TEXT.get(code, "[错误] 抽牌失败。"), "ooc"))
            return

        deck = decks.get(parts[0])
        title = deck.title if deck else parts[0]
        if len(items) == 1:
            text = f"🎴 {title}：{items[0]}"
        else:
            text = f"🎴 {title}：\n" + "\n".join(f"· {item}" for item in items)

        if deck is not None:
            left = len(decks.remaining(scope, deck.name))
            text += f"\n（本群剩余 {left}/{deck.size} 张）"
        if code == "storage_error":
            text += "\n⚠️ 已抽索引未能落盘，重启后可能重复抽到。"

        yield event.plain_result(await self.say(event, text, "game"))

    # ----------------- 文本 -----------------
    def _deck_list_text(self, scope: str) -> str:
        all_decks = decks.list_decks()
        if not all_decks:
            return "data/decks 下没有牌堆（可以放一个 <名称>.yaml，或用数据包提供）。"
        lines = ["可用牌堆（本群剩余）："]
        for deck in all_decks:
            left = len(decks.remaining(scope, deck.name))
            desc = f" — {deck.description}" if deck.description else ""
            source = f"［来自数据包 {deck.pack}］" if deck.pack else ""
            lines.append(f"· {deck.name}（{deck.title}）{left}/{deck.size}{source}{desc}")
        lines.append("抽牌：.draw <牌堆名> [数量]；洗回：.draw reset <牌堆名|all>")
        return "\n".join(lines)

    def _deck_reset_text(self, scope: str, target: str) -> str:
        if not target:
            return _DRAW_USAGE
        if target.lower() == "all":
            if not decks.reset_all(scope):
                return "[错误] 洗回失败：存储不可用。"
            return "已洗回本群的全部牌堆。"

        deck = decks.get(target)
        if deck is None:
            return _ERROR_TEXT["not_found"]
        if not decks.reset(scope, deck.name):
            return "[错误] 洗回失败：存储不可用。"
        return f"已洗回「{deck.title}」（{deck.size} 张）。"
