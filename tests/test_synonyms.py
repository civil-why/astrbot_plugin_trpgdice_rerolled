"""core/synonyms.py 单测（读时归一化 / 写入只同步已存在键）。"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import synonyms  # noqa: E402


class ResolveTest(unittest.TestCase):
    def test_exact_key_wins(self):
        attrs = {"力量": 60, "str": 55}
        self.assertEqual(synonyms.resolve_key(attrs, "力量"), "力量")
        self.assertEqual(synonyms.resolve_key(attrs, "str"), "str")

    def test_synonym_fallback(self):
        attrs = {"力量": 60}
        self.assertEqual(synonyms.resolve_key(attrs, "str"), "力量")
        self.assertEqual(synonyms.get_value(attrs, "str"), 60)

    def test_missing_returns_none(self):
        self.assertIsNone(synonyms.resolve_key({}, "力量"))
        self.assertIsNone(synonyms.get_value({}, "力量", None))

    def test_unknown_key_is_itself(self):
        self.assertEqual(synonyms.synonyms_of("自制属性"), ("自制属性",))


class SetValueTest(unittest.TestCase):
    def test_syncs_only_existing_synonyms(self):
        attrs = {"力量": 60, "str": 55, "侦查": 25}
        written = synonyms.set_value(attrs, "str", 70)
        self.assertEqual(written, "str")
        self.assertEqual(attrs["str"], 70)
        self.assertEqual(attrs["力量"], 70)  # 已存在的同义词键同步
        self.assertNotIn("体力", attrs)  # 不新增任何键

    def test_no_new_key_by_default(self):
        attrs = {"侦查": 25}
        self.assertIsNone(synonyms.set_value(attrs, "力量", 60))
        self.assertNotIn("力量", attrs)

    def test_allow_new(self):
        attrs = {"侦查": 25}
        self.assertEqual(synonyms.set_value(attrs, "力量", 60, allow_new=True), "力量")
        self.assertEqual(attrs["力量"], 60)
        self.assertNotIn("str", attrs)  # 新增只写被请求的键，不复制同义词

    def test_write_through_missing_key_resolves(self):
        attrs = {"力量": 60}
        self.assertEqual(synonyms.set_value(attrs, "str", 65), "力量")
        self.assertEqual(attrs["力量"], 65)


class GroupsTest(unittest.TestCase):
    def test_groups_loaded(self):
        groups = synonyms.groups()
        self.assertTrue(groups)
        flat = {key for group in groups for key in group}
        for key in ("力量", "str", "san", "理智"):
            self.assertIn(key, flat)

    def test_reload_is_idempotent(self):
        before = synonyms.synonyms_of("力量")
        synonyms.reload()
        self.assertEqual(synonyms.synonyms_of("力量"), before)


if __name__ == "__main__":
    unittest.main()
