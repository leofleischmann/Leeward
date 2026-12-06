"""Download Thunderbird's UI sources for every supported major version.

Usage:
  python -I tools/fetch_sources.py [--major N ...] [--repo NAME=PATH[@REV] ...] [--refresh]

The trees come from targets.json: every major of a channel
(channels.<name>.majors.<major>: repository and optional rev) lands in
.cache/sources/<major>/, every repository a channel follows
(channels.<name>.follow, whatever version it is at, e.g. the current release
in releases/comm-release) in .cache/sources/<last part of its path>/, each
with the repository's paths plus a SOURCE file (repository, revision,
changeset, version). --repo adds ad-hoc trees, e.g.
comm-beta=releases/comm-beta as an early warning for the next release.

Revisions: "default" (the default) is the newest commit of the repository's
main branch. Never use "tip": on the release repositories tip is often a
tagging commit on another branch that contains no files (hg answers 404). A
major in a repository that moves on to the next version (comm-release,
comm-beta, comm-central) is pinned to its release tag, e.g.
THUNDERBIRD_161_0_RELEASE.
Files already fetched are kept. A tree at "default" follows the newest
commit: when the repository has newer ones, hg's pushlog names the files
they changed and only those are fetched again (the whole tree when the
version changed), so a local run sees what CI sees. Without an answer from
hg the cached tree stays (--refresh: always fetch everything again).

#include lines in XHTML are followed, so every document is complete. A
document listed as "a|b" is the first of those paths that exists (files
renamed between majors). A cached file that no document includes any more
is removed, so a tree is always what a fresh fetch gives.
Requests are slow on purpose and retried, and files hg failed are requested
once more after a pause: hg.mozilla.org throttles (and then answers 406 for
minutes). A tree that follows comm-release, comm-beta or comm-central fails
when its branch has had no new commit for 60 days: then hg.mozilla.org
probably no longer gets Thunderbird's changes, and the static test would
compare against old sources. Exit code 0 = everything fetched, 1 = files
missing or such a quiet branch, 2 = wrong call.

The files are data: they are only read by tools/selector_compat.py.
"""
from __future__ import annotations

import argparse
import json
import posixpath
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DEST = ROOT / ".cache" / "sources"
HOST = "https://hg-edge.mozilla.org"
USER_AGENT = "leeward-fetch-sources"

DOCS = [
    "mail/base/content/about3Pane.xhtml",
    "mail/base/content/aboutMessage.xhtml",
    "mail/base/content/messenger.xhtml",
    "mail/components/compose/content/messengercompose.xhtml",
    "mail/components/addrbook/content/aboutAddressBook.xhtml",
    "mail/components/preferences/preferences.xhtml",
    "mail/base/content/multimessageview.xhtml",
    "mail/base/content/glodaFacetView.xhtml",
    "mailnews/base/content/msgAccountCentral.xhtml",
    # Windows and in-content pages beyond the main views
    "mail/base/content/FilterListDialog.xhtml",
    "mail/components/activity/content/activity.xhtml",
    "calendar/base/content/item-editing/calendar-item-iframe.xhtml",
    "mailnews/base/prefs/content/AccountManager.xhtml",
    "mailnews/base/prefs/content/am-main.xhtml",
    "mailnews/base/prefs/content/am-smtp.xhtml",
    "mail/components/addrbook/content/abContactsPanel.xhtml",
    "calendar/base/content/dialogs/calendar-event-dialog.xhtml",
    "calendar/base/content/dialogs/calendar-summary-dialog.xhtml",
    "calendar/base/content/dialogs/calendar-alarm-dialog.xhtml",
    "calendar/base/content/dialogs/calendar-event-dialog-attendees.xhtml",
    "mail/base/content/messageWindow.xhtml",
    # Renamed after 153; "a|b": the first of them that exists.
    "mail/base/content/searchDialog.xhtml|mail/base/content/SearchDialog.xhtml",
    "mailnews/search/content/FilterEditor.xhtml",
    "mail/components/downloads/content/aboutDownloads.xhtml",
    "mailnews/import/content/aboutImport.xhtml",
    "mail/extensions/openpgp/content/ui/enigmailKeyManager.xhtml",
]

