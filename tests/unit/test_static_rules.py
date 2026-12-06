"""Tests for the rules of tests/static/test_static.py: which allowlist entry
covers which Thunderbird version, and when an entry is no longer needed."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "static"))

import test_static  # noqa: E402

BUNDLE = "/* ===== src/adapters/shared/x.css ===== */\n:root { --gone: 1; --kept: 2; }\n"


class AllowlistTest(unittest.TestCase):
    def test_an_entry_covers_every_major_the_listed_ones_or_all_from_since_on(self) -> None:
        self.assertTrue(test_static.allowed({"reason": "x"}, "163"))
        self.assertTrue(test_static.allowed({"majors": ["153"]}, "153"))
        self.assertFalse(test_static.allowed({"majors": ["153"]}, "161"))
        for major, covered in (("161", False), ("162", True), ("170", True), ("?", False)):
            self.assertEqual(test_static.allowed({"since": "162"}, major), covered, major)
        self.assertFalse(test_static.allowed(None, "162"))

    def test_an_entry_is_stale_once_a_tree_it_covers_has_the_building_block(self) -> None:
        allow = {"var-set:--gone": {"since": "162"}, "var-set:--kept": {"majors": ["153"]},
                 "var-set:--other": {"reason": "x"}}
        corpora = {"161": ("161", "a { color: var(--gone); }"), "comm-release": ("162", ""),
                   "153": ("153", "")}
        self.assertEqual(test_static.stale_entries(allow, [BUNDLE], corpora), ["var-set:--other: not in any build"])
        corpora["comm-release"] = ("162", "a { color: var(--gone); }")
        corpora["153"] = ("153", "a { color: var(--kept); }")
        self.assertEqual(test_static.stale_entries(allow, [BUNDLE], corpora), [
            "var-set:--gone: present in comm-release (162), which the entry covers",
            "var-set:--kept: present in 153 (153), which the entry covers",
            "var-set:--other: not in any build",
        ])


if __name__ == "__main__":
    unittest.main()
