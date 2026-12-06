"""Resolve Leeward's colour tokens to concrete colours, per colour scheme.

Understands what the token files use: hex colours, rgb()/rgba(), transparent,
var(), light-dark() and color-mix(in srgb, ...). Used by
tests/unit/test_contrast.py; also handy on its own:

  python -I tools/tokens.py --lw-fg-tertiary --lw-bg-app
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
TOKEN_FILES = ["tokens/primitives.css", "tokens/semantic.css", "tokens/components.css"]

Colour = tuple[float, float, float, float]  # sRGB 0..1 plus alpha


def load(variants: list[str] | None = None, src: Path = SRC) -> dict[str, str]:
    """Token name -> raw value; variants override like they do in the bundle."""
    tokens: dict[str, str] = {}
    for rel in TOKEN_FILES + list(variants or []):
        css = re.sub(r"/\*.*?\*/", "", (src / rel).read_text(encoding="utf-8"), flags=re.S)
        for name, value in re.findall(r"(--lw-[\w-]+)\s*:\s*([^;]+);", css):
            tokens[name] = " ".join(value.split())
    return tokens


def split_args(text: str) -> list[str]:
    """Split a function's arguments at top-level commas."""
    args, depth, buf = [], 0, ""
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            args.append(buf.strip())
            buf = ""
        else:
            buf += ch
    args.append(buf.strip())
    return args


def call(value: str) -> tuple[str, list[str]] | None:
    m = re.fullmatch(r"([\w-]+)\((.*)\)", value.strip())
    return (m.group(1), split_args(m.group(2))) if m else None


def resolve(value: str, tokens: dict[str, str], scheme: str) -> Colour:
    value = value.strip()
    if value == "transparent":
        return (0.0, 0.0, 0.0, 0.0)
    if re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        return tuple(int(value[i:i + 2], 16) / 255 for i in (1, 3, 5)) + (1.0,)
    fn = call(value)
    if not fn:
        raise ValueError(f"cannot resolve {value!r}")
    name, args = fn
    if name == "var":
        if args[0] not in tokens:
            raise KeyError(args[0])
        return resolve(tokens[args[0]], tokens, scheme)
    if name == "light-dark":
        return resolve(args[0] if scheme == "light" else args[1], tokens, scheme)
    if name in ("rgb", "rgba"):
        nums = [float(x) for x in args]
        return (nums[0] / 255, nums[1] / 255, nums[2] / 255, nums[3] if len(nums) > 3 else 1.0)
    if name == "color-mix":
        space, first, second = args
        if space != "in srgb":
            raise ValueError(f"unsupported colour space {space!r}")
        (c1, p1), (c2, p2) = mix_part(first), mix_part(second)
        if p1 is None and p2 is None:
            p1 = p2 = 0.5
        elif p1 is None:
            p1 = 1 - p2
        elif p2 is None:
            p2 = 1 - p1
        a, b = resolve(c1, tokens, scheme), resolve(c2, tokens, scheme)
        alpha = a[3] * p1 + b[3] * p2
        rgb = tuple((a[i] * a[3] * p1 + b[i] * b[3] * p2) / alpha if alpha else 0.0 for i in range(3))
        return rgb + (alpha,)
    raise ValueError(f"unsupported function {name!r}")


def mix_part(part: str) -> tuple[str, float | None]:
    m = re.fullmatch(r"(.*?)\s+([\d.]+)%", part)
    return (m.group(1), float(m.group(2)) / 100) if m else (part, None)


def over(top: Colour, bottom: Colour) -> Colour:
    """Composite a (possibly translucent) colour over an opaque one."""
    a = top[3]
    return tuple(top[i] * a + bottom[i] * (1 - a) for i in range(3)) + (1.0,)


def luminance(c: Colour) -> float:
    def channel(v: float) -> float:
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(v) for v in c[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(fg: Colour, bg: Colour) -> float:
    """WCAG 2 contrast ratio; a translucent foreground is composited first."""
    fg = over(fg, bg) if fg[3] < 1 else fg
    hi, lo = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def hex_of(c: Colour) -> str:
    return "#" + "".join(f"{round(v * 255):02x}" for v in c[:3])


def main() -> int:
    tokens = load()
    for name in sys.argv[1:]:
        print(name, *(f"{s}={hex_of(resolve(tokens[name], tokens, s))}" for s in ("light", "dark")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
