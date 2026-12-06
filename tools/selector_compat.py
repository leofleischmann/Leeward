"""Static compatibility check: which building blocks of a stylesheet exist in a
Thunderbird version's sources?

A building block is an ID, class, attribute (and value), hyphenated element
name, or a Thunderbird CSS variable the stylesheet sets or reads (own --lw-*
tokens are skipped). A variable counts as present only if Thunderbird reads it
with var(), otherwise overriding it has no effect.

Library use: tests/static/test_static.py. CLI:
  python -I tools/selector_compat.py --css dist/release/userchrome/chrome/leeward.css --sources .cache/sources/161
  python -I tools/selector_compat.py --churn .cache/sources/153 .cache/sources/161
"""
from __future__ import annotations

import argparse
import os
import posixpath
import re
import sys
from collections import OrderedDict
from pathlib import Path

GENERIC = {
    "container", "name", "icon", "selected", "date", "sender", "subject", "spacer", "button",
    "children", "current", "unread", "body", "html", "label", "hidden", "header", "row",
}
INCLUDE = re.compile(r"^#include\s+(\S+)", re.M)
SECTION = re.compile(r"/\* ===== (src/[^ ]+) ===== \*/")


def strip_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def tokens_from_css(css: str, origin: str = "") -> "OrderedDict[tuple[str, str], set[str]]":
    """Map (kind, value) -> set of source files (from bundle section banners)."""
    tokens: OrderedDict[tuple[str, str], set[str]] = OrderedDict()
    sections = SECTION.split(css)
    # split() yields [before, name1, text1, name2, text2, ...]
    chunks = [(origin, sections[0])] + list(zip(sections[1::2], sections[2::2]))
    for name, text in chunks:
        body = strip_comments(text)
        # Selectors: text before "{" that is not an at-rule prelude.
        for prelude in re.findall(r"([^{};]+)\{", body):
            prelude = prelude.strip()
            if prelude.startswith("@"):
                continue
            prelude_wo_strings = re.sub(r'"[^"]*"', '""', prelude)
            for i in re.findall(r"#([A-Za-z][\w-]*)", prelude_wo_strings):
                tokens.setdefault(("id", i), set()).add(name)
            for c in re.findall(r"\.([A-Za-z][\w-]*)", prelude_wo_strings):
                tokens.setdefault(("class", c), set()).add(name)
            for a, v in re.findall(r'\[([\w-]+)(?:[~|^$*]?="?([^\]"]*)"?)?\]', prelude):
                tokens.setdefault(("attr", f"{a}={v}" if v else a), set()).add(name)
            for e in re.findall(r"(?:^|[\s>+~,(])([a-z]+-[a-z-]+)(?=[\s.#\[:>+~,)]|$)", prelude_wo_strings):
                tokens.setdefault(("element", e), set()).add(name)
        for var in re.findall(r"(--(?!lw-)[\w-]+)\s*:", body):
            tokens.setdefault(("var-set", var), set()).add(name)
        for var in re.findall(r"var\((--(?!lw-)[\w-]+)", body):
            tokens.setdefault(("var-use", var), set()).add(name)
    return tokens


def expand(base: Path, path: str, seen: set | None = None) -> str:
    seen = seen if seen is not None else set()
    if path in seen:
        return ""
    seen.add(path)
    full = base / path
    if not full.exists():
        return ""
    text = full.read_text(encoding="utf-8", errors="replace")

    def repl(m: re.Match) -> str:
        inc = posixpath.normpath(posixpath.join(posixpath.dirname(path), m.group(1)))
        return expand(base, inc, seen)

    return INCLUDE.sub(repl, text)


def load_corpus(base: Path) -> str:
    parts = []
    for dirpath, _, files in os.walk(base):
        for name in files:
            parts.append(Path(dirpath, name).read_text(encoding="utf-8", errors="replace"))
    return "\n".join(parts)


def present(kind: str, value: str, corpus: str) -> bool:
    if kind in ("var-set", "var-use"):
        return re.search(r"var\(\s*" + re.escape(value) + r"\b", corpus) is not None
    if kind == "attr":
        name, _, val = value.partition("=")
        if val:
            return val in corpus and name in corpus
        return name in corpus
    return re.search(r"(?<![\w-])" + re.escape(value) + r"(?![\w-])", corpus) is not None


def ids_classes(text: str) -> tuple[set[str], set[str]]:
    ids = set(re.findall(r'\bid="([^"]+)"', text))
    classes: set[str] = set()
    for c in re.findall(r'\bclass="([^"]+)"', text):
        classes |= set(c.split())
    return ids, classes


def churn(a: Path, b: Path) -> list[str]:
    docs = [
        "mail/base/content/about3Pane.xhtml",
        "mail/base/content/aboutMessage.xhtml",
        "mail/base/content/messenger.xhtml",
        "mail/components/compose/content/messengercompose.xhtml",
        "mail/components/addrbook/content/aboutAddressBook.xhtml",
    ]
    lines = ["| Document | IDs | removed | added | Classes | removed | added |", "|---|---|---|---|---|---|---|"]
    for doc in docs:
        ai, ac = ids_classes(expand(a, doc))
        bi, bc = ids_classes(expand(b, doc))
        lines.append(f"| {doc.split('/')[-1]} | {len(ai)} -> {len(bi)} | {len(ai - bi)} | {len(bi - ai)} | "
                     f"{len(ac)} -> {len(bc)} | {len(ac - bc)} | {len(bc - ac)} |")
    return lines


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--css")
    ap.add_argument("--sources", action="append", default=[])
    ap.add_argument("--churn", nargs=2)
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if args.churn:
        print("\n".join(churn(Path(args.churn[0]), Path(args.churn[1]))))
        return 0
    css = Path(args.css).read_text(encoding="utf-8")
    toks = tokens_from_css(css)
    corpora = {Path(s).name: load_corpus(Path(s)) for s in args.sources}
    print("| kind | token | " + " | ".join(corpora) + " | files |")
    print("|---|---|" + "---|" * len(corpora) + "---|")
    for (kind, value), files in toks.items():
        marks = ["yes" if present(kind, value, c) else "**no**" for c in corpora.values()]
        generic = " (generic)" if value in GENERIC else ""
        print(f"| {kind} | `{value}`{generic} | " + " | ".join(marks) + f" | {', '.join(sorted(files))} |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
