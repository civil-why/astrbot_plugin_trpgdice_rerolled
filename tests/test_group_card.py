"""群名片（.sn）生成测试。

``component.character`` 依赖 ``component.output``，后者首行 import astrbot，
因此在没装 astrbot 的环境里整组跳过（与其它涉及 component 的测试一致）。
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

try:
    from component import character as charmod  # noqa: E402

    _IMPORT_ERROR = None
except Exception as exc:  # pragma: no cover - 取决于运行环境
    charmod = None
    _IMPORT_ERROR = exc


@unittest.skipIf(charmod is None, f"component.character 不可导入: {_IMPORT_ERROR}")
class BuildGroupCardTest(unittest.TestCase):
    def test_default_format_matches_v2(self):
        card = charmod.build_group_card(
            {
                "name": "张三",
                "attributes": {"hp": 12, "max_hp": 12, "san": 60, "dex": 70, "con": 50, "siz": 70},
            }
        )
        self.assertEqual(card, "张三 HP:12/12 SAN:60 DEX:70")

    def test_max_hp_falls_back_to_formula(self):
        card = charmod.build_group_card(
            {"name": "李四", "attributes": {"hp": 9, "san": 55, "dex": 60, "con": 50, "siz": 70}}
        )
        self.assertEqual(card, "李四 HP:9/12 SAN:55 DEX:60")

    def test_explicit_max_hp_wins_over_formula(self):
        card = charmod.build_group_card(
            {
                "name": "王五",
                "attributes": {"hp": 9, "max_hp": 15, "san": 55, "dex": 60, "con": 50, "siz": 70},
            }
        )
        self.assertIn("HP:9/15", card)

    def test_dirty_values_do_not_raise(self):
        card = charmod.build_group_card(
            {
                "name": None,
                "attributes": {"hp": "abc", "max_hp": None, "san": "60", "dex": None, "con": "x", "siz": {}},
            }
        )
        self.assertTrue(card.startswith("调查员 "))
        self.assertIn("HP:0/0", card)
        self.assertIn("SAN:60", card)
        self.assertIn("DEX:0", card)

    def test_missing_attributes_dict(self):
        self.assertEqual(charmod.build_group_card({}), "调查员 HP:0/0 SAN:0 DEX:0")
        self.assertEqual(charmod.build_group_card(None), "调查员 HP:0/0 SAN:0 DEX:0")

    def test_over_length_drops_dex_first(self):
        card = charmod.build_group_card(
            {
                "name": "调查员",
                "attributes": {"hp": 12, "max_hp": 12, "san": 60, "dex": 70},
            },
            max_bytes=30,
        )
        self.assertNotIn("DEX", card)
        self.assertLessEqual(charmod.utf8_len(card), 30)

    def test_over_length_trims_name(self):
        card = charmod.build_group_card(
            {
                "name": "一个非常非常长的调查员名字",
                "attributes": {"hp": 12, "max_hp": 12, "san": 60, "dex": 70},
            },
            max_bytes=30,
        )
        self.assertLessEqual(charmod.utf8_len(card), 30)
        self.assertIn("HP:12/12", card)

    def test_extreme_limit_hard_truncates_without_breaking_utf8(self):
        card = charmod.build_group_card(
            {"name": "张三", "attributes": {"hp": 100, "max_hp": 100, "san": 100, "dex": 100}},
            max_bytes=10,
        )
        self.assertLessEqual(charmod.utf8_len(card), 10)
        card.encode("utf-8").decode("utf-8")  # 不应出现半个汉字

    def test_zero_limit_means_unlimited(self):
        card = charmod.build_group_card(
            {
                "name": "一个非常非常长的调查员名字",
                "attributes": {"hp": 12, "max_hp": 12, "san": 60, "dex": 70},
            },
            max_bytes=0,
        )
        self.assertIn("DEX:70", card)

    def test_invalid_limit_falls_back_to_default(self):
        card = charmod.build_group_card(
            {"name": "张三", "attributes": {"hp": 1, "max_hp": 2, "san": 3, "dex": 4}},
            max_bytes="abc",
        )
        self.assertEqual(card, "张三 HP:1/2 SAN:3 DEX:4")

    def test_safe_int(self):
        self.assertEqual(charmod.safe_int("12"), 12)
        self.assertEqual(charmod.safe_int(None, 7), 7)
        self.assertEqual(charmod.safe_int("abc", 3), 3)
        self.assertEqual(charmod.safe_int({}, 1), 1)


if __name__ == "__main__":
    unittest.main()
