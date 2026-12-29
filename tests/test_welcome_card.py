"""component/welcome_card.py 单测。

纯逻辑部分（指令数据 / 文本兜底 / 折行 / 入群判定 / 冷却）不需要 Pillow；
图片渲染用例在没有 Pillow 或没有中文字体时自动走回落分支。
"""

import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from component import welcome_card  # noqa: E402


class SectionsTest(unittest.TestCase):
    def test_structure(self):
        self.assertTrue(welcome_card.SECTIONS)
        for title, rows in welcome_card.SECTIONS:
            self.assertTrue(title.strip())
            self.assertTrue(rows)
            for row in rows:
                self.assertEqual(len(row), 2, row)
                cmd, desc = row
                self.assertTrue(cmd.startswith("."), cmd)
                self.assertTrue(desc.strip(), cmd)

    def test_covers_core_commands(self):
        commands = {cmd for _, rows in welcome_card.SECTIONS for cmd, _ in rows}
        for expected in (".r 1d100", ".st 力量65", ".ra 侦查 50", ".ri 1d20+3 角色名", ".dicehelp"):
            self.assertIn(expected, commands)

    def test_sections_accessor(self):
        self.assertEqual(tuple(welcome_card.sections()), welcome_card.SECTIONS)


class BuildTextTest(unittest.TestCase):
    def test_contains_every_command(self):
        text = welcome_card.build_text()
        for _, rows in welcome_card.SECTIONS:
            for cmd, desc in rows:
                self.assertIn(cmd, text)
                self.assertIn(desc, text)

    def test_default_title_and_footer(self):
        text = welcome_card.build_text()
        self.assertIn(welcome_card.DEFAULT_TITLE, text)
        self.assertIn(welcome_card.DEFAULT_SUBTITLE, text)
        self.assertIn(welcome_card.FOOTER, text)

    def test_custom_title_and_subtitle(self):
        text = welcome_card.build_text(title="我的骰娘", subtitle="哈喽")
        self.assertIn("【我的骰娘】", text)
        self.assertIn("哈喽", text)
        self.assertNotIn(welcome_card.DEFAULT_SUBTITLE, text)

    def test_blank_title_falls_back(self):
        self.assertIn(welcome_card.DEFAULT_TITLE, welcome_card.build_text(title="   "))


class WrapTest(unittest.TestCase):
    def test_tokens_keep_ascii_words(self):
        self.assertEqual(
            welcome_card._tokens(".r 1d100 掷骰"),
            [".r", " ", "1d100", " ", "掷", "骰"],
        )

    def test_wrap_respects_width(self):
        # 每个字符算 1 宽；ASCII 单词能整行放下就不拆
        lines = welcome_card._wrap("ab 中文中文", 6, len)
        self.assertTrue(all(len(line) <= 6 for line in lines), lines)
        self.assertEqual("".join(lines), "ab 中文中文")

    def test_wrap_hard_splits_overlong_token(self):
        # 单个 token 比整行还宽时必须逐字符拆，否则会溢出卡片
        lines = welcome_card._wrap("abcdefghij", 4, len)
        self.assertEqual(lines, ["abcd", "efgh", "ij"])

    def test_wrap_empty(self):
        self.assertEqual(welcome_card._wrap("", 10, len), [""])

    def test_wrap_keeps_all_characters(self):
        text = "组合表达式，支持四则与括号"
        lines = welcome_card._wrap(text, 5, len)
        self.assertEqual("".join(lines).replace(" ", ""), text.replace(" ", ""))


class FontTest(unittest.TestCase):
    def test_find_font_returns_existing_file_or_none(self):
        path = welcome_card.find_font()
        if path is not None:
            self.assertTrue(os.path.isfile(path), path)

    def test_env_override(self):
        original = os.environ.get("TRPGDICE_FONT")
        try:
            os.environ["TRPGDICE_FONT"] = os.path.abspath(__file__)
            self.assertEqual(welcome_card.find_font(), os.path.abspath(__file__))
        finally:
            if original is None:
                os.environ.pop("TRPGDICE_FONT", None)
            else:
                os.environ["TRPGDICE_FONT"] = original


class RenderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_available_matches_dependencies(self):
        try:
            import PIL  # noqa: F401
            has_pillow = True
        except Exception:
            has_pillow = False
        self.assertEqual(
            welcome_card.available(), has_pillow and welcome_card.find_font() is not None
        )

    def test_render_or_fallback(self):
        target = os.path.join(self.tmp, "card.png")
        path = welcome_card.render(path=target, title="测试标题")
        if path is None:
            # 没有 Pillow / 没有中文字体：必须回落文本，而不是抛异常
            self.assertIn("测试标题", welcome_card.build_text(title="测试标题"))
            self.assertFalse(os.path.exists(target))
            return

        self.assertEqual(path, target)
        self.assertTrue(os.path.isfile(target))
        with open(target, "rb") as f:
            self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")
        self.assertFalse(os.path.exists(target + ".tmp"))

    def test_render_creates_parent_dir(self):
        target = os.path.join(self.tmp, "nested", "card.png")
        path = welcome_card.render(path=target)
        if path is not None:
            self.assertTrue(os.path.isfile(target))


class NoticeFieldTest(unittest.TestCase):
    def test_dict(self):
        field = welcome_card.notice_field
        self.assertEqual(field({"notice_type": "group_increase"}, "notice_type"), "group_increase")
        self.assertIsNone(field({}, "notice_type"))

    def test_object(self):
        class Raw:
            notice_type = "group_increase"
            user_id = 123

        field = welcome_card.notice_field
        self.assertEqual(field(Raw(), "notice_type"), "group_increase")
        self.assertEqual(field(Raw(), "user_id"), 123)
        self.assertIsNone(field(Raw(), "missing"))

    def test_none(self):
        self.assertIsNone(welcome_card.notice_field(None, "notice_type"))


class IsBotJoinTest(unittest.TestCase):
    def test_self_join(self):
        raw = {"notice_type": "group_increase", "user_id": "10001"}
        self.assertTrue(welcome_card.is_bot_join(raw, "10001"))
        self.assertTrue(welcome_card.is_bot_join(raw, 10001))  # 数字 / 字符串都能比

    def test_other_member_join(self):
        raw = {"notice_type": "group_increase", "user_id": "222"}
        self.assertFalse(welcome_card.is_bot_join(raw, "10001"))

    def test_other_notice_types(self):
        for notice_type in ("group_decrease", "group_recall", "notify"):
            raw = {"notice_type": notice_type, "user_id": "10001"}
            self.assertFalse(welcome_card.is_bot_join(raw, "10001"), notice_type)

    def test_missing_fields(self):
        self.assertFalse(welcome_card.is_bot_join(None, "10001"))
        self.assertFalse(welcome_card.is_bot_join({}, "10001"))
        self.assertFalse(welcome_card.is_bot_join({"notice_type": "group_increase"}, "10001"))
        self.assertFalse(
            welcome_card.is_bot_join({"notice_type": "group_increase", "user_id": "10001"}, "")
        )
        self.assertFalse(
            welcome_card.is_bot_join({"notice_type": "group_increase", "user_id": "10001"}, None)
        )

    def test_object_raw(self):
        class Raw:
            notice_type = "group_increase"
            user_id = "10001"

        self.assertTrue(welcome_card.is_bot_join(Raw(), "10001"))


class ShouldSendTest(unittest.TestCase):
    def test_first_send_allowed_then_blocked(self):
        ok, records = welcome_card.should_send(None, "g1", 1000, 300)
        self.assertTrue(ok)
        self.assertEqual(records, {"g1": 1000})

        ok, records = welcome_card.should_send(records, "g1", 1100, 300)
        self.assertFalse(ok)
        self.assertEqual(records, {"g1": 1000})  # 被拒绝时不改数据

    def test_after_cooldown(self):
        ok, _ = welcome_card.should_send({"g1": 1000}, "g1", 1300, 300)
        self.assertTrue(ok)

    def test_other_group_not_affected(self):
        ok, _ = welcome_card.should_send({"g1": 1000}, "g2", 1001, 300)
        self.assertTrue(ok)

    def test_zero_cooldown_never_writes(self):
        records = {"g1": 1000}
        ok, updated = welcome_card.should_send(records, "g1", 1001, 0)
        self.assertTrue(ok)
        self.assertIs(updated, records)  # 调用方据此判断不需要落盘

    def test_dirty_records_are_tolerated(self):
        ok, records = welcome_card.should_send({"g1": "abc", "g2": None}, "g3", 1000, 300)
        self.assertTrue(ok)
        self.assertEqual(records, {"g3": 1000})  # 脏值被清掉

    def test_stale_records_are_pruned(self):
        now = 10_000_000
        stale = now - welcome_card._KEEP_SECONDS - 1
        ok, records = welcome_card.should_send({"old": stale}, "g1", now, 300)
        self.assertTrue(ok)
        self.assertNotIn("old", records)
        self.assertIn("g1", records)

    def test_non_dict_records(self):
        ok, records = welcome_card.should_send("garbage", "g1", 1000, 300)
        self.assertTrue(ok)
        self.assertEqual(records, {"g1": 1000})


if __name__ == "__main__":
    unittest.main()