FILES = [
    "mail/base/content/widgets/tabmail-tab.js",
    "mail/components/compose/content/composeWidgets.mjs",
    "mail/components/compose/content/addressingWidgetOverlay.js",
    "calendar/base/themes/common/calendar-views.css",
    "calendar/base/content/widgets/calendar-minimonth.js",
    "calendar/base/themes/common/widgets/minimonth.css",
    "calendar/base/themes/common/today-pane.css",
    "calendar/base/content/today-pane-agenda.js",
    "calendar/base/content/widgets/calendar-item-summary.js",
    # They rename the event windows for tasks and name the dialogs.
    "calendar/base/content/item-editing/calendar-item-panel.js",
    "calendar/base/content/item-editing/calendar-item-iframe.js",
    "calendar/base/content/dialogs/calendar-summary-dialog.js",
    "calendar/base/modules/utils/calInvitationUtils.sys.mjs",
    "mail/base/content/widgets/glodaFacet.js",
    "calendar/base/content/widgets/calendar-alarm-widget.js",
] + [
    "mail/themes/shared/mail/" + name
    for name in (
        "threadCard.css threadPane.css tree-listbox.css list-container.css spacesToolbar.css "
        "unifiedToolbar.css unifiedToolbarShared.css tabmail.css messageHeader.css messengercompose.css "
        "variables.css colors.css about3Pane.css search-bar.css folderColors.css icons.css layout.css "
        "messenger.css aboutAddressBook.css contextMenu.css widgets.css "
        "multimessageview.css accountCentral.css glodaFacetView.css infobar.css"
    ).split()
] + ["mail/themes/windows/mail/messenger.css"]

INCLUDE = re.compile(r"^#include\s+(\S+)", re.M)


VERSION_FILE = "mail/config/version.txt"


def follow_name(repo: str) -> str:
    """Tree name of a followed repository: releases/comm-release -> comm-release."""
    return repo.rstrip("/").rsplit("/", 1)[-1]


def source_trees(targets: dict) -> dict[str, tuple[str, str]]:
    """Every major and every followed repository of every channel:
    name -> (repository, revision)."""
    trees = {}
    for channel in targets["channels"].values():
        for major, cfg in channel["majors"].items():
            trees[major] = (cfg["repository"], cfg.get("rev", "default"))
        for repo in channel.get("follow", []):
            trees[follow_name(repo)] = (repo, "default")
    return trees


# Pause before a tree's missing files are requested once more (fetch_tree).
RETRY_PAUSE = 30

# Branches that move on to the next version get commits every few weeks. One
# quiet for longer is likely no longer kept up to date on hg (Thunderbird moves
# to Git): its sources would only look current.
MOVING = ("releases/comm-release", "releases/comm-beta", "comm-central")
STALE_DAYS = 60


def get(url: str) -> bytes | None:
    """GET from hg; None if it does not exist, or if hg keeps failing (then a
    warning names the error)."""
    error: Exception | None = None
    for attempt in range(6):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = resp.read()
            time.sleep(1.5)
            return data
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            error = exc
        except OSError as exc:
            error = exc
        time.sleep(10 * (attempt + 1))
    print(f"warning: {url}: {error}", file=sys.stderr, flush=True)
    return None


def download(repo: str, rev: str, path: str) -> bytes | None:
    """One file of a repository; None if it does not exist (or hg keeps failing)."""
    return get(f"{HOST}/{repo}/raw-file/{rev}/{path}")


def head(repo: str, rev: str) -> str | None:
    """The changeset a revision is at now ("default": the newest commit);
    None if hg does not answer."""
    data = get(f"{HOST}/{repo}/json-rev/{rev}")
    try:
        node = json.loads(data)["node"] if data else None
    except (ValueError, KeyError, TypeError):
        return None
    return node if is_node(node) else None


def stale(repo: str) -> str | None:
    """Why a moving branch (MOVING) looks no longer kept up to date on hg: no
    new commit for STALE_DAYS days. None if it is current or hg does not say."""
    data = get(f"{HOST}/{repo}/json-rev/default")
    try:
        when = float(json.loads(data)["pushdate"][0]) if data else None
    except (ValueError, KeyError, TypeError, IndexError):
        return None
    if when is None or time.time() - when < STALE_DAYS * 86400:
        return None
    return f"no new commit since {time.strftime('%Y-%m-%d', time.gmtime(when))}"


def is_node(value: object) -> bool:
    """A changeset id (40 hex digits), not a name such as "default" or a tag."""
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}", value) is not None


def changed_files(repo: str, old: str, new: str) -> set[str] | None:
    """The paths that the commits after `old` up to `new` changed, from hg's
    pushlog; None if hg does not say."""
    data = get(f"{HOST}/{repo}/json-pushes?fromchange={old}&tochange={new}&full=1&version=2")
    try:
        pushes = json.loads(data)["pushes"] if data else None
        return {f for push in pushes.values() for cset in push["changesets"] for f in cset["files"]}
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def fetch(repo: str, rev: str, path: str, out: Path) -> bytes | None:
    """A file of the tree, from the cache or downloaded into it."""
    if out.exists() and out.stat().st_size > 0:
        return out.read_bytes()
    data = download(repo, rev, path)
    if data is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
    return data


def changeset(tree: Path) -> str | None:
    """The changeset a cached tree was fetched at (SOURCE: repository,
    revision, changeset, version)."""
    source = tree / "SOURCE"
    lines = source.read_text(encoding="utf-8").split() if source.exists() else []
    return lines[2] if len(lines) == 4 else None


