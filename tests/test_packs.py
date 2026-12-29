"""core/packs.py 单测（L1 数据包加载器）。"""

import os
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

from _p2base import HAS_YAML, SKIP_REASON, P2TestCase  # noqa: E402
from core import packs  # noqa: E402


class ReadYamlTest(unittest.TestCase):
    def test_missing_file_returns_false(self):
        ok, data = packs.read_yaml(os.path.join(TESTS_DIR, "does-not-exist.yaml"))
        self.assertFalse(ok)
        self.assertIsNone(data)


@unittest.skipUnless(HAS_YAML, SKIP_REASON)
class ManifestTest(P2TestCase):
    def test_valid_manifest(self):
        pack_dir = self.make_pack(
            "demo",
            manifest=(
                'name: demo-pack\n'
                'version: "1.2"\n'
                'author: someone\n'
                'description: 测试包\n'
                'provides:\n'
                '  systems: [coc7x]\n'
                '  decks: [demo-deck]\n'
                '  synonyms: true\n'
                'requires:\n'
                '  systems: [coc7]\n'
            ),
        )
        info = packs.load_manifest(pack_dir)
        self.assertTrue(info.ok)
        self.assertEqual(info.name, "demo-pack")
        self.assertEqual(info.version, "1.2")
        self.assertEqual(info.author, "someone")
        self.assertEqual(info.provides["systems"], ["coc7x"])
        self.assertEqual(info.provides["decks"], ["demo-deck"])
        self.assertTrue(info.provides["synonyms"])
        self.assertEqual(info.requires["systems"], ["coc7"])

    def test_missing_manifest(self):
        info = packs.load_manifest(self.make_pack("demo"))
        self.assertFalse(info.ok)
        self.assertTrue(any("pack.yaml" in err for err in info.errors))

    def test_manifest_missing_required_fields(self):
        info = packs.load_manifest(self.make_pack("demo", manifest="author: x\n"))
        self.assertFalse(info.ok)
        self.assertTrue(any("name" in err for err in info.errors))
        self.assertTrue(any("version" in err for err in info.errors))

    def test_manifest_not_a_mapping(self):
        info = packs.load_manifest(self.make_pack("demo", manifest="- a\n- b\n"))
        self.assertFalse(info.ok)
        self.assertTrue(any("无法解析" in err for err in info.errors))

    def test_string_provides_is_normalized(self):
        info = packs.load_manifest(
            self.make_pack("demo", manifest='name: d\nversion: "1"\nprovides:\n  decks: single\n')
        )
        self.assertTrue(info.ok)
        self.assertEqual(info.provides["decks"], ["single"])


@unittest.skipUnless(HAS_YAML, SKIP_REASON)
class DiscoverTest(P2TestCase):
    def test_builtin_and_pack_files(self):
        self.write_file(os.path.join(self.systems_dir, "coc7.yaml"), "name: coc7\n")
        self.write_file(os.path.join(self.decks_dir, "d1.yaml"), "items:\n  - a\n")
        self.make_pack(
            "p1",
            manifest='name: p1\nversion: "1"\n',
            systems={"extra.yaml": "name: extra\n"},
            decks={"d2.yaml": "items:\n  - b\n"},
        )

        result = packs.discover(force=True)
        system_names = sorted(os.path.basename(ref.path) for ref in result.systems)
        self.assertEqual(system_names, ["coc7.yaml", "extra.yaml"])
        self.assertEqual(len(result.decks), 2)
        self.assertEqual([ref.pack for ref in result.systems if ref.pack], ["p1"])
        self.assertEqual(len(result.packs), 1)
        self.assertTrue(result.packs[0].ok)

    def test_broken_pack_is_skipped_entirely(self):
        self.make_pack(
            "bad",
            manifest="- not a mapping\n",
            systems={"x.yaml": "name: x\n"},
        )
        result = packs.discover(force=True)
        self.assertEqual(len(result.packs), 1)
        self.assertFalse(result.packs[0].ok)
        self.assertEqual(result.systems, [])  # 坏包的文件不加载
        self.assertTrue(result.errors)

    def test_missing_dependency_is_warning_only(self):
        self.make_pack(
            "p1",
            manifest='name: p1\nversion: "1"\nrequires:\n  systems: [nope]\n',
            decks={"d.yaml": "items:\n  - a\n"},
        )
        result = packs.discover(force=True)
        info = result.packs[0]
        self.assertTrue(info.ok)
        self.assertTrue(any("nope" in warning for warning in info.warnings))
        self.assertEqual(len(result.decks), 1)  # 仍然照常加载

    def test_hidden_and_non_yaml_files_are_ignored(self):
        self.write_file(os.path.join(self.decks_dir, ".hidden.yaml"), "items:\n  - a\n")
        self.write_file(os.path.join(self.decks_dir, "note.txt"), "hello")
        self.assertEqual(packs.discover(force=True).decks, [])

    def test_reload_picks_up_new_files(self):
        self.assertEqual(packs.discover(force=True).decks, [])
        self.write_file(os.path.join(self.decks_dir, "new.yaml"), "items:\n  - a\n")
        self.assertEqual(packs.discover().decks, [])  # 缓存未失效
        result = packs.reload()
        self.assertEqual(len(result.decks), 1)

    def test_pack_synonyms_file_is_discovered(self):
        pack_dir = self.make_pack("p1", manifest='name: p1\nversion: "1"\n')
        self.write_file(os.path.join(pack_dir, "synonyms.yaml"), "groups:\n  - [a, b]\n")
        result = packs.discover(force=True)
        self.assertEqual(len(result.synonyms), 1)
        self.assertEqual(result.synonyms[0].pack, "p1")
