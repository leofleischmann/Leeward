"""Static compatibility test for every channel in targets.json.

For each channel, every building block of the built userChrome bundle
(dist/<channel>/userchrome/chrome/leeward.css: all options included) must
exist in the Thunderbird sources of each of the channel's majors and of each
repository it follows, whatever version that is at (the current release:
comm-release). The trees are in .cache/sources/<name>, see
tools/fetch_sources.py. Known exceptions are listed with a reason in
tests/static/allowlist.json: for every major, for the majors listed
("majors"), or from a major on ("since": what Thunderbird removed stays
removed in later versions).

The test also fails when a major's tree is not that major: a major in a
repository that moves on (comm-release, comm-beta) must be pinned to its
release tag in targets.json.

Usage: python -I tests/static/test_static.py [--channel NAME] [--against TREE]
  --against TREE  check the channel's build against another tree in
                  .cache/sources, e.g. "comm-beta" (the next release)
Exit code 0 = compatible, 1 = missing building blocks or stale sources,
2 = setup problem (no build or no sources).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from fetch_sources import follow_name  # noqa: E402
from selector_compat import GENERIC, load_corpus, present, tokens_from_css  # noqa: E402

DEFAULT_SOURCES = ROOT / ".cache" / "sources"


def source_version(tree: Path) -> str:
    source = tree / "SOURCE"
    return source.read_text(encoding="utf-8").split()[-1] if source.exists() else "?"


def scoped(entry: dict) -> bool:
    """An entry for some majors only ("majors" or "since")."""
    return "majors" in entry or "since" in entry


def covers(entry: dict, major: str) -> bool:
    """Whether a scoped entry covers a major: one it lists, or any from "since" on."""
    if "since" in entry:
        return major.isdigit() and int(major) >= int(entry["since"])
    return major in entry.get("majors", [])


def allowed(entry: dict | None, major: str) -> bool:
    return bool(entry) and (covers(entry, major) if scoped(entry) else True)


def check(css: str, corpus: str, major: str, allow: dict) -> tuple[list[tuple[str, list[str]]], int]:
    """Missing building blocks of a bundle in one source tree."""
    tokens = tokens_from_css(css)
    missing = []
    for (kind, value), files in tokens.items():
        key = f"{kind}:{value}"
        if value in GENERIC or allowed(allow.get(key), major):
            continue
        if not present(kind, value, corpus):
            missing.append((key, sorted(files)))
    return missing, len(tokens)


def stale_entries(allow: dict, bundles: list[str], corpora: dict[str, tuple[str, str]]) -> list[str]:
    """Allowlist entries that no longer do anything: the building block left
    the bundle, or a checked tree the entry covers has it.
    corpora: tree name -> (major, corpus)."""
    used = set()
    for css in bundles:
        used |= {f"{kind}:{value}" for kind, value in tokens_from_css(css)}
    stale = []
    for key, entry in allow.items():
        if key not in used:
            stale.append(f"{key}: not in any build")
            continue
        if not scoped(entry):
            continue
        kind, _, value = key.partition(":")
        for name, (major, corpus) in corpora.items():
            if covers(entry, major) and present(kind, value, corpus):
                stale.append(f"{key}: present in {name} ({major}), which the entry covers")
    return stale


def main() -> int:
    ap = argparse.ArgumentParser(description="Check each build against its Thunderbird sources.")
    ap.add_argument("--channel", action="append")
    ap.add_argument("--sources", default=str(DEFAULT_SOURCES))
    ap.add_argument("--against", help="another source tree name (early warning)")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    targets = json.loads((ROOT / "targets.json").read_text(encoding="utf-8"))
    allow = json.loads((ROOT / "tests" / "static" / "allowlist.json").read_text(encoding="utf-8"))
    channels = args.channel or list(targets["channels"])
    failed = False
    bundles: list[str] = []
    corpora: dict[str, tuple[str, str]] = {}
    for channel in channels:
        css_path = ROOT / "dist" / channel / "userchrome" / "chrome" / "leeward.css"
        if not css_path.exists():
            print(f"{channel}: no build at {css_path}; run tools/build.py", file=sys.stderr)
            return 2
        css = css_path.read_text(encoding="utf-8")
        bundles.append(css)
        cfg = targets["channels"][channel]
        # (tree, whether it must be the major it is named after)
        trees = [(args.against, False)] if args.against else (
            [(major, True) for major in cfg["majors"]] + [(follow_name(r), False) for r in cfg.get("follow", [])])
        for name, pinned in trees:
            tree = Path(args.sources) / name
            if not tree.exists():
                print(f"{channel}: no sources at {tree}; run tools/fetch_sources.py", file=sys.stderr)
                return 2
            version = source_version(tree)
            major = version.split(".")[0]
            label = f"{channel} build vs {name} sources ({version})"
            if pinned and major != name:
                failed = True
                print(f"FAIL {label}: the sources are not version {name}. The repository moved on; pin "
                      f"channels.{channel}.majors.{name} to its release tag in targets.json (CONTRIBUTING.md).")
                continue
            corpus = corpora.setdefault(name, (major, load_corpus(tree)))[1]
            missing, total = check(css, corpus, major, allow)
            if missing:
                failed = True
                print(f"FAIL {label}: {len(missing)} of {total} building blocks missing")
                for key, files in missing:
                    print(f"  - {key}  ({', '.join(files)})")
            else:
                print(f"ok   {label}: all {total} building blocks present")
    if not args.against and not args.channel:
        stale = stale_entries(allow, bundles, corpora)
        if stale:
            failed = True
            print("FAIL allowlist: entries that are no longer needed (tests/static/allowlist.json)")
            for line in stale:
                print(f"  - {line}")
        else:
            print(f"ok   allowlist: all {len(allow)} entries still needed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
