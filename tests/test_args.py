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


class SplitSkillArgTest(unittest.TestCase):
    """技能检定参数解析：技能名不得带尾随技能值 / 奖惩骰数（v2 的 expr_raw 缺陷）。"""

    @staticmethod
    def parse(text, cmd):
        # 模拟 router：rest 是命令词之后的原文
        rest = text[len(cmd):].strip() if text[:len(cmd)].lower() == cmd else text
        return args_mod.split_skill_arg(rest, cmd, allow_bonus_penalty=(cmd[:2] != "en"))

    def test_trailing_skill_value_is_stripped(self):
        self.assertEqual(self.parse("ra 侦查 50", "ra"), ("ra", "侦查", "50", "1"))
        self.assertEqual(self.parse("ra 侦查50", "ra"), ("ra", "侦查", "50", "1"))
        self.assertEqual(self.parse("ra 射击2", "ra"), ("ra", "射击", "2", "1"))
        self.assertEqual(self.parse("ra  侦查   50 ", "ra"), ("ra", "侦查", "50", "1"))

    def test_name_keeps_internal_spaces(self):
        # v2 的 expr 会把空格删掉（SpotHidden），这里必须保留
        self.assertEqual(self.parse("ra Spot Hidden", "ra").name, "Spot Hidden")
        self.assertEqual(self.parse("ra Spot Hidden 50", "ra"), ("ra", "Spot Hidden", "50", "1"))

    def test_no_skill_value_reads_card(self):
        self.assertEqual(self.parse("ra 侦查", "ra"), ("ra", "侦查", None, "1"))
        self.assertEqual(self.parse("ra", "ra"), ("ra", "", None, "1"))

    def test_bonus_penalty_count(self):
        self.assertEqual(self.parse("rab 2 侦查 50", "rab"), ("rab", "侦查", "50", "2"))
        self.assertEqual(self.parse("rab 侦查", "rab"), ("rab", "侦查", None, "1"))
        self.assertEqual(self.parse("rap 1 聆听", "rap"), ("rap", "聆听", None, "1"))
        self.assertEqual(self.parse("rab 3 聆听 40", "rab"), ("rab", "聆听", "40", "3"))
        self.assertEqual(self.parse("rab 侦查2", "rab"), ("rab", "侦查", "2", "1"))

    def test_inline_bonus_penalty_prefix(self):
        # v2 兼容：.ra b2 侦查 等价 .rab 2 侦查
        self.assertEqual(self.parse("ra b2 侦查 50", "ra"), ("rab", "侦查", "50", "2"))
        self.assertEqual(self.parse("ra p 聆听", "ra"), ("rap", "聆听", None, "1"))

    def test_command_word_normalization(self):
        # v2 会把 .rabbit / .rapid 归一化成 rab / rap
        self.assertEqual(self.parse("rabbit 侦查 50", "rabbit").cmd, "rab")
        self.assertEqual(self.parse("rapid 聆听", "rapid").cmd, "rap")
        self.assertEqual(self.parse("rax 侦查", "rax").cmd, "rax")

    def test_uppercase_prefix_not_treated_as_bonus(self):
        # v2 只认小写 b / p
        self.assertEqual(self.parse("ra B2 侦查", "ra").cmd, "ra")

    def test_pure_number(self):
        self.assertEqual(self.parse("ra 50", "ra"), ("ra", "50", "50", "1"))
        self.assertEqual(self.parse("ra 2", "ra"), ("ra", "2", "2", "1"))

    def test_spaced_digits_are_one_value(self):
        # v2 去空格后取尾部数字，"5 0" 视为 50
        self.assertEqual(self.parse("ra 侦查 5 0", "ra"), ("ra", "侦查", "50", "1"))

    def test_leading_number_is_not_value(self):
        self.assertEqual(self.parse("ra 50 侦查", "ra"), ("ra", "50 侦查", None, "1"))

    def test_en_has_no_bonus_penalty(self):
        self.assertEqual(self.parse("en 侦查 50", "en"), ("en", "侦查", "50", "1"))
        self.assertEqual(self.parse("en 侦查", "en"), ("en", "侦查", None, "1"))
        # .en 不识别 b/p 前缀（与 v2 一致）
        self.assertEqual(self.parse("en b2 侦查", "en").cmd, "en")

    def test_result_is_named_tuple(self):
        parsed = self.parse("ra 侦查 50", "ra")
        self.assertEqual(parsed.cmd, "ra")
        self.assertEqual(parsed.name, "侦查")
        self.assertEqual(parsed.skill_value, "50")
        self.assertEqual(parsed.dice_count, "1")


if __name__ == "__main__":
    unittest.main()
