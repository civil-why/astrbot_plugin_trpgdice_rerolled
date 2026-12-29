"""入群指令卡片 Mixin。

- **骰娘被拉进新群**（OneBot ``group_increase`` 且 ``user_id == self_id``）时自动发一张
  「常用指令」图片卡片；图片渲染失败时自动回落纯文本。
- ``.card`` 随时重新索取这张卡片。

只在骰娘**自己**入群时触发，普通群成员入群不会刷屏；同一群短时间内反复被拉入也不会
重复刷（冷却时间见配置 ``welcome.cooldown``）。

判定与冷却逻辑都放在 :mod:`component.welcome_card` 的纯函数里（可单测），这里只做接线。

配置（``_conf_schema.json`` → ``welcome``）：
  * ``enabled``  是否在入群时自动发送
  * ``image``    是否渲染成图片（关闭则发纯文本）
  * ``cooldown`` 同一群两次发送的最小间隔（秒），0 表示不限制
  * ``title``    卡片标题，留空则用插件 display_name
"""

from __future__ import annotations

import time

from ..component import bot_switch, welcome_card
from ..component.astrbot_compat import AstrMessageEvent, filter
from ..component.output import get_config

from .bot_handler import _plugin_meta

try:  # 插件包内导入
    from ..core import permission, storage
except ImportError:  # 单测把插件目录当作顶层路径时
    from core import permission, storage  # type: ignore

# 记录每个群上次发送时间，落在统一存储层 kv_config
_KV_KEY = "welcome_sent"


class WelcomeMixin:

    # ----------------- 入群事件 -----------------

    @filter.event_message_type(filter.EventMessageType.ALL)
    async def on_group_increase(self, event: AstrMessageEvent):
        """骰娘自己入群时发送指令卡片。"""
        if not bool(get_config("welcome.enabled", True)):
            return

        raw = getattr(event.message_obj, "raw_message", None)
        self_id = welcome_card.notice_field(event.message_obj, "self_id")
        if not self_id:
            try:
                self_id = event.get_self_id()
            except Exception:
                self_id = ""
        if not welcome_card.is_bot_join(raw, self_id):
            return

        group_id = str(event.get_group_id() or welcome_card.notice_field(raw, "group_id") or "").strip()
        if not group_id:
            return

        if bot_switch.is_globally_disabled():
            return
        try:
            if permission.is_blocked(None, group_id):
                return
        except Exception:
            pass

        if not self._welcome_allow(group_id):
            return

        async for result in self.send_welcome_card(event):
            yield result

    # ----------------- .card -----------------

    async def card_command(self, event: AstrMessageEvent, rest: str = ""):
        """``.card``：重新发送指令卡片（由 router 派发，不受冷却限制）。"""
        async for result in self.send_welcome_card(event):
            yield result

    # ----------------- 发送 -----------------

    async def send_welcome_card(self, event: AstrMessageEvent):
        """发送指令卡片：优先图片，渲染不了就发纯文本。"""
        title = self._card_title()

        if bool(get_config("welcome.image", True)):
            path = welcome_card.render(title=title)
            if path:
                yield event.image_result(path)
                return

        yield event.plain_result(
            await self.say(event, welcome_card.build_text(title=title), "ooc")
        )

    def _card_title(self) -> str:
        custom = str(get_config("welcome.title", "") or "").strip()
        if custom:
            return custom
        try:
            name, _ = _plugin_meta()
        except Exception:
            name = "骰娘"
        return f"{name} · {welcome_card.DEFAULT_TITLE}"

    # ----------------- 冷却 -----------------

    def _welcome_allow(self, group_id: str) -> bool:
        """同一群在冷却时间内不重复发送。"""
        try:
            cooldown = int(get_config("welcome.cooldown", welcome_card.DEFAULT_COOLDOWN) or 0)
        except (TypeError, ValueError):
            cooldown = welcome_card.DEFAULT_COOLDOWN

        records = storage.kv_get(_KV_KEY, None)
        allowed, updated = welcome_card.should_send(
            records, group_id, int(time.time()), cooldown
        )
        if allowed and updated is not records:
            storage.kv_set(_KV_KEY, updated)
        return allowed
