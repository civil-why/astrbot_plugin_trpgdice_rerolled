"""core/storage.py 单测（临时目录，无 AstrBot 依赖）。

覆盖：4 张表的 CRUD、限额与脏数据容错、旧存储单向迁移、每日备份与清理。
"""

import json
import os
import sqlite3
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import storage  # noqa: E402


class StorageTestCase(unittest.TestCase):
    """每个用例都把存储层重定向到独立的临时目录。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = self._tmp.name
        self.data_dir = os.path.join(self.base, "data")
        self.chara_dir = os.path.join(self.base, "chara_data")
        self.backup_dir = os.path.join(self.data_dir, "backups")
        os.makedirs(self.data_dir, exist_ok=True)
        os.makedirs(self.chara_dir, exist_ok=True)
        storage.configure(
            db_path=os.path.join(self.data_dir, "dice.db"),
            chara_dir=self.chara_dir,
            backup_dir=self.backup_dir,
        )

    def tearDown(self):
        storage.configure(
            db_path=storage.DB_PATH,
            chara_dir=storage.CHARA_DIR,
            backup_dir=storage.BACKUP_DIR,
        )
        self._tmp.cleanup()


class RuleTest(StorageTestCase):
    def test_default_then_set(self):
        self.assertIsNone(storage.get_rule("g1"))
        self.assertEqual(storage.get_rule("g1", 2), 2)
        self.assertTrue(storage.set_rule("g1", 3))
        self.assertEqual(storage.get_rule("g1"), 3)

    def test_overwrite_and_group_isolation(self):
        storage.set_rule("g1", 1)
        storage.set_rule("g1", 4)
        storage.set_rule("g2", 2)
        self.assertEqual(storage.get_rule("g1"), 4)
        self.assertEqual(storage.get_rule("g2"), 2)

    def test_group_id_type_is_normalized(self):
        storage.set_rule(12345, 2)
        self.assertEqual(storage.get_rule("12345"), 2)
        self.assertEqual(storage.get_rule(12345), 2)


class BindingTest(StorageTestCase):
    def test_crud(self):
        self.assertIsNone(storage.get_binding("g1", "u1"))
        self.assertTrue(storage.set_binding("g1", "u1", "card_a"))
        self.assertEqual(storage.get_binding("g1", "u1"), "card_a")
        # 覆盖绑定
        self.assertTrue(storage.set_binding("g1", "u1", "card_b"))
        self.assertEqual(storage.get_binding("g1", "u1"), "card_b")
        # 不同群互不影响
        self.assertIsNone(storage.get_binding("g2", "u1"))

    def test_list_and_delete(self):
        storage.set_binding("g1", "u1", "card_a")
        storage.set_binding("g1", "u2", "card_b")
        storage.set_binding("g2", "u1", "card_c")
        self.assertEqual(
            storage.list_bindings("g1"), {"u1": "card_a", "u2": "card_b"}
        )
        self.assertTrue(storage.delete_binding("g1", "u1"))
        self.assertEqual(storage.list_bindings("g1"), {"u2": "card_b"})
        self.assertEqual(storage.list_bindings("g2"), {"u1": "card_c"})

    def test_invalid_arguments_return_false(self):
        self.assertFalse(storage.set_binding("", "u1", "card"))
        self.assertFalse(storage.set_binding("g1", "", "card"))
        self.assertFalse(storage.set_binding("g1", "u1", ""))
        self.assertIsNone(storage.get_binding(None, "u1"))
        self.assertEqual(storage.list_bindings(""), {})

    def test_clear_group_removes_bindings_and_initiative(self):
        storage.set_binding("g1", "u1", "card_a")
        storage.set_initiative("g1", [{"name": "A", "init_value": 10, "player_id": "u1"}], 0)
        self.assertTrue(storage.clear_group("g1"))
        self.assertEqual(storage.list_bindings("g1"), {})
        self.assertEqual(storage.get_initiative("g1"), {"items": [], "current_index": -1})


class InitiativeTest(StorageTestCase):
    def test_empty_state(self):
        self.assertEqual(storage.get_initiative("g1"), {"items": [], "current_index": -1})
        self.assertEqual(storage.get_initiative(""), {"items": [], "current_index": -1})

    def test_roundtrip(self):
        items = [
            {"name": "A", "init_value": 20, "player_id": "u1"},
            {"name": "B", "init_value": 15, "player_id": "u2"},
        ]
        self.assertTrue(storage.set_initiative("g1", items, 1))
        state = storage.get_initiative("g1")
        self.assertEqual(state["current_index"], 1)
        self.assertEqual([item["name"] for item in state["items"]], ["A", "B"])
        self.assertEqual(state["items"][0]["init_value"], 20)
        self.assertEqual(state["items"][1]["player_id"], "u2")

    def test_dirty_items_are_sanitized_on_write(self):
        self.assertTrue(
            storage.set_initiative(
                "g1",
                [
                    {"name": "A", "init_value": "18", "player_id": 7},
                    {"name": None},
                    "not-a-dict",
                    {"init_value": "abc"},  # 非法数值整条丢弃
                ],
                0,
            )
        )
        state = storage.get_initiative("g1")
        self.assertEqual([item["name"] for item in state["items"]], ["A", ""])
        self.assertEqual(state["items"][0]["init_value"], 18)
        self.assertEqual(state["items"][0]["player_id"], "7")
        self.assertEqual(state["items"][1]["init_value"], 0)

    def test_invalid_index_rejects_write(self):
        self.assertFalse(storage.set_initiative("g1", [], "not-an-int"))
        self.assertEqual(storage.get_initiative("g1"), {"items": [], "current_index": -1})

    def test_dirty_rows_are_sanitized_on_read(self):
        storage.kv_set("warmup", 1)  # 触发建表
        conn = sqlite3.connect(storage.db_path())
        conn.execute(
            "INSERT INTO initiative(group_id, items, current_index, updated_at) VALUES(?,?,?,?)",
            (
                "g_raw",
                json.dumps(
                    [
                        {"name": "A", "init_value": "18", "player_id": 7},
                        "not-a-dict",
                        {"init_value": "abc"},
                    ]
                ),
                "oops",
                0,
            ),
        )
        conn.commit()
        conn.close()

        state = storage.get_initiative("g_raw")
        self.assertEqual([item["name"] for item in state["items"]], ["A"])
        self.assertEqual(state["items"][0]["init_value"], 18)
        self.assertEqual(state["current_index"], -1)  # 非法索引回落 -1

    def test_clear(self):
        storage.set_initiative("g1", [{"name": "A", "init_value": 1, "player_id": "u"}], 0)
        self.assertTrue(storage.clear_initiative("g1"))
        self.assertEqual(storage.get_initiative("g1"), {"items": [], "current_index": -1})


class KvTest(StorageTestCase):
    def test_get_set_delete(self):
        self.assertIsNone(storage.kv_get("missing"))
        self.assertEqual(storage.kv_get("missing", {"a": 1}), {"a": 1})
        payload = {"g1": {"enabled": False}}
        self.assertTrue(storage.kv_set("bot_state", payload))
        self.assertEqual(storage.kv_get("bot_state"), payload)
        self.assertTrue(storage.kv_delete("bot_state"))
        self.assertIsNone(storage.kv_get("bot_state"))

    def test_chinese_values_survive(self):
        storage.kv_set("k", {"名字": "风铃Velinithra"})
        self.assertEqual(storage.kv_get("k"), {"名字": "风铃Velinithra"})

    def test_increment(self):
        self.assertEqual(storage.kv_increment("counter"), 1)
        self.assertEqual(storage.kv_increment("counter"), 2)
        self.assertEqual(storage.kv_increment("counter", 5), 7)
        self.assertEqual(storage.kv_get("counter"), 7)

    def test_increment_recovers_from_non_numeric(self):
        storage.kv_set("counter", "oops")
        self.assertEqual(storage.kv_increment("counter"), 1)


class MigrateTest(StorageTestCase):
    def _make_legacy_db(self, rows):
        path = os.path.join(self.data_dir, "cocrule.db")
        conn = sqlite3.connect(path)
        conn.execute("CREATE TABLE GroupRule (GroupID TEXT, Rule INTEGER)")
        conn.executemany("INSERT INTO GroupRule VALUES (?, ?)", rows)
        conn.commit()
        conn.close()
        return path

    def _write_json(self, name, payload):
        path = os.path.join(self.data_dir, name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        return path

    def test_migrate_all_legacy_sources(self):
        legacy_db = self._make_legacy_db([("g1", 2), ("g2", 4)])
        bot_state = self._write_json("bot_state.json", {"g1": {"enabled": False}})
        overrides = self._write_json("plugin_overrides.json", {"dice.normal.success": "x"})

        notes = storage.migrate_legacy()

        self.assertEqual(len(notes), 3)
        self.assertEqual(storage.get_rule("g1"), 2)
        self.assertEqual(storage.get_rule("g2"), 4)
        self.assertEqual(storage.kv_get("bot_state"), {"g1": {"enabled": False}})
        self.assertEqual(storage.kv_get("plugin_overrides"), {"dice.normal.success": "x"})
        # 旧文件保留内容但改名为 *.migrated，不再被读取
        for path in (legacy_db, bot_state, overrides):
            self.assertFalse(os.path.exists(path))
            self.assertTrue(os.path.exists(path + ".migrated"))

    def test_migrate_is_idempotent(self):
        self._make_legacy_db([("g1", 2)])
        self._write_json("bot_state.json", {"g1": {"enabled": True}})
        self.assertEqual(len(storage.migrate_legacy()), 2)
        self.assertEqual(storage.migrate_legacy(), [])  # 第二次没有可迁移的源

    def test_existing_kv_is_not_overwritten(self):
        storage.kv_set("bot_state", {"g1": {"enabled": False}})
        path = self._write_json("bot_state.json", {"g1": {"enabled": True}})
        storage.migrate_legacy()
        self.assertEqual(storage.kv_get("bot_state"), {"g1": {"enabled": False}})
        self.assertTrue(os.path.exists(path))  # 未迁移的文件保持原样

    def test_broken_legacy_file_does_not_raise(self):
        path = os.path.join(self.data_dir, "bot_state.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write("{not json")
        notes = storage.migrate_legacy()
        self.assertTrue(any("迁移失败" in note for note in notes))


class BackupTest(StorageTestCase):
    def test_backup_once_per_day(self):
        storage.set_rule("g1", 2)  # 让 dice.db 有内容
        card = os.path.join(self.chara_dir, "card.json")
        with open(card, "w", encoding="utf-8") as f:
            f.write('{"name": "测试"}')

        path = storage.backup_daily()
        self.assertIsNotNone(path)
        self.assertTrue(os.path.isfile(path))
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
        self.assertIn("dice.db", names)
        self.assertIn("chara_data/card.json", names)
        self.assertIsNone(storage.backup_daily())  # 当天不再重复备份

    def test_prune_keeps_latest(self):
        os.makedirs(self.backup_dir, exist_ok=True)
        for day in ("2000-01-01", "2000-01-02", "2000-01-03"):
            with open(os.path.join(self.backup_dir, f"backup-{day}.zip"), "wb") as f:
                f.write(b"x")

        path = storage.backup_daily(keep=2)
        self.assertIsNotNone(path)
        remaining = sorted(os.listdir(self.backup_dir))
        self.assertEqual(len(remaining), 2)
        self.assertEqual(remaining[-1], os.path.basename(path))


class InitTest(StorageTestCase):
    def test_init_creates_db_and_returns_notes(self):
        notes = storage.init()
        self.assertTrue(os.path.isfile(storage.db_path()))
        self.assertTrue(any("已备份" in note for note in notes))


if __name__ == "__main__":
    unittest.main()
