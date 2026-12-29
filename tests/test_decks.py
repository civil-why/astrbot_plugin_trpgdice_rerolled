"""core/decks.py 单测（简版只读牌堆：不重复抽取 + 已抽索引按群持久化）。"""

import os
import random
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

from _p2base import HAS_YAML, SKIP_REASON, P2TestCase  # noqa: E402
from core import decks, storage  # noqa: E402


@unittest.skipUnless(HAS_YAML, SKIP_REASON)
class DeckParseTest(P2TestCase):
    def test_items_key(self):
        self.write_file(
            os.path.join(self.decks_dir, "a.yaml"),
            'name: alpha\ndisplay: "阿尔法"\ndescription: 说明\nitems:\n  - 一\n  - 二\n',
        )
        decks.reload()
        deck = decks.get("alpha")
        self.assertIsNotNone(deck)
        self.assertEqual(deck.title, "阿尔法")
        self.assertEqual(deck.description, "说明")
        self.assertEqual(deck.items, ["一", "二"])
        self.assertEqual(deck.size, 2)

    def test_cards_key_and_top_level_list(self):
        self.write_file(os.path.join(self.decks_dir, "b.yaml"), "cards:\n  - x\n  - y\n")
        self.write_file(os.path.join(self.decks_dir, "c.yaml"), "- p\n- q\n")
        decks.reload()
        self.assertEqual(decks.get("b").items, ["x", "y"])
        self.assertEqual(decks.get("c").items, ["p", "q"])

    def test_name_falls_back_to_filename(self):
        self.write_file(os.path.join(self.decks_dir, "fallback.yaml"), "items:\n  - only\n")
        decks.reload()
        self.assertIsNotNone(decks.get("fallback"))

    def test_blank_and_non_text_items_are_dropped(self):
        self.write_file(
            os.path.join(self.decks_dir, "d.yaml"),
            "items:\n  - 有效\n  - '   '\n  - 42\n",
        )
        decks.reload()
        self.assertEqual(decks.get("d").items, ["有效", "42"])

    def test_deck_without_items_is_reported(self):
        self.write_file(os.path.join(self.decks_dir, "empty.yaml"), "name: empty\n")
        decks.reload()
        self.assertIsNone(decks.get("empty"))
        self.assertTrue(any("牌堆" in err for err in decks.errors()))

    def test_duplicate_name_keeps_first(self):
        self.write_file(os.path.join(self.decks_dir, "dup.yaml"), "items:\n  - 内置\n")
        self.make_pack(
            "p1",
            manifest='name: p1\nversion: "1"\n',
            decks={"dup.yaml": "items:\n  - 数据包\n"},
        )
        decks.reload()
        self.assertEqual(decks.get("dup").items, ["内置"])
        self.assertTrue(any("重复" in err for err in decks.errors()))


@unittest.skipUnless(HAS_YAML, SKIP_REASON)
class DeckDrawTest(P2TestCase):
    def setUp(self):
        super().setUp()
        self.write_file(
            os.path.join(self.decks_dir, "three.yaml"),
            "items:\n  - A\n  - B\n  - C\n",
        )
        decks.reload()

    def test_no_repeat_until_exhausted(self):
        drawn = []
        for _ in range(3):
            ok, code, items = decks.draw("three", "g1")
            self.assertTrue(ok, code)
            self.assertEqual(len(items), 1)
            drawn.extend(items)

        self.assertEqual(sorted(drawn), ["A", "B", "C"])
        ok, code, items = decks.draw("three", "g1")
        self.assertFalse(ok)
        self.assertEqual(code, "exhausted")
        self.assertEqual(items, [])

    def test_multi_draw_is_unique(self):
        ok, code, items = decks.draw("three", "g1", 3)
        self.assertTrue(ok, code)
        self.assertEqual(sorted(items), ["A", "B", "C"])

    def test_not_enough_remaining(self):
        decks.draw("three", "g1", 2)
        ok, code, _ = decks.draw("three", "g1", 2)
        self.assertFalse(ok)
        self.assertEqual(code, "not_enough")

    def test_bad_count(self):
        for bad in (0, -1, decks.MAX_DRAW + 1, "abc", None):
            ok, code, _ = decks.draw("three", "g1", bad)
            self.assertFalse(ok, bad)
            self.assertEqual(code, "bad_count")

    def test_unknown_deck(self):
        ok, code, _ = decks.draw("ghost", "g1")
        self.assertFalse(ok)
        self.assertEqual(code, "not_found")

    def test_groups_are_isolated(self):
        decks.draw("three", "g1", 3)
        ok, _, items = decks.draw("three", "g2")
        self.assertTrue(ok)
        self.assertEqual(len(items), 1)

    def test_reset_single_and_all(self):
        decks.draw("three", "g1", 3)
        self.assertEqual(decks.remaining("g1", "three"), [])
        self.assertTrue(decks.reset("three", "g1"))
        self.assertEqual(len(decks.remaining("g1", "three")), 3)

        decks.draw("three", "g1", 2)
        self.assertTrue(decks.reset_all("g1"))
        self.assertEqual(decks.drawn("g1", "three"), [])

    def test_reset_unknown_deck(self):
        self.assertFalse(decks.reset("ghost", "g1"))

    def test_drawn_index_is_persisted(self):
        decks.draw("three", "g1", 2)
        raw = storage.kv_get("deck_drawn:g1", None)
        self.assertIsInstance(raw, dict)
        self.assertEqual(len(raw["three"]), 2)

    def test_rng_injection_is_deterministic(self):
        ok1, _, items1 = decks.draw("three", "g1", 1, rng=random.Random(7))
        ok2, _, items2 = decks.draw("three", "g2", 1, rng=random.Random(7))
        self.assertTrue(ok1 and ok2)
        self.assertEqual(items1, items2)
