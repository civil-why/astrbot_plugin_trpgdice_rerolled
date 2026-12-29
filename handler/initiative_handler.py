"""
先攻系统 Mixin。

管理 D&D 风格先攻列表：掷先攻、排序、回合推进。
v3 起先攻表持久化在统一存储层（core.storage 的 initiative 表），重启不再丢失。
命令路由见 handler/router.py（本文件不挂任何命令装饰器）。
"""

import re
import random

from ..component.astrbot_compat import AstrMessageEvent

from ..component import character as charmod
from ..component.output import get_output, get_config

try:  # 插件包内导入
    from ..core import storage
    from ..engine import evaluator as engine_mod
except ImportError:  # 单测把插件目录当作顶层路径时
    from core import storage  # type: ignore
    from engine import evaluator as engine_mod  # type: ignore

_NAME_SPLIT_RE = re.compile(r"[0-9dD+\-*/@()]")


class InitiativeMixin:

    class InitiativeItem:
        def __init__(self, name: str, init_value: int, player_id):
            self.name = name
            self.init_value = init_value
            self.player_id = player_id  # 用于区分同名不同玩家

        def to_dict(self) -> dict:
            return {
                "name": self.name,
                "init_value": self.init_value,
                "player_id": str(self.player_id),
            }

    # ----------------- 存取（统一存储层） -----------------

    def _load_init(self, group_id):
        state = storage.get_initiative(group_id)
        items = [
            self.InitiativeItem(item["name"], item["init_value"], item["player_id"])
            for item in state.get("items", [])
        ]
        try:
            current_index = int(state.get("current_index", -1))
        except (TypeError, ValueError):
            current_index = -1
        return items, current_index

    def _save_init(self, group_id, items, current_index):
        return storage.set_initiative(group_id, [item.to_dict() for item in items], current_index)

    # ----------------- 列表操作 -----------------

    def add_item(self, item, group_id: str):
        """添加先攻项并排序"""
        items, current_index = self._load_init(group_id)
        items.append(item)
        items.sort(key=lambda x: x.init_value, reverse=True)
        self._save_init(group_id, items, current_index)

    def remove_by_name(self, name: str, group_id: str):
        """按名字删除先攻项"""
        items, current_index = self._load_init(group_id)
        items = [item for item in items if item.name != name]
        self._save_init(group_id, items, current_index)

    def remove_by_player(self, player_id, group_id: str):
        """按玩家ID删除先攻项"""
        items, current_index = self._load_init(group_id)
        items = [item for item in items if str(item.player_id) != str(player_id)]
        self._save_init(group_id, items, current_index)

    def init_clear(self, group_id: str):
        """清空先攻表"""
        self._save_init(group_id, [], -1)

    def sort_list(self, group_id: str):
        """按先攻值降序排序 (稳定排序)"""
        items, current_index = self._load_init(group_id)
        items.sort(key=lambda x: x.init_value, reverse=True)
        self._save_init(group_id, items, current_index)

    def next_turn(self, group_id: str):
        """移动到下一回合并返回当前项"""
        items, current_index = self._load_init(group_id)
        if not items:
            return None

        if current_index < 0:
            current_index = 0
        else:
            current_index = (current_index + 1) % len(items)

        self._save_init(group_id, items, current_index)
        return items[current_index]

    def format_list(self, group_id: str) -> str:
        """格式化先攻表输出"""
        items, current_index = self._load_init(group_id)
        if not items:
            return "先攻列表为空"

        lines = []
        for i, item in enumerate(items):
            prefix = "-> " if i == current_index else "   "
            lines.append(f"{prefix}{item.name}: {item.init_value}")
        return "\n".join(lines)

    # ----------------- 命令实现 -----------------

    async def initiative(self, event: AstrMessageEvent, instruction: str = None, player_name: str = None):
        group_id = event.get_group_id()
        user_name = event.get_sender_name()
        if not instruction:
            yield event.plain_result(get_output("initiative.current_list", content=self.format_list(group_id)))
        elif instruction == "clr":
            self.init_clear(group_id)
            yield event.plain_result(get_output("initiative.cleared"))
        elif instruction == "del":
            if not player_name:
                player_name = user_name
            self.remove_by_name(player_name, group_id)
            yield event.plain_result(get_output("initiative.deleted", player_name=player_name))

    @staticmethod
    def _split_player_name(expr: str):
        """把表达式末尾的纯文本 token 拆成角色名。

        ``.ri 1d20+3 哥布林`` → ("1d20+3", "哥布林")；没有名字时返回 (expr, "")。
        """
        parts = expr.split()
        if len(parts) >= 2 and not _NAME_SPLIT_RE.search(parts[-1]):
            return " ".join(parts[:-1]), parts[-1]
        return expr, ""

    def _roll_initiative_expression(self, expr: str, user_id, group_id):
        """用表达式引擎求先攻值，返回 (值, 明细) 或 None。"""
        outcome = engine_mod.roll(
            expr,
            attr_resolver=charmod.make_attr_resolver(user_id, group_id),
            max_count=self._cfg_int("dice.max_count", 100),
            max_faces=self._cfg_int("dice.max_faces", 1000),
            max_repeat=self._cfg_int("dice.max_repeat", 20),
        )
        if outcome is None or outcome.error or outcome.total is None:
            return None
        return outcome.total, outcome.detail

    @staticmethod
    def _cfg_int(key, default):
        try:
            return int(get_config(key, default))
        except (TypeError, ValueError):
            return default

    async def roll_initiative(self, event: AstrMessageEvent, expr: str = None):

        group_id = event.get_group_id()
        user_id = event.get_sender_id()
        user_name = event.get_sender_name()

        # 从配置获取先攻掷骰范围
        dice_min = get_config("initiative.dice_range.min", 1)
        dice_max = get_config("initiative.dice_range.max", 20)

        player_name = user_name
        detail = ""
        init_value = None

        expr = (expr or "").strip()
        if not expr:
            init_value = random.randint(dice_min, dice_max)
        else:
            core_expr, maybe_name = self._split_player_name(expr)
            compact = core_expr.replace(" ", "")

            modifier_match = re.fullmatch(r"([+-])(\d+)", compact)
            plain_match = re.fullmatch(r"(\d+)", compact)

            if modifier_match:
                # v2 行为：.ri +3 / .ri -2 → 掷先攻骰再加减调整值
                adjust = int(modifier_match.group(2))
                init_value = random.randint(dice_min, dice_max) + (
                    adjust if modifier_match.group(1) == "+" else -adjust
                )
                player_name = maybe_name or user_name
            elif plain_match:
                # v2 行为：.ri 12 [名字] → 直接设定先攻值
                init_value = int(plain_match.group(1))
                player_name = maybe_name or user_name
            else:
                # v3 新增：.ri 1d20+3 / .ri 敏捷/5 → 走表达式引擎（支持 @属性）
                rolled = self._roll_initiative_expression(core_expr, user_id, group_id)
                if rolled is not None:
                    init_value, detail = rolled
                    player_name = maybe_name or user_name
                else:
                    # 回落 v2 的「数字 + 名字」解析
                    fallback = re.match(r"(\d+)", core_expr)
                    if not fallback:
                        yield event.plain_result(
                            await self.say(
                                event,
                                "[错误] 用法: .ri [+/-n] | [数值] [角色名] | [表达式] [角色名]",
                                "ooc",
                            )
                        )
                        return
                    init_value = int(fallback.group(1))
                    player_name = (core_expr[fallback.end():].strip() or maybe_name or user_name)

        # 先攻值范围限制
        init_value = max(-9999, min(int(init_value), 9999))
        # 角色名长度限制
        player_name = player_name[:50].strip() or user_name

        item = self.InitiativeItem(player_name, init_value, user_id)
        self.remove_by_name(player_name, group_id)
        self.add_item(item, group_id)
        added_text = get_output("initiative.added", player_name=player_name, init_value=init_value)
        if detail:
            added_text = f"{added_text}\n{detail}"
        added_text = await self._beautify(added_text, event)
        yield event.plain_result(added_text)
        async for result in self.initiative(event):
            yield result

    async def end_current_round(self, event: AstrMessageEvent):
        group_id = event.get_group_id()
        items, current_index = self._load_init(group_id)
        if not items:
            yield event.plain_result(get_output("initiative.empty_no_advance"))
            return

        if current_index < 0 or current_index >= len(items):
            current_index = 0
            self._save_init(group_id, items, current_index)

        current_item = items[current_index]
        next_item = self.next_turn(group_id)
        if not next_item:
            yield event.plain_result(get_output("initiative.empty_no_advance"))
        else:
            yield event.plain_result(
                get_output(
                    "initiative.turn_end",
                    current_name=current_item.name,
                    next_name=next_item.name,
                    next_init=next_item.init_value,
                )
            )
