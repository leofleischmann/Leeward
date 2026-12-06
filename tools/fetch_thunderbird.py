"""Download Thunderbird binaries into .cache/thunderbird/<version>/.

Usage:
  python -I tools/fetch_thunderbird.py                 # every major in targets.json
  python -I tools/fetch_thunderbird.py --major 153 162
  python -I tools/fetch_thunderbird.py --version 161.0 162.0b3
  python -I tools/fetch_thunderbird.py --print-binary 161
  python -I tools/fetch_thunderbird.py --resolve       # the releases CI tests (see below)
  python -I tools/fetch_thunderbird.py --refresh

--resolve prints, as lines for $GITHUB_OUTPUT, the oldest release Leeward
supports (the newest build of the lowest major of the channel that takes
newer versions), the newest published release, and as a JSON list without
repeats those two and the newest build of every other channel (ESR): the
Thunderbird versions CI runs the runtime tests on (.github/workflows/ci.yml).

Network requests are retried, so a single failure of the server does not
fail CI.

Packages come from archive.mozilla.org. Linux gets the .tar.xz, Windows the
full Setup .exe (silent install into the cache folder), macOS the .dmg
(attached and copied on Darwin only).

Also used by tools/check.py and tests/runtime (resolve_binary): a version or
major on --binary, e.g. --binary 153, looks here before PATH / Program Files.

Exit code 0 = ready, 1 = download/extract failed, 2 = wrong call.
"""
from __future__ import annotations

import argparse
import json
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DEST = ROOT / ".cache" / "thunderbird"
RELEASES = "https://archive.mozilla.org/pub/thunderbird/releases/"

# Affects: tools/check.py (--binary / runtime), tests/runtime/harness.py
# (resolve_tb_binary), CONTRIBUTING.md (how to fetch test TBs).


def targets_majors() -> list[str]:
    data = json.loads((ROOT / "targets.json").read_text(encoding="utf-8"))
    majors: list[str] = []
    for channel in data["channels"].values():
        majors.extend(channel["majors"])
    return sorted(set(majors), key=lambda m: int(m))


def platform_key() -> str:
    if sys.platform == "win32":
        return "win64" if platform.machine().lower() in ("amd64", "x86_64") else "win32"
    if sys.platform == "darwin":
        return "mac"
    return "linux-x86_64"


def package_name(version: str, plat: str) -> str:
    if plat.startswith("win"):
        return f"Thunderbird Setup {version}.exe"
    if plat == "mac":
        return f"Thunderbird {version}.dmg"
    return f"thunderbird-{version}.tar.xz"


def package_url(version: str, plat: str | None = None) -> str:
    plat = plat or platform_key()
    name = urllib.parse.quote(package_name(version, plat))
    return f"{RELEASES}{version}/{plat}/en-US/{name}"


def _urlopen(url: str, timeout: int = 60, *, method: str | None = None):
    req = urllib.request.Request(url, headers={"User-Agent": "leeward-fetch-thunderbird"}, method=method)
    return urllib.request.urlopen(req, timeout=timeout)


def _retry(action, what: str, attempts: int = 4, pause: float = 10):
    """Run a network action again after a failure of the connection or the
    server (5xx); a missing file (4xx) and the last failure are raised."""
    for attempt in range(1, attempts + 1):
        try:
            return action()
        except urllib.error.HTTPError as exc:
            if exc.code < 500 or attempt == attempts:
                raise
            exc.close()
            error: Exception = exc
        except OSError as exc:  # URLError, timeouts, reset connections
            if attempt == attempts:
                raise
            error = exc
        print(f"[Debug fetch_thunderbird]: {what} failed ({error}), trying again", flush=True)
        time.sleep(pause * attempt)
    raise AssertionError("unreachable")


