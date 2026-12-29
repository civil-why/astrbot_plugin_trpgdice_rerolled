"""
人物卡管理 Mixin。

提供 COC/D&D 人物卡的创建、显示、切换、更新、删除、群名片同步，
以及 v3 新增的群内绑卡（.st bind / .st unbind）与导入导出（.st export / .st import）。
命令路由见 handler/router.py（本文件不挂任何命令装饰器）。
"""

import json
import os
import re
import random
from typing import Optional

from ..component.astrbot_compat import AstrMessageEvent

from ..component import character as charmod
from ..component import dice as dice_mod
from ..component.output import get_output, get_config
from ..component.platform_adapter import get_adapter

_PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_EXPORT_DIR = os.path.join(_PLUGIN_DIR, "data", "exports")


class CharacterMixin:

    async def get_roll_display_name(self, event) -> str:
        """掷骰/检定输出中的称呼：优先本群绑定卡/当前人物卡名，回退平台昵称。"""
        name = charmod.get_character_name_for_session(
            event.get_sender_id(), event.get_group_id()
        )
        if name:
            return name
        try:
            adapter = get_adapter(event)
            return await adapter.get_nickname(event)
        except Exception:
            return event.get_sender_name()

    async def status(self, event: AstrMessageEvent, attributes: str = None, exp: str = None):
        """人物卡属性更新 / 掷骰"""
        if not attributes:
            return

        user_id = event.get_sender_id()
        group_id = event.get_group_id()
        chara_id = charmod.resolve_character_id(user_id, group_id)
        is_new_character = False
        if not chara_id:
            # 直接使用 .st 时，以当前平台昵称自动创建一张默认人物卡
            default_name = charmod.sanitize_name(event.get_sender_name() or "调查员")
            existing_names = charmod.get_all_characters(user_id)
            chara_id = charmod.get_or_create_character(user_id, default_name)
            is_new_character = default_name not in existing_names

        chara_data = charmod.load_character(user_id, chara_id)
        if not chara_data:
            yield event.plain_result(
                await self.say(event, get_output("pc.show.load_fail", id=chara_id), "ooc")
            )
            return

        created_note = ""
        if is_new_character:
            created_note = get_output("pc.create.default", name=chara_data.get("name", ""))

        full_expr = (str(attributes) if attributes else "") + (str(exp) if exp else "")
        attributes_clean = re.sub(r'\s+', '', full_expr)
        attrs = chara_data.setdefault("attributes", {})

        # 批量解析：
        # 1. 优先用已有属性名匹配，避免 "sansan值理智理智值" 这类连续无数字属性被合并；
        # 2. 未知属性名用通用规则匹配，因此 .st 也可以顺便新增属性；
        # 3. 只有解析出多于 1 个属性时才走批量逻辑，单个属性仍完全保留原逻辑。
        known_keys = sorted(attrs.keys(), key=len, reverse=True)
        known_pattern = re.compile(
            r"(" + "|".join(re.escape(k) for k in known_keys) + r")\s*([+\-*]?)\s*(\d+(?:d\d+)?|\d*)"
        ) if known_keys else None
        generic_pattern = re.compile(
            r"([\u4e00-\u9fa5a-zA-Z]+)\s*([+\-*]?)\s*(\d+(?:d\d+)?|\d*)"
        )

        tokens = []
        pos = 0
        while pos < len(attributes_clean):
            match = known_pattern.match(attributes_clean, pos) if known_pattern else None
            if not match:
                match = generic_pattern.match(attributes_clean, pos)
            if not match:
                tokens = []
                break
            tokens.append((match.group(1), match.group(2) or None, match.group(3) or None))
            pos = match.end()

        # 多个属性：批量更新，并允许新增属性
        if len(tokens) > 1:
            responses = []
            for attribute, operator, value_expr in tokens:
                actual_key = charmod.resolve_attr_key(attrs, attribute)
                if actual_key is None:
                    actual_key = attribute
                    attrs[attribute] = 0

                current_value = attrs.get(actual_key, 0)
                value_num = 0
                roll_detail = ""

                if value_expr and 'd' in value_expr.lower():
                    dice_match = re.match(r"(\d*)d(\d+)", value_expr.lower())
                    if dice_match:
                        dice_count = int(dice_match.group(1)) if dice_match.group(1) else 1
                        dice_faces = int(dice_match.group(2))
                        rolls = dice_mod.roll_dice(dice_count, dice_faces)
                        value_num = sum(rolls)
                        roll_detail = get_output(
                            "dice.detail",
                            detail=f"[{' + '.join(map(str, rolls))}] = {value_num}"
                        )
                elif value_expr:
                    try:
                        value_num = int(value_expr)
                    except ValueError:
                        yield event.plain_result(
                            await self.say(event, get_output("pc.show.invalid_value", value=value_expr), "ooc")
                        )
                        return

                if operator == "+":
                    new_value = current_value + value_num
                elif operator == "-":
                    new_value = current_value - value_num
                elif operator == "*":
                    new_value = current_value * value_num
                else:
                    new_value = value_num

                charmod.set_attr_value(attrs, actual_key, max(0, new_value), allow_new=True)
                response = get_output(
                    "pc.update.success",
                    attr=attribute,
                    old=current_value,
                    new=new_value
                )
                if roll_detail:
                    response += "\n" + roll_detail
                responses.append(response)

            charmod.save_character(user_id, chara_id, chara_data)
            response = "\n".join(responses)
            if created_note:
                response = created_note + "\n" + response
            yield event.plain_result(await self.say(event, response, "game"))
            return

        # 下面保持原有单属性逻辑不变
        match = re.match(r"([\u4e00-\u9fa5a-zA-Z]+)\s*([+\-*]?)\s*(\d+(?:d\d+)?|\d*)", attributes_clean)
        if not match:
            yield event.plain_result(
                await self.say(event, get_output("pc.show.attr_missing", attribute=attributes_clean), "ooc")
            )
            return

        attribute = match.group(1)
        operator = match.group(2) if match.group(2) else None
        value_expr = match.group(3) if match.group(3) else None

        actual_key = charmod.resolve_attr_key(attrs, attribute)
        if actual_key is None:
            yield event.plain_result(
                await self.say(event, get_output("pc.show.attr_missing", attribute=attribute), "ooc")
            )
            return

        current_value = attrs.get(actual_key, 0)

        value_num = 0
        roll_detail = ""
        if value_expr and 'd' in value_expr.lower():
            dice_match = re.match(r"(\d*)d(\d+)", value_expr.lower())
            if dice_match:
                dice_count = int(dice_match.group(1)) if dice_match.group(1) else 1
                dice_faces = int(dice_match.group(2))
                rolls = dice_mod.roll_dice(dice_count, dice_faces)
                value_num = sum(rolls)

                roll_detail = get_output("dice.detail", detail=f"[{' + '.join(map(str, rolls))}] = {value_num}")
        elif value_expr:
            try:
                value_num = int(value_expr)
            except ValueError:
                yield event.plain_result(
                    await self.say(event, get_output("pc.show.invalid_value", value=value_expr), "ooc")
                )
                return

        if operator == "+":
            new_value = current_value + value_num
        elif operator == "-":
            new_value = current_value - value_num
        elif operator == "*":
            new_value = current_value * value_num
        else:
            new_value = value_num

        charmod.set_attr_value(attrs, actual_key, max(0, new_value))
        charmod.save_character(user_id, chara_id, chara_data)

        response = get_output("pc.update.success", attr=attribute, old=current_value, new=new_value)
        if roll_detail:
            response += "\n" + roll_detail
        if created_note:
            response = created_note + "\n" + response

        yield event.plain_result(await self.say(event, response, "game"))

    # ----------------- .st bind / unbind / export / import -----------------

    async def st_bind(self, event):
        """把当前人物卡绑定到本群（本群检定优先使用它）。"""
        ok, text = charmod.bind_current_character(event.get_sender_id(), event.get_group_id())
        yield event.plain_result(await self.say(event, text, "ooc"))

    async def st_unbind(self, event):
        """解除本群绑卡。"""
        ok, text = charmod.unbind_character(event.get_sender_id(), event.get_group_id())
        yield event.plain_result(await self.say(event, text, "ooc"))

    async def st_export(self, event):
        """导出当前/本群绑定人物卡为 JSON。"""
        user_id = event.get_sender_id()
        group_id = event.get_group_id()
        chara_id = charmod.resolve_character_id(user_id, group_id)
        payload = charmod.export_character(user_id, chara_id) if chara_id else None
        if not payload:
            yield event.plain_result(
                await self.say(event, "未找到可导出的人物卡（先用 .pc create 或 .st 建卡）。", "ooc")
            )
            return

        name = str(payload["character"]["name"] or "character")
        text = json.dumps(payload, ensure_ascii=False, indent=2)

        file_path = None
        try:
            os.makedirs(_EXPORT_DIR, exist_ok=True)
            safe_name = re.sub(r"[^\w\-]", "_", name) or "character"
            file_path = os.path.join(_EXPORT_DIR, f"chara_{user_id}_{safe_name}.json")
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(text)
        except OSError:
            file_path = None

        if file_path:
            try:
                from astrbot.api.message_components import File

                yield event.chain_result([File(file=file_path, name=f"{name}.json")])
                yield event.plain_result(await self.say(event, f"人物卡「{name}」已导出。", "ooc"))
                return
            except Exception:
                pass

        yield event.plain_result(
            await self.say(event, f"人物卡「{name}」导出（JSON）：\n{text}", "ooc")
        )

    async def st_import(self, event, payload_text: str = ""):
        """从 JSON 文本导入人物卡。"""
        payload_text = (payload_text or "").strip()
        if not payload_text:
            yield event.plain_result(
                await self.say(
                    event,
                    "[错误] 用法: .st import <人物卡 JSON>\n"
                    "（JSON 可来自 .st export 的输出）",
                    "ooc",
                )
            )
            return

        ok, text = charmod.import_character(event.get_sender_id(), payload_text)
        yield event.plain_result(await self.say(event, text, "ooc"))

    # ----------------- pc create -----------------
    async def pc_create_character(self, event, name: Optional[str] = None, attributes: str = ""):
        user_id = event.get_sender_id()
        user_name = event.get_sender_name()
        characters = charmod.get_all_characters(user_id)

        name = charmod.sanitize_name(name or user_name or "调查员")

        if name in characters:
            yield event.plain_result(await self.say(event, get_output("pc.create.duplicate", name=name), "ooc"))
            return

        attributes_dict = charmod.default_attributes()

        matches = re.findall(r"([\u4e00-\u9fa5a-zA-Z]+)(\d+)", attributes)
        for attr, val in matches:
            attributes_dict[attr] = int(val)

        attributes_dict['max_hp'] = (attributes_dict.get('siz', 0) + attributes_dict.get('con', 0)) // 10
        attributes_dict['max_san'] = attributes_dict.get('pow', 0)

        chara_id = charmod.create_character(user_id, name, attributes_dict)
        response = get_output("pc.create.success", name=name, id=chara_id)

        yield event.plain_result(await self.say(event, response, "ooc"))

    # ----------------- pc show -----------------
    async def pc_show_character(self, event, attribute_name: Optional[str] = None):
        user_id = event.get_sender_id()
        group_id = event.get_group_id()
        chara_id = charmod.resolve_character_id(user_id, group_id)

        if not chara_id:
            yield event.plain_result(await self.say(event, get_output("pc.show.no_active"), "ooc"))
            return

        chara_data = charmod.load_character(user_id, chara_id)
        if not chara_data:
            yield event.plain_result(
                await self.say(event, get_output("pc.show.load_fail", id=chara_id), "ooc")
            )
            return

        attrs = chara_data.get("attributes", {}) or {}
        if attribute_name:
            actual_key = charmod.resolve_attr_key(attrs, attribute_name)
            if actual_key is None:
                yield event.plain_result(
                    await self.say(event, get_output("pc.show.attr_missing", attribute=attribute_name), "ooc")
                )
                return
            val = attrs.get(actual_key)
            yield event.plain_result(
                await self.say(event, get_output("pc.show.attr", attr=attribute_name, value=val), "ooc")
            )
        else:
            attributes = "\n".join([f"{key}: {value}" for key, value in attrs.items()])
            yield event.plain_result(
                await self.say(event, get_output("pc.show.all", name=chara_data['name'], attributes=attributes), "ooc")
            )

    # ----------------- pc list -----------------
    async def pc_list_characters(self, event):
        user_id = event.get_sender_id()
        characters = charmod.get_all_characters(user_id)
        if not characters:
            yield event.plain_result(await self.say(event, get_output("pc.list.empty"), "ooc"))
            return

        current = charmod.get_current_character_id(user_id)
        chara_list = "\n".join([f"- {name} (ID: {ch}) {'(当前)' if ch == current else ''}" for name, ch in characters.items()])
        yield event.plain_result(await self.say(event, get_output("pc.list.result", list=chara_list), "ooc"))

    # ----------------- pc change -----------------
    async def pc_change_character(self, event, name: str):
        user_id = event.get_sender_id()
        characters = charmod.get_all_characters(user_id)
        if name not in characters:
            yield event.plain_result(await self.say(event, get_output("pc.change.missing", name=name), "ooc"))
            return

        charmod.set_current_character(user_id, characters[name])
        yield event.plain_result(await self.say(event, get_output("pc.change.success", name=name), "ooc"))

    # ----------------- pc update -----------------
    async def pc_update_character(self, event, attribute: str, value: str):
        user_id = event.get_sender_id()
        group_id = event.get_group_id()
        chara_id = charmod.resolve_character_id(user_id, group_id)
        if not chara_id:
            yield event.plain_result(await self.say(event, get_output("pc.update.no_active"), "ooc"))
            return

        chara_data = charmod.load_character(user_id, chara_id)
        if not chara_data:
            yield event.plain_result(
                await self.say(event, get_output("pc.show.load_fail", id=chara_id), "ooc")
            )
            return

        attrs = chara_data.setdefault("attributes", {})
        actual_key = charmod.resolve_attr_key(attrs, attribute)
        if actual_key is None:
            actual_key = attribute
            attrs[attribute] = 0

        current_value = attrs.get(actual_key, 0)
        match = re.match(r"([+\-*]?)(\d*)[dD]?(\d*)", value)
        if not match:
            yield event.plain_result(await self.say(event, get_output("pc.update.error_format"), "ooc"))
            return

        operator = match.group(1)
        dice_count = int(match.group(2)) if match.group(2) else 1
        dice_faces = int(match.group(3)) if match.group(3) else 0

        if dice_faces > 0:
            rolls = [random.randint(1, dice_faces) for _ in range(dice_count)]
            value_num = sum(rolls)
            roll_detail = f"掷骰结果: [{' + '.join(map(str, rolls))}] = {value_num}"
        else:
            value_num = int(match.group(2)) if match.group(2) else 0
            roll_detail = ""

        if operator == "+":
            new_value = current_value + value_num
        elif operator == "-":
            new_value = current_value - value_num
        elif operator == "*":
            new_value = current_value * value_num
        else:
            new_value = value_num

        charmod.set_attr_value(attrs, actual_key, max(0, new_value), allow_new=True)
        charmod.save_character(user_id, chara_id, chara_data)

        text = get_output("pc.update.success", attr=attribute, old=current_value, new=new_value)
        if roll_detail:
            text = text + "\n" + roll_detail
        yield event.plain_result(await self.say(event, text, "game"))

    # ----------------- pc delete -----------------
    async def pc_delete_character(self, event, name: str):
        user_id = event.get_sender_id()
        success, _ = charmod.delete_character(user_id, name)
        if not success:
            yield event.plain_result(await self.say(event, get_output("pc.delete.fail", name=name), "ooc"))
            return
        yield event.plain_result(await self.say(event, get_output("pc.delete.success", name=name), "ooc"))

    # ----------------- sn 群名片同步 -----------------
    async def filter_set_nickname(self, event):
        group_id = event.get_group_id()
        if not group_id:
            yield event.plain_result(await self.say(event, get_output("nick.group_only"), "ooc"))
            return

        adapter = get_adapter(event)
        if not adapter.supports_group_card:
            yield event.plain_result(await self.say(event, get_output("nick.platform_unsupported"), "ooc"))
            return

        user_id = event.get_sender_id()
        chara_data = charmod.get_character_for_session(user_id, group_id)
        if not chara_data:
            chara_id = charmod.get_current_character_id(user_id)
            yield event.plain_result(
                await self.say(event, get_output("nick.no_character", id=chara_id), "ooc")
            )
            return

        try:
            max_bytes = int(get_config("nick.max_bytes", 60))
        except (TypeError, ValueError):
            max_bytes = 60
        new_card = charmod.build_group_card(chara_data, max_bytes)

        try:
            ok = await adapter.set_group_card(event, new_card)
        except Exception:
            ok = False
        if not ok:
            yield event.plain_result(await self.say(event, get_output("nick.failed"), "ooc"))
            return

        yield event.plain_result(await self.say(event, get_output("nick.success"), "ooc"))
