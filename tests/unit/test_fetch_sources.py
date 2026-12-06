"""Unit tests for tools/fetch_sources.py (no network): which changeset a
tree is fetched at, what of a cached tree is fetched again, and that a tree
holds what a fresh fetch gives."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import fetch_sources as fs  # noqa: E402

OLD, NEW = "a" * 40, "b" * 40
REPO = "releases/comm-release"
DOC = "mail/base/content/about3Pane.xhtml"


def no_network(url: str) -> None:
    raise AssertionError(f"unexpected request: {url}")


class PrepareTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.tree = self.tmp / "comm-release"
        guard = mock.patch.object(fs, "get", side_effect=no_network)
        guard.start()
        self.addCleanup(guard.stop)

    def cache(self, tree: Path, rev: str, changeset: str) -> None:
        (tree / DOC).parent.mkdir(parents=True)
        (tree / "SOURCE").write_text(f"{REPO}\n{rev}\n{changeset}\n162.0\n", encoding="utf-8")
        (tree / "file.css").write_text("x", encoding="utf-8")
        (tree / DOC).write_text("<window/>", encoding="utf-8")

    def test_after_new_commits_only_the_files_they_changed_are_fetched_again(self) -> None:
        self.cache(self.tree, "default", OLD)
        (self.tmp / "outside.css").write_text("x", encoding="utf-8")
        changed = {DOC, "calendar/unrelated.js", "../outside.css", "", "mail"}
        with mock.patch.object(fs, "head", return_value=NEW), \
                mock.patch.object(fs, "changed_files", return_value=changed) as pushlog:
            self.assertEqual(fs.prepare(self.tree, REPO, "default", False), NEW)
        pushlog.assert_called_once_with(REPO, OLD, NEW)
        self.assertFalse((self.tree / DOC).exists())
        self.assertTrue((self.tree / "file.css").exists())
        # A path out of the tree is not touched.
        self.assertTrue((self.tmp / "outside.css").exists())

    def test_a_new_version_or_no_answer_from_the_pushlog_fetches_the_whole_tree_again(self) -> None:
        for changed in ({DOC, fs.VERSION_FILE}, None):
            self.cache(self.tree, "default", OLD)
            with mock.patch.object(fs, "head", return_value=NEW), \
                    mock.patch.object(fs, "changed_files", return_value=changed):
                self.assertEqual(fs.prepare(self.tree, REPO, "default", False), NEW)
            self.assertFalse(self.tree.exists(), changed)

    def test_the_cached_tree_stays_while_the_branch_has_no_new_commits(self) -> None:
        self.cache(self.tree, "default", OLD)
        with mock.patch.object(fs, "head", return_value=OLD), \
                mock.patch.object(fs, "changed_files") as pushlog:
            self.assertEqual(fs.prepare(self.tree, REPO, "default", False), OLD)
        pushlog.assert_not_called()
        self.assertTrue((self.tree / DOC).exists())

    def test_without_an_answer_from_hg_the_cached_tree_stays(self) -> None:
        self.cache(self.tree, "default", OLD)
        with mock.patch.object(fs, "head", return_value=None):
            self.assertEqual(fs.prepare(self.tree, REPO, "default", False), OLD)
        self.assertTrue((self.tree / DOC).exists())
        # Nothing cached and no answer: the branch as hg serves it.
        with mock.patch.object(fs, "head", return_value=None):
            self.assertEqual(fs.prepare(self.tmp / "comm-beta", "releases/comm-beta", "default", False), "default")

    def test_a_tree_without_a_known_changeset_is_fetched_again_whole(self) -> None:
        # An older SOURCE format, a tree fetched while hg did not name the
        # changeset, and an interrupted fetch (SOURCE comes last).
        for source in (f"{REPO}\ndefault\n162.0\n", f"{REPO}\ndefault\ndefault\n162.0\n", None):
            self.tree.mkdir()
            if source:
                (self.tree / "SOURCE").write_text(source, encoding="utf-8")
            with mock.patch.object(fs, "head", return_value=NEW):
                self.assertEqual(fs.prepare(self.tree, REPO, "default", False), NEW)
            self.assertFalse(self.tree.exists(), source)

    def test_a_pinned_tree_stays_without_asking_hg_unless_refreshed(self) -> None:
        tag = "THUNDERBIRD_161_0_RELEASE"
        tree = self.tmp / "161"
        self.cache(tree, tag, tag)
        with mock.patch.object(fs, "head") as head:
            self.assertEqual(fs.prepare(tree, REPO, tag, False), tag)
            head.assert_not_called()
        self.assertTrue((tree / "file.css").exists())
        fs.prepare(tree, REPO, tag, True)
        self.assertFalse(tree.exists())


class FetchTest(unittest.TestCase):
    def test_every_file_of_a_tree_comes_from_one_changeset(self) -> None:
        urls: list[str] = []

        def get(url: str) -> bytes:
            urls.append(url)
            return b"162.0\n" if url.endswith(fs.VERSION_FILE) else b"<window/>"

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(fs, "get", side_effect=get):
            self.assertEqual(fs.fetch_tree("comm-release", REPO, "default", Path(tmp), NEW), [])
            tree = Path(tmp) / "comm-release"
            self.assertEqual(fs.changeset(tree), NEW)
            self.assertEqual((tree / "SOURCE").read_text(encoding="utf-8").split(), [REPO, "default", NEW, "162.0"])
        self.assertGreater(len(urls), 30)
        self.assertTrue(all(u.startswith(f"{fs.HOST}/{REPO}/raw-file/{NEW}/") for u in urls), urls[:3])

    def test_a_file_hg_failed_once_is_requested_again(self) -> None:
        flaky = "mail/themes/shared/mail/variables.css"
        gone = "mail/themes/shared/mail/infobar.css"
        calls: dict[str, int] = {}

        def get(url: str) -> bytes | None:
            path = url.split(f"/raw-file/{NEW}/", 1)[1]
            calls[path] = calls.get(path, 0) + 1
            if path == gone or (path == flaky and calls[path] == 1):
                return None
            return b"162.0\n" if path == fs.VERSION_FILE else b"<window/>"

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(fs, "get", side_effect=get), \
                mock.patch.object(fs, "RETRY_PAUSE", 0):
            # Only what is still missing is requested again; what is really gone stays missing.
            self.assertEqual(fs.fetch_tree("comm-release", REPO, "default", Path(tmp), NEW), [gone])
            self.assertTrue((Path(tmp) / "comm-release" / flaky).exists())
        self.assertEqual((calls[flaky], calls[gone], calls["mail/base/content/messenger.xhtml"]), (2, 2, 1))

    def test_a_tree_holds_what_a_fresh_fetch_gives(self) -> None:
        content = "mail/base/content/"
        cached = {
            content + "messenger.xhtml": "#include menubar.inc.xhtml\n<window/>",
            content + "old.inc.xhtml": "<toolbar/>",  # no document includes it any more
            "mail/themes/shared/mail/gone.css": "x",  # left FILES
            content + "SearchDialog.xhtml": "<dialog/>",  # this tree's name of the search dialog
        }
        requests: list[str] = []

        def get(url: str) -> bytes | None:
            path = url.split(f"/raw-file/{NEW}/", 1)[1]
            requests.append(path)
            if path == content + "searchDialog.xhtml":
                return None
            return b"162.0\n" if path == fs.VERSION_FILE else b"<window/>"

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(fs, "get", side_effect=get):
            tree = Path(tmp) / "comm-release"
            for path, text in cached.items():
                (tree / path).parent.mkdir(parents=True, exist_ok=True)
                (tree / path).write_text(text, encoding="utf-8")
            # Twice: the second run fetches from the cache and must keep the tree as it is.
            for run in (1, 2):
                requests.clear()
                self.assertEqual(fs.fetch_tree("comm-release", REPO, "default", Path(tmp), NEW), [], run)
                self.assertTrue((tree / content / "menubar.inc.xhtml").exists(), run)
                self.assertFalse((tree / content / "old.inc.xhtml").exists(), run)
                self.assertFalse((tree / "mail/themes/shared/mail/gone.css").exists(), run)
                # Windows and macOS ignore case, so the cached SearchDialog.xhtml
                # also answers for searchDialog.xhtml there; it stays either way.
                self.assertIn("SearchDialog.xhtml", os.listdir(tree / content), run)
                self.assertEqual((tree / content / "messenger.xhtml").read_text(encoding="utf-8"),
                                 cached[content + "messenger.xhtml"], run)
                self.assertNotIn(content + "messenger.xhtml", requests, run)
            # Linux asks hg for searchDialog.xhtml each time (it does not exist there).
            self.assertLessEqual(set(requests), {content + "searchDialog.xhtml"})

    def test_changed_files_reads_hg_s_pushlog(self) -> None:
        url = f"{fs.HOST}/{REPO}/json-pushes?fromchange={OLD}&tochange={NEW}&full=1&version=2"
        pushes = {"lastpushid": 9, "pushes": {
            "8": {"changesets": [{"node": OLD, "files": ["a.css", "b/c.xhtml"]}], "user": "x"},
            "9": {"changesets": [{"node": NEW, "files": ["a.css"]}, {"node": NEW, "files": []}]},
        }}
        with mock.patch.object(fs, "get", side_effect={url: json.dumps(pushes).encode()}.get):
            self.assertEqual(fs.changed_files(REPO, OLD, NEW), {"a.css", "b/c.xhtml"})
        with mock.patch.object(fs, "get", return_value=b'{"lastpushid": 9, "pushes": {}}'):
            self.assertEqual(fs.changed_files(REPO, OLD, NEW), set())
        for answer in (None, b"<html>busy</html>", b"{}", b'{"pushes": []}', b'{"pushes": {"1": {}}}'):
            with mock.patch.object(fs, "get", return_value=answer):
                self.assertIsNone(fs.changed_files(REPO, OLD, NEW), answer)

    def test_head_reads_the_changeset_from_hg(self) -> None:
        answers = {f"{fs.HOST}/{REPO}/json-rev/default": b'{"node": "%s", "desc": "x"}' % NEW.encode()}
        with mock.patch.object(fs, "get", side_effect=answers.get):
            self.assertEqual(fs.head(REPO, "default"), NEW)
            self.assertIsNone(fs.head("releases/comm-beta", "default"))
        for answer in (b"<html>busy</html>", b'{"node": "tip"}', b"{}"):
            with mock.patch.object(fs, "get", return_value=answer):
                self.assertIsNone(fs.head(REPO, "default"), answer)

    def test_a_branch_without_new_commits_for_long_is_reported(self) -> None:
        url = f"{fs.HOST}/{REPO}/json-rev/default"
        day = 86400
        now = 1_800_000_000.0

        def answer(pushed: float) -> dict[str, bytes]:
            return {url: json.dumps({"node": NEW, "pushdate": [pushed, 0]}).encode()}

        with mock.patch.object(fs.time, "time", return_value=now):
            with mock.patch.object(fs, "get", side_effect=answer(now - 3 * day).get):
                self.assertIsNone(fs.stale(REPO))
            with mock.patch.object(fs, "get", side_effect=answer(now - (fs.STALE_DAYS + 1) * day).get):
                self.assertEqual(fs.stale(REPO), "no new commit since 2026-11-15")
            # Without an answer from hg nothing is reported.
            for data in (None, b"<html>busy</html>", b"{}", b'{"pushdate": []}', b'{"pushdate": ["x", 0]}'):
                with mock.patch.object(fs, "get", return_value=data):
                    self.assertIsNone(fs.stale(REPO), data)
        # Only branches that move on are checked; an ESR ends some day.
        self.assertIn(REPO, fs.MOVING)
        self.assertNotIn("releases/comm-esr153", fs.MOVING)

    def test_trees_of_targets_json(self) -> None:
        targets = {"channels": {"esr153": {"majors": {"153": {"repository": "releases/comm-esr153"}}},
                                "release": {"majors": {"161": {"repository": REPO, "rev": "THUNDERBIRD_161_0_RELEASE"}},
                                            "follow": [REPO]}}}
        self.assertEqual(fs.source_trees(targets), {
            "153": ("releases/comm-esr153", "default"),
            "161": (REPO, "THUNDERBIRD_161_0_RELEASE"),
            "comm-release": (REPO, "default"),
        })


if __name__ == "__main__":
    unittest.main()