def package_exists(version: str, plat: str | None = None) -> bool:
    url = package_url(version, plat)

    def check() -> bool:
        try:
            with _urlopen(url, timeout=30, method="HEAD") as resp:
                return getattr(resp, "status", 200) == 200
        except urllib.error.HTTPError as exc:
            # Some mirrors reject HEAD; fall back to a ranged GET of 0 bytes.
            if exc.code >= 500:
                raise
            if exc.code not in (403, 405):
                return False
        req = urllib.request.Request(url, headers={"User-Agent": "leeward-fetch-thunderbird", "Range": "bytes=0-0"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return getattr(resp, "status", 200) in (200, 206)
        except urllib.error.HTTPError as exc:
            if exc.code >= 500:
                raise
            return False

    try:
        return _retry(check, f"looking for {url}")
    except OSError:
        return False


def list_release_versions() -> list[str]:
    """Version folder names on the releases index (best effort)."""
    def read() -> str:
        with _urlopen(RELEASES, timeout=60) as resp:
            return resp.read().decode("utf-8", "replace")

    html = _retry(read, "listing the releases")
    # Links look like href="/pub/thunderbird/releases/161.0/"
    versions = re.findall(r'href="(?:https?://[^"]+)?/pub/thunderbird/releases/([0-9][^"/]*)/"', html)
    return sorted(set(versions), key=version_sort_key)


def version_sort_key(version: str) -> tuple:
    """Order like 161.0 < 161.0.1 < 162.0b1 < 162.0b3 < 162.0."""
    m = re.match(r"^(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:([ab])(\d+))?(esr)?$", version)
    if not m:
        return (0, 0, 0, 99, 0, version)
    major = int(m.group(1))
    minor = int(m.group(2) or 0)
    patch = int(m.group(3) or 0)
    pre = {"a": 1, "b": 2}.get(m.group(4) or "", 3)  # release after betas
    pre_n = int(m.group(5) or 0)
    return (major, minor, patch, pre, pre_n, version)


def major_of(version: str) -> str:
    return version.split(".", 1)[0]


def latest_for_major(major: str, versions: list[str] | None = None) -> str | None:
    """Newest published build for a major that has a package for this platform."""
    versions = versions or list_release_versions()
    plat = platform_key()
    candidates = [v for v in versions if major_of(v) == str(major)]
    for version in sorted(candidates, key=version_sort_key, reverse=True):
        if package_exists(version, plat):
            return version
    return None


RELEASE = re.compile(r"\d+\.\d+(?:\.\d+)?")


def newest_release(versions: list[str] | None = None) -> str | None:
    """Newest published release (no beta, no ESR) with a package for this platform."""
    versions = versions or list_release_versions()
    plat = platform_key()
    for version in sorted((v for v in versions if RELEASE.fullmatch(v)), key=version_sort_key, reverse=True):
        if package_exists(version, plat):
            return version
    return None


def oldest_major(targets: dict | None = None) -> str:
    """The lowest major of the channel that takes newer versions (targets.json
    "newer"): the oldest release Leeward supports."""
    data = targets or json.loads((ROOT / "targets.json").read_text(encoding="utf-8"))
    for channel in data["channels"].values():
        if channel.get("newer"):
            return str(min(int(m) for m in channel["majors"]))
    raise ValueError("no channel in targets.json takes newer versions")


def resolve(published: list[str], targets: dict | None = None) -> dict[str, str | list[str]]:
    """The Thunderbird versions CI tests at runtime (--resolve): the oldest
    supported release, the newest release and the newest build of every other
    channel's highest major (ESR). Raises LookupError when one has no package
    for this platform."""
    data = targets or json.loads((ROOT / "targets.json").read_text(encoding="utf-8"))
    found = {"oldest": latest_for_major(oldest_major(data), published), "newest": newest_release(published)}
    for name, channel in data["channels"].items():
        if not channel.get("newer"):
            found[name] = latest_for_major(str(max(int(m) for m in channel["majors"])), published)
    missing = [name for name, version in found.items() if not version]
    if missing:
        raise LookupError(f"no package on {platform_key()} for: {', '.join(missing)}")
    return {"oldest": found["oldest"], "newest": found["newest"],
            "versions": list(dict.fromkeys(found.values()))}


def binary_in(dir_path: Path) -> Path | None:
    """thunderbird executable under a cache version folder."""
    names = {
        "win32": "thunderbird.exe",
        "darwin": "thunderbird",
        "linux": "thunderbird",
    }
    name = names.get(sys.platform, "thunderbird")
    direct = dir_path / name
    if direct.is_file():
        return direct
    if sys.platform == "darwin":
        app = dir_path / "Thunderbird.app" / "Contents" / "MacOS" / "thunderbird"
        if app.is_file():
            return app
    for cand in dir_path.rglob(name):
        if cand.is_file():
            return cand
    return None


def cached_versions(dest: Path = DEFAULT_DEST) -> dict[str, Path]:
    out: dict[str, Path] = {}
    if not dest.is_dir():
        return out
    for child in dest.iterdir():
        if not child.is_dir():
            continue
        exe = binary_in(child)
        if exe:
            out[child.name] = exe
    return out


def resolve_binary(spec: str | None = None, *, dest: Path = DEFAULT_DEST) -> str | None:
    """Resolve a path, version, or major to a Thunderbird binary.

    None -> None (caller keeps its own default). Absolute/relative path or a
    name on PATH is returned as-is when it exists. A version folder name or
    major (e.g. "161" / "153.8.0esr") uses .cache/thunderbird/.
    """
    if spec is None or spec == "":
        return None
    path = Path(spec)
    if path.is_file() or (path.suffix.lower() == ".exe" and path.exists()):
        return str(path.resolve())
    which = shutil.which(spec)
    if which:
        return which
    cached = cached_versions(dest)
    if spec in cached:
        return str(cached[spec])
    # Major only: newest cached build for that major.
    if re.fullmatch(r"\d+", spec):
        matches = sorted(
            ((ver, exe) for ver, exe in cached.items() if major_of(ver) == spec),
            key=lambda item: version_sort_key(item[0]),
            reverse=True,
        )
        if matches:
            return str(matches[0][1])
    return None


def _download(url: str, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".partial")
    print(f"[Debug fetch_thunderbird]: GET {url}", flush=True)

    def get() -> None:
        with _urlopen(url, timeout=120) as resp, tmp.open("wb") as out:
            shutil.copyfileobj(resp, out)

    _retry(get, f"downloading {url}")
    tmp.replace(target)


def _extract_linux(archive: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    subprocess.run(["tar", "-xJf", str(archive), "-C", str(dest), "--strip-components=1"], check=True)


def _extract_windows(setup: Path, dest: Path) -> None:
    """Silent NSIS install into dest. /D= must be last and unquoted."""
    dest.mkdir(parents=True, exist_ok=True)
    # NSIS: /S silent, /D=absolute install dir (last argument, no quotes).
    cmd = [str(setup), "/S", f"/D={dest}"]
    print(f"[Debug fetch_thunderbird]: silent install -> {dest}", flush=True)
    subprocess.run(cmd, check=True)
    # The installer returns before files are always flushed; wait briefly.
    deadline = time.time() + 120
    while time.time() < deadline:
        if binary_in(dest):
            return
        time.sleep(1)
    raise RuntimeError(f"silent install finished but no thunderbird.exe under {dest}")


def _extract_mac(dmg: Path, dest: Path) -> None:
    if sys.platform != "darwin":
        raise RuntimeError("macOS .dmg can only be unpacked on Darwin")
    dest.mkdir(parents=True, exist_ok=True)
    mount = Path(tempfile.mkdtemp(prefix="leeward-tb-dmg-"))
    try:
        subprocess.run(["hdiutil", "attach", str(dmg), "-mountpoint", str(mount), "-nobrowse", "-quiet"], check=True)
        apps = list(mount.glob("*.app"))
        if not apps:
            raise RuntimeError(f"no .app in {dmg.name}")
        target_app = dest / apps[0].name
        if target_app.exists():
            shutil.rmtree(target_app)
        shutil.copytree(apps[0], target_app, symlinks=True)
    finally:
        subprocess.run(["hdiutil", "detach", str(mount), "-quiet"], check=False)
        shutil.rmtree(mount, ignore_errors=True)


def fetch_version(version: str, dest_root: Path = DEFAULT_DEST, *, refresh: bool = False) -> Path:
    dest = dest_root / version
    existing = binary_in(dest)
    if existing and not refresh:
        print(f"[Debug fetch_thunderbird]: cache hit {existing}")
        return existing

    if dest.exists() and refresh:
        shutil.rmtree(dest)

    plat = platform_key()
    url = package_url(version, plat)
    work = Path(tempfile.mkdtemp(prefix="leeward-tb-dl-"))
    try:
        package = work / package_name(version, plat)
        _download(url, package)
        if plat.startswith("win"):
            _extract_windows(package, dest)
        elif plat == "mac":
            _extract_mac(package, dest)
        else:
            _extract_linux(package, dest)
        (dest / "VERSION").write_text(version + "\n", encoding="utf-8")
        (dest / "SOURCE").write_text(url + "\n", encoding="utf-8")
    finally:
        shutil.rmtree(work, ignore_errors=True)

    exe = binary_in(dest)
    if not exe:
        raise RuntimeError(f"download finished but binary missing in {dest}")
    print(f"[Debug fetch_thunderbird]: ready {exe}")
    return exe


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", action="append", default=[], help="exact version folder name on archive.mozilla.org")
    ap.add_argument("--major", action="append", default=[], help="major from targets.json (picks newest package)")
    ap.add_argument("--dest", type=Path, default=DEFAULT_DEST)
    ap.add_argument("--refresh", action="store_true", help="download again even if cached")
    ap.add_argument("--print-binary", metavar="SPEC", help="print resolved binary for a version/major/path and exit")
    ap.add_argument("--list", action="store_true", help="list cached binaries and exit")
    ap.add_argument("--resolve", action="store_true",
                    help="print the oldest supported and the newest release (for CI) and exit")
    args = ap.parse_args()

    if args.resolve:
        try:
            found = resolve(list_release_versions())
        except OSError as exc:
            print(f"could not list releases: {exc}", file=sys.stderr)
            return 1
        except LookupError as exc:
            print(exc, file=sys.stderr)
            return 1
        print(f"oldest={found['oldest']}")
        print(f"newest={found['newest']}")
        print(f"versions={json.dumps(found['versions'])}")
        return 0

    if args.list:
        cached = cached_versions(args.dest)
        if not cached:
            print("no cached Thunderbird binaries", file=sys.stderr)
            return 1
        for ver, exe in sorted(cached.items(), key=lambda item: version_sort_key(item[0])):
            print(f"{ver}\t{exe}")
        return 0

    if args.print_binary is not None:
        resolved = resolve_binary(args.print_binary, dest=args.dest)
        if not resolved:
            print(f"no Thunderbird binary for {args.print_binary!r}", file=sys.stderr)
            return 1
        print(resolved)
        return 0

    versions = list(args.version)
    majors = list(args.major) or ([] if versions else targets_majors())
    if majors:
        try:
            published = list_release_versions()
        except OSError as exc:
            print(f"could not list releases: {exc}", file=sys.stderr)
            return 1
        for major in majors:
            latest = latest_for_major(major, published)
            if not latest:
                print(f"no package for major {major} on {platform_key()}", file=sys.stderr)
                return 1
            print(f"[Debug fetch_thunderbird]: major {major} -> {latest}")
            versions.append(latest)

    if not versions:
        print("nothing to fetch", file=sys.stderr)
        return 2

    # Unique, stable order
    seen: set[str] = set()
    ordered = []
    for v in versions:
        if v not in seen:
            seen.add(v)
            ordered.append(v)

    failed = 0
    for version in ordered:
        try:
            fetch_version(version, args.dest, refresh=args.refresh)
        except (urllib.error.URLError, urllib.error.HTTPError, OSError, RuntimeError, subprocess.CalledProcessError) as exc:
            print(f"FAILED {version}: {exc}", file=sys.stderr)
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
