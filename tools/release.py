"""Releases: one version number, one changelog, the rest is automatic.

Usage:
  python -I tools/release.py prepare <X.Y.Z|major|minor|patch> [--no-push]
      on dev: the new version into targets.json, the changelog's "## Unreleased"
      section becomes "## <version> – <date>", a commit, then push and a pull
      request dev -> main (needs gh; --no-push stops after the commit)
  python -I tools/release.py check [--base REF]
      CI on a pull request into main: a new version with its changelog section
      (or only documentation changed, which releases nothing)
  python -I tools/release.py version            the version in targets.json
  python -I tools/release.py notes [VERSION] [--footer [--repo OWNER/NAME]]
      the changelog section of a version: the pull request's text and, with
      --footer (download hints), the release notes
  python -I tools/release.py assets [VERSION]   the files a release publishes (after the build)

The flow (CONTRIBUTING.md#release): work on dev and note every change under
"## Unreleased" in CHANGELOG.md; `prepare` turns it into the new version; CI
checks the pull request; merging it into main makes .github/workflows/release.yml
build the exe from the sources, run the checks and publish tag v<version> with
the setup, the packages, SHA256SUMS and the changelog section as notes.
Exit code 0 = ok, 1 = a rule is broken (the message says which), 2 = usage.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGETS = ROOT / "targets.json"
CHANGELOG = ROOT / "CHANGELOG.md"
DEV, MAIN = "dev", "main"

VERSION = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
HEADING = re.compile(r"^## (?P<name>Unreleased|\d+\.\d+\.\d+)(?P<rest>.*)$", re.MULTILINE)
DATED = re.compile(r"^ – \d{4}-\d{2}-\d{2}$")
# Changes that publish nothing (documentation, tests, workflows): they may go to
# main without a new version.
UNPUBLISHED = re.compile(r"^(docs/.*|tests/.*|\.github/.*|[^/]*\.md|\.gitignore|\.editorconfig)$")


class ReleaseError(Exception):
    pass


# --- versions -----------------------------------------------------------------

def parse(version: str) -> tuple[int, int, int]:
    m = VERSION.match(version)
    if not m:
        raise ReleaseError(f"not a version (X.Y.Z): {version!r}")
    return int(m[1]), int(m[2]), int(m[3])


def next_version(current: str, how: str) -> str:
    major, minor, patch = parse(current)
    if how == "major":
        return f"{major + 1}.0.0"
    if how == "minor":
        return f"{major}.{minor + 1}.0"
    if how == "patch":
        return f"{major}.{minor}.{patch + 1}"
    if parse(how) <= parse(current):
        raise ReleaseError(f"{how} is not newer than {current}")
    return how


def read_version(targets_text: str) -> str:
    return json.loads(targets_text)["version"]


def set_version(targets_text: str, version: str) -> str:
    """The new version in targets.json, the file otherwise byte for byte."""
    text, n = re.subn(r'("version"\s*:\s*")[^"]*(")', rf"\g<1>{version}\g<2>", targets_text, count=1)
    if n != 1 or read_version(text) != version:
        raise ReleaseError('targets.json has no top-level "version"')
    return text


# --- changelog ------------------------------------------------------------------

def sections(changelog: str) -> list[tuple[str, str, str]]:
    """(name, rest of the heading, body) of every "## " section, top to bottom."""
    heads = list(HEADING.finditer(changelog))
    out = []
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(changelog)
        out.append((m["name"], m["rest"], changelog[m.end():end].strip("\n")))
    return out


def validate(changelog: str, version: str) -> list[str]:
    """Problems with the changelog's structure: sections newest first, each
    version once and dated, at most an "Unreleased" section on top, the newest
    version the one in targets.json."""
    problems = []
    found = sections(changelog)
    versions = [(name, rest) for name, rest, _ in found if name != "Unreleased"]
    if any(name == "Unreleased" for name, _, _ in found[1:]):
        problems.append('"## Unreleased" must be the first section')
    for name, rest in versions:
        if not DATED.match(rest):
            problems.append(f'"## {name}{rest}" must read "## {name} – YYYY-MM-DD"')
    numbers = [parse(name) for name, _ in versions]
    if numbers != sorted(set(numbers), reverse=True):
        problems.append("versions must be listed newest first, each once")
    if versions and versions[0][0] != version:
        problems.append(f"newest section is {versions[0][0]}, targets.json says {version}")
    if not versions:
        problems.append("no version section")
    return problems


def release_changelog(changelog: str, version: str, date: str) -> str:
    """The "## Unreleased" section becomes "## <version> – <date>"."""
    found = sections(changelog)
    if not found or found[0][0] != "Unreleased" or not found[0][2].strip():
        raise ReleaseError('nothing to release: note the changes under "## Unreleased" at the top of CHANGELOG.md')
    return HEADING.sub(f"## {version} – {date}", changelog, count=1)


def notes(changelog: str, version: str) -> str:
    for name, _, body in sections(changelog):
        if name == version:
            if not body.strip():
                break
            return body.strip() + "\n"
    raise ReleaseError(f'CHANGELOG.md has no text under "## {version} – <date>"')


def absolute_links(text: str, repo: str, ref: str) -> str:
    """Links to files of the repository, for text shown outside it (release notes)."""
    return re.sub(r"\]\((?!https?://|#|mailto:)([^)\s]+)\)", rf"](https://github.com/{repo}/blob/{ref}/\1)", text)


def footer(version: str, repo: str | None = None) -> str:
    verify = (f" To check that a download was built here: `gh attestation verify <file> --repo {repo}`."
              if repo else "")
    channels = json.loads(TARGETS.read_text(encoding="utf-8"))["channels"]
    themes = ", ".join(f"`leeward-{name}-{version}.xpi` for {cfg['label']}" for name, cfg in channels.items())
    return (
        "\n---\n\n"
        f"**Windows:** download `Leeward-Setup-{version}.exe`, close Thunderbird and run it; **Remove** in "
        "the same window takes Leeward out again. **Linux and macOS:** unpack "
        f"`leeward-{version}-userchrome.zip` and run `sh install.sh`. **Theme** (fewer views, no options): "
        f"{themes}. Details: [README.md](README.md).\n\n"
        f"GitHub Actions built these files from this tag; `SHA256SUMS` lists their checksums.{verify}\n\n"
        "Leeward is an independent community project, not made by, affiliated with or endorsed by Mozilla "
        "or MZLA Technologies. Thunderbird is a trademark of the Mozilla Foundation.\n"
    )


# --- git --------------------------------------------------------------------------

def git(*args: str, check: bool = True) -> str:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if check and r.returncode != 0:
        raise ReleaseError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout.strip()


def check(base: str) -> str:
    """Rules for a pull request into main; returns what merging it will do."""
    version = read_version(TARGETS.read_text(encoding="utf-8"))
    parse(version)
    changelog = CHANGELOG.read_text(encoding="utf-8")
    problems = validate(changelog, version)
    if sections(changelog)[:1] and sections(changelog)[0][0] == "Unreleased":
        problems.append('"## Unreleased" is left: run `python -I tools/release.py prepare <version>` on dev')
    base_version = read_version(git("show", f"{base}:targets.json"))
    changed = [f for f in git("diff", "--name-only", f"{base}...HEAD").splitlines() if f]
    if version == base_version:
        code = [f for f in changed if not UNPUBLISHED.match(f)]
        if code:
            problems.append(f"version {version} is already on main, but these files change what a release "
                            f"contains: {', '.join(code[:8])}{' …' if len(code) > 8 else ''}. "
                            "Run `python -I tools/release.py prepare <version>` on dev.")
        elif not problems:
            return f"only documentation, tests or workflows change; merging releases nothing (main stays {version})"
    elif parse(version) < parse(base_version):
        problems.append(f"version {version} is older than {base_version} on main")
    else:
        if git("tag", "--list", f"v{version}"):
            problems.append(f"tag v{version} exists already")
        try:
            notes(changelog, version)
        except ReleaseError as e:
            problems.append(str(e))
    if problems:
        raise ReleaseError("not releasable:\n  " + "\n  ".join(problems))
    return f"merging releases Leeward {version} (main has {base_version})"


def prepare(how: str, push: bool) -> None:
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    if branch != DEV:
        raise ReleaseError(f"releases are prepared on {DEV}, this is {branch}")
    if git("status", "--porcelain"):
        raise ReleaseError("commit or stash your changes first (git status)")
    targets, changelog = TARGETS.read_text(encoding="utf-8"), CHANGELOG.read_text(encoding="utf-8")
    current = read_version(targets)
    version = next_version(current, how)
    new_changelog = release_changelog(changelog, version, dt.date.today().isoformat())
    problems = validate(new_changelog, version)
    if problems:
        raise ReleaseError("CHANGELOG.md: " + "; ".join(problems))
    TARGETS.write_text(set_version(targets, version), encoding="utf-8", newline="")
    CHANGELOG.write_text(new_changelog, encoding="utf-8", newline="")
    git("add", "targets.json", "CHANGELOG.md")
    git("commit", "-q", "-m", f"Leeward {version}")
    print(f"{current} -> {version}: targets.json and CHANGELOG.md committed on {DEV}")
    if not push:
        print(f"next: git push origin {DEV}, then a pull request {DEV} -> {MAIN}")
        return
    git("push", "-q", "origin", DEV)
    gh = shutil.which("gh")
    if gh is None:
        print(f"pushed; open the pull request {DEV} -> {MAIN} on GitHub (gh not found)")
        return
    r = subprocess.run([gh, "pr", "create", "--base", MAIN, "--head", DEV, "--title", f"Leeward {version}",
                        "--body", notes(new_changelog, version)], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8")
    if r.returncode == 0:
        print(f"pull request: {r.stdout.strip()}")
        print("merge it when the checks are green; the release workflow publishes the release")
    elif "already exists" in r.stderr:
        print(f"pushed; the open pull request {DEV} -> {MAIN} now contains the release")
    else:
        raise ReleaseError(f"gh pr create: {r.stderr.strip()}")


def assets(version: str) -> list[Path]:
    sys.path.insert(0, str(ROOT / "tools"))
    import build_exe  # noqa: PLC0415

    files = build_exe.release_files(version)
    expected = {f"Leeward-Setup-{version}.exe", f"leeward-{version}-userchrome.zip"}
    missing = expected - {f.name for f in files}
    if missing or not any(f.suffix == ".xpi" for f in files):
        raise ReleaseError(f"build incomplete, missing: {', '.join(sorted(missing)) or '*.xpi'} (python -I tools/build.py)")
    return [*files, build_exe.DIST / "SHA256SUMS"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare", help="new version on dev, commit, push, pull request into main")
    p.add_argument("version", help="X.Y.Z, or major, minor, patch")
    p.add_argument("--no-push", action="store_true", help="stop after the commit")
    p = sub.add_parser("check", help="a pull request into main is releasable")
    p.add_argument("--base", default=f"origin/{MAIN}", help="what the pull request merges into")
    sub.add_parser("version", help="the version in targets.json")
    p = sub.add_parser("notes", help="the changelog section of a version")
    p.add_argument("version", nargs="?")
    p.add_argument("--footer", action="store_true", help="add download hints (release notes)")
    p.add_argument("--repo", help="owner/name, for the hint how to verify a download")
    p = sub.add_parser("assets", help="the files a release publishes")
    p.add_argument("version", nargs="?")
    args = ap.parse_args(argv)
    # UTF-8 (the notes contain dashes) and LF on every system: the release
    # workflow reads this output in Git Bash on Windows.
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    sys.stderr.reconfigure(encoding="utf-8")
    current = read_version(TARGETS.read_text(encoding="utf-8"))
    try:
        if args.cmd == "prepare":
            prepare(args.version, not args.no_push)
        elif args.cmd == "check":
            print(check(args.base))
        elif args.cmd == "version":
            print(current)
        elif args.cmd == "notes":
            version = args.version or current
            text = notes(CHANGELOG.read_text(encoding="utf-8"), version)
            text += footer(version, args.repo) if args.footer else ""
            print(absolute_links(text, args.repo, f"v{version}") if args.repo else text, end="")
        elif args.cmd == "assets":
            for f in assets(args.version or current):
                print(f.relative_to(ROOT).as_posix())
    except ReleaseError as e:
        print(f"release: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
