"""Lint for Leeward's CSS sources (src/). Runs before every build.

Rules, by folder:

  all        no @-moz-document or @import (the theme build is an author sheet,
             and the bundle must stay one file); balanced brackets.
  tokens/,   no !important, so a user's own userChrome.css can override any
  variants/  token after the @import line.
  bridge/,   every declaration !important (user origin must beat Thunderbird's
  adapters/  author rules); no colour literals and no colour primitives (only
             semantic and component tokens); font sizes only from tokens.
  tokens     every var(--lw-*) is defined somewhere in src/; every semantic and
             component token is used somewhere (primitives may form complete
             ramps and are exempt).

Usage: python -I tools/csslint.py   (also imported by tools/build.py and tests)
Exit code 0 = clean, 1 = problems.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"

COLOUR_LITERAL = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch)\(")
TOKEN_DEF = re.compile(r"(--lw-[\w-]+)\s*:\s*([^;]+);")
TOKEN_USE = re.compile(r"var\(\s*(--lw-[\w-]+)")
UNUSED_EXEMPT = {"tokens/primitives.css"}


def strip_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def strip_strings(css: str) -> str:
    """Blank out quoted strings (data URIs, content values) for pattern checks."""
    return re.sub(r'"[^"]*"|\'[^\']*\'', '""', css)


def declarations(css: str) -> list[tuple[str, str]]:
    """(property, value) of every declaration inside a block. Selectors and
    at-rule preludes are skipped because "{" resets the buffer."""
    out = []
    depth, buf = 0, ""
    for ch in strip_comments(css):
        if ch == "{":
            depth += 1
            buf = ""
        elif ch in ";}":
            decl = buf.strip()
            if depth > 0 and ":" in decl:
                prop, _, value = decl.partition(":")
                out.append((prop.strip(), value.strip()))
            if ch == "}":
                depth -= 1
            buf = ""
        else:
            buf += ch
    return out


def area(rel: str) -> str:
    """tokens, variants, bridge or adapters (first folder below src/)."""
    return rel.split("/", 1)[0]


def lint_file(rel: str, css: str, colour_primitives: set[str]) -> list[str]:
    problems = []
    body = strip_comments(css)
    if "@-moz-document" in body:
        problems.append("@-moz-document is not allowed (author sheets in the theme build ignore it)")
    if re.search(r"@import\b", body):
        problems.append("@import is not allowed inside the bundle")
    for open_c, close_c in (("{", "}"), ("(", ")"), ("[", "]")):
        if body.count(open_c) != body.count(close_c):
            problems.append(f"unbalanced {open_c}{close_c}: {body.count(open_c)} vs {body.count(close_c)}")
    kind = area(rel)
    for prop, value in declarations(css):
        short = f"{prop}: {value}"[:90]
        important = value.endswith("!important")
        if kind in ("tokens", "variants") and important:
            problems.append(f"no !important in tokens (users override them): {short}")
        if kind not in ("bridge", "adapters"):
            continue
        if not important:
            problems.append(f"missing !important: {short}")
        if COLOUR_LITERAL.search(strip_strings(value)):
            problems.append(f"colour literal, use a semantic or component token: {short}")
        for token in TOKEN_USE.findall(value):
            if token in colour_primitives:
                problems.append(f"colour primitive {token}, use a semantic or component token: {short}")
        if prop == "font-size" and not value.startswith("var(--lw-"):
            problems.append(f"font size not from a token: {short}")
    return [f"src/{rel}: {p}" for p in problems]


def lint_tokens(sources: dict[str, str]) -> list[str]:
    """Cross-file checks: undefined and unused tokens."""
    defined: dict[str, str] = {}
    used: set[str] = set()
    for rel, css in sources.items():
        body = strip_comments(css)
        for name, _ in TOKEN_DEF.findall(body):
            defined.setdefault(name, rel)
        used |= set(TOKEN_USE.findall(body))
    problems = []
    for rel, css in sources.items():
        for name in sorted(set(TOKEN_USE.findall(strip_comments(css))) - set(defined)):
            problems.append(f"src/{rel}: {name} is used but never defined")
    for name, rel in sorted(defined.items()):
        if area(rel) == "tokens" and rel not in UNUSED_EXEMPT and name not in used:
            problems.append(f"src/{rel}: {name} is defined but never used")
    return problems


def colour_primitives(primitives_css: str) -> set[str]:
    return {name for name, value in TOKEN_DEF.findall(strip_comments(primitives_css))
            if COLOUR_LITERAL.match(value.strip())}


def lint_sources(sources: dict[str, str]) -> list[str]:
    """All rules for a set of sources, keyed by their path below src/."""
    colours = colour_primitives(sources.get("tokens/primitives.css", ""))
    problems = []
    for rel, css in sorted(sources.items()):
        problems += lint_file(rel, css, colours)
    return problems + lint_tokens(sources)


def read_sources(src: Path = SRC) -> dict[str, str]:
    return {f.relative_to(src).as_posix(): f.read_text(encoding="utf-8") for f in sorted(src.rglob("*.css"))}


def main() -> int:
    problems = lint_sources(read_sources())
    if problems:
        print("Lint errors:", *problems, sep="\n  ", file=sys.stderr)
        return 1
    print("csslint: clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
