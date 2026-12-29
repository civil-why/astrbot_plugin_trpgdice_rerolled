"""core/args.py 单测（纯逻辑，无 AstrBot 依赖）。"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import args as args_mod  # noqa: E402


class StripPrefixTest(unittest.TestCase):
    def test_all_prefixes(self):
        for prefix in (".", "。", "/"):
            has, rest = args_mod.strip_prefix(f"{prefix}r 1d100")
            self.assertTrue(has)
            self.assertEqual(rest, "r 1d100")

    def test_no_prefix(self):
        has, rest = args_mod.strip_prefix("r 1d100")
        self.assertFalse(has)
        self.assertEqual(rest, "r 1d100")

    def test_empty(self):
        self.assertEqual(args_mod.strip_prefix(""), (False, ""))


class SplitCommandTest(unittest.TestCase):
    def test_command_and_raw_rest(self):
        self.assertEqual(args_mod.split_command("pc list"), ("pc", "list"))
        self.assertEqual(args_mod.split_command("ra 侦查 50"), ("ra", "侦查 50"))

    def test_no_command_word(self):
        self.assertEqual(args_mod.split_command("1d100"), ("", "1d100"))


class TokenizeTest(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(args_mod.tokenize("a b   c"), ["a", "b", "c"])

    def test_quotes_keep_spaces(self):
        self.assertEqual(args_mod.tokenize('new "我的 团录"'), ["new", "我的 团录"])
        self.assertEqual(args_mod.tokenize("new '我的 团录'"), ["new", "我的 团录"])

    def test_empty(self):
        self.assertEqual(args_mod.tokenize(""), [])


class ArgsTest(unittest.TestCase):
    def test_cursor(self):
        a = args_mod.Args("draw 2 extra")
        self.assertFalse(a.empty)
        self.assertEqual(a.peek(), "draw")
        self.assertEqual(a.next_str(), "draw")
        self.assertEqual(a.next_int(), 2)
        self.assertEqual(a.rest(), "extra")
        self.assertTrue(a.empty)

    def test_next_int_invalid(self):
        a = args_mod.Args("abc")
        self.assertIsNone(a.next_int())  # 非数字返回默认值，且 token 已被消费
        self.assertTrue(a.empty)
        self.assertEqual(a.next_str("默认"), "默认")

    def test_next_int_keeps_default_on_non_number(self):
        a = args_mod.Args("3")
        self.assertEqual(a.next_int(9), 3)

    def test_defaults_when_empty(self):
        a = args_mod.Args("")
        self.assertTrue(a.empty)
        self.assertEqual(a.next_str("x"), "x")
        self.assertEqual(a.next_int(3), 3)  # 空游标返回默认值
        self.assertEqual(a.rest(), "")
        self.assertEqual(a.remaining(), [])


class SplitRollExprTest(unittest.TestCase):
    """掷骰「表达式 / 备注」切分：v2 窄正则会把 v3 语法截断成备注。"""

    def test_plain_expression(self):
        self.assertEqual(args_mod.split_roll_expr("1d100"), ("1d100", ""))
        self.assertEqual(args_mod.split_roll_expr("3d6+2d4-1d8"), ("3d6+2d4-1d8", ""))

    def test_remark_is_preserved(self):
        self.assertEqual(args_mod.split_roll_expr("1d100攻击哥布林"), ("1d100", "攻击哥布林"))
        self.assertEqual(args_mod.split_roll_expr("1d20备注abc"), ("1d20", "备注abc"))

    def test_digits_glued_to_expression_follow_v2(self):
        # 备注紧贴表达式且以数字开头时无法区分，沿用 v2 行为：数字并入骰子面数
        self.assertEqual(args_mod.split_roll_expr("1d1003点伤害"), ("1d1003", "点伤害"))

    def test_operators_keep_remark_boundary(self):
        self.assertEqual(args_mod.split_roll_expr("1d20+"), ("1d20", "+"))
        self.assertEqual(args_mod.split_roll_expr("1d100+攻击"), ("1d100", "+攻击"))
        self.assertEqual(args_mod.split_roll_expr("1d100+5攻击"), ("1d100+5", "攻击"))

    def test_v3_selectors(self):
        self.assertEqual(args_mod.split_roll_expr("10d6k5"), ("10d6k5", ""))
        self.assertEqual(args_mod.split_roll_expr("2d20kh1优势"), ("2d20kh1", "优势"))
        self.assertEqual(args_mod.split_roll_expr("4d6dl1"), ("4d6dl1", ""))
        self.assertEqual(args_mod.split_roll_expr("2d20ro<3重掷"), ("2d20ro<3", "重掷"))

    def test_coc_bonus_penalty(self):
        self.assertEqual(args_mod.split_roll_expr("1d100b2"), ("1d100b2", ""))
        self.assertEqual(args_mod.split_roll_expr("1d100p1闪避"), ("1d100p1", "闪避"))

    def test_fate_wod_attr_parens(self):
        self.assertEqual(args_mod.split_roll_expr("4dF"), ("4dF", ""))
        self.assertEqual(args_mod.split_roll_expr("8d10>7"), ("8d10>7", ""))
        self.assertEqual(args_mod.split_roll_expr("1d20+@敏捷/5"), ("1d20+@敏捷/5", ""))
        self.assertEqual(args_mod.split_roll_expr("(1d6+2)*2"), ("(1d6+2)*2", ""))

    def test_multiply_x(self):
        self.assertEqual(args_mod.split_roll_expr("2x1d6"), ("2x1d6", ""))

    def test_repeat(self):
        self.assertEqual(args_mod.split_roll_expr("3#1d20"), ("3#1d20", ""))
        self.assertEqual(args_mod.split_roll_expr("3#b"), ("3#b", ""))
        self.assertEqual(args_mod.split_roll_expr("2#p备注"), ("2#p", "备注"))

    def test_unbalanced_parens_fall_back(self):
        self.assertEqual(args_mod.split_roll_expr("1d20+(备注"), ("1d20", "+(备注"))
        self.assertEqual(args_mod.split_roll_expr("(1d6+2"), ("", "(1d6+2"))

    def test_no_expression(self):
        self.assertEqual(args_mod.split_roll_expr("攻击"), ("", "攻击"))
        self.assertEqual(args_mod.split_roll_expr(""), ("", ""))

    def test_has_dice(self):
        self.assertTrue(args_mod.has_dice("1d20"))
        self.assertTrue(args_mod.has_dice("4dF"))
        self.assertTrue(args_mod.has_dice("(1d6+2)*2"))
        self.assertFalse(args_mod.has_dice("5+3"))
        self.assertFalse(args_mod.has_dice("@敏捷"))
        self.assertFalse(args_mod.has_dice(""))


if __name__ == "__main__":
    unittest.main()
