"""core/speak.py 单测（OOC 发言括号规则，硬需求 C4）。

不依赖 AstrBot：用假的 plugin / event 验证 game 与 ooc 两条路径。
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import speak  # noqa: E402


class FakeEvent:
    def __init__(self, group_id="g1"):
        self._group_id = group_id

    def get_group_id(self):
        return self._group_id


class BrokenEvent:
    def get_group_id(self):
        raise RuntimeError("no group id")


class FakeLoggerCore:
    def __init__(self, active=True, raise_error=False):
        self.active = active
        self.raise_error = raise_error
        self.queried = []

    async def has_active_session(self, group_id):
        self.queried.append(group_id)
        if self.raise_error:
            raise RuntimeError("boom")
        return self.active


class FakePlugin:
    def __init__(self, active=True, raise_save=False, raise_session=False):
        self.logger_core = FakeLoggerCore(active, raise_session)
        self.saved = []
        self.raise_save = raise_save

    async def save_log(self, group_id=None, content=None):
        if self.raise_save:
            raise RuntimeError("save failed")
        self.saved.append((group_id, content))


class WrapTest(unittest.TestCase):
    def test_is_wrapped(self):
        self.assertTrue(speak.is_wrapped("（你好）"))
        self.assertTrue(speak.is_wrapped("  （你好）  "))
        self.assertFalse(speak.is_wrapped("你好"))
        self.assertFalse(speak.is_wrapped("（未闭合"))
        self.assertFalse(speak.is_wrapped(""))
        self.assertFalse(speak.is_wrapped(None))

    def test_wrap(self):
        self.assertEqual(speak.wrap_ooc("你好"), "（你好）")
        self.assertEqual(speak.wrap_ooc("  你好  "), "（你好）")

    def test_wrap_is_idempotent(self):
        self.assertEqual(speak.wrap_ooc("（你好）"), "（你好）")

    def test_wrap_empty(self):
        self.assertEqual(speak.wrap_ooc(""), "")
        self.assertEqual(speak.wrap_ooc("   "), "   ")
        self.assertIsNone(speak.wrap_ooc(None))


class SayTest(unittest.IsolatedAsyncioTestCase):
    async def test_ooc_wrapped_when_session_active(self):
        plugin = FakePlugin(active=True)
        text = await speak.say(plugin, FakeEvent(), "骰娘简介", kind="ooc")
        self.assertEqual(text, "（骰娘简介）")
        self.assertEqual(plugin.saved, [])  # ooc 不写日志
        self.assertEqual(plugin.logger_core.queried, ["g1"])

    async def test_ooc_raw_when_no_session(self):
        plugin = FakePlugin(active=False)
        text = await speak.say(plugin, FakeEvent(), "骰娘简介", kind="ooc")
        self.assertEqual(text, "骰娘简介")
        self.assertEqual(plugin.saved, [])

    async def test_ooc_raw_in_private_chat(self):
        plugin = FakePlugin(active=True)
        text = await speak.say(plugin, FakeEvent(group_id=""), "骰娘简介", kind="ooc")
        self.assertEqual(text, "骰娘简介")
        self.assertEqual(plugin.logger_core.queried, [])  # 没有群号就不查询会话

    async def test_ooc_not_double_wrapped(self):
        plugin = FakePlugin(active=True)
        text = await speak.say(plugin, FakeEvent(), "（已包裹）", kind="ooc")
        self.assertEqual(text, "（已包裹）")

    async def test_ooc_survives_session_query_error(self):
        plugin = FakePlugin(raise_session=True)
        text = await speak.say(plugin, FakeEvent(), "骰娘简介", kind="ooc")
        self.assertEqual(text, "骰娘简介")

    async def test_game_is_logged_and_unchanged(self):
        plugin = FakePlugin(active=True)
        text = await speak.say(plugin, FakeEvent(), "1d100 = 42", kind="game")
        self.assertEqual(text, "1d100 = 42")  # 游戏内容不加括号
        self.assertEqual(plugin.saved, [("g1", "1d100 = 42")])

    async def test_game_with_log_disabled(self):
        plugin = FakePlugin(active=True)
        text = await speak.say(plugin, FakeEvent(), "1d100 = 42", kind="game", log=False)
        self.assertEqual(text, "1d100 = 42")
        self.assertEqual(plugin.saved, [])

    async def test_game_survives_save_error(self):
        plugin = FakePlugin(raise_save=True)
        text = await speak.say(plugin, FakeEvent(), "1d100 = 42", kind="game")
        self.assertEqual(text, "1d100 = 42")

    async def test_broken_event_is_tolerated(self):
        plugin = FakePlugin(active=True)
        text = await speak.say(plugin, BrokenEvent(), "骰娘简介", kind="ooc")
        self.assertEqual(text, "骰娘简介")

    async def test_none_text_passthrough(self):
        plugin = FakePlugin(active=True)
        self.assertIsNone(await speak.say(plugin, FakeEvent(), None, kind="ooc"))


if __name__ == "__main__":
    unittest.main()
