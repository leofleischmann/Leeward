"""Tests for the verdict of tests/runtime/run.py (evaluate), without Thunderbird."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "runtime"))

import run  # noqa: E402

ALL_DOCS = {"messenger": True, "about:3pane": True, "about:message": True, "summary": True, "account": True,
            "about:addressbook": True, "about:preferences": True, "search": True, "compose": True}
PROBE_OK = {"bool": "yes", "version": "yes", "appVersion": "161.0"}


def verdict(route: str = "userchrome", **checks) -> list[str]:
    report = {"checks": {"reach": dict(ALL_DOCS), "moz_pref_probe": dict(PROBE_OK), **checks}, "failures": []}
    run.evaluate(report, route)
    return report["failures"]


class EvaluateTest(unittest.TestCase):
    def test_a_clean_run_passes(self) -> None:
        self.assertEqual(verdict(), [])

    def test_a_document_without_the_design_fails(self) -> None:
        self.assertEqual(verdict(reach={**ALL_DOCS, "compose": False}), ["design missing in: compose"])

    def test_the_theme_may_miss_only_the_documents_without_theme_support(self) -> None:
        unreachable = {"about:preferences": False, "summary": False, "search": False, "about:addons": False,
                       "about:accountsettings": False, "account-page": False, "settings-dialog": False}
        self.assertEqual(verdict("theme", reach={**ALL_DOCS, **unreachable}), [])
        self.assertEqual(verdict("theme", reach={**ALL_DOCS, "account": False}), ["design missing in: account"])
        self.assertEqual(verdict("userchrome", reach={**ALL_DOCS, "summary": False}),
                         ["design missing in: summary"])

    def test_a_surface_that_did_not_open_fails(self) -> None:
        self.assertEqual(verdict(open_today=0), ["surface did not open: today (0)"])
        self.assertEqual(verdict(attachment_reminder=False),
                         ["surface did not open: attachment_reminder (False)"])
        self.assertEqual(verdict(open_today=200, open_search="glodaFacet"), [])

    def test_a_probe_that_does_not_match_the_running_version_fails(self) -> None:
        failures = verdict(moz_pref_probe={**PROBE_OK, "version": ""})
        self.assertEqual(len(failures), 1)
        self.assertTrue(failures[0].startswith("-moz-pref() probe"))

    def test_the_gate_must_switch_on_exactly_the_expected_block(self) -> None:
        ok = {**PROBE_OK, "gates": ["release"], "expected_gates": ["release"]}
        self.assertEqual(verdict(moz_pref_probe=ok), [])
        for gates in ([], ["esr153"], ["esr153", "release"]):
            failures = verdict(moz_pref_probe={**ok, "gates": gates})
            self.assertEqual(len(failures), 1, gates)
            self.assertTrue(failures[0].startswith("version gate: "), failures)

    def test_expected_gates(self) -> None:
        info = {"channels": [{"name": "esr153", "gate_versions": ["153.0", "153.8.0"], "newer": False},
                             {"name": "release", "gate_versions": [], "newer": True}]}
        self.assertEqual(run.expected_gates(info, "153.8.0"), ["esr153"])
        for version in ("161.0", "162.0", "999.0a1"):
            self.assertEqual(run.expected_gates(info, version), ["release"])

    def test_the_channel_follows_from_the_thunderbird_version(self) -> None:
        info = {"channels": [{"name": "esr153", "gate_versions": ["153.0", "153.8.0"], "newer": False},
                             {"name": "release", "gate_versions": [], "newer": True}]}
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp) / "userchrome"
            package.mkdir()
            (package / "leeward-build.json").write_text(json.dumps(info), encoding="utf-8")
            for version, channel in (("153.8.0", "esr153"), ("161.0", "release"), ("164.0a1", "release")):
                folder = Path(tmp) / version
                folder.mkdir()
                # application.ini names the version without "esr" (Services.appinfo.version).
                (folder / "application.ini").write_text(f"[App]\nVendor=Mozilla\nVersion={version}\n",
                                                        encoding="utf-8")
                binary = folder / "thunderbird"
                binary.write_text("", encoding="utf-8")
                self.assertEqual(run.default_channel(package, str(binary)), channel, version)
            self.assertEqual(run.default_channel(Path(tmp) / "no-build", str(binary)), "release")

    def test_invalid_selectors_fail_and_unmatched_ones_are_only_listed(self) -> None:
        report = {"checks": {"coverage": {".a": 1, ".b": 0, ".c::bogus": -1}}, "failures": []}
        run.evaluate(report, "theme")
        self.assertEqual(report["failures"], ["invalid selectors: .c::bogus"])
        self.assertEqual(report["checks"]["unmatched_selectors"], [".b"])

    def test_coverage_of_the_views_adds_up(self) -> None:
        total: dict[str, int] = {}
        run.merge_coverage(total, {".a": 0, ".b": 2, ".c": 0})
        run.merge_coverage(total, {".a": 3, ".b": 0, ".c": -1})
        run.merge_coverage(total, {".a": 1, ".b": 1, ".c": 4})
        self.assertEqual(total, {".a": 3, ".b": 2, ".c": -1})

    def test_a_contract_mismatch_names_the_element(self) -> None:
        contract = [{"what": "app bar", "ok": False, "actual": "rgb(0, 0, 0)", "expected": "--lw-brand-fill"}]
        self.assertEqual(verdict(contract=contract),
                         ["contract: app bar: got 'rgb(0, 0, 0)', expected --lw-brand-fill"])

    def test_clipped_rows_fail(self) -> None:
        self.assertEqual(verdict(rows={"rows": 2, "clipped": ["row 1: subject"]}), ["clipped rows: row 1: subject"])


if __name__ == "__main__":
    unittest.main()
