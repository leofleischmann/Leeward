"""Debug helper: start the headless test instance, open one view and evaluate
JavaScript in its document. Prints the result as JSON.

Usage: python -I tests/runtime/probe.py --view addressbook --js "return doc.title"
The script runs with `doc` (the view's document) and `win` (its window).
The views are those of run.py (openers in harness.py).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))

from harness import (  # noqa: E402
    CONTACTS_SIDEBAR, EXTRA_TAB_OPENERS, OPEN_COMPOSE, SEED_CALENDAR, SETTINGS_DIALOG, SHOW_INBOX, SURFACE_OPENERS,
    TAB_OPENERS, WINDOW_OPENERS, Thunderbird, find_window, install_theme, open_window, resolve_tb_binary,
)
from run import default_channel, parse_pref  # noqa: E402

VIEWS = ["mail", "compose", "contacts", *TAB_OPENERS, "settings-dialog", *EXTRA_TAB_OPENERS, *SURFACE_OPENERS,
         *WINDOW_OPENERS]

DOC_FOR_VIEW = """
const [view, ownWindow] = arguments;
let doc = document;
if (!ownWindow) {
  const tab = window.gTabmail.currentTabInfo;
  const a3 = window.gTabmail.currentAbout3Pane;
  const compose = Services.wm.getMostRecentWindow("msgcompose")?.document;
  if (view == "mail") doc = a3.document;
  else if (view == "compose") doc = compose;
  else if (view == "contacts") doc = compose.getElementById("contactsBrowser").contentDocument;
  else if (view == "summary") doc = a3.multiMessageBrowser.contentDocument;
  else if (view == "account") doc = a3.accountCentralBrowser.contentDocument;
  else if (view == "notification" || view == "find") doc = a3.messageBrowser.contentDocument;
  else if (view == "search") doc = tab.iframe.contentDocument.querySelector("iframe, browser").contentDocument;
  else if (view == "settings-dialog") doc = tab.browser.contentDocument.querySelector(".dialogFrame").contentDocument;
  else if (view == "today" || view == "tasks" || view == "chat") doc = document;
  else if (tab.browser) doc = tab.browser.contentDocument;
}
const win = doc.defaultView;
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--view", default="mail", choices=VIEWS)
    ap.add_argument("--js", required=True)
    ap.add_argument("--channel", help="theme of this channel (default: the one for this Thunderbird)")
    ap.add_argument("--scheme", choices=["light", "dark"], default="light")
    ap.add_argument("--route", default="userchrome", choices=["userchrome", "theme", "none"])
    ap.add_argument("--pref", action="append", default=[], help="extra pref NAME=VALUE")
    ap.add_argument("--binary", default=None, help="path or cached version/major (tools/fetch_thunderbird.py)")
    args = ap.parse_args()
    args.binary = resolve_tb_binary(args.binary)
    args.channel = args.channel or default_channel(ROOT / "dist" / "userchrome", args.binary)
    prefs = {"ui.systemUsesDarkTheme": 1 if args.scheme == "dark" else 0, **dict(parse_pref(p) for p in args.pref)}
    uc = ROOT / "dist" / "userchrome" if args.route == "userchrome" else None
    tb = Thunderbird(HERE / ".work" / "probe", args.binary, userchrome_dir=uc, prefs=prefs)
    tb.create_profile()
    with tb:
        m = tb.start()
        main_handle = m._value(m.send("WebDriver:GetWindowHandle"))
        if args.route == "theme":
            install_theme(m, args.channel)
        if args.view in ("today", "calendar", "tasks"):
            m.js(SEED_CALENDAR)
        m.js(SHOW_INBOX, timeout_ms=40000)
        if args.view in SURFACE_OPENERS:
            m.js(SURFACE_OPENERS[args.view], timeout_ms=40000)
        elif args.view in ("compose", "contacts"):
            m.js(OPEN_COMPOSE)
            find_window(m, "msgcompose", wait=30)
            m.js("await new Promise(r => setTimeout(r, 4000)); return true;")
            if args.view == "contacts":
                m.js(CONTACTS_SIDEBAR, timeout_ms=20000)
            m.switch(main_handle)
        elif args.view in TAB_OPENERS:
            m.js(TAB_OPENERS[args.view])
        elif args.view == "settings-dialog":
            m.js(TAB_OPENERS["settings"])
            m.js(SETTINGS_DIALOG, timeout_ms=30000)
        elif args.view in EXTRA_TAB_OPENERS:
            m.js(EXTRA_TAB_OPENERS[args.view], timeout_ms=40000)
        elif args.view in WINDOW_OPENERS:
            open_window(m, args.view)
        result = m.js(DOC_FOR_VIEW + "\nawait null;\n" + args.js, [args.view, args.view in WINDOW_OPENERS])
        print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
