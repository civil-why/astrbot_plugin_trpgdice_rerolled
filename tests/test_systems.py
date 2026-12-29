"""core/systems.py 单测（游戏系统模板 + 薄模板化规则范围）。

最重要的一条：仓库自带的 ``data/systems/coc7.yaml`` 求出来的范围必须与
``component/rules.py`` 的硬编码逻辑**逐条一致**（C5 向后兼容底线）。
"""

import os
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

from _p2base import HAS_YAML, SKIP_REASON, P2TestCase  # noqa: E402
from core import packs, systems  # noqa: E402


def _hardcoded_great_success(skill, rule):
    if rule in (1, 2):
        return list(range(1, 2))
    if rule == 3:
        return list(range(1, 2)) if skill < 50 else list(range(1, 6))
    if rule == 4:
        return list(range(1, min(5, skill) + 1))
    return [-2, "InvalidRuleNum"]


def _hardcoded_great_failure(skill, rule):
    if rule == 1:
        return list(range(100, 101))
    if rule in (2, 3):
        return list(range(96, 101)) if skill < 50 else list(range(100, 101))
    if rule == 4:
        return list(range(96, 101))
    return [-2, "InvalidRuleNum"]


class SpecEvalTest(unittest.TestCase):
    """范围写法的纯逻辑求值（不需要 pyyaml）。"""

    def test_fixed(self):
        self.assertEqual(list(systems._eval_spec({"fixed": [1, 1]}, 50)), [1])
        self.assertEqual(list(systems._eval_spec({"fixed": [96, 100]}, 50)), [96, 97, 98, 99, 100])
        self.assertEqual(list(systems._eval_spec([3, 5], 50)), [3, 4, 5])  # 简写

    def test_by_skill(self):
        spec = {"by_skill": {"below": [96, 100], "from": [100, 100]}, "threshold": 50}
        self.assertEqual(list(systems._eval_spec(spec, 49)), [96, 97, 98, 99, 100])
        self.assertEqual(list(systems._eval_spec(spec, 50)), [100])

    def test_clamp(self):
        spec = {"clamp": {"base": 5, "with_skill": True}}
        self.assertEqual(list(systems._eval_spec(spec, 80)), [1, 2, 3, 4, 5])
        self.assertEqual(list(systems._eval_spec(spec, 3)), [1, 2, 3])
        self.assertEqual(systems._eval_spec(spec, 0), None)  # 1..0 非法 → 回落硬编码

    def test_invalid_specs_return_none(self):
        for spec in (None, "x", {}, {"fixed": [5, 1]}, {"fixed": [0, 3]}, {"fixed": [1, 101]},
                     {"by_skill": {"below": [1, 2]}}, {"unknown": 1}):
            self.assertIsNone(systems._eval_spec(spec, 50), spec)

    def test_range_for_unknown_system_or_rule(self):
        self.assertIsNone(systems.range_for("ghost", 1, "great_success", 50))
        self.assertIsNone(systems.range_for(None, 99, "great_success", 50))
        self.assertIsNone(systems.range_for(None, "abc", "great_success", 50))


@unittest.skipUnless(HAS_YAML, SKIP_REASON)
class ShippedTemplateTest(unittest.TestCase):
    """直接读仓库自带的 data/systems/*.yaml。"""

    def setUp(self):
        packs._cache = None
        systems.reload()

    def tearDown(self):
        packs._cache = None
        systems.reload()

    def test_coc7_exists_with_four_rules(self):
        system = systems.get("coc7")
        self.assertIsNotNone(system)
        self.assertEqual(sorted(system.rules), [1, 2, 3, 4])
        self.assertFalse(system.placeholder)
        self.assertEqual(system.default_rule, 2)
        self.assertEqual(systems.rule_name("coc7", 2), "COC7版规则")

    def test_coc7_template_matches_hardcoded_rules(self):
        """模板范围必须与 rules.py 硬编码逐条一致，否则 .ra 判定会变（C5）。"""
        for rule in (1, 2, 3, 4):
            for skill in (0, 1, 25, 49, 50, 75, 99, 100):
                for kind, hardcoded in (
                    ("great_success", _hardcoded_great_success),
                    ("great_failure", _hardcoded_great_failure),
                ):
                    expected = hardcoded(skill, rule)
                    templated = systems.range_for("coc7", rule, kind, skill)
                    if templated is None:
                        # 只有「宽松规则 + 技能值 0」这种退化情况允许回落硬编码
                        self.assertEqual(expected, [], f"rule={rule} skill={skill} kind={kind}")
                    else:
                        self.assertEqual(
                            list(templated), expected, f"rule={rule} skill={skill} kind={kind}"
                        )

    def test_dnd5e_is_placeholder(self):
        system = systems.get("dnd5e")
        self.assertIsNotNone(system)
        self.assertTrue(system.placeholder)


@unittest.skipUnless(HAS_YAML, SKIP_REASON)
class ActiveSystemTest(P2TestCase):
    def test_default_when_no_record(self):
        self.assertEqual(systems.active_name("g1"), "coc7")
        self.assertEqual(systems.active_name(None), "coc7")

    def test_set_and_read_per_group(self):
        self.write_file(os.path.join(self.systems_dir, "coc7.yaml"), "name: coc7\n")
        self.write_file(os.path.join(self.systems_dir, "x.yaml"), "name: x\ndisplay: X 系统\n")
        systems.reload()

        self.assertTrue(systems.set_active("g1", "x"))
        self.assertEqual(systems.active_name("g1"), "x")
        self.assertEqual(systems.active_name("g2"), "coc7")

    def test_unknown_or_removed_system_falls_back(self):
        self.write_file(os.path.join(self.systems_dir, "coc7.yaml"), "name: coc7\n")
        systems.reload()
        systems.set_active("g1", "ghost")
        self.assertEqual(systems.active_name("g1"), "coc7")

    def test_set_active_without_group_fails(self):
        self.assertFalse(systems.set_active(None, "coc7"))

    def test_duplicate_name_keeps_first_and_reports_error(self):
        self.write_file(os.path.join(self.systems_dir, "a.yaml"), "name: dup\ndisplay: 内置\n")
        self.make_pack(
            "p1",
            manifest='name: p1\nversion: "1"\n',
            systems={"b.yaml": "name: dup\ndisplay: 数据包\n"},
        )
        systems.reload()
        self.assertEqual(systems.get("dup").display, "内置")
        self.assertTrue(any("重复" in err for err in systems.errors()))

    def test_unparsable_template_is_reported(self):
        self.write_file(os.path.join(self.systems_dir, "broken.yaml"), "- not a mapping\n")
        systems.reload()
        self.assertIsNone(systems.get("broken"))
        self.assertTrue(any("无法解析" in err for err in systems.errors()))
