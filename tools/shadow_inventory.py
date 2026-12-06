"""Inventory of the shadow-DOM widgets in an unpacked Thunderbird omni.ja.

Research tool: which custom
elements attach a shadow root, in which mode, with how many ::part names and
which variables their shadow stylesheets read - i.e. what an author sheet
(theme build) can still reach.

Usage: python -I tools/shadow_inventory.py <unpacked-omni-folder>
Prints a Markdown table.
"""
import os
import re
import sys

ROOTS = ["chrome/messenger", "chrome/calendar", "moz-src"]
DOCS = {
    "messenger": "chrome/messenger/content/messenger/messenger.xhtml",
    "3pane": "chrome/messenger/content/messenger/about3Pane.xhtml",
    "message": "chrome/messenger/content/messenger/aboutMessage.xhtml",
    "compose": "chrome/messenger/content/messenger/messengercompose/messengercompose.xhtml",
    "addressbook": "chrome/messenger/content/messenger/addressbook/aboutAddressBook.xhtml",
}
DEFINE = re.compile(r'customElements\.define\(\s*"([a-z0-9-]+)"\s*,\s*(\w+)')
SHADOW = re.compile(r'attachShadow\(\{\s*mode:\s*"(\w+)"')
CSSREF = re.compile(r'"(chrome://[^"]+\.css)"')
PART = re.compile(r'\bpart="([^"]+)"')


def read(path: str) -> str:
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def chrome_to_path(base: str, url: str) -> str | None:
    # chrome://messenger/skin/X -> classic/skin/classic/messenger/X
    m = re.match(r"chrome://(\w+)/(skin|content)/(.+)", url)
    if not m:
        return None
    pkg, kind, rest = m.groups()
    cands = []
    if kind == "skin":
        cands.append(os.path.join(base, "chrome/classic/skin/classic", pkg, rest))
        cands.append(os.path.join(base, "chrome", pkg, "skin/classic", pkg, rest))
    else:
        cands.append(os.path.join(base, "chrome", pkg, "content", pkg, rest))
        cands.append(os.path.join(base, "chrome", pkg, "content", rest))
    for c in cands:
        if os.path.exists(c):
            return c
    return None


def main(base: str) -> None:
    docs = {k: read(os.path.join(base, v)) for k, v in DOCS.items() if os.path.exists(os.path.join(base, v))}
    rows = []
    for root in ROOTS:
        for dirpath, _, files in os.walk(os.path.join(base, root)):
            for name in files:
                if not name.endswith((".js", ".mjs")):
                    continue
                path = os.path.join(dirpath, name)
                src = read(path)
                if "attachShadow" not in src:
                    continue
                modes = sorted(set(SHADOW.findall(src))) or ["?"]
                elements = [e for e, _ in DEFINE.findall(src)]
                css_vars = set()
                parts = set(PART.findall(src))
                for url in CSSREF.findall(src):
                    p = chrome_to_path(base, url)
                    if p:
                        css = read(p)
                        css_vars |= set(re.findall(r"var\((--[\w-]+)", css))
                used = []
                for key, text in docs.items():
                    if any(f"<{e}" in text or f'is="{e}"' in text for e in elements):
                        used.append(key)
                rows.append((", ".join(elements) or "(base class)", os.path.relpath(path, base).replace("\\", "/"),
                             "/".join(modes), len(parts), len(css_vars), ", ".join(used) or "–"))
    print("| Element | File | Mode | part attributes | Variables in shadow CSS | In main documents |")
    print("|---|---|---|---|---|---|")
    for r in sorted(rows, key=lambda r: r[1]):
        print("| `{}` | `{}` | {} | {} | {} | {} |".format(*r))
    print(f"\n{len(rows)} files with attachShadow")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    main(sys.argv[1])
