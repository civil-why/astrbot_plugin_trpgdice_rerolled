"""P2（规则体系 / 扩展 / 数据包 / 牌堆 / 权限）测试的公共基类。

每个用例把存储层与数据包扫描目录重定向到独立临时目录，测试之间互不影响。
依赖 pyyaml 的用例（packs / systems / decks）在缺 pyyaml 时自动跳过；
开发机可以用 ``PYTHONPATH=tests/_stubs`` 顶一个极简 YAML 解析器来验证。
"""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import decks, extensions, packs, permission, storage, systems  # noqa: E402

HAS_YAML = importlib.util.find_spec("yaml") is not None
SKIP_REASON = "需要 pyyaml（AstrBot 环境自带；开发机可用 PYTHONPATH=tests/_stubs 验证）"


class P2TestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = self._tmp.name
        self.data_dir = os.path.join(base, "data")
        self.systems_dir = os.path.join(self.data_dir, "systems")
        self.decks_dir = os.path.join(self.data_dir, "decks")
        self.packs_dir = os.path.join(self.data_dir, "packs")
        for folder in (self.systems_dir, self.decks_dir, self.packs_dir):
            os.makedirs(folder, exist_ok=True)

        storage.configure(
            db_path=os.path.join(self.data_dir, "dice.db"),
            chara_dir=os.path.join(base, "chara_data"),
            backup_dir=os.path.join(self.data_dir, "backups"),
        )

        self._orig_dirs = (packs.DATA_DIR, packs.SYSTEMS_DIR, packs.DECKS_DIR, packs.PACKS_DIR)
        packs.DATA_DIR = self.data_dir
        packs.SYSTEMS_DIR = self.systems_dir
        packs.DECKS_DIR = self.decks_dir
        packs.PACKS_DIR = self.packs_dir
        packs._cache = None
        systems.reload()
        decks.reload()
        permission.reset_cache()

    def tearDown(self):
        packs.DATA_DIR, packs.SYSTEMS_DIR, packs.DECKS_DIR, packs.PACKS_DIR = self._orig_dirs
        packs._cache = None
        systems.reload()
        decks.reload()
        extensions.clear_registry()
        permission.set_extra_masters([])
        permission.reset_cache()
        storage.configure(
            db_path=storage.DB_PATH,
            chara_dir=storage.CHARA_DIR,
            backup_dir=storage.BACKUP_DIR,
        )
        self._tmp.cleanup()

    # ----------------- 工具 -----------------
    def write_file(self, path: str, text: str) -> str:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def make_pack(self, name: str, manifest: str = None, systems: dict = None, decks: dict = None) -> str:
        pack_dir = os.path.join(self.packs_dir, name)
        os.makedirs(pack_dir, exist_ok=True)
        if manifest is not None:
            self.write_file(os.path.join(pack_dir, "pack.yaml"), manifest)
        for file_name, text in (systems or {}).items():
            self.write_file(os.path.join(pack_dir, "systems", file_name), text)
        for file_name, text in (decks or {}).items():
            self.write_file(os.path.join(pack_dir, "decks", file_name), text)
        return pack_dir


class FakeEvent:
    """最小化的 AstrMessageEvent 替身（权限判定只需要这几个方法）。"""

    def __init__(self, sender="u1", group="g1", admin=False, admin_raises=False):
        self._sender = sender
        self._group = group
        self._admin = admin
        self._admin_raises = admin_raises

    def is_admin(self):
        if self._admin_raises:
            raise RuntimeError("no role attribute")
        return self._admin

    def get_sender_id(self):
        return self._sender

    def get_group_id(self):
        return self._group
