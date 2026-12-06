"""Tests for tools/release.py: versions, the changelog, and the rules for a
pull request into main, on a throw-away git repository."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import release  # noqa: E402

CHANGELOG = """# Changelog

## 1.2.0 – 2026-02-01

Added:

- something

## 1.1.0 – 2026-01-01

- first
"""


class VersionTest(unittest.TestCase):
    def test_next_version(self) -> None:
        self.assertEqual(release.next_version("1.2.3", "patch"), "1.2.4")
        self.assertEqual(release.next_version("1.2.3", "minor"), "1.3.0")
        self.assertEqual(release.next_version("1.2.3", "major"), "2.0.0")
        self.assertEqual(release.next_version("1.2.3", "1.10.0"), "1.10.0")

    def test_a_version_must_be_newer_and_well_formed(self) -> None:
        for bad in ("1.2.3", "1.2.2", "1.3", "v1.3.0", "1.3.0-beta"):
            with self.assertRaises(release.ReleaseError, msg=bad):
                release.next_version("1.2.3", bad)

    def test_set_version_changes_nothing_else(self) -> None:
        text = (ROOT / "targets.json").read_text(encoding="utf-8")
        new = release.set_version(text, "9.8.7")
        self.assertEqual(json.loads(new)["version"], "9.8.7")
        self.assertEqual(json.loads(new) | {"version": None}, json.loads(text) | {"version": None})
        self.assertEqual(len(new.splitlines()), len(text.splitlines()))


class ChangelogTest(unittest.TestCase):
    def test_the_repository_changelog_is_valid(self) -> None:
        version = json.loads((ROOT / "targets.json").read_text(encoding="utf-8"))["version"]
        self.assertEqual(release.validate((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), version), [])

    def test_notes_are_the_section_of_a_version(self) -> None:
        self.assertEqual(release.notes(CHANGELOG, "1.2.0"), "Added:\n\n- something\n")
        self.assertEqual(release.notes(CHANGELOG, "1.1.0"), "- first\n")
        with self.assertRaises(release.ReleaseError):
            release.notes(CHANGELOG, "1.3.0")

    def test_unreleased_becomes_the_new_version(self) -> None:
        text = CHANGELOG.replace("## 1.2.0", "## Unreleased\n\n- new\n\n## 1.2.0", 1)
        new = release.release_changelog(text, "1.3.0", "2026-03-01")
        self.assertEqual(new, CHANGELOG.replace("## 1.2.0", "## 1.3.0 – 2026-03-01\n\n- new\n\n## 1.2.0", 1))
        self.assertEqual(release.validate(new, "1.3.0"), [])

    def test_nothing_to_release_without_unreleased_text(self) -> None:
        for text in (CHANGELOG, CHANGELOG.replace("## 1.2.0", "## Unreleased\n\n## 1.2.0", 1)):
            with self.assertRaises(release.ReleaseError):
                release.release_changelog(text, "1.3.0", "2026-03-01")

    def test_structure_problems(self) -> None:
        cases = {
            "first section": CHANGELOG.replace("## 1.1.0", "## Unreleased\n\n- x\n\n## 1.1.0"),
            "YYYY-MM-DD": CHANGELOG.replace("## 1.2.0 – 2026-02-01", "## 1.2.0"),
            "newest first": CHANGELOG.replace("1.1.0", "1.3.0"),
            "targets.json says": CHANGELOG.replace("1.2.0", "1.1.5"),
        }
        for expected, text in cases.items():
            problems = release.validate(text, "1.2.0")
            self.assertTrue(any(expected in p for p in problems), f"{expected}: {problems}")

    def test_footer_names_the_files_of_the_version(self) -> None:
        text = release.footer("1.2.0", "someone/leeward")
        for part in ("Leeward-Setup-1.2.0.exe", "leeward-1.2.0-userchrome.zip", "SHA256SUMS",
                     "--repo someone/leeward", "`leeward-release-1.2.0.xpi` for Thunderbird"):
            self.assertIn(part, text)
        self.assertNotIn("attestation", release.footer("1.2.0"))

    def test_release_notes_link_to_the_files_of_the_tag(self) -> None:
        text = "See [docs/x.md](docs/x.md), [y](https://example.invalid/y) and [z](#z)."
        self.assertEqual(release.absolute_links(text, "someone/leeward", "v1.2.0"),
                         "See [docs/x.md](https://github.com/someone/leeward/blob/v1.2.0/docs/x.md), "
                         "[y](https://example.invalid/y) and [z](#z).")


@unittest.skipUnless(shutil.which("git"), "needs git")
class RepositoryTest(unittest.TestCase):
    """prepare and check on a throw-away repository with main and dev."""

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="leeward-release-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        for name, value in (("ROOT", self.dir), ("TARGETS", self.dir / "targets.json"),
                            ("CHANGELOG", self.dir / "CHANGELOG.md")):
            patcher = mock.patch.object(release, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.write("targets.json", '{\n  "name": "Leeward",\n  "version": "1.2.0"\n}\n')
        self.write("CHANGELOG.md", CHANGELOG)
        self.write("src/a.css", "a {}\n")
        self.write("README.md", "# Leeward\n")
        self.commit("first")
        self.git("switch", "-q", "-c", "dev")

    def git(self, *args: str) -> str:
        r = subprocess.run(["git", *args], cwd=self.dir, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def write(self, name: str, text: str) -> None:
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="")

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def test_prepare_then_check(self) -> None:
        self.write("src/a.css", "a { color: blue; }\n")
        self.write("CHANGELOG.md", CHANGELOG.replace("## 1.2.0", "## Unreleased\n\n- blue\n\n## 1.2.0", 1))
        self.commit("blue")
        with self.assertRaisesRegex(release.ReleaseError, "Unreleased.* is left"):
            release.check("main")
        with mock.patch("sys.stdout"):
            release.prepare("minor", push=False)
        self.assertEqual(json.loads((self.dir / "targets.json").read_text(encoding="utf-8"))["version"], "1.3.0")
        self.assertEqual(release.notes((self.dir / "CHANGELOG.md").read_text(encoding="utf-8"), "1.3.0"),
                         "- blue\n")
        self.assertEqual(self.git("log", "-1", "--format=%s"), "Leeward 1.3.0")
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertIn("releases Leeward 1.3.0", release.check("main"))

    def test_code_changes_need_a_new_version(self) -> None:
        self.write("src/a.css", "a { color: red; }\n")
        self.commit("red")
        with self.assertRaisesRegex(release.ReleaseError, "already on main.*src/a.css"):
            release.check("main")

    def test_documentation_alone_releases_nothing(self) -> None:
        self.write("README.md", "# Leeward\n\nMore text.\n")
        self.write("docs/x.md", "x\n")
        self.commit("docs")
        self.assertIn("releases nothing", release.check("main"))

    def test_a_released_version_is_not_released_again(self) -> None:
        self.git("tag", "v1.3.0")
        self.write("src/a.css", "a { color: green; }\n")
        self.write("CHANGELOG.md", CHANGELOG.replace("## 1.2.0", "## 1.3.0 – 2026-03-01\n\n- green\n\n## 1.2.0", 1))
        self.write("targets.json", '{\n  "name": "Leeward",\n  "version": "1.3.0"\n}\n')
        self.commit("green")
        with self.assertRaisesRegex(release.ReleaseError, "tag v1.3.0 exists"):
            release.check("main")

    def test_prepare_only_on_a_clean_dev(self) -> None:
        self.write("CHANGELOG.md", CHANGELOG.replace("## 1.2.0", "## Unreleased\n\n- x\n\n## 1.2.0", 1))
        with self.assertRaisesRegex(release.ReleaseError, "commit or stash"):
            release.prepare("patch", push=False)
        self.commit("x")
        self.git("switch", "-q", "main")
        with self.assertRaisesRegex(release.ReleaseError, "prepared on dev"):
            release.prepare("patch", push=False)


class WorkflowTest(unittest.TestCase):
    def test_main_requires_the_summary_of_every_ci_job(self) -> None:
        import github_setup  # noqa: PLC0415

        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        jobs = re.findall(r"^  ([a-z0-9-]+):$", ci.split("\njobs:\n", 1)[1], re.MULTILINE)
        check = github_setup.REQUIRED_CHECK
        self.assertIn(check, jobs)
        summary = ci.split(f"\n  {check}:\n", 1)[1]
        needs = re.search(r"needs: \[(.*)\]", summary)[1].split(", ")
        self.assertEqual(sorted(needs), sorted(j for j in jobs if j != check))
        main = dict((path.rsplit("/", 2)[-2], body) for method, path, body in github_setup.calls("o/r")
                    if path.endswith("/protection"))["main"]
        self.assertEqual(main["required_status_checks"]["checks"], [{"context": check}])

    def test_the_workflows_call_existing_commands(self) -> None:
        text = "".join(p.read_text(encoding="utf-8") for p in (ROOT / ".github" / "workflows").glob("*.yml"))
        for cmd in re.findall(r"tools/release\.py (\w+)", text):
            self.assertIn(cmd, ("prepare", "check", "version", "notes", "assets"))


class AssetsTest(unittest.TestCase):
    def test_assets_of_the_build(self) -> None:
        version = json.loads((ROOT / "targets.json").read_text(encoding="utf-8"))["version"]
        setup = ROOT / "dist" / f"Leeward-Setup-{version}.exe"
        if not setup.exists():
            with self.assertRaises(release.ReleaseError):
                release.assets(version)
            return
        names = [f.name for f in release.assets(version)]
        self.assertEqual(names[0], setup.name)
        self.assertEqual(names[-1], "SHA256SUMS")
        self.assertIn(f"leeward-{version}-userchrome.zip", names)
        self.assertTrue(any(n.endswith(f"-{version}.xpi") for n in names))
        sums = (ROOT / "dist" / "SHA256SUMS").read_text(encoding="utf-8")
        self.assertEqual(sorted(line.split()[1] for line in sums.splitlines()), sorted(names[:-1]))


if __name__ == "__main__":
    unittest.main()
