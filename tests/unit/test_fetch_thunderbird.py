"""Unit tests for tools/fetch_thunderbird.py (no network, no install)."""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import fetch_thunderbird as ft  # noqa: E402


class VersionOrderTest(unittest.TestCase):
    def test_releases_sort_after_betas_of_the_same_major(self) -> None:
        versions = ["162.0b3", "162.0", "162.0b1", "161.0", "153.8.0esr", "153.9.0esr"]
        ordered = sorted(versions, key=ft.version_sort_key)
        self.assertEqual(ordered, ["153.8.0esr", "153.9.0esr", "161.0", "162.0b1", "162.0b3", "162.0"])


class ResolveReleasesTest(unittest.TestCase):
    def test_newest_release_skips_betas_and_esr(self) -> None:
        versions = ["160.0.1", "161.0", "162.0b4", "153.9.0esr", "3.0"]
        with mock.patch.object(ft, "package_exists", return_value=True):
            self.assertEqual(ft.newest_release(versions), "161.0")
            self.assertEqual(ft.newest_release([*versions, "162.0"]), "162.0")

    def test_oldest_major_is_the_lowest_of_the_channel_that_takes_newer_versions(self) -> None:
        targets = {"channels": {"esr": {"majors": {"153": {}}},
                                "release": {"newer": True, "majors": {"163": {}, "161": {}}}}}
        self.assertEqual(ft.oldest_major(targets), "161")
        real = json.loads((ROOT / "targets.json").read_text(encoding="utf-8"))
        newer = next(c for c in real["channels"].values() if c.get("newer"))
        self.assertEqual(ft.oldest_major(), str(min(int(m) for m in newer["majors"])))

    def test_ci_tests_the_oldest_and_newest_release_and_the_newest_esr(self) -> None:
        targets = {"channels": {"esr153": {"majors": {"153": {}}},
                                "release": {"newer": True, "majors": {"161": {}}}}}
        published = ["153.0", "153.0.1", "153.8.0esr", "153.9.0esr", "160.0", "161.0b4", "161.0", "161.0.1",
                     "162.0b4", "162.0"]
        with mock.patch.object(ft, "package_exists", return_value=True):
            self.assertEqual(ft.resolve(published, targets), {
                "oldest": "161.0.1", "newest": "162.0", "versions": ["161.0.1", "162.0", "153.9.0esr"]})
            # The oldest release is the newest: listed once.
            self.assertEqual(ft.resolve(["153.8.0esr", "161.0"], targets)["versions"], ["161.0", "153.8.0esr"])
        # A version without a package for this platform is passed over; none at all is an error.
        with mock.patch.object(ft, "package_exists", side_effect=lambda v, plat=None: v not in ("162.0", "153.9.0esr")):
            self.assertEqual(ft.resolve(published, targets)["versions"], ["161.0.1", "153.8.0esr"])
        with mock.patch.object(ft, "package_exists", return_value=False), self.assertRaises(LookupError):
            ft.resolve(published, targets)


class RetryTest(unittest.TestCase):
    """A failed connection or server error is retried, so CI does not report a false alarm."""

    def run_quietly(self, action, **kw):
        with contextlib.redirect_stdout(io.StringIO()):
            return ft._retry(action, "test", pause=0, **kw)

    def test_a_failed_connection_is_retried(self) -> None:
        calls = []

        def flaky() -> str:
            calls.append(1)
            if len(calls) < 3:
                raise urllib.error.URLError("connection reset")
            return "ok"

        self.assertEqual(self.run_quietly(flaky), "ok")
        self.assertEqual(len(calls), 3)

    def test_a_missing_file_is_not_retried_and_the_last_failure_is_raised(self) -> None:
        calls = []

        def fails(code: int):
            def action() -> None:
                calls.append(code)
                raise urllib.error.HTTPError("https://archive.example/x", code, "error", {}, None)
            return action

        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.run_quietly(fails(404))
        caught.exception.close()
        self.assertEqual(calls, [404])
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.run_quietly(fails(503), attempts=2)
        caught.exception.close()
        self.assertEqual(calls, [404, 503, 503])


class ResolveBinaryTest(unittest.TestCase):
    def test_missing_spec_returns_none(self) -> None:
        self.assertIsNone(ft.resolve_binary(None))
        self.assertIsNone(ft.resolve_binary(""))

    def test_cached_version_and_major(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            v161 = dest / "161.0"
            v161.mkdir()
            exe = v161 / ("thunderbird.exe" if sys.platform == "win32" else "thunderbird")
            exe.write_text("", encoding="utf-8")
            self.assertEqual(ft.resolve_binary("161.0", dest=dest), str(exe))
            self.assertEqual(ft.resolve_binary("161", dest=dest), str(exe))
            self.assertIsNone(ft.resolve_binary("153", dest=dest))


class ContractModulesTest(unittest.TestCase):
    def test_runtime_modules_import(self) -> None:
        sys.path.insert(0, str(ROOT / "tests" / "runtime"))
        import contract  # noqa: PLC0415
        import scripts  # noqa: PLC0415

        self.assertIn("about:addons", contract.THEME_UNREACHABLE)
        self.assertTrue(scripts.CONTRACT_JS.startswith(scripts.DOCS_JS))
        self.assertTrue(contract.surface_contract("tasks", "userchrome"))
        self.assertEqual(contract.surface_contract("addons", "theme"), [])


if __name__ == "__main__":
    unittest.main()
