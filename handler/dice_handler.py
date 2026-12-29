"""
掷骰命令处理 Mixin。

命令路由见 handler/router.py（本文件不挂任何命令装饰器）。
"""

from ..component.astrbot_compat import AstrMessageEvent

from ..component import character as charmod
from ..component import dice as dice_mod
from ..component.output import get_output, get_config
from ..component.platform_adapter import get_adapter


class DiceMixin:

    async def handle_roll_dice(self, event: AstrMessageEvent, message: str = None, remark: str = None) -> str:
        """普通掷骰，返回结果文本（由调用方负责平台发送）。"""
        message = message.strip() if message else None

        name = await self.get_roll_display_name(event)

        default_dice = get_config("dice.default_faces", 100)

        result_text = dice_mod.handle_roll_dice(
            message if message else f"1d{default_dice}",
            name=name,
            remark=remark,
            attr_resolver=charmod.make_attr_resolver(event.get_sender_id(), event.get_group_id()),
        )
        result_text = await self._beautify(result_text, event)
        # 掷骰属于游戏内容：写入日志
        result_text = await self.say(event, result_text, "game")

        return result_text

    async def roll_hidden(self, event: AstrMessageEvent, message: str = None):
        """私聊发送掷骰结果"""
        adapter = get_adapter(event)
        default_dice = get_config("dice.default_faces", 100)
        message = message.strip() if message else f"1d{default_dice}"

        notice_text = get_output("dice.hidden.group")
        # 群里掷暗骰才提示「已进行隐藏掷骰」；私聊里结果本来只有自己看得到
        if event.get_group_id() and notice_text:
            yield event.plain_result(await self.say(event, notice_text, "ooc"))

        private_text = dice_mod.roll_hidden(
            message,
            attr_resolver=charmod.make_attr_resolver(event.get_sender_id(), event.get_group_id()),
        )
        private_text = await self._beautify(private_text, event)

        await self.say(event, "[Private Roll Result]" + private_text, "game")

        sent = await adapter.send_private_message(event, private_text)
        if not sent:
            yield event.plain_result(private_text)
