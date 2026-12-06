"""End-to-end test of the installers with a real Thunderbird (headless,
throw-away profile, tests/runtime/.work/installer): what a user does, and the
promise that removing Leeward leaves the profile as before.

  1. new profile; Thunderbird starts once (writes prefs.js, compatibility.ini)
  2. install with the installer as shipped (the exe on Windows, install.sh
     elsewhere), which finds the Thunderbird version itself
  3. Thunderbird: the design applies and the prefs are set; the user switches
     an option; while Thunderbird runs, installer and uninstaller refuse (3)
  4. uninstall
  5. the chrome folder, user.js and every pref Leeward touched are as
     before step 2; Thunderbird starts without the design

Usage: python -I tests/runtime/installer_e2e.py [--binary PATH] [--installer exe|sh]
Exit code 0 = passed, 1 = a check failed, 2 = harness error.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))

from harness import Thunderbird, resolve_tb_binary  # noqa: E402
from tbprofile import create_profile  # noqa: E402

PACKAGE = ROOT / "dist" / "userchrome"
DESIGN = 'return getComputedStyle(document.documentElement).getPropertyValue("--lw-bg-app").trim() != "";'
PREF_STATE = """
const [names] = arguments;
const out = {};
for (const n of names) {
  const t = Services.prefs.getPrefType(n);
  out[n] = !Services.prefs.prefHasUserValue(n) ? null
    : t == Services.prefs.PREF_BOOL ? Services.prefs.getBoolPref(n)
    : t == Services.prefs.PREF_INT ? Services.prefs.getIntPref(n) : Services.prefs.getStringPref(n);
}
return out;
"""


def prefs_js(profile: Path, names: list[str]) -> dict[str, str | None]:
    """Lines in prefs.js for these prefs and every leeward.* pref."""
    out: dict[str, str | None] = {n: None for n in names}
    path = profile / "prefs.js"
    for line in path.read_text(encoding="utf-8").splitlines() if path.exists() else []:
        if line.startswith('user_pref("'):
            name = line[len('user_pref("'):].split('"', 1)[0]
            if name in out or name.startswith("leeward."):
                out[name] = line
    return out


def installer(kind: str, version: str):
    if kind == "exe":
        setup = ROOT / "dist" / f"Leeward-Setup-{version}.exe"

        def run(action: str, profile: Path) -> subprocess.CompletedProcess:
            extra = [] if action == "install" else ["--uninstall"]
            return subprocess.run([str(setup), "--silent", "--lang", "en", "--profile", str(profile), *extra],
                                  capture_output=True, timeout=120)
    else:
        def run(action: str, profile: Path) -> subprocess.CompletedProcess:
            extra = [] if action == "install" else ["--uninstall"]
            return subprocess.run([shutil.which("sh"), (PACKAGE / "install.sh").as_posix(), "--profile",
                                   profile.as_posix(), *extra], capture_output=True, timeout=300)
    return run


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--binary", default=None, help="path or cached version/major (tools/fetch_thunderbird.py)")
    ap.add_argument("--installer", choices=["exe", "sh"], default="exe" if sys.platform == "win32" else "sh")
    args = ap.parse_args()
    args.binary = resolve_tb_binary(args.binary)
    info = json.loads((PACKAGE / "leeward-build.json").read_text(encoding="utf-8"))
    ours = [p["name"] for p in info["prefs"]]
    run = installer(args.installer, info["version"])
    failures: list[str] = []
    report: dict = {"installer": args.installer}

    def check(ok: bool, what: str) -> None:
        if not ok:
            failures.append(what)

    def ran(r: subprocess.CompletedProcess, code: int, what: str) -> None:
        out = (r.stdout + r.stderr).decode("utf-8", "replace").strip()
        report.setdefault("output", []).append(f"{what}: exit {r.returncode}: {out}")
        check(r.returncode == code, f"{what}: exit {r.returncode}, expected {code}: {out}")

    profile = HERE / ".work" / "installer"
    # The installer sets these prefs; the test profile must not have them already.
    create_profile(profile)
    user_js = "".join(line + "\n" for line in (profile / "user.js").read_text(encoding="utf-8").splitlines()
                      if not any(f'"{n}"' in line for n in ours))
    (profile / "user.js").write_text(user_js, encoding="utf-8")
    tb = Thunderbird(profile, args.binary)
    try:
        with tb:
            m = tb.start()
            report["thunderbird"] = m.js("return Services.appinfo.version")
            check(not m.js(DESIGN), "design applied before installing")
        before_prefs = prefs_js(profile, ours)
        before_user_js = (profile / "user.js").read_bytes()
        had_chrome = (profile / "chrome").exists()

        ran(run("install", profile), 0, "install")
        with tb:
            m = tb.start()
            check(bool(m.js(DESIGN)), "design not applied after installing")
            state = m.js(PREF_STATE, [ours])
            report["prefs_installed"] = state
            for spec in info["prefs"]:
                check(state[spec["name"]] == spec["value"], f"{spec['name']} is {state[spec['name']]!r}")
            m.js('Services.prefs.setBoolPref("leeward.appbar-brand", false); return true;')
            ran(run("install", profile), 3, "install while Thunderbird runs")
            ran(run("uninstall", profile), 3, "uninstall while Thunderbird runs")
        check(prefs_js(profile, ours).get("leeward.appbar-brand") is not None, "option not saved by Thunderbird")

        ran(run("uninstall", profile), 0, "uninstall")
        check(prefs_js(profile, ours) == before_prefs, f"prefs after uninstall: {prefs_js(profile, ours)} != {before_prefs}")
        check((profile / "user.js").read_bytes() == before_user_js, "user.js changed")
        check((profile / "chrome").exists() == had_chrome, "chrome folder left behind")
        with tb:
            m = tb.start()
            check(not m.js(DESIGN), "design still applied after uninstalling")
            report["prefs_removed"] = m.js(PREF_STATE, [ours + ["leeward.appbar-brand"]])
        check(prefs_js(profile, ours) == before_prefs, "prefs changed by the start after uninstalling")
    except Exception as exc:  # noqa: BLE001 - report every harness problem
        print(json.dumps(report, indent=2, ensure_ascii=False))
        print(f"harness: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    report["failures"] = failures
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
