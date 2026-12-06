"""Run every check, the same way locally and in CI.

Usage:
  python -I tools/check.py             lint + build (on Windows also the setup exe),
                                       unit tests, installer tests, static compatibility
                                       (with cached sources)
  python -I tools/check.py --fetch     download the Thunderbird sources first
  python -I tools/check.py --runtime   also the runtime matrix and the installer end-to-end
                                       test (needs Thunderbird; --binary PATH|version|major)

Exit code 0 = all passed, 1 = something failed. Skipped steps are listed.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = [sys.executable, "-I"]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests" / "runtime"))

# Runtime runs that cover routes, schemes, densities and options.
RUNTIME_MATRIX = [
    [],
    ["--scheme", "dark"],
    ["--route", "theme"],
    ["--route", "theme", "--scheme", "dark"],
    ["--density", "2"],
    ["--pref", "leeward.appbar-brand=false"],
    # The options the setup's look switches besides the app bar (targets.json "features").
    ["--pref", "leeward.flat=true", "--pref", "leeward.contrast=true", "--pref", "leeward.mono-folder-icons=false"],
    ["--scheme", "dark", "--pref", "leeward.contrast=true"],
    # The look the Windows setup writes (green, soft corners) reaches the
    # main window and the views loaded as content (address book).
    ["--custom-css", "tests/runtime/fixtures/custom-look.css",
     "--expect", "messenger|#unifiedToolbarContainer|background-color|rgb(12, 122, 13)",
     "--expect", "about:addressbook|#cardsPane|border-top-left-radius|8px"],
    ["--user-css", "tests/runtime/fixtures/custom-accent.css",
     "--expect", "messenger|#unifiedToolbarContainer|background-color|rgb(138, 63, 252)"],
]


def ensure_git_bash_on_path() -> bool:
    """On Windows, put Git's bin ahead of PATH so install.sh tests find sh.

    Affects: tests/install/test_install.py (ShInstallerTest / CrossInstallerTest
    skip unless shutil.which("sh")). Returns whether sh is available afterwards.
    """
    if shutil.which("sh"):
        return True
    if sys.platform != "win32":
        return False
    candidates = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Git" / "bin",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Git" / "bin",
    ]
    for bin_dir in candidates:
        if (bin_dir / "sh.exe").is_file():
            os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")
            print(f"[Debug check]: added Git Bash to PATH ({bin_dir})", flush=True)
            return bool(shutil.which("sh"))
    return False


def step(name: str, cmd: list[str], results: list[tuple[str, str, float]]) -> bool:
    print(f"\n=== {name}\n$ {' '.join(cmd)}", flush=True)
    start = time.time()
    code = subprocess.run(cmd, cwd=ROOT).returncode
    results.append((name, "ok" if code == 0 else f"FAILED ({code})", time.time() - start))
    return code == 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--fetch", action="store_true", help="download Thunderbird sources before the static test")
    ap.add_argument("--runtime", action="store_true", help="run the headless runtime matrix")
    ap.add_argument("--binary", help="Thunderbird path, or version/major from .cache/thunderbird/")
    ap.add_argument("--channel", help="channel for the runtime tests (default: the one for this Thunderbird)")
    args = ap.parse_args()
    results: list[tuple[str, str, float]] = []
    skipped: list[str] = []

    if not step("lint and build", PY + ["tools/build.py"], results):
        return report(results, skipped)
    step("unit tests", PY + ["-m", "unittest", "discover", "-s", "tests/unit"], results)

    has_sh = ensure_git_bash_on_path()
    step("installer tests", PY + ["-m", "unittest", "discover", "-s", "tests/install"], results)
    if not has_sh:
        skipped.append("install.sh tests (sh/Git Bash not found; install Git for Windows or add its bin to PATH)")

    if args.fetch:
        step("fetch sources", PY + ["tools/fetch_sources.py"], results)
    if (ROOT / ".cache" / "sources").exists():
        step("static compatibility", PY + ["tests/static/test_static.py"], results)
    else:
        skipped.append("static compatibility (no sources; use --fetch)")
    if args.runtime:
        from harness import resolve_tb_binary  # noqa: PLC0415

        binary_path = resolve_tb_binary(args.binary)
        binary = ["--binary", binary_path]
        print(f"[Debug check]: runtime Thunderbird = {binary_path}", flush=True)
        for extra in RUNTIME_MATRIX:
            label = " ".join(extra) or "userchrome light"
            channel = ["--channel", args.channel] if args.channel else []
            step(f"runtime: {label}", PY + ["tests/runtime/run.py", *channel, *binary, *extra], results)
        step("installer end-to-end", PY + ["tests/runtime/installer_e2e.py", *binary], results)
    else:
        skipped.append("runtime tests (use --runtime)")
    return report(results, skipped)


def report(results: list[tuple[str, str, float]], skipped: list[str]) -> int:
    print("\n=== summary")
    for name, status, seconds in results:
        print(f"{status:<12} {name} ({seconds:.0f} s)")
    for name in skipped:
        print(f"{'skipped':<12} {name}")
    return 0 if all(status == "ok" for _, status, _ in results) else 1


if __name__ == "__main__":
    sys.exit(main())
