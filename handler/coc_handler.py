"""
COC 相关命令处理 Mixin（技能检定、理智检定、疯狂症状、技能成长）。

命令路由见 handler/router.py（本文件不挂任何命令装饰器）。
检定用卡解析顺序：群内绑定卡 → 用户当前卡 → 自动建卡（见 component/character.py）。
"""

from ..component.astrbot_compat import AstrMessageEvent

from ..component import character as charmod
from ..component import dice as dice_mod
from ..component import sanity
from ..component.output import get_output
from ..component.platform_adapter import get_adapter


class CoCMixin:

    async def roll_attribute(self, event: AstrMessageEvent, skill_name: str = "", skill_value: str = None) -> str:
        user_id = event.get_sender_id()
        group_id = event.get_group_id()

        if skill_value is None:
            skill_value = charmod.get_skill_value_for_session(user_id, skill_name, group_id)

        name = await self.get_roll_display_name(event)
        result_message = dice_mod.roll_attribute(skill_name, skill_value, str(group_id), name)
        result_message = await self._beautify(result_message, event)
        return await self.say(event, result_message, "game")

    async def roll_attribute_penalty(self, event: AstrMessageEvent, dice_count: str = "1", skill_name: str = "", skill_value: str = None) -> str:
        user_id = event.get_sender_id()
        group_id = event.get_group_id()

        if skill_value is None:
            skill_value = charmod.get_skill_value_for_session(user_id, skill_name, group_id)

        name = await self.get_roll_display_name(event)
        result_message = dice_mod.roll_attribute_penalty(dice_count, skill_name, skill_value, str(group_id), name)
        result_message = await self._beautify(result_message, event)
        return await self.say(event, result_message, "game")

    async def roll_attribute_bonus(self, event: AstrMessageEvent, dice_count: str = "1", skill_name: str = "", skill_value: str = None) -> str:
        user_id = event.get_sender_id()
        group_id = event.get_group_id()

        if skill_value is None:
            skill_value = charmod.get_skill_value_for_session(user_id, skill_name, group_id)

        name = await self.get_roll_display_name(event)
        result_message = dice_mod.roll_attribute_bonus(dice_count, skill_name, skill_value, str(group_id), name)
        result_message = await self._beautify(result_message, event)
        return await self.say(event, result_message, "game")

    async def pc_grow_up(self, event: AstrMessageEvent, skill_name: str, skill_value: str = None) -> str:
        """
        .en 技能成长判定
        调用 character 模块的 grow_up 生成结果文本，交给调用方发送。
        """
        user_id = event.get_sender_id()
        group_id = event.get_group_id()

        result_str = charmod.grow_up(
            user_id,
            skill_name=skill_name,
            skill_value=skill_value,
            group_id=group_id,
        )
        result_str = await self._beautify(result_str, event)
        return await self.say(event, result_str, "game")

    async def pc_san_check(self, event: AstrMessageEvent, loss_formula: str):
        """理智检定"""
        user_id = event.get_sender_id()
        group_id = event.get_group_id()
        chara_data = charmod.get_character_for_session(user_id, group_id)

        if not chara_data:
            yield event.plain_result(await self.say(event, get_output("pc.show.no_active"), "ooc"))
            return

        roll_result, san_value, result_msg, loss, new_san = sanity.san_check(chara_data, loss_formula)

        # 更新人物卡（同步已存在的同义词键，如 理智 / san值）
        charmod.set_attr_value(chara_data.setdefault("attributes", {}), "san", new_san)
        charmod.save_character(user_id, chara_data["id"], chara_data)

        if new_san == 0:
            text = get_output(
                    "san.check_result.zero",
                    name=chara_data["name"],
                    roll_result=roll_result,
                    san_value=san_value,
                    result_msg=result_msg,
                    loss=loss,
                    new_san=new_san
                )

        elif loss == 0:
            text = get_output(
                "san.check_result.no_loss",
                name=chara_data["name"],
                roll_result=roll_result,
                san_value=san_value,
                result_msg=result_msg,
                loss=loss,
                new_san=new_san
            )
        elif loss <= 5:
            text = get_output(
                "san.check_result.loss",
                name=chara_data["name"],
                roll_result=roll_result,
                san_value=san_value,
                result_msg=result_msg,
                loss=loss,
                new_san=new_san
            )
        else:
            text = get_output(
                "san.check_result.great_loss",
                name=chara_data["name"],
                roll_result=roll_result,
                san_value=san_value,
                result_msg=result_msg,
                loss=loss,
                new_san=new_san
            )

        text = await self._beautify(text, event)
        text = await self.say(event, text, "game")

        adapter = get_adapter(event)
        sent = await adapter.send_message(event, text, reply=True)
        if not sent:
            yield event.plain_result(text)

    async def pc_temporary_insanity(self, event: AstrMessageEvent):
        """临时疯狂"""
        result = sanity.get_temporary_insanity(sanity.phobias, sanity.manias)
        text = get_output("san.temporary_insanity", result=result)
        text = await self._beautify(text, event)
        yield event.plain_result(await self.say(event, text, "game"))

    async def pc_long_term_insanity(self, event: AstrMessageEvent):
        """长期疯狂"""
        result = sanity.get_long_term_insanity(sanity.phobias, sanity.manias)
        text = get_output("san.long_term_insanity", result=result)
        text = await self._beautify(text, event)
        yield event.plain_result(await self.say(event, text, "game"))
