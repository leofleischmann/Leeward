"""Build the Windows installer from dist/userchrome/.

Usage: python -I tools/build_exe.py [--package DIR] [--out DIR] [--version V]

Output:
  dist/Leeward-Setup-<version>.exe   installs, updates, repairs and removes (the
                                        stylesheets embedded; --uninstall for scripts)
  dist/SHA256SUMS                       checksums of the release files

Compiles tools/installer/*.cs with the C# compiler that ships with Windows
(.NET Framework 4.x, C# 5): building needs no download, and the exe runs on
every Windows 10 and 11 without installing anything. Where that compiler is
missing (Linux, macOS) the step is skipped with exit code 0, unless
--require is given. --package/--out/--version build test installers from
another package (tests/install). Behaviour: tools/installer/Core.cs.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
SRC = ROOT / "tools" / "installer"
sys.path.insert(0, str(ROOT / "tools"))

import logo  # noqa: E402

REFERENCES = ["System.dll", "System.Core.dll", "System.Drawing.dll", "System.Windows.Forms.dll",
              "System.Web.Extensions.dll"]


def find_csc() -> Path | None:
    windir = os.environ.get("WINDIR") or os.environ.get("SystemRoot")
    if not windir:
        return None
    for fw in ("Framework64", "Framework"):
        csc = Path(windir) / "Microsoft.NET" / fw / "v4.0.30319" / "csc.exe"
        if csc.exists():
            return csc
    return None


# --- build ---

def assembly_info(version: str, title: str, description: str) -> str:
    numeric = ".".join((re.findall(r"\d+", version) + ["0", "0", "0"])[:3]) + ".0"
    return "\n".join([
        "using System.Reflection;",
        f'[assembly: AssemblyTitle("{title}")]',
        f'[assembly: AssemblyDescription("{description}")]',
        '[assembly: AssemblyProduct("Leeward")]',
        '[assembly: AssemblyCopyright("MPL-2.0")]',
        f'[assembly: AssemblyVersion("{numeric}")]',
        f'[assembly: AssemblyFileVersion("{numeric}")]',
        f'[assembly: AssemblyInformationalVersion("{version}")]',
        "",
    ])


def compile_exe(csc: Path, out: Path, info: str, resources: list[tuple[Path, str]], icon: Path, work: Path) -> None:
    info_file = work / "AssemblyInfo.cs"
    info_file.write_text(info, encoding="utf-8")
    cmd = [str(csc), "/nologo", "/target:winexe", "/optimize+", "/codepage:65001", "/utf8output", "/warnaserror+",
           f"/out:{out}", f"/win32icon:{icon}",
           f"/win32manifest:{SRC / 'app.manifest'}",
           *[f"/reference:{r}" for r in REFERENCES],
           *[f"/resource:{path},{name}" for path, name in resources],
           *[str(f) for f in sorted(SRC.glob("*.cs"))], str(info_file)]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"csc failed for {out.name}:\n{result.stdout}{result.stderr}")


def release_files(version: str) -> list[Path]:
    """What a release publishes (the release workflow uploads these and SHA256SUMS)."""
    return [*sorted(DIST.glob(f"Leeward-Setup-{version}.exe")),
            *sorted(DIST.glob(f"leeward-*-{version}.xpi")),
            *sorted(DIST.glob(f"leeward-{version}-userchrome.zip"))]


def sha256sums(files: list[Path], out: Path) -> None:
    lines = [f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in sorted(files)]
    out.write_text("".join(lines), encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--package", default=str(DIST / "userchrome"), help="built userChrome package")
    ap.add_argument("--out", default=str(DIST), help="output folder")
    ap.add_argument("--version", help="version of the test installer (default: the package's)")
    ap.add_argument("--require", action="store_true", help="fail instead of skipping without the compiler")
    args = ap.parse_args(argv)
    csc = find_csc()
    if csc is None:
        print("exe: skipped (needs the C# compiler of Windows, .NET Framework 4.x)")
        return 1 if args.require else 0
    package, out = Path(args.package), Path(args.out)
    info = json.loads((package / "leeward-build.json").read_text(encoding="utf-8"))
    version = args.version or info["version"]
    if args.version:
        info["version"] = version
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="leeward-exe-") as tmp:
        work = Path(tmp)
        icon = work / "leeward.ico"
        icon.write_bytes(logo.ico())
        manifest = work / "leeward-build.json"
        manifest.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
        folder = package / info["folder"]
        resources = []
        for src, name in [(manifest, "leeward-build.json")] + [(folder / f, f"files/{f}") for f in info["files"]]:
            packed = work / (name.replace("/", "-") + ".gz")
            packed.write_bytes(gzip.compress(src.read_bytes(), mtime=0))
            resources.append((packed, name))
        setup = out / f"Leeward-Setup-{version}.exe"
        compile_exe(csc, setup, assembly_info(version, "Leeward Setup",
                    "Installs and removes Leeward in Thunderbird profiles"), resources, icon, work)
    if out == DIST:
        sha256sums(release_files(info["version"]), DIST / "SHA256SUMS")
    print(f"exe: {setup.name} ({setup.stat().st_size // 1024} KB) -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
