"""engine/ 单测。

- 预处理（preprocessor.prepare）是纯逻辑，无第三方依赖，全部用例都跑；
- 求值（evaluator.roll）依赖 d20，未安装时整组跳过；COC 奖惩骰 / WoD 的内部实现
  用注入的随机源直接测，同样不依赖 d20。
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine import evaluator, preprocessor  # noqa: E402
from engine.preprocessor import ExpressionError, UnsupportedExpression  # noqa: E402


class FakeRng:
    """按固定序列返回 randint 结果的随机源。"""

    def __init__(self, values):
        self._values = list(values)
        self._index = 0

    def randint(self, low, high):
        value = self._values[self._index % len(self._values)]
        self._index += 1
        assert low <= value <= high, f"脚本值 {value} 超出 randint({low}, {high})"
        return value


def resolver(mapping):
    return lambda name: mapping.get(name)


# --------------------------------------------------------------------------- #
# 预处理
# --------------------------------------------------------------------------- #

class PrepareBasicTest(unittest.TestCase):
    def test_plain_expression(self):
        prepared = preprocessor.prepare("1d20+3")
        self.assertEqual(prepared.template, "1d20+3")
        self.assertEqual(prepared.repeat, 1)
        self.assertEqual(prepared.coc_specs, [])
        self.assertIsNone(prepared.wod)

    def test_empty_expression(self):
        for raw in ("", "   ", None):
            with self.assertRaises(ExpressionError):
                preprocessor.prepare(raw)

    def test_too_long(self):
        with self.assertRaises(ExpressionError):
            preprocessor.prepare("1+" * 120)

    def test_multiply_only_between_operands(self):
        self.assertEqual(preprocessor.prepare("2x3").template, "2*3")
        self.assertEqual(preprocessor.prepare("1d20X2").template, "1d20*2")
        self.assertEqual(preprocessor.prepare("(1d6+2) x 3").template, "(1d6+2)*3")

    def test_multiply_does_not_break_attribute_names(self):
        prepared = preprocessor.prepare(
            "1d20+@max_san", attr_resolver=resolver({"max_san": 60})
        )
        self.assertEqual(prepared.template, "1d20+60")

    def test_multiply_after_attribute(self):
        prepared = preprocessor.prepare("@str x2", attr_resolver=resolver({"str": 60}))
        self.assertEqual(prepared.template, "60*2")


class PrepareRepeatTest(unittest.TestCase):
    def test_repeat(self):
        prepared = preprocessor.prepare("3#1d20")
        self.assertEqual(prepared.repeat, 3)
        self.assertEqual(prepared.template, "1d20")

    def test_repeat_without_count(self):
        prepared = preprocessor.prepare("#1d20")
        self.assertEqual(prepared.repeat, 1)

    def test_repeat_limit(self):
        with self.assertRaises(ExpressionError):
            preprocessor.prepare("25#1d20")

    def test_v2_bonus_penalty_shorthand(self):
        bonus = preprocessor.prepare("3#b")
        self.assertEqual(bonus.repeat, 3)
        self.assertEqual(len(bonus.coc_specs), 1)
        self.assertEqual(bonus.coc_specs[0].kind, "b")
        self.assertEqual(bonus.coc_specs[0].extra, 1)

        penalty = preprocessor.prepare("2#p")
        self.assertEqual(penalty.coc_specs[0].kind, "p")


class PrepareDiceSyntaxTest(unittest.TestCase):
    def test_fate(self):
        prepared = preprocessor.prepare("4dF")
        self.assertEqual(prepared.template, "4d3-8")
        self.assertTrue(prepared.notes)

    def test_keep_becomes_kh(self):
        self.assertEqual(preprocessor.prepare("10d6k5").template, "10d6kh5")

    def test_drop_lowest_highest(self):
        self.assertEqual(preprocessor.prepare("4d6dl1").template, "4d6pl1")
        self.assertEqual(preprocessor.prepare("4d6dh1").template, "4d6ph1")

    def test_native_selectors_untouched(self):
        self.assertEqual(preprocessor.prepare("2d20kh1").template, "2d20kh1")
        self.assertEqual(preprocessor.prepare("2d20kl1").template, "2d20kl1")

    def test_wod_whole_expression(self):
        prepared = preprocessor.prepare("8d10>7")
        self.assertEqual(prepared.wod, (8, 10, 7))

    def test_wod_only_when_whole_expression(self):
        prepared = preprocessor.prepare("8d10>7+1")
        self.assertIsNone(prepared.wod)


class PrepareCocBonusPenaltyTest(unittest.TestCase):
    def test_bonus_and_penalty(self):
        bonus = preprocessor.prepare("1d100b2")
        self.assertEqual(bonus.template, "__COCBP0__")
        self.assertEqual(bonus.coc_specs[0].kind, "b")
        self.assertEqual(bonus.coc_specs[0].extra, 2)

        penalty = preprocessor.prepare("1d100p1")
        self.assertEqual(penalty.coc_specs[0].kind, "p")
        self.assertEqual(penalty.coc_specs[0].extra, 1)

    def test_default_extra_is_one(self):
        self.assertEqual(preprocessor.prepare("1d100b").coc_specs[0].extra, 1)

    def test_unsupported_faces_and_count(self):
        with self.assertRaises(UnsupportedExpression):
            preprocessor.prepare("1d20b1")
        with self.assertRaises(UnsupportedExpression):
            preprocessor.prepare("2d100b1")

    def test_extra_limit(self):
        with self.assertRaises(ExpressionError):
            preprocessor.prepare("1d100b11")


class PrepareAttrTest(unittest.TestCase):
    def test_attr_substitution(self):
        prepared = preprocessor.prepare(
            "1d20+@敏捷/5", attr_resolver=resolver({"敏捷": 60})
        )
        self.assertEqual(prepared.template, "1d20+60/5")

    def test_missing_attr_is_user_error(self):
        with self.assertRaises(ExpressionError):
            preprocessor.prepare("1d20+@力量", attr_resolver=resolver({}))

    def test_attr_without_resolver_is_user_error(self):
        with self.assertRaises(ExpressionError):
            preprocessor.prepare("1d20+@力量")

    def test_non_numeric_attr_is_user_error(self):
        with self.assertRaises(ExpressionError):
            preprocessor.prepare("@力量", attr_resolver=resolver({"力量": "abc"}))


class PrepareLimitTest(unittest.TestCase):
    def test_count_and_faces_limits(self):
        with self.assertRaises(ExpressionError):
            preprocessor.prepare("101d6")
        with self.assertRaises(ExpressionError):
            preprocessor.prepare("1d1001")
        with self.assertRaises(ExpressionError):
            preprocessor.prepare("0d6")

    def test_limits_still_checked_with_selectors(self):
        # 带 kh/pl 算符的骰子也必须参与限额校验
        with self.assertRaises(ExpressionError):
            preprocessor.prepare("200d6kh5")
        with self.assertRaises(ExpressionError):
            preprocessor.prepare("4d6dl1", max_faces=4)

    def test_limits_checked_next_to_coc_placeholder(self):
        with self.assertRaises(ExpressionError):
            preprocessor.prepare("1d100b1+200d6")


# --------------------------------------------------------------------------- #
# 求值内部实现（注入随机源，不依赖 d20）
# --------------------------------------------------------------------------- #

class CocBonusPenaltyRollTest(unittest.TestCase):
    def _spec(self, kind, extra=1):
        return preprocessor.CocBonusPenalty(
            placeholder="__COCBP0__", kind=kind, extra=extra
        )

    def test_bonus_takes_lowest_tens(self):
        value, detail = evaluator._roll_coc_bp(self._spec("b"), FakeRng([5, 3, 7]), {})
        self.assertEqual(value, 35)
        self.assertIn("1d100b1", detail)

    def test_penalty_takes_highest_tens(self):
        value, _ = evaluator._roll_coc_bp(self._spec("p"), FakeRng([5, 3, 7]), {})
        self.assertEqual(value, 75)

    def test_zero_counts_as_100(self):
        value, _ = evaluator._roll_coc_bp(self._spec("b"), FakeRng([0, 0, 0]), {})
        self.assertEqual(value, 100)

    def test_labels_are_used(self):
        _, detail = evaluator._roll_coc_bp(
            self._spec("b"), FakeRng([5, 3, 7]), {"bonus": "奖励骰"}
        )
        self.assertIn("奖励骰", detail)


class WodRollTest(unittest.TestCase):
    def test_success_count(self):
        outcome = evaluator._roll_wod((4, 10, 7), FakeRng([8]))
        self.assertEqual(outcome.total, 4)
        self.assertIn("成功 4 个", outcome.detail)

    def test_no_success(self):
        outcome = evaluator._roll_wod((3, 10, 7), FakeRng([7]))
        self.assertEqual(outcome.total, 0)


class CleanTest(unittest.TestCase):
    def test_markdown_markers_removed(self):
        self.assertEqual(evaluator._clean("**1d20** = `5`"), "1d20 = 5")
        self.assertEqual(evaluator._clean("~~4~~"), "4")


# --------------------------------------------------------------------------- #
# 求值入口（需要 d20）
# --------------------------------------------------------------------------- #

@unittest.skipUnless(evaluator.available(), "未安装 d20，跳过引擎求值用例")
class EngineRollTest(unittest.TestCase):
    def test_simple_roll(self):
        outcome = evaluator.roll("1d20")
        self.assertIsNotNone(outcome)
        self.assertIsNone(outcome.error)
        self.assertTrue(1 <= outcome.total <= 20)
        self.assertTrue(outcome.detail)
        self.assertFalse(outcome.is_multi)

    def test_repeat_is_multi(self):
        outcome = evaluator.roll("3#1d20")
        self.assertTrue(outcome.is_multi)
        self.assertEqual(len(outcome.detail.splitlines()), 3)

    def test_coc_bonus_dice_with_injected_rng(self):
        outcome = evaluator.roll("1d100b1", rng=FakeRng([5, 3, 7]))
        self.assertIsNone(outcome.error)
        self.assertEqual(outcome.total, 35)
        self.assertIn("1d100b1", outcome.detail)

    def test_wod_with_injected_rng(self):
        outcome = evaluator.roll("4d10>7", rng=FakeRng([8]))
        self.assertEqual(outcome.total, 4)

    def test_attr_resolver(self):
        outcome = evaluator.roll("1d20+@敏捷", attr_resolver=resolver({"敏捷": 60}))
        self.assertGreaterEqual(outcome.total, 61)

    def test_user_errors_are_reported(self):
        outcome = evaluator.roll("999d6")
        self.assertIsNotNone(outcome.error)
        self.assertIsNone(outcome.total)

    def test_unsupported_syntax_falls_back(self):
        self.assertIsNone(evaluator.roll("1d20b1"))  # 非 d100 奖惩骰 → 回落旧解析器

    def test_garbage_falls_back(self):
        self.assertIsNone(evaluator.roll("这不是骰子表达式"))


if __name__ == "__main__":
    unittest.main()
