"""
消息路由与日志收集模块。

架构说明：
  AstrBot 中 @event_message_type 和 @filter.command 是互斥的调度链——
  一旦插件注册了 @event_message_type 处理器，@filter.command 就不会被调度。
  因此本插件将所有命令路由集中在 identify_command() 中处理，
  各 Mixin 类不再挂任何命令装饰器（router 是唯一入口）。
"""

import re

from ..component.astrbot_compat import AstrMessageEvent, filter, event_message_type, EventMessageType

from ..component import bot_switch
from ..component.output import get_config
from ..component.platform_adapter import get_adapter

try:  # 插件包内导入
    from ..core import args as args_mod
    from ..core import permission
except ImportError:  # 单测把插件目录当作顶层路径时
    from core import args as args_mod  # type: ignore
    from core import permission  # type: ignore

# 撤回事件的 notice_type
NOTICE_GROUP_RECALL = "group_recall"
NOTICE_FRIEND_RECALL = "friend_recall"

# 本插件处理的命令词。命中后要禁止 AstrBot 再把同一条消息送进默认 LLM 对话链路：
# 私聊里所有消息都会被判定为 wake，插件回复之后 AstrBot 还会再让模型答一遍，
# 表现为“LLM 抢答 / 迟迟没有掷骰反馈”。组聊里被 @ 或使用唤醒前缀时同理。
PLUGIN_COMMANDS = {
    "r", "rd", "rh", "ra", "rab", "rap", "en",
    "sc", "ti", "li", "ri", "init", "ed",
    "coc", "dnd", "dicehelp", "help", "fireball", "jrrp", "setcoc",
    "bot", "dismiss", "st", "sn", "pc", "log",
    # P2：规则体系 / 扩展 / 数据包 / 牌堆 / 权限
    "sys", "ext", "pack", "draw", "black", "master",
    # 入群指令卡片
    "card",
}

# 掷骰「表达式 / 备注」切分见 core/args.py 的 split_roll_expr()（纯逻辑，可单测）


def _raw_field(raw, name):
    """从 OneBot 原始事件里取字段，兼容 dict 与对象两种形态。"""
    if raw is None:
        return None
    if isinstance(raw, dict):
        return raw.get(name)
    return getattr(raw, name, None)