def prepare(tree: Path, repo: str, rev: str, refresh: bool) -> str:
    """The changeset to fetch a tree at, with the cached tree made ready for
    it. A tree at "default" follows the newest commit; without an answer from
    hg a cached tree stays. Of a cached tree at an older commit only the files
    changed since are removed (fetch_tree fetches them again); the whole tree
    when the version changed, the pushlog does not answer, or with refresh."""
    at = rev
    if rev == "default":
        at = head(repo, rev) or changeset(tree) or rev
    old = changeset(tree)
    if not tree.exists() or (old == at and not refresh):
        return at
    changed = changed_files(repo, old, at) if not refresh and is_node(old) and is_node(at) else None
    if changed is None or VERSION_FILE in changed:
        shutil.rmtree(tree)
        return at
    root = tree.resolve()
    for path in changed:
        file = tree / path
        # A path that leads out of the tree is not the tree's to remove.
        if file.is_file() and file.resolve().is_relative_to(root):
            file.unlink()
    return at


def fetch_tree(name: str, repo: str, rev: str, dest: Path, at: str | None = None) -> list[str]:
    """Fetch one source tree at changeset `at` (default: rev); returns the
    paths that could not be fetched. hg now and then fails a request for a
    while, so missing files are requested once more after a pause (the files
    fetched already are not requested again)."""
    at = at or rev
    target = dest / name
    target.mkdir(parents=True, exist_ok=True)
    found, missing = fetch_files(repo, at, target)
    if missing:
        time.sleep(RETRY_PAUSE)
        found, missing = fetch_files(repo, at, target)
    version = fetch(repo, at, VERSION_FILE, target / VERSION_FILE)
    # What no document includes any more (or left FILES) goes: the tree is
    # what a fresh fetch gives. Case is ignored, as Windows and macOS do: there
    # the cached SearchDialog.xhtml answers for searchDialog.xhtml.
    keep = {path.casefold() for path in found | {VERSION_FILE, "SOURCE"}}
    for f in [f for f in target.rglob("*") if f.is_file()]:
        if f.relative_to(target).as_posix().casefold() not in keep:
            f.unlink()
    (target / "SOURCE").write_text(f"{repo}\n{rev}\n{at}\n{(version or b'?').decode().strip()}\n",
                                   encoding="utf-8")
    return missing


def fetch_files(repo: str, at: str, target: Path) -> tuple[set[str], list[str]]:
    """The documents (with their #include files) and FILES of a tree, from
    the cache or hg; returns the paths fetched and those that could not be."""
    found: set[str] = set()
    missing = []
    todo, seen = list(DOCS), set()
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        for option in path.split("|"):
            data = fetch(repo, at, option, target / option)
            if data is not None:
                path = option
                break
        if data is None:
            missing.append(path)
            continue
        found.add(path)
        for inc in INCLUDE.findall(data.decode("utf-8", "replace")):
            full = posixpath.normpath(posixpath.join(posixpath.dirname(path), inc))
            # Includes from mozilla-central (../toolkit/...) are not in the comm
            # repositories; Leeward does not style them. Nothing lands outside the tree.
            if not full.startswith(("../", "/")):
                todo.append(full)
    for path in FILES:
        if fetch(repo, at, path, target / path) is None:
            missing.append(path)
        else:
            found.add(path)
    return found, missing


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--major", action="append",
                    help="only these trees, e.g. 161 or comm-release (default: all in targets.json)")
    ap.add_argument("--repo", action="append", default=[],
                    help="extra tree NAME=PATH[@REV], e.g. comm-beta=releases/comm-beta")
    ap.add_argument("--dest", default=str(DEFAULT_DEST))
    ap.add_argument("--refresh", action="store_true", help="download again even if cached")
    args = ap.parse_args()
    targets = json.loads((ROOT / "targets.json").read_text(encoding="utf-8"))
    trees = {n: t for n, t in source_trees(targets).items() if not args.major or n in args.major}
    for spec in args.repo:
        name, sep, path = spec.partition("=")
        if not sep or not name or not path:
            print(f"--repo expects NAME=PATH[@REV], got {spec!r}", file=sys.stderr)
            return 2
        repo, _, rev = path.partition("@")
        trees[name] = (repo, rev or "default")
    dest = Path(args.dest)
    failed = False
    for name, (repo, rev) in trees.items():
        at = prepare(dest / name, repo, rev, args.refresh)
        missing = fetch_tree(name, repo, rev, dest, at)
        version = (dest / name / "SOURCE").read_text(encoding="utf-8").split()[-1]
        quiet = stale(repo) if rev == "default" and repo in MOVING else None
        print(f"{name}: {repo}@{rev}" + (f" ({at[:12]})" if at != rev else "") + f" {version}"
              + (f", missing: {missing}" if missing else "")
              + (f", {quiet}: does hg.mozilla.org still get Thunderbird's changes? (CONTRIBUTING.md)"
                 if quiet else ""))
        failed |= bool(missing or quiet)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
