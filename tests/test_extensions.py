"""core/extensions.py 单测（内置模块注册表 + 按群开关）。"""

import os
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

from _p2base import P2TestCase  # noqa: E402
from core import extensions as ext  # noqa: E402


class RegistryTest(unittest.TestCase):
    def setUp(self):
        ext.clear_registry()

    def tearDown(self):
        ext.clear_registry()

    def test_register_and_get(self):
        info = ext.register("deck", "牌堆", commands=("draw",), default_enabled=True)
        self.assertEqual(info.name, "deck")
        self.assertEqual(info.commands, ("draw",))
        self.assertIs(ext.get("deck"), info)
        self.assertIsNone(ext.get("ghost"))
        self.assertEqual(len(ext.list_exts()), 1)

    def test_commands_are_normalized(self):
        info = ext.register("x", commands=["Draw", " LIST ", ""])
        self.assertEqual(info.commands, ("draw", "list"))

    def test_string_command(self):
        self.assertEqual(ext.register("x", commands="draw").commands, ("draw",))

    def test_duplicate_registration_overrides(self):
        ext.register("x", "旧")
        ext.register("x", "新")
        self.assertEqual(len(ext.list_exts()), 1)
        self.assertEqual(ext.get("x").description, "新")

    def test_empty_name_rejected(self):
        with self.assertRaises(ValueError):
            ext.register("  ")

    def test_unregister(self):
        ext.register("x")
        ext.unregister("x")
        self.assertIsNone(ext.get("x"))


class SwitchTest(P2TestCase):
    def setUp(self):
        super().setUp()
        ext.clear_registry()
        ext.register("deck", "牌堆", commands=("draw",), default_enabled=True)
        ext.register("fun", "娱乐", commands=("joke",), default_enabled=False)

    def test_default_state(self):
        self.assertTrue(ext.is_enabled("deck", "g1"))
        self.assertFalse(ext.is_enabled("fun", "g1"))

    def test_explicit_override(self):
        self.assertTrue(ext.set_enabled("deck", "g1", False))
        self.assertFalse(ext.is_enabled("deck", "g1"))
        self.assertTrue(ext.is_enabled("deck", "g2"))  # 按群隔离

        self.assertTrue(ext.set_enabled("fun", "g1", True))
        self.assertTrue(ext.is_enabled("fun", "g1"))

    def test_state_only_contains_explicit_values(self):
        ext.set_enabled("deck", "g1", False)
        self.assertEqual(ext.state("g1"), {"deck": False})
        self.assertEqual(ext.state("g2"), {})

    def test_unknown_ext_is_disabled_and_cannot_be_set(self):
        self.assertFalse(ext.is_enabled("ghost", "g1"))
        self.assertFalse(ext.set_enabled("ghost", "g1", True))

    def test_private_scope_key(self):
        ext.set_enabled("deck", "private:u1", False)
        self.assertFalse(ext.is_enabled("deck", "private:u1"))
        self.assertTrue(ext.is_enabled("deck", "g1"))


class BuiltinDeckExtTest(unittest.TestCase):
    def test_deck_module_registers_itself(self):
        ext.clear_registry()
        try:
            import extensions  # noqa: F401  导入即注册内置模块

            info = ext.get("deck")
            self.assertIsNotNone(info)
            self.assertIn("draw", info.commands)
            self.assertTrue(info.default_enabled)
        finally:
            ext.clear_registry()