class RouterMixin:

    @filter.event_message_type(filter.EventMessageType.ALL, priority=100)
    async def handle_recall_event(self, event: AstrMessageEvent):
        """监听撤回事件，从日志中移除撤回的消息"""
        adapter = get_adapter(event)
        if not adapter.supports_recall_events:
            return
        try:
            raw = getattr(event.message_obj, "raw_message", None)
            if not raw:
                return

            post_type = raw.get("post_type") if isinstance(raw, dict) else getattr(raw, "post_type", None)
            if post_type not in (None, "notice"):
                return

            notice_type = raw.get("notice_type") if isinstance(raw, dict) else getattr(raw, "notice_type", None)
            if notice_type not in (NOTICE_GROUP_RECALL, NOTICE_FRIEND_RECALL):
                return

            recalled_msg_id = raw.get("message_id") if isinstance(raw, dict) else getattr(raw, "message_id", None)
            group_id = raw.get("group_id") if isinstance(raw, dict) else getattr(raw, "group_id", None)

            if recalled_msg_id and group_id:
                recalled_msg_id = str(recalled_msg_id)
                group_id = str(group_id)
                removed = await self.logger_core.remove_message_by_id(group_id, recalled_msg_id)
                if removed:
                    print(f"[TRPGDice] 已从日志中移除撤回的消息: {recalled_msg_id}")
        except Exception as e:
            print(f"[TRPGDice] 处理撤回事件出错: {e}")

    # ----------------- @骰娘 免前缀触发 -----------------

    def _extract_mention_text(self, event: AstrMessageEvent) -> str:
        """若消息以 @骰娘 开头，返回去掉 @ 之后的文本；否则返回空串。"""
        if not get_config("bot.at_command", True):
            return ""

        self_id = ""
        try:
            self_id = str(event.get_self_id() or "")
        except Exception:
            self_id = ""

        components = getattr(event.message_obj, "message", None) or []
        mentioned = False
        texts = []
        for comp in components:
            if comp is None:
                continue
            name = type(comp).__name__.lower()
            target = getattr(comp, "qq", None) or getattr(comp, "target", None)
            if name == "at" or target:
                if self_id and str(target or "") == self_id:
                    mentioned = True
                continue
            text = getattr(comp, "text", None)
            if isinstance(text, str):
                texts.append(text)

        if mentioned:
            return "".join(texts).strip()

        # 文本兜底：配置 bot.at_names 里的昵称
        names = get_config("bot.at_names", []) or []
        if isinstance(names, str):
            names = [names]
        message_str = str(getattr(event.message_obj, "message_str", "") or "")
        for nick in names:
            nick = str(nick or "").strip()
            if not nick:
                continue
            for prefix in (f"@{nick} ", f"@{nick}", f"＠{nick} ", f"＠{nick}"):
                if message_str.startswith(prefix):
                    return message_str[len(prefix):].strip()
        return ""

    @staticmethod
    def _looks_like_command(text: str) -> bool:
        match = re.match(r"^([a-zA-Z]+)", text or "")
        return bool(match) and match.group(1).lower() in PLUGIN_COMMANDS

    # 日志收集 + 全部命令路由（@event_message_type 在 AstrBot 中会先于 @filter.command 消费事件）
    @event_message_type(EventMessageType.ALL)
    async def identify_command(self, event: AstrMessageEvent):
        message = event.message_obj.message_str or ""

        # ------------------- 非消息事件直接放行 -------------------
        # 入群 / 退群 / 撤回 / 加群请求等 OneBot 非消息事件（message_str 为空），
        # 既不该写进跑团日志（否则会落一堆空消息），也不该走命令路由。
        # 入群卡片由 welcome_handler 处理，撤回由 handle_recall_event 处理。
        # post_type 缺失（其它平台适配器）时保持原行为不变。
        post_type = _raw_field(getattr(event.message_obj, "raw_message", None), "post_type")
        if post_type is not None and post_type != "message":
            return
        # ----------------------------------------------------

        # ------------------- 黑名单（最前端）-------------------
        # 命中黑名单的用户 / 群直接丢弃事件：不记录日志、不回复、不拦截给其它插件。
        # 骰主（AstrBot 管理员）不受黑名单影响，避免把自己锁死。
        try:
            if permission.is_blocked(
                event.get_sender_id(), event.get_group_id()
            ) and not permission.is_master(event):
                return
        except Exception:
            pass
        # ----------------------------------------------------

        # 先解析命令词，再决定是否记录日志：
        # 插件被 .bot off 关闭后不再产生任何后台行为（包括日志落盘）。
        raw_message = message
        source_text = message
        message_after_prefix = ""
        cmd = ""
        expr_raw = ""

        has_prefix, rest = args_mod.strip_prefix(source_text)
        if not has_prefix:
            # @骰娘 免前缀触发：@星星 .r 1d100 等价 .r 1d100
            at_text = self._extract_mention_text(event)
            if at_text:
                at_has_prefix, _ = args_mod.strip_prefix(at_text)
                if at_has_prefix:
                    source_text = at_text
                elif self._looks_like_command(at_text):
                    source_text = "." + at_text
                raw_message = source_text
                has_prefix, rest = args_mod.strip_prefix(source_text)

        if has_prefix:
            # 从原始消息（保留空格）中提取命令词，避免 "pc list" → "pclist" 的合并问题
            message_after_prefix = rest
            m_space = re.match(r'^([a-z]+)', message_after_prefix, re.I)
            if m_space:
                cmd = m_space.group(1).lower()
                expr_raw = message_after_prefix[m_space.end():].strip()

        # ------------------- 总开关（按群独立）-------------------
        # 关闭时只放行 .bot（查看状态 / 重新开启）、.dismiss（退群）与骰主管理命令
        # （.black / .master，避免骰主把自己锁死），本群的其余指令与日志记录全部跳过。
        # 这里直接 return 而不拦截事件，AstrBot 本体、LLM 对话与其他插件不受影响。
        if cmd not in ("bot", "dismiss", "black", "master") and not bot_switch.is_enabled(
            bot_switch.session_key(event)
        ):
            return
        # ----------------------------------------------

        # 命令由本插件处理，禁止 AstrBot 默认 LLM 对话链路再答一遍
        # （私聊下所有消息都算 wake，不处理会出现“掷骰结果 + LLM 抢答”双重响应）
        # 注意：AstrBot 4.29 的语义是 call_llm=True 表示“禁止默认 LLM 请求”，
        # 同时标记已发送过消息，双保险兼容不同版本。
        if cmd in PLUGIN_COMMANDS:
            try:
                event.should_call_llm(True)
            except Exception:
                pass
            try:
                event._has_send_oper = True
            except Exception:
                pass

        # ------------------- 日志收集 -------------------
        group_id = event.message_obj.group_id

        if group_id:
            user_id = event.message_obj.sender.user_id
            nickname = getattr(event.message_obj.sender, "nickname", "")
            timestamp = int(event.message_obj.timestamp)
            components = getattr(event.message_obj, "message", [])
            message_id = getattr(event.message_obj, "message_id", None)

            await self.logger_core.add_message(
                group_id=group_id,
                user_id=user_id,
                nickname=nickname,
                timestamp=timestamp,
                text=message,
                components=components,
                message_id=message_id
            )
        # ----------------------------------------------------

        if not cmd:
            return

        # 空格剔除版，用于 ra/en/rd/r 等复杂表达式的数值提取
        message = re.sub(r'\s+', '', message_after_prefix)
        m = re.match(r'^([a-z]+)', message, re.I)
        expr = message[m.end():].strip() if m else ""
        remark = None

        skill_value = ""
        dice_count = "1"
        skill_name = expr_raw  # 仅 ra/rab/rap/en 会被解析覆盖，其余命令沿用原文

        # ===================== en / ra / rab / rap =====================
        # 解析收敛到 core.args.split_skill_arg：技能名不再带尾随技能值与奖惩骰数。
        # v2 早就算出了干净的 expr，只是分发时传的是 expr_raw（命令词之后的原文）。
        if cmd[0:2] == "en":
            parsed = args_mod.split_skill_arg(expr_raw, cmd, allow_bonus_penalty=False)
            skill_name = parsed.name
            skill_value = parsed.skill_value

        elif cmd[0:2] == "ra" and cmd not in ("rd", "rh"):
            parsed = args_mod.split_skill_arg(expr_raw, cmd)
            cmd = parsed.cmd
            skill_name = parsed.name
            skill_value = parsed.skill_value
            dice_count = parsed.dice_count

        # ===================== rd =====================
        elif cmd[0:2] == "rd":
            raw_expr = message[2:].strip()
            dice_match = re.match(r'(\d+)', raw_expr)
            default_dice = get_config("dice.default_faces", 100)
            if dice_match:
                dice_size = dice_match.group(1)
                expr = f"1d{dice_size}"
                remark = raw_expr[len(dice_size):].strip()[:100]
            else:
                expr = f"1d{default_dice}"
                remark = raw_expr.strip()

        # ===================== r / rh =====================
        elif cmd[0] == "r":
            # 注意：cmd 可能是 "r" 或 "rh"，不能再用 message[1:]（v2 会把 .rh 1d20 截成 "h1d20"）
            tail = message[len(cmd):] if message[:len(cmd)].lower() == cmd else message[1:]
            expr, remark = args_mod.split_roll_expr(tail)
            if not expr or not args_mod.has_dice(expr):
                # v2 行为：没解析出骰子表达式时按默认面数掷，且不带备注
                default_dice = get_config("dice.default_faces", 100)
                expr = f"1d{default_dice}"
                remark = None
            else:
                remark = remark[:100] or None

        # ===================== 命令分发 =====================
        # --- 掷骰 ---
        if cmd == "r":
            text = await self.handle_roll_dice(event, expr, remark)
            if text:
                adapter = get_adapter(event)
                sent = await adapter.send_message(event, text, reply=True)
                if not sent:
                    yield event.plain_result(text)
        elif cmd == "rd":
            text = await self.handle_roll_dice(event, expr, remark)
            if text:
                adapter = get_adapter(event)
                sent = await adapter.send_message(event, text, reply=True)
                if not sent:
                    yield event.plain_result(text)
        elif cmd == "rh":
            async for result in self.roll_hidden(event, expr if expr else None):
                yield result

        # --- COC 技能 ---
        elif cmd == "ra":
            if not expr_raw:
                yield event.plain_result(await self.say(event, "[错误] 用法: .ra 技能名 [技能值]", "ooc"))
                return
            text = await self.roll_attribute(event, skill_name, skill_value)
            if text:
                adapter = get_adapter(event)
                sent = await adapter.send_message(event, text, reply=True)
                if not sent:
                    yield event.plain_result(text)
        elif cmd == "rab":
            if not expr_raw:
                yield event.plain_result(await self.say(event, "[错误] 用法: .rab [n] 技能名 [技能值]", "ooc"))
                return
            text = await self.roll_attribute_bonus(event, dice_count, skill_name, skill_value)
            if text:
                adapter = get_adapter(event)
                sent = await adapter.send_message(event, text, reply=True)
                if not sent:
                    yield event.plain_result(text)
        elif cmd == "rap":
            if not expr_raw:
                yield event.plain_result(await self.say(event, "[错误] 用法: .rap [n] 技能名 [技能值]", "ooc"))
                return
            text = await self.roll_attribute_penalty(event, dice_count, skill_name, skill_value)
            if text:
                adapter = get_adapter(event)
                sent = await adapter.send_message(event, text, reply=True)
                if not sent:
                    yield event.plain_result(text)
        elif cmd == "en":
            if not expr_raw:
                yield event.plain_result(await self.say(event, "[错误] 用法: .en 技能名 [技能值]", "ooc"))
                return
            text = await self.pc_grow_up(event, skill_name, skill_value)
            if text:
                adapter = get_adapter(event)
                sent = await adapter.send_message(event, text, reply=True)
                if not sent:
                    yield event.plain_result(text)

        # --- 理智 ---
        elif cmd == "sc":
            # 兼容三种输入格式：
            #   .sc 1d3/1d9 → 标准格式，成功扣1d3，失败扣1d9
            #   .sc 1d3 1d9 → 空格分隔，等同 "/"
            #   .sc 1d9     → 仅指定失败损失，成功不扣 san
            if not expr_raw:
                sc_formula = "1d6/1d10"
                yield event.plain_result(
                    await self.say(event, "⚠️ 未指定理智损失公式，将使用默认值：成功扣 1d6 / 失败扣 1d10", "ooc")
                )
            elif "/" in expr_raw:
                sc_formula = expr_raw
            elif " " in expr_raw.strip():
                parts = expr_raw.strip().split(None, 1)
                sc_formula = f"{parts[0]}/{parts[1]}"
            else:
                # 仅一个值：成功不扣，失败扣该值
                sc_formula = f"0/{expr_raw}"
            async for result in self.pc_san_check(event, sc_formula):
                yield result
        elif cmd == "ti":
            async for result in self.pc_temporary_insanity(event):
                yield result
        elif cmd == "li":
            async for result in self.pc_long_term_insanity(event):
                yield result

        # --- 先攻 ---
        elif cmd == "ri":
            async for result in self.roll_initiative(event, expr_raw if expr_raw else None):
                yield result
        elif cmd == "init":
            sub_expr = expr_raw.lower() if expr_raw else ""
            if not sub_expr:
                async for result in self.initiative(event, None, None):
                    yield result
            elif sub_expr == "clr":
                async for result in self.initiative(event, "clr", None):
                    yield result
            elif sub_expr.startswith("del"):
                name = sub_expr[3:].strip() if len(sub_expr) > 3 else ""
                async for result in self.initiative(event, "del", name if name else None):
                    yield result
            else:
                async for result in self.initiative(event, None, None):
                    yield result
        elif cmd == "ed":
            async for result in self.end_current_round(event):
                yield result

        # --- 杂项 ---
        elif cmd == "coc":
            try:
                x = int(expr_raw) if expr_raw else 1
            except ValueError:
                x = 1
            async for result in self.generate_coc_character(event, x):
                yield result
        elif cmd == "dnd":
            try:
                x = int(expr_raw) if expr_raw else 1
            except ValueError:
                x = 1
            async for result in self.generate_dnd_character(event, x):
                yield result
        elif cmd == "dicehelp":
            async for result in self.help(event):
                yield result
        elif cmd == "help":
            async for result in self.help_topic(event, expr_raw):
                yield result
        elif cmd == "fireball":
            try:
                ring = int(expr_raw) if expr_raw else 3
            except ValueError:
                yield event.plain_result(await self.say(event, "[错误] 用法: .fireball [环位] (3-20)", "ooc"))
                return
            async for result in self.fireball_cmd(event, ring):
                yield result
        elif cmd == "jrrp":
            async for result in self.roll_RP_cmd(event):
                yield result
        elif cmd == "setcoc":
            async for result in self.setcoc_cmd(event, expr_raw if expr_raw else " "):
                yield result

        # --- P2：游戏系统 / 扩展模块 / 数据包 / 牌堆 / 权限 ---
        elif cmd == "sys":
            async for result in self.sys_command(event, expr_raw):
                yield result
        elif cmd == "ext":
            async for result in self.ext_command(event, expr_raw):
                yield result
        elif cmd == "pack":
            async for result in self.pack_command(event, expr_raw):
                yield result
        elif cmd == "draw":
            async for result in self.draw_command(event, expr_raw):
                yield result
        elif cmd == "black":
            async for result in self.black_command(event, expr_raw):
                yield result
        elif cmd == "master":
            async for result in self.master_command(event):
                yield result
        elif cmd == "card":
            async for result in self.card_command(event, expr_raw):
                yield result

        # --- 插件介绍 / 总开关 ---
        elif cmd == "bot":
            async for result in self.bot_command(event, expr_raw):
                yield result

        # --- 退群 ---
        elif cmd == "dismiss":
            async for result in self.dismiss_group(event):
                yield result

        # --- 人物卡属性 ---
        elif cmd == "st":
            st_parts = raw_message[1:].strip().split(maxsplit=2)
            sub_raw = st_parts[1].strip() if len(st_parts) >= 2 else ""
            sub_cmd = sub_raw.lower()
            rest = st_parts[2] if len(st_parts) >= 3 else ""

            if sub_cmd == "bind":
                async for result in self.st_bind(event):
                    yield result
            elif sub_cmd == "unbind":
                async for result in self.st_unbind(event):
                    yield result
            elif sub_cmd == "export":
                async for result in self.st_export(event):
                    yield result
            elif sub_cmd == "import":
                async for result in self.st_import(event, rest):
                    yield result
            elif len(st_parts) >= 2:
                async for result in self.status(event, sub_raw, rest):
                    yield result
            else:
                yield event.plain_result(
                    await self.say(
                        event,
                        "[错误] 用法: .st 属性名[+/-/*]值  (如 .st san+5 或 .st hp+2d6)\n"
                        "其它子命令: .st bind / .st unbind / .st export / .st import <JSON>",
                        "ooc",
                    )
                )
        elif cmd == "sn":
            async for result in self.filter_set_nickname(event):
                yield result

        # --- 人物卡管理 (pc) ---
        elif cmd == "pc":
            pc_parts = raw_message[1:].strip().split(maxsplit=2)
            sub_cmd = pc_parts[1].strip().lower() if len(pc_parts) >= 2 else ""
            rest = pc_parts[2] if len(pc_parts) >= 3 else ""

            if sub_cmd == "create":
                rest_parts = rest.split(maxsplit=1)
                name = rest_parts[0] if rest_parts else None
                attrs = rest_parts[1] if len(rest_parts) >= 2 else ""
                if not name:
                    yield event.plain_result(await self.say(event, "[错误] 用法: .pc create <名称> [属性值]", "ooc"))
                    return
                async for result in self.pc_create_character(event, name, attrs):
                    yield result
            elif sub_cmd == "show":
                attr_name = rest if rest else None
                async for result in self.pc_show_character(event, attr_name):
                    yield result
            elif sub_cmd == "list":
                async for result in self.pc_list_characters(event):
                    yield result
            elif sub_cmd == "change":
                if not rest:
                    yield event.plain_result(await self.say(event, "[错误] 用法: .pc change <名称>", "ooc"))
                    return
                async for result in self.pc_change_character(event, rest):
                    yield result
            elif sub_cmd == "update":
                upd_parts = rest.split(maxsplit=1)
                attr = upd_parts[0] if upd_parts else ""
                val = upd_parts[1] if len(upd_parts) >= 2 else ""
                if not attr:
                    yield event.plain_result(await self.say(event, "[错误] 用法: .pc update <属性名> <值/公式>", "ooc"))
                    return
                async for result in self.pc_update_character(event, attr, val):
                    yield result
            elif sub_cmd == "delete":
                if not rest:
                    yield event.plain_result(await self.say(event, "[错误] 用法: .pc delete <名称>", "ooc"))
                    return
                async for result in self.pc_delete_character(event, rest):
                    yield result
            else:
                yield event.plain_result(
                    await self.say(event, "[提示] pc 子命令: create / show / list / change / update / delete", "ooc")
                )

        # --- 日志管理 (log) ---
        elif cmd == "log":
            log_parts = raw_message[1:].strip().split(maxsplit=1)
            sub_cmd = log_parts[1].strip().lower() if len(log_parts) >= 2 else ""

            if sub_cmd.startswith("new"):
                async for result in self.cmd_log_new(event):
                    yield result
            elif sub_cmd.startswith("end"):
                async for result in self.cmd_log_end(event):
                    yield result
            elif sub_cmd.startswith("off"):
                async for result in self.cmd_log_off(event):
                    yield result
            elif sub_cmd.startswith("on"):
                async for result in self.cmd_log_on(event):
                    yield result
            elif sub_cmd.startswith("list"):
                async for result in self.cmd_log_list(event):
                    yield result
            elif sub_cmd.startswith("del"):
                parts_check = raw_message[1:].strip().split()
                if len(parts_check) < 3:
                    yield event.plain_result(await self.say(event, "[错误] 用法: .log del <日志名>", "ooc"))
                    return
                async for result in self.cmd_log_del(event):
                    yield result
            elif sub_cmd.startswith("get"):
                parts_check = raw_message[1:].strip().split()
                if len(parts_check) < 3:
                    yield event.plain_result(await self.say(event, "[错误] 用法: .log get <日志名>", "ooc"))
                    return
                async for result in self.cmd_log_get(event):
                    yield result
            elif sub_cmd.startswith("stat"):
                async for result in self.cmd_log_stat(event):
                    yield result
            elif sub_cmd.startswith("draw") or sub_cmd.startswith("画"):
                async for result in self.cmd_log_draw(event):
                    yield result
            else:
                yield event.plain_result(
                    await self.say(
                        event,
                        "[提示] log 子命令: new / on / off / end / list / del / get / stat / draw",
                        "ooc",
                    )
                )
