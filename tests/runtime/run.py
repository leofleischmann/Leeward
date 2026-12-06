"""Runtime test: start Thunderbird headless with a throw-away profile, apply a
Leeward build, open the main views and the further surfaces of the mail tab,
check the design contract and take screenshots.

Usage:
  python -I tests/runtime/run.py [--channel NAME] [--route userchrome|theme|none]
                                 [--scheme light|dark] [--density 0|1|2] [--grouped]
                                 [--views LIST] [--pref NAME=VALUE ...] [--user-css FILE]
                                 [--expect DOC|SELECTOR|PROPERTY|VALUE ...] [--binary PATH]

Views (default all): mail, then the surfaces summary (several messages
selected), account (account overview), notification (message bars), find
(find bar), quickfilter (quick filter, a chip on), tableview (the message
list as a table), today (today pane), the windows filters (message filters),
activity (activity manager), event (new event), event-summary (an event as on
double-click), folder-properties, msgwindow (a message in its own window),
searchdialog (Search Messages), filtereditor (a new filter rule), keymanager
(OpenPGP keys) and reminders, then compose (with the attachment reminder) and
contacts (its contacts sidebar), addressbook, calendar, settings and
settings-dialog (one of its dialogs), the tabs tasks, chat, addons (add-ons
manager), account-settings, msgtab (a message in a tab), downloads (Saved
Files) and import (the import tool), and last search (global search
results). Surfaces, windows and the tabs after the settings are checked while
shown; windows and those tabs are closed again.

Contract tables live in contract.py; Marionette JS snippets in scripts.py;
openers in harness.py. --binary accepts a path, a cached version/major from
tools/fetch_thunderbird.py (.cache/thunderbird/), or the installed default.
--channel (whose theme and selectors are checked) defaults to the channel
whose version gate takes that Thunderbird, e.g. esr153 for 153.8.0.

Checks (failures make the exit code 1):
- reach: the design reaches every document (the theme cannot reach settings
  and their dialogs, the summary, the search results, the add-ons manager and
  account settings: they lack the lightweightthemes attribute);
- CSS errors from Leeward files in the console;
- invalid selectors in the bundle;
- contract: computed styles of key elements equal the tokens they are bound
  to, resolved in the same document (catches rules that silently stop
  applying, e.g. a reference to an undefined token);
- rows: message list rows are not clipped (Thunderbird computes row heights in
  JavaScript, so CSS must not add vertical space);
- probe (userChrome route): -moz-pref() matches a bool pref and the running
  version, the basis of the version gate and the options; and the gate
  switches on exactly the channel block meant for the running version.
The report and the summary line name the Thunderbird version that ran.
Options (prefs leeward.*) are honoured: --pref leeward.appbar-brand=false
expects a neutral app bar. --user-css appends a user's own rules below the @import
line (customisation), --expect adds a literal check, e.g.
  --expect "messenger|#unifiedToolbarContainer|background-color|rgb(138, 63, 252)".
Exit code 0 = passed, 1 = a check failed, 2 = harness error.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "tools"))

from contract import (  # noqa: E402
    ALL_VIEWS, THEME_UNREACHABLE, contract, surface_contract, window_contract,
)
from harness import (  # noqa: E402
    ATTACHMENT_REMINDER, CLOSE_SETTINGS_DIALOG, CLOSE_TAB, CONTACTS_SIDEBAR, EXTRA_TAB_OPENERS, GROUP_BY_DATE,
    HIDE_QUICK_FILTER, HIDE_TODAY_PANE, OPEN_COMPOSE, SEED_CALENDAR, SETTINGS_DIALOG, SHOW_CARDS, SHOW_INBOX,
    SURFACE_OPENERS, TAB_OPENERS, WINDOW_OPENERS, Thunderbird, app_version, close_window, find_window,
    install_theme, open_window, resolve_tb_binary,
)
from scripts import (  # noqa: E402
    CONTRACT_JS, CONVERSATIONS_SETUP, CONVERSATIONS_VIEW, COVERAGE, CSS_ERRORS, PREF_PROBE, PROBE, REACH, ROW_FIT,
    WINDOW_CONTRACT_JS,
)


def bundle_selectors(css_path: Path) -> list[str]:
    css = re.sub(r"/\*.*?\*/", "", css_path.read_text(encoding="utf-8"), flags=re.S)
    selectors = set()
    for prelude in re.findall(r"([^{};]+)\{", css):
        prelude = prelude.strip()
        if prelude.startswith("@") or prelude == ":root":
            continue
        for sel in re.split(r",(?![^()]*\))", prelude):
            # Pseudo-elements make querySelectorAll throw; state pseudo-classes
            # are valid and simply match nothing unless the state is active.
            sel = re.sub(r"::(before|after|part\([^)]*\))", "", sel.strip())
            if sel and sel != ":root":
                selectors.add(sel)
    return sorted(selectors)


def merge_coverage(total: dict[str, int], counts: dict[str, int]) -> None:
    """Add one view's matches per selector to the run's: the most matches
    any view had; -1 (invalid selector) wins."""
    for sel, n in counts.items():
        old = total.get(sel, 0)
        total[sel] = -1 if -1 in (old, n) else max(old, n)


def parse_pref(spec: str) -> tuple[str, object]:
    name, _, raw = spec.partition("=")
    value: object = {"true": True, "false": False}.get(raw, raw)
    if isinstance(value, str) and re.fullmatch(r"-?\d+", value):
        value = int(value)
    return name, value


def expected_gates(info: dict, version: str) -> list[str]:
    """The channel blocks the version gate should switch on in this version
    (tools/build.py gate_condition): the channel that lists it, else the one
    that takes newer versions."""
    listed = [c["name"] for c in info["channels"] if version in c["gate_versions"]]
    return listed or [c["name"] for c in info["channels"] if c.get("newer")]


def default_channel(package: Path, binary: str) -> str:
    """The channel whose block the version gate switches on in this
    Thunderbird (esr153 for 153.8.0, release for 161.0 or 164.0a1), so its
    theme and selectors are the ones checked; "release" without a build."""
    info_path = package / "leeward-build.json"
    if not info_path.exists():
        return "release"
    gates = expected_gates(json.loads(info_path.read_text(encoding="utf-8")), app_version(binary))
    return gates[0] if gates else "release"


def option_state(package: Path, prefs: dict, route: str) -> dict[str, bool]:
    """Which options are on: build defaults, overridden by prefs (userChrome
    only; the theme bundle has its defaults built in)."""
    info_path = package / "leeward-build.json"
    if not info_path.exists():
        return {}
    info = json.loads(info_path.read_text(encoding="utf-8"))
    state = {opt["pref"]: opt["default"] for opt in info["options"]}
    if route == "userchrome":
        state.update({n: v for n, v in prefs.items() if n in state and isinstance(v, bool)})
    return state


def main() -> int:
    ap = argparse.ArgumentParser(description="Headless runtime test of a Leeward build.")
    ap.add_argument("--channel", help="default: the channel whose version gate takes this Thunderbird")
    ap.add_argument("--route", choices=["userchrome", "theme", "none"], default="userchrome")
    ap.add_argument("--scheme", choices=["light", "dark"], default="light")
    ap.add_argument("--density", type=int, choices=[0, 1, 2], default=1)
    ap.add_argument("--binary", default=None,
                    help="Thunderbird path, or a version/major from .cache/thunderbird/ "
                         "(see tools/fetch_thunderbird.py); default: installed Thunderbird")
    ap.add_argument("--out", default=str(HERE / "out"))
    ap.add_argument("--views", default=ALL_VIEWS, help="comma-separated, see the head of this file")
    ap.add_argument("--grouped", action="store_true", help="message list grouped by date (Today, Yesterday, ...)")
    ap.add_argument("--pref", action="append", default=[], help="extra pref NAME=VALUE, e.g. leeward.appbar-brand=false")
    ap.add_argument("--user-css", help="append this file to userChrome.css (a user's own overrides)")
    ap.add_argument("--custom-css", help="install this file as chrome/leeward/custom.css (the user's look)")
    ap.add_argument("--conversations", help="the .xpi of the add-on Conversations: check Leeward's adapter for it")
    ap.add_argument("--expect", action="append", default=[], help="extra check DOC|SELECTOR|PROPERTY|VALUE")
    args = ap.parse_args()
    args.binary = resolve_tb_binary(args.binary)

    # The userChrome route installs what ships: the package for every channel,
    # in which the version gate picks this Thunderbird's block.
    package = ROOT / "dist" / "userchrome"
    args.channel = args.channel or default_channel(package, args.binary)
    dist = ROOT / "dist" / args.channel
    if args.route != "none" and not dist.exists():
        print(f"missing build {dist}; run tools/build.py first", file=sys.stderr)
        return 2
    extra = dict(parse_pref(p) for p in args.pref)
    suffix = ("-grouped" if args.grouped else "") + "".join(
        f"-{n.split('.')[-1]}-{v}" for n, v in extra.items()) + (f"-{Path(args.user_css).stem}" if args.user_css else "") \
        + (f"-{Path(args.custom_css).stem}" if args.custom_css else "") \
        + ("-conversations" if args.conversations else "")
    name = f"{args.channel}-{args.route}-{args.scheme}-d{args.density}{suffix}"
    out = Path(args.out) / name
    out.mkdir(parents=True, exist_ok=True)
    views = args.views.split(",")
    options = option_state(package, extra, args.route)

    if args.conversations:
        # The add-on states an older maximum version than the one under test.
        extra.update({f"extensions.checkCompatibility.{app_version(args.binary)}": False,
                      "extensions.checkCompatibility.nightly": False})
    prefs = {"mail.uidensity": args.density, "leeward.probe": True,
             "ui.systemUsesDarkTheme": 1 if args.scheme == "dark" else 0, **extra}
    tb = Thunderbird(HERE / ".work" / name, args.binary, prefs=prefs,
                     userchrome_dir=package if args.route == "userchrome" else None)
    tb.create_profile()
    if args.route == "userchrome":
        uc = tb.profile / "chrome" / "userChrome.css"
        own = Path(args.user_css).read_text(encoding="utf-8") if args.user_css else ""
        uc.write_text(uc.read_text(encoding="utf-8") + own + PREF_PROBE % app_version(args.binary), encoding="utf-8")
        if args.custom_css:
            shutil.copyfile(args.custom_css, tb.profile / "chrome" / "leeward" / "custom.css")

    report: dict = {"run": name, "thunderbird": None, "options": options, "checks": {}, "failures": []}
    surface_results: list = []
    sels = bundle_selectors(dist / "userchrome" / "chrome" / "leeward.css") if args.route != "none" else []
    coverage: dict[str, int] = {}

    def shown(m, checks: list | None = None, contract_js: str = CONTRACT_JS) -> None:
        """Checks (if any) and selector coverage of what is shown right now."""
        if args.route == "none":
            return
        if checks:
            surface_results.extend(m.js(contract_js, [checks]))
        merge_coverage(coverage, m.js(COVERAGE, [sels]))

    try:
        with tb:
            m = tb.start()
            main_handle = m._value(m.send("WebDriver:GetWindowHandle"))
            report["thunderbird"] = m.js("return Services.appinfo.version")
            if args.conversations:
                m.send("Addon:Install", {"path": str(Path(args.conversations).resolve()), "temporary": True})
                m.js(CONVERSATIONS_SETUP)
            if args.route == "theme":
                report["checks"]["theme_active"] = install_theme(m, args.channel)
            # The calendar, today pane, tasks and the event windows need an
            # enabled calendar (and the sample events and tasks) in the throw-away profile.
            if {"calendar", "today", "tasks", "event", "event-summary", "reminders"} & set(views):
                report["checks"]["calendars"] = m.js(SEED_CALENDAR)
            if "mail" in views:
                report["checks"]["inbox_rows"] = m.js(SHOW_INBOX, timeout_ms=40000)
                if args.grouped:
                    m.js(GROUP_BY_DATE)
                m.screenshot(str(out / "mail.png"))
                report["checks"]["rows"] = m.js(ROW_FIT)
                shown(m)
                surfaces = [v for v in SURFACE_OPENERS if v in views and v != "search"]
                for view in surfaces:
                    report["checks"][f"open_{view}"] = m.js(SURFACE_OPENERS[view], timeout_ms=40000)
                    m.screenshot(str(out / f"{view}.png"))
                    shown(m, surface_contract(view, args.route))
                    if view == "account":
                        m.js(SHOW_INBOX, timeout_ms=40000)
                    if view == "today":
                        m.js(HIDE_TODAY_PANE)
                    if view == "quickfilter":
                        m.js(HIDE_QUICK_FILTER)
                    if view == "tableview":
                        m.js(SHOW_CARDS)
                if args.conversations:
                    report["checks"]["open_conversations"] = m.js(CONVERSATIONS_VIEW, timeout_ms=40000)
                    m.screenshot(str(out / "conversations.png"))
                    shown(m, [
                        ["conversations", ".quickReply.collapsed .replyBox", None, "height", "--lw-button-height",
                         "Conversations: reply button height"],
                        ["conversations", ".quickReply.collapsed .replyBox", None, "border-top-left-radius",
                         "--lw-button-radius", "Conversations: reply button corners"],
                    ])
                if surfaces:
                    m.js("window.gTabmail.currentAbout3Pane.threadTree.selectedIndex = 2;"
                         "await new Promise(r => setTimeout(r, 1500)); return true;")
            for view in WINDOW_OPENERS:
                # Folder properties come from the folder shown in the mail tab.
                if view not in views or (view == "folder-properties" and "mail" not in views):
                    continue
                handle, report["checks"][f"open_{view}"] = open_window(m, view)
                m.screenshot(str(out / f"{view}.png"))
                shown(m, window_contract(view, args.route), WINDOW_CONTRACT_JS)
                close_window(m, handle, main_handle)
            if "compose" in views:
                m.js(OPEN_COMPOSE)
                find_window(m, "msgcompose", wait=30)
                m.js("window.resizeTo(1200, 900); await new Promise(r => setTimeout(r, 2500)); return true;")
                m.screenshot(str(out / "compose.png"))
                report["checks"]["attachment_reminder"] = m.js(ATTACHMENT_REMINDER, timeout_ms=20000)
                m.screenshot(str(out / "compose-reminder.png"))
                if "contacts" in views:
                    report["checks"]["open_contacts"] = m.js(CONTACTS_SIDEBAR, timeout_ms=20000)
                    m.screenshot(str(out / "contacts.png"))
                shown(m)
                m.switch(main_handle)
            for view, script in TAB_OPENERS.items():
                if view in views:
                    m.js(script)
                    m.screenshot(str(out / f"{view}.png"))
                    shown(m)
            if "settings-dialog" in views and "settings" in views:
                report["checks"]["open_settings-dialog"] = m.js(SETTINGS_DIALOG, timeout_ms=30000)
                m.screenshot(str(out / "settings-dialog.png"))
                shown(m, surface_contract("settings-dialog", args.route))
                m.js(CLOSE_SETTINGS_DIALOG)
            for view, script in EXTRA_TAB_OPENERS.items():
                if view in views:
                    report["checks"][f"open_{view}"] = m.js(script, timeout_ms=40000)
                    m.screenshot(str(out / f"{view}.png"))
                    shown(m, surface_contract(view, args.route))
                    m.js(CLOSE_TAB)
            # Last: the search tab would otherwise show in the other screenshots.
            if "search" in views:
                report["checks"]["open_search"] = m.js(SURFACE_OPENERS["search"], timeout_ms=40000)
                m.screenshot(str(out / "search.png"))
                shown(m, surface_contract("search", args.route))
                # Back to the mail tab, so the active space can be checked.
                m.js("window.gTabmail.selectTabByIndex(null, 0); await new Promise(r => setTimeout(r, 1000)); return true;")
            if args.route != "none":
                shown(m)
                report["checks"]["coverage"] = coverage
                report["checks"]["reach"] = m.js(REACH)
                checks = contract(options, args.route, views)
                if options.get("leeward.contrast") and "mail" in views:
                    # The option's darker secondary text, as tools/tokens.py resolves it.
                    sys.path.insert(0, str(ROOT / "tools"))
                    import tokens as tk  # noqa: PLC0415
                    variants = ["variants/appbar-brand.css", "variants/contrast.css"]
                    r, g, b, _ = tk.resolve("var(--lw-fg-secondary)", tk.load(variants), args.scheme)
                    checks.append(["about:message", ".message-header-datetime", None, "color",
                                   f"rgb({round(r * 255)}, {round(g * 255)}, {round(b * 255)})",
                                   "darker secondary text (option contrast)"])
                if args.conversations:
                    # The add-on shows messages in its own view instead.
                    checks = [c for c in checks if c[0] != "about:message"]
                for spec in args.expect:
                    doc, selector, prop, value = spec.split("|")
                    checks.append([doc, selector, None, prop, value, f"expected {prop} of {selector}"])
                report["checks"]["contract"] = m.js(CONTRACT_JS, [checks]) + surface_results
            report["checks"]["css_errors"] = m.js(CSS_ERRORS)
            if args.route == "userchrome":
                info = json.loads((package / "leeward-build.json").read_text(encoding="utf-8"))
                probe = m.js(PROBE, [[c["name"] for c in info["channels"]]])
                probe["expected_gates"] = expected_gates(info, probe["appVersion"])
                report["checks"]["moz_pref_probe"] = probe
    except Exception as exc:  # noqa: BLE001 - report every harness problem
        report["failures"].append(f"harness: {type(exc).__name__}: {exc}")

    evaluate(report, args.route)
    (out / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    summary = {k: v for k, v in report.items() if k in ("run", "thunderbird", "failures")}
    summary["contract"] = f"{sum(c['ok'] for c in report['checks'].get('contract', []))}/" \
                          f"{len(report['checks'].get('contract', []))}"
    print(json.dumps(summary, ensure_ascii=False))
    print(f"report: {out / 'report.json'}")
    if any(f.startswith("harness") for f in report["failures"]):
        return 2
    return 1 if report["failures"] else 0


def evaluate(report: dict, route: str) -> None:
    checks, failures = report["checks"], report["failures"]
    reach = checks.get("reach") or {}
    # The theme cannot reach documents without the lightweightthemes attribute
    # (settings, summary, search results) - documented limit.
    expected_missing = THEME_UNREACHABLE if route == "theme" else set()
    missing = [doc for doc, ok in reach.items() if ok is False and doc not in expected_missing]
    if missing:
        failures.append("design missing in: " + ", ".join(missing))
    # A surface that did not open would let its contract pass on hidden
    # elements; the openers return a falsy value then.
    for key, value in checks.items():
        if (key.startswith("open_") or key == "attachment_reminder") and not value:
            failures.append(f"surface did not open: {key.removeprefix('open_')} ({value!r})")
    errors = checks.get("css_errors") or []
    if errors:
        failures.append(f"{len(errors)} CSS errors in Leeward files")
    coverage = checks.get("coverage") or {}
    checks["invalid_selectors"] = [s for s, n in coverage.items() if n == -1]
    checks["unmatched_selectors"] = [s for s, n in coverage.items() if n == 0]
    if checks["invalid_selectors"]:
        failures.append("invalid selectors: " + ", ".join(checks["invalid_selectors"]))
    for c in checks.get("contract") or []:
        if not c["ok"]:
            failures.append(f"contract: {c['what']}: got {c['actual']!r}, expected {c.get('expected')}")
    # The version gate and the options rely on -moz-pref() in userChrome.css;
    # this names the cause directly instead of a missing design everywhere.
    probe = checks.get("moz_pref_probe")
    if probe is not None and (probe.get("bool") != "yes" or probe.get("version") != "yes"):
        failures.append(f"-moz-pref() probe: {probe}")
    elif probe is not None and "expected_gates" in probe and probe.get("gates") != probe["expected_gates"]:
        failures.append(f"version gate: blocks {probe.get('gates')} apply in Thunderbird {probe.get('appVersion')}, "
                        f"expected {probe['expected_gates']}")
    rows = checks.get("rows") or {}
    if rows.get("clipped"):
        failures.append("clipped rows: " + "; ".join(rows["clipped"][:5]))


if __name__ == "__main__":
    sys.exit(main())
