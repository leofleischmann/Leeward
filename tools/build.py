"""Build Leeward for every channel in targets.json.

Usage: python -I tools/build.py [--channel NAME] [--feature NAME] [--no-feature NAME]
                                [--no-version-gate] [--gate-version V ...] [--no-exe]

Output (dist/, not versioned):
  dist/<channel>/userchrome/chrome/leeward.css   one channel's bundle, version-gated, options
                                                    as prefs (checked by tests/static)
  dist/<channel>/theme/                             static theme with theme_experiment
  dist/leeward-<channel>-<version>.xpi            the theme, ready to install
  dist/userchrome/                                  the userChrome package for every channel:
    chrome/leeward/leeward.css                each channel's bundle, each behind its gate
    chrome/leeward/leeward-content.css        the same, limited to content views
    chrome/userChrome.css, chrome/userContent.css   the @import lines (manual install)
    leeward-build.json                           what the installers install (tools/installer/Core.cs)
    install.sh and the plain-text files it reads    Linux and macOS
  dist/leeward-<version>-userchrome.zip
  dist/Leeward-Setup-<version>.exe               Windows installer (tools/build_exe.py; skipped
                                                    where the C# compiler is missing)
  dist/SHA256SUMS                                   checksums of the release files

Options (targets.json "features"): the userChrome bundle contains every
feature, each switched by a pref (`-moz-pref()` works in user sheets only); the
theme bundle contains the features that are on by default, without
conditions. --feature/--no-feature change the defaults.

The bundle may not use @-moz-document (user and agent sheets only) or @import;
tools/csslint.py enforces this and the token rules.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import csslint  # noqa: E402
import logo  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
DIST = ROOT / "dist"
PREF_PREFIX = "leeward."
TOKENS_ANCHOR = "@tokens"
# Install contract (CONTRIBUTING.md, tools/installer/Core.cs): Leeward's files live in this folder
# of the profile, and these lines load them. Changing a line is allowed (the
# install record knows the old one), the folder name is not.
INSTALL_FOLDER = "chrome/leeward"
IMPORT_LINES = {
    "chrome/userChrome.css":
        '@import url("leeward/leeward.css"); /* Leeward: keep first, own rules below; remove with its uninstaller */',
    "chrome/userContent.css":
        '@import url("leeward/leeward-content.css"); /* Leeward: keep first; remove with its uninstaller */',
}

# Colours for the static theme. They only decide which colour scheme
# Thunderbird resolves (light or dark) and give a sane fallback; the real
# design comes from the experiment stylesheet.
# tab_background_text must be dark in the light theme: a bright value sets
# lwtheme-brighttext, and Gecko then forces `color-scheme: dark` on <body>
# (toolkit global-shared.css), which flips every light-dark() token to dark.
THEME_LIGHT = {
    "frame": "#f0f0f0",
    "frame_inactive": "#f0f0f0",
    "tab_background_text": "#242424",
    "toolbar": "#f0f0f0",
    "toolbar_text": "#242424",
    "toolbar_field": "#ffffff",
    "toolbar_field_text": "#242424",
    "toolbar_field_border": "#d1d1d1",
    "popup": "#ffffff",
    "popup_text": "#242424",
    "popup_border": "#ebebeb",
    "popup_highlight": "#f5f5f5",
    "popup_highlight_text": "#242424",
    "tab_line": "#0f6cbd",
    "icons": "#424242",
}
THEME_DARK = {
    "frame": "#141414",
    "frame_inactive": "#141414",
    "tab_background_text": "#ffffff",
    "toolbar": "#1f1f1f",
    "toolbar_text": "#ffffff",
    "toolbar_field": "#292929",
    "toolbar_field_text": "#ffffff",
    "toolbar_field_border": "#3d3d3d",
    "popup": "#2e2e2e",
    "popup_text": "#ffffff",
    "popup_border": "#3d3d3d",
    "popup_highlight": "#333333",
    "popup_highlight_text": "#ffffff",
    "tab_line": "#479ef5",
    "icons": "#d6d6d6",
}

ICON_SVG = logo.svg()
ICON_SMALL_SVG = logo.svg(small=True)

MPL_HEADER = [
    " * This Source Code Form is subject to the terms of the Mozilla Public",
    " * License, v. 2.0. If a copy of the MPL was not distributed with this",
    " * file, You can obtain one at https://mozilla.org/MPL/2.0/. */",
]


class BuildError(Exception):
    pass


@dataclass(frozen=True)
class Source:
    path: Path
    feature: str | None = None  # name of the option this file belongs to

    @property
    def rel(self) -> str:
        return "src/" + self.path.relative_to(SRC).as_posix()


def feature_defaults(targets: dict, enabled: set[str], disabled: set[str]) -> dict[str, bool]:
    unknown = (enabled | disabled) - set(targets["features"])
    if unknown:
        raise BuildError(f"unknown feature(s): {', '.join(sorted(unknown))}")
    return {name: (feat.get("default", False) or name in enabled) and name not in disabled
            for name, feat in targets["features"].items()}


def pref_name(feature: str) -> str:
    return PREF_PREFIX + feature


def collect(targets: dict, channel: str, defaults: dict[str, bool], all_features: bool) -> list[Source]:
    """Ordered sources: layers, channel bridge, features anchored at "@tokens"
    (token variants), then each adapter, its channel override and its
    features. all_features=True includes features that are off by default
    (the userChrome bundle switches them with prefs)."""
    after: dict[str, list[Source]] = {}
    for name, feat in targets["features"].items():
        if all_features or defaults[name]:
            after.setdefault(feat["after"], []).extend(Source(SRC / f, name) for f in feat["files"])
    unknown = set(after) - set(targets["adapters"]) - {TOKENS_ANCHOR}
    if unknown:
        raise BuildError(f"feature anchored at unknown adapter(s): {', '.join(sorted(unknown))}")
    files = [Source(SRC / layer) for layer in targets["layers"]]
    bridge = SRC / "bridge" / f"{channel}.css"
    if bridge.exists():
        files.append(Source(bridge))
    files += after.get(TOKENS_ANCHOR, [])
    for adapter in targets["adapters"]:
        shared = SRC / "adapters" / "shared" / f"{adapter}.css"
        if not shared.exists():
            raise BuildError(f"missing adapter {shared.relative_to(ROOT)}")
        files.append(Source(shared))
        override = SRC / "adapters" / channel / f"{adapter}.css"
        if override.exists():
            files.append(Source(override))
        files += after.get(adapter, [])
    for f in files:
        if not f.path.exists():
            raise BuildError(f"missing source {f.path.relative_to(ROOT)}")
    return files


def majors(cfg: dict) -> list[int]:
    return sorted(int(m) for m in cfg["majors"])


def takes_newer(cfg: dict) -> bool:
    """A channel that also takes every newer Thunderbird version (targets.json
    "newer"), unless its gate is given explicitly (--gate-version)."""
    return bool(cfg.get("newer")) and "gate_versions" not in cfg


def version_range(cfg: dict) -> tuple[str, str | None]:
    """strict_min_version / strict_max_version for the theme manifest; a
    channel that takes newer versions has no maximum."""
    ms = majors(cfg)
    return f"{ms[0]}.0", None if takes_newer(cfg) else f"{ms[-1]}.*"


def gate_versions(cfg: dict) -> list[str]:
    """All version strings of the channel's majors that the gate accepts.

    `-moz-pref()` only compares strings for equality, so the gate lists the
    versions Thunderbird uses for releases and their updates: "161.0",
    "161.0.1" ... and for ESR "153.8.1" etc. Services.appinfo.version (and so
    extensions.lastAppVersion) never carries the "esr" suffix.
    """
    if "gate_versions" in cfg:
        return list(cfg["gate_versions"])
    versions = set()
    for major in majors(cfg):
        versions.add(f"{major}.0")
        for minor in range(0, 21):
            versions.add(f"{major}.{minor}")
            for patch in range(0, 10):
                versions.add(f"{major}.{minor}.{patch}")
    return sorted(versions, key=lambda v: [int(x) for x in v.split(".")])


def option_condition(feature: str, default_on: bool) -> str:
    """Media condition that switches a feature with its pref. A missing pref
    means "default"; `-moz-pref(name, false)` is only true for a bool pref
    set to false (verified in tests/runtime)."""
    name = json.dumps(pref_name(feature))
    return f"not -moz-pref({name}, false)" if default_on else f"-moz-pref({name})"


def bundle(targets: dict, channel: str, files: list[Source], stamp: str,
           defaults: dict[str, bool], with_prefs: bool) -> str:
    cfg = targets["channels"][channel]
    lo, hi = version_range(cfg)
    head = [
        f"/* Leeward {targets['version']} for {cfg['label']} ({lo} - {hi})" if hi else
        f"/* Leeward {targets['version']} for {cfg['label']} ({lo} and newer)",
        f" * Built {stamp} from:",
        *[f" *   {f.rel}" + (f" (option {pref_name(f.feature)})" if f.feature and with_prefs else "") for f in files],
        " * Generated file - edit the sources in src/ instead.",
        *MPL_HEADER,
        "",
    ]
    parts = ["\n".join(head)]
    for f in files:
        text = f.path.read_text(encoding="utf-8").strip()
        banner = f"/* ===== {f.rel} ===== */\n"
        if f.feature and with_prefs:
            on = defaults[f.feature]
            note = f"/* Option {pref_name(f.feature)}: {'on' if on else 'off'} unless the pref says otherwise. */\n"
            text = f"{note}@media {option_condition(f.feature, on)} {{\n{text}\n}}"
        parts.append(banner + text + "\n")
    return "\n".join(parts)


def gate_condition(channels: dict[str, dict], name: str) -> str | None:
    """The media condition under which a channel's block applies.

    A channel applies in the versions it lists (gate_versions). The channel
    that takes newer versions applies in every version that no other channel
    lists, so also in Thunderbird versions that do not exist yet; None when
    there is no other channel. channels: every channel of targets.json, not
    only the ones being built."""
    def pref(v: str) -> str:
        return f'-moz-pref("extensions.lastAppVersion", "{v}")'

    if not takes_newer(channels[name]):
        return ",\n  ".join(pref(v) for v in gate_versions(channels[name]))
    others = [v for n, c in channels.items() if n != name for v in gate_versions(c)]
    return "not (" + "\n  or ".join(pref(v) for v in others) + ")" if others else None


def gate(css: str, name: str, condition: str | None, newer: bool) -> str:
    """Wrap a channel's stylesheet in its version gate (gate_condition). Works
    in user sheets (userChrome.css, userContent.css). The block sets
    --lw-gate-<channel>, so tests/runtime sees which block applies
    (moz_pref_probe)."""
    note = ("in every Thunderbird version that no other block lists, newer ones included" if newer
            else "only in the Thunderbird versions listed here")
    body = f":root {{ --lw-gate-{name}: on; }}\n{css}"
    head = f"/* Version gate: this block applies {note}. */\n"
    return head + (f"@media {condition} {{\n{body}\n}}\n" if condition else f"{body}\n")


def manifest(targets: dict, channel: str) -> dict:
    lo, hi = version_range(targets["channels"][channel])
    gecko = {"id": targets["addon_id"], "strict_min_version": lo}
    if hi:
        gecko["strict_max_version"] = hi
    return {
        "manifest_version": 2,
        "name": targets["name"],
        "version": targets["version"],
        # Shown in the Add-ons Manager in the user's language (_locales/).
        "description": "__MSG_description__",
        "default_locale": "en",
        "browser_specific_settings": {"gecko": gecko},
        "icons": {"32": "icon-small.svg", "64": "icon.svg"},
        "theme_experiment": {"stylesheet": "leeward.css"},
        "theme": {"colors": THEME_LIGHT},
        "dark_theme": {"colors": THEME_DARK},
    }


def js_value(value: object) -> str:
    """A pref value as Thunderbird writes it in prefs.js."""
    return json.dumps(value, ensure_ascii=False)


def install_prefs(targets: dict) -> list[dict]:
    out = []
    for kind in ("required", "recommended"):
        for name, pref in targets[f"{kind}_prefs"].items():
            out.append({"name": name, "kind": kind, "value": pref["value"], "js": js_value(pref["value"]),
                        "why": pref["why"], "why_de": pref.get("why_de", pref["why"])})
    return out


CUSTOM_CSS = "custom.css"
LOOK_PREFS = ["ui.systemUsesDarkTheme", "mail.uidensity"]
# The user's look (tools/installer/Look.cs writes the same header with other values).
CUSTOM_HEADER = ("/* Leeward: your own look, made by the setup (or by you). Updates keep this\n"
                 " * file; removing Leeward removes it.\n"
                 " * leeward-look accent=standard corners=round */\n")
CUSTOM_IMPORT = f'@import url("{CUSTOM_CSS}");'


def brand_ramp() -> list[dict]:
    """The design's brand ramp from the primitives, for the user's own accent."""
    css = (SRC / "tokens" / "primitives.css").read_text(encoding="utf-8")
    return [{"name": n, "value": v} for n, v in re.findall(r"--lw-(brand-\d+):\s*(#[0-9a-fA-F]{6});", css)]


def build_info(targets: dict, channels: dict[str, dict], defaults: dict[str, bool],
               version_gate: bool, stamp: str) -> dict:
    """leeward-build.json: what the installers install (schema 3). The installers take everything version-specific from
    here, so a new Leeward or Thunderbird version needs no installer change. A channel takes the versions it lists
    (gate_versions); the one with "newer" takes every other version from its lowest major on, as its gate does."""
    return {
        "schema": 3,
        "name": targets["name"],
        "version": targets["version"],
        "built": stamp,
        "version_gate": version_gate,
        "channels": [
            {"name": name, "label": cfg["label"], "majors": majors(cfg), "newer": takes_newer(cfg),
             "gate_versions": [] if takes_newer(cfg) else gate_versions(cfg)}
            for name, cfg in channels.items()
        ],
        "folder": INSTALL_FOLDER,
        "files": ["leeward.css", "leeward-content.css", CUSTOM_CSS],
        "user_files": [CUSTOM_CSS],
        # Thunderbird's prefs the user's look sets (tools/installer/Look.cs).
        "look_prefs": LOOK_PREFS,
        "brand": brand_ramp(),
        "imports": [{"file": f, "line": line} for f, line in IMPORT_LINES.items()],
        "prefs": install_prefs(targets),
        "options": [
            {"pref": pref_name(n), "default": defaults[n], "description": f["description"],
             "description_de": f.get("description_de", f["description"])}
            for n, f in targets["features"].items()
        ],
    }


def zip_dir(src: Path, out: Path) -> None:
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(src.rglob("*")):
            if f.is_file():
                zf.write(f, f.relative_to(src).as_posix())


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def channel_config(targets: dict, channel: str, args: argparse.Namespace) -> dict:
    cfg = dict(targets["channels"][channel])
    if args.gate_version:
        cfg["gate_versions"] = args.gate_version
    return cfg


def build_channel(targets: dict, channel: str, args: argparse.Namespace, stamp: str) -> str:
    cfg = channel_config(targets, channel, args)
    defaults = feature_defaults(targets, set(args.feature), set(args.no_feature))
    uc_files = collect(targets, channel, defaults, all_features=True)
    theme_files = collect(targets, channel, defaults, all_features=False)
    uc_css = bundle(targets, channel, uc_files, stamp, defaults, with_prefs=True)
    theme_css = bundle(targets, channel, theme_files, stamp, defaults, with_prefs=False)
    if not args.no_version_gate:
        # The gate of the channel that takes newer versions leaves out the
        # versions of every other channel, also of those not built now.
        channels = {name: channel_config(targets, name, args) for name in targets["channels"]}
        uc_css = gate(uc_css, channel, gate_condition(channels, channel), takes_newer(cfg))

    out = DIST / channel
    if out.exists():
        shutil.rmtree(out)
    write(out / "userchrome" / "chrome" / "leeward.css", uc_css)

    theme = out / "theme"
    write(theme / "leeward.css", theme_css)
    write(theme / "icon.svg", ICON_SVG)
    write(theme / "icon-small.svg", ICON_SMALL_SVG)
    write(theme / "manifest.json", json.dumps(manifest(targets, channel), indent=2) + "\n")
    for locale, key in (("en", "description"), ("de", "description_de")):
        write(theme / "_locales" / locale / "messages.json", json.dumps(
            {"description": {"message": targets[key]}}, indent=2, ensure_ascii=False) + "\n")
    version = targets["version"]
    zip_dir(theme, DIST / f"leeward-{channel}-{version}.xpi")
    print(f"{channel}: {len(uc_files)} source files, {len(uc_css.splitlines())} lines -> dist/{channel}/")
    return uc_css


def check_gates_disjoint(channels: dict[str, dict]) -> None:
    """Every Thunderbird version may switch on at most one channel's block:
    the listed versions do not overlap, and at most one channel takes newer
    versions (it applies where no other channel lists the version)."""
    newer = [name for name, cfg in channels.items() if takes_newer(cfg)]
    if len(newer) > 1:
        raise BuildError(f"only one channel may take newer versions, not {' and '.join(newer)}")
    seen: dict[str, str] = {}
    for name, cfg in channels.items():
        if takes_newer(cfg):
            continue
        for v in gate_versions(cfg):
            if v in seen:
                raise BuildError(f"version {v} is in the gate of both {seen[v]} and {name}")
            seen[v] = name


def write_installer_files(uc: Path, info: dict) -> None:
    """leeward-build.json and the plain-text copies install.sh reads (no
    JSON parser in POSIX sh). tests/install also writes test packages with it."""
    labels = ", ".join(c["label"] for c in info["channels"])
    write(uc / "leeward-build.json", json.dumps(info, indent=2, ensure_ascii=False) + "\n")
    write(uc / "install-files.txt", "".join(f + "\n" for f in info["files"]))
    write(uc / "install-user-files.txt", "".join(f + "\n" for f in info.get("user_files", [])))
    write(uc / "install-look-prefs.txt", "".join(f + "\n" for f in info.get("look_prefs", [])))
    write(uc / "install-imports.tsv", "".join(f"{i['file']}\t{i['line']}\n" for i in info["imports"]))
    write(uc / "install-prefs.tsv", "".join(
        f"{p['kind']}\t{p['name']}\t{p['js']}\t{p['why']}\t{p['why_de']}\n" for p in info["prefs"]))
    write(uc / "gate-versions.txt", "".join(v + "\n" for c in info["channels"] for v in c["gate_versions"]))
    # The lowest major of the channel that takes every newer version (none: empty).
    write(uc / "gate-newer.txt", "".join(f"{min(c['majors'])}\n" for c in info["channels"] if c.get("newer")))
    write(uc / "options.tsv", "".join(
        f"{o['pref']}\t{str(o['default']).lower()}\t{o['description']}\t{o['description_de']}\n"
        for o in info["options"]))
    write(uc / "BUILD", f"{info['name']} {info['version']} ({labels})\n")


def addon_sheet(targets: dict, defaults: dict[str, bool], stamp: str) -> str:
    """Other add-ons' pages (targets.json "addons"): the tokens, the token
    variants and the add-on's adapter, limited to the add-on's URL. Only in
    userContent.css: the add-ons show their pages in content browsers."""
    blocks = []
    for addon in targets.get("addons", {}).values():
        files = [Source(SRC / layer) for layer in targets["layers"] if layer.startswith("tokens/")]
        files += [Source(SRC / f, name) for name, feat in targets["features"].items()
                  if feat["after"] == TOKENS_ANCHOR for f in feat["files"]]
        files += [Source(SRC / f) for f in addon["files"]]
        css = bundle(targets, next(iter(targets["channels"])), files, stamp, defaults, with_prefs=True)
        blocks.append(f"/* {addon['name']} */\n@-moz-document url-prefix(\"{addon['url']}\") {{\n{css}\n}}\n")
    return "".join(blocks)


def build_userchrome(targets: dict, sheets: dict[str, str], channels: dict[str, dict],
                     defaults: dict[str, bool], version_gate: bool, stamp: str) -> Path:
    """The userChrome package for every channel. Each channel's bundle keeps
    its own version gate, so exactly the block for the running Thunderbird
    applies, and switching between ESR and release needs no reinstall."""
    if not version_gate and len(sheets) > 1:
        raise BuildError("--no-version-gate needs --channel: ungated channel blocks would all apply")
    if version_gate:
        check_gates_disjoint(channels)
    labels = ", ".join(cfg["label"] for cfg in channels.values())
    css = "\n".join([
        f"/* Leeward {targets['version']}, userChrome build for {labels}.",
        " * One block per channel; each applies only in its Thunderbird versions.",
        " * Generated file - edit the sources in src/ instead.",
        *MPL_HEADER,
        "",
        *sheets.values(),
    ])
    uc = DIST / "userchrome"
    if uc.exists():
        shutil.rmtree(uc)
    folder = uc / INSTALL_FOLDER
    # custom.css (the user's look) loads first; its token overrides are
    # !important, so they win over the design's own values.
    write(folder / "leeward.css", f"{CUSTOM_IMPORT}\n{css}")
    write(folder / CUSTOM_CSS, CUSTOM_HEADER)
    # Thunderbird loads some views (address book, settings, the summary of
    # several messages) in content browsers. userChrome.css never reaches
    # them, userContent.css does - but it also reaches every e-mail and web
    # page, so the content copy is limited to those views with @-moz-document
    # (allowed in user sheets).
    docs = ", ".join(f'url-prefix("{u}")' for u in targets["content_documents"])
    write(folder / "leeward-content.css",
          f"{CUSTOM_IMPORT}\n"
          "/* Leeward for views Thunderbird loads in content browsers.\n"
          " * Generated from leeward.css - edit src/ instead. */\n"
          f"@-moz-document {docs} {{\n{css}\n}}\n" + addon_sheet(targets, defaults, stamp))
    for sheet, line in IMPORT_LINES.items():
        write(uc / sheet, line + "\n")
    write_installer_files(uc, build_info(targets, channels, defaults, version_gate, stamp))
    shutil.copy2(ROOT / "tools" / "install.sh", uc / "install.sh")
    zip_dir(uc, DIST / f"leeward-{targets['version']}-userchrome.zip")
    print(f"userchrome: {len(sheets)} channel(s) -> dist/userchrome/, "
          f"dist/leeward-{targets['version']}-userchrome.zip")
    return uc


def main() -> int:
    ap = argparse.ArgumentParser(description="Lint and build Leeward into dist/.")
    ap.add_argument("--channel", action="append", help="only this channel (repeatable)")
    ap.add_argument("--feature", action="append", default=[], help="turn a feature on by default")
    ap.add_argument("--no-feature", action="append", default=[], help="turn a feature off by default")
    ap.add_argument("--no-version-gate", action="store_true",
                    help="userChrome build applies in every Thunderbird version (no -moz-pref gate)")
    ap.add_argument("--gate-version", action="append", help="override the gate with exact versions (tests)")
    ap.add_argument("--no-exe", action="store_true", help="do not build the Windows installer")
    args = ap.parse_args()
    targets = json.loads((ROOT / "targets.json").read_text(encoding="utf-8"))

    problems = csslint.lint_sources(csslint.read_sources(SRC))
    if problems:
        print("Lint errors:", *problems, sep="\n  ", file=sys.stderr)
        return 1
    channels = args.channel or list(targets["channels"])
    unknown = [c for c in channels if c not in targets["channels"]]
    if unknown:
        print(f"unknown channel(s): {', '.join(unknown)}", file=sys.stderr)
        return 2
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    # Release files of other versions would end up next to the new ones.
    version = targets["version"]
    for old in [*DIST.glob("leeward-*.xpi"), *DIST.glob("leeward-*-userchrome.zip"),
                *DIST.glob("Leeward-Setup-*.exe")]:
        if f"-{version}." not in old.name and f"-{version}-" not in old.name:
            old.unlink()
    try:
        sheets = {channel: build_channel(targets, channel, args, stamp) for channel in channels}
        defaults = feature_defaults(targets, set(args.feature), set(args.no_feature))
        configs = {c: channel_config(targets, c, args) for c in channels}
        build_userchrome(targets, sheets, configs, defaults, not args.no_version_gate, stamp)
    except BuildError as exc:
        print(f"build error: {exc}", file=sys.stderr)
        return 1
    if args.no_exe:
        return 0
    import build_exe  # noqa: PLC0415 - optional step, Windows only
    return build_exe.main([])


if __name__ == "__main__":
    sys.exit(main())
