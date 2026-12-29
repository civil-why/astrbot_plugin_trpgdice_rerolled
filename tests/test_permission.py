"""core/permission.py 单测（骰主判定 + 黑名单）。

骰主 = AstrBot 管理员（``event.is_admin()``）+ 配置 ``permission.masters`` 追加。
"""

import os
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

from _p2base import FakeEvent, P2TestCase  # noqa: E402
from core import permission  # noqa: E402


class MasterTest(unittest.TestCase):
    def tearDown(self):
        permission.set_extra_masters([])

    def test_astrbot_admin_is_master(self):
        self.assertTrue(permission.is_master(FakeEvent(admin=True)))

    def test_normal_member_is_not_master(self):
        self.assertFalse(permission.is_master(FakeEvent(admin=False)))

    def test_is_admin_raising_is_tolerated(self):
        self.assertFalse(permission.is_master(FakeEvent(admin_raises=True)))

    def test_extra_masters(self):
        permission.set_extra_masters(["u9", "  ", 123])
        self.assertEqual(permission.extra_masters(), ["u9", "123"])
        self.assertTrue(permission.is_master(FakeEvent(sender="u9")))
        self.assertTrue(permission.is_master(FakeEvent(sender=123)))
        self.assertFalse(permission.is_master(FakeEvent(sender="u1")))

    def test_extra_masters_accepts_string_and_garbage(self):
        permission.set_extra_masters("u9")
        self.assertEqual(permission.extra_masters(), ["u9"])
        permission.set_extra_masters(42)
        self.assertEqual(permission.extra_masters(), [])


class BlacklistTest(P2TestCase):
    def test_empty_by_default(self):
        self.assertEqual(permission.list_all(), {"users": [], "groups": []})
        self.assertFalse(permission.is_blocked("u1", "g1"))

    def test_add_user_and_group(self):
        self.assertEqual(permission.add("user", "u1"), (True, ""))
        self.assertEqual(permission.add("group", "g1"), (True, ""))
        self.assertTrue(permission.is_blocked("u1", "g9"))
        self.assertTrue(permission.is_blocked("u9", "g1"))
        self.assertFalse(permission.is_blocked("u9", "g9"))

    def test_kind_aliases(self):
        for kind in ("user", "u", "用户", "USER"):
            self.assertEqual(permission.bucket(kind), "users")
        for kind in ("group", "g", "群"):
            self.assertEqual(permission.bucket(kind), "groups")
        self.assertEqual(permission.bucket("wat"), "")

    def test_duplicate_and_missing(self):
        permission.add("user", "u1")
        self.assertEqual(permission.add("user", "u1"), (False, "exists"))
        self.assertEqual(permission.remove("user", "u2"), (False, "missing"))

    def test_remove(self):
        permission.add("user", "u1")
        self.assertEqual(permission.remove("user", "u1"), (True, ""))
        self.assertFalse(permission.is_blocked("u1", "g1"))

    def test_bad_arguments(self):
        self.assertEqual(permission.add("wat", "u1"), (False, "bad_kind"))
        self.assertEqual(permission.add("user", "  "), (False, "bad_value"))
        self.assertEqual(permission.remove("wat", "u1"), (False, "bad_kind"))

    def test_empty_ids_do_not_match(self):
        permission.add("user", "u1")
        self.assertFalse(permission.is_blocked(None, None))
        self.assertFalse(permission.is_blocked("", ""))

    def test_list_all_reflects_state(self):
        permission.add("user", "u1")
        permission.add("group", "g1")
        data = permission.list_all()
        self.assertEqual(data["users"], ["u1"])
        self.assertEqual(data["groups"], ["g1"])
