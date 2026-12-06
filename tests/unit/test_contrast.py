"""Contrast contract: text and icons stay readable on the surfaces the
adapters put them on, in light and dark, with and without the blue app bar.

WCAG 2.2: 4.5:1 for text (AA), 3:1 for icons, indicators and focus rings
(non-text contrast). Each pair names where it is used; when a token changes,
this test says which use became unreadable.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import tokens as tk  # noqa: E402

TEXT, NON_TEXT = 4.5, 3.0

# (foreground, background, minimum, where). A background may be "top over
# base" for translucent fills such as hover states on the app bar.
PAIRS = [
    ("--lw-fg-primary", "--lw-bg-card", TEXT, "body text on cards"),
    ("--lw-fg-primary", "--lw-bg-app", TEXT, "folder names, tabs on the app background"),
    ("--lw-fg-secondary", "--lw-bg-card", TEXT, "read subjects, reading-pane recipients"),
    ("--lw-nav-section-fg", "--lw-nav-bg", TEXT, "account headings in the folder pane"),
    ("--lw-row-fg", "--lw-row-selected", TEXT, "sender on the selected row"),
    ("--lw-row-fg", "--lw-row-hover", TEXT, "sender on the hovered row"),
    ("--lw-row-fg", "--lw-row-flagged", TEXT, "sender on a flagged row"),
    ("--lw-row-fg-secondary", "--lw-row-selected", TEXT, "read subject on the selected row"),
    ("--lw-row-meta", "--lw-row-bg", TEXT, "date on a row"),
    ("--lw-row-meta", "--lw-row-selected", TEXT, "date on the selected row"),
    ("--lw-row-unread-subject", "--lw-row-bg", TEXT, "unread subject"),
    ("--lw-row-unread-subject", "--lw-row-selected", TEXT, "unread subject on the selected row"),
    ("--lw-row-unread-meta", "--lw-row-selected", TEXT, "unread date on the selected row"),
    ("--lw-list-header-meta", "--lw-pane-bg", TEXT, "message count and group counts"),
    ("--lw-nav-count", "--lw-nav-bg", TEXT, "unread count in the folder pane"),
    ("--lw-nav-count", "--lw-nav-item-selected", TEXT, "unread count on the selected folder"),
    ("--lw-nav-count-muted", "--lw-nav-bg", TEXT, "total count in the folder pane"),
    ("--lw-nav-fg", "--lw-nav-item-selected", TEXT, "selected folder name"),
    ("--lw-nav-fg", "--lw-nav-item-hover", TEXT, "hovered folder name"),
    ("--lw-tab-fg", "--lw-bg-app", TEXT, "inactive tab"),
    ("--lw-tab-fg", "--lw-tab-hover", TEXT, "hovered tab"),
    ("--lw-tab-active-fg", "--lw-tab-active-bg", TEXT, "active tab"),
    ("--lw-button-fg", "--lw-button-bg", TEXT, "secondary button"),
    ("--lw-button-primary-fg", "--lw-button-primary-bg", TEXT, "primary button (Send, New message)"),
    ("--lw-button-primary-fg", "--lw-button-primary-hover", TEXT, "primary button, hover"),
    ("--lw-button-primary-fg", "--lw-button-primary-pressed", TEXT, "primary button, pressed"),
    ("--lw-chip-fg", "--lw-chip-bg", TEXT, "recipient chip"),
    ("--lw-toggle-fg", "--lw-toggle-bg", TEXT, "quick filter and search filter chip"),
    ("--lw-toggle-fg", "--lw-toggle-hover over --lw-toggle-bg", TEXT, "filter chip, hover"),
    ("--lw-toggle-on-fg", "--lw-toggle-on-bg", TEXT, "filter chip, on"),
    ("--lw-toggle-count", "--lw-toggle-bg", TEXT, "count on a search filter chip"),
    ("--lw-search-match-fg", "--lw-search-match-bg", TEXT, "matched words in search results"),
    ("--lw-form-label-fg", "--lw-pane-bg", TEXT, "field labels in the event dialog and summary"),
    ("--lw-menu-fg", "--lw-menu-bg", TEXT, "menu item"),
    ("--lw-menu-fg", "--lw-menu-item-hover", TEXT, "menu item, hover"),
    ("--lw-appbar-fg", "--lw-appbar-bg", TEXT, "app bar title and buttons"),
    ("--lw-appbar-fg", "--lw-appbar-hover over --lw-appbar-bg", TEXT, "app bar button, hover"),
    ("--lw-appbar-field-fg", "--lw-appbar-field-bg", TEXT, "search text"),
    ("--lw-appbar-field-placeholder", "--lw-appbar-field-bg", TEXT, "search placeholder"),
    ("--lw-calendar-today-label-fg", "--lw-calendar-today-label", TEXT, "today in the mini month"),
    ("--lw-calendar-selected-fg", "--lw-calendar-selected", TEXT, "selected day in the mini month"),
    ("--lw-messagebar-fg", "--lw-messagebar-info-bg", TEXT, "text of an info bar"),
    ("--lw-messagebar-fg", "--lw-messagebar-warning-bg", TEXT, "text of a warning bar (junk, remote content)"),
    ("--lw-messagebar-fg", "--lw-messagebar-error-bg", TEXT, "text of an error bar"),
    ("--lw-messagebar-fg", "--lw-messagebar-success-bg", TEXT, "text of a success bar"),
    ("--lw-icon-button-fg", "--lw-pane-bg", NON_TEXT, "message action icons"),
    ("--lw-nav-icon", "--lw-nav-bg", NON_TEXT, "folder icons"),
    ("--lw-nav-icon-selected", "--lw-nav-item-selected", NON_TEXT, "selected folder icon"),
    ("--lw-rail-fg", "--lw-rail-bg", NON_TEXT, "app rail icons"),
    ("--lw-rail-active-fg", "--lw-rail-active-bg", NON_TEXT, "active space icon"),
    ("--lw-avatar-fg", "--lw-avatar-bg", NON_TEXT, "sender initial in the reading pane"),
    ("--lw-row-unread-indicator", "--lw-row-bg", NON_TEXT, "unread pill"),
    ("--lw-nav-indicator", "--lw-nav-item-selected", NON_TEXT, "selected folder pill"),
    ("--lw-input-focus", "--lw-pane-bg", NON_TEXT, "focused field underline"),
    ("--lw-toggle-on-border", "--lw-pane-bg", NON_TEXT, "outline of a filter chip that is on"),
    ("--lw-messagebar-info-icon", "--lw-messagebar-info-bg", NON_TEXT, "info bar icon"),
    ("--lw-messagebar-warning-icon", "--lw-messagebar-warning-bg", NON_TEXT, "warning bar icon"),
    ("--lw-messagebar-error-icon", "--lw-messagebar-error-bg", NON_TEXT, "error bar icon"),
    ("--lw-messagebar-success-icon", "--lw-messagebar-success-bg", NON_TEXT, "success bar icon"),
    ("--lw-stroke-focus", "--lw-bg-card", NON_TEXT, "focus ring"),
]

VARIANT_SETS = {
    "appbar-brand on": ["variants/appbar-brand.css"],
    "appbar-brand off": [],
    "flat": ["variants/appbar-brand.css", "variants/flat.css"],
    "more contrast": ["variants/appbar-brand.css", "variants/contrast.css"],
}

# With the option "contrast", the quieter texts reach WCAG AAA.
AAA = 7.0
QUIET_TEXT = [
    ("--lw-fg-secondary", "--lw-bg-card", "secondary text on cards"),
    ("--lw-fg-tertiary", "--lw-bg-card", "tertiary text on cards"),
    ("--lw-fg-tertiary", "--lw-bg-app", "tertiary text on the app background"),
    ("--lw-row-meta", "--lw-row-bg", "date on a row"),
    ("--lw-row-fg-secondary", "--lw-row-bg", "read subject on a row"),
    ("--lw-list-header-meta", "--lw-pane-bg", "message count"),
    ("--lw-nav-count-muted", "--lw-nav-bg", "total count in the folder pane"),
]


def background(spec: str, tokens: dict[str, str], scheme: str) -> tk.Colour:
    if " over " in spec:
        top, base = spec.split(" over ")
        return tk.over(tk.resolve(f"var({top})", tokens, scheme), tk.resolve(f"var({base})", tokens, scheme))
    return tk.resolve(f"var({spec})", tokens, scheme)


class ContrastTest(unittest.TestCase):
    def test_pairs_meet_wcag(self) -> None:
        failures = []
        for label, variants in VARIANT_SETS.items():
            tokens = tk.load(variants)
            for scheme in ("light", "dark"):
                for fg, bg, minimum, where in PAIRS:
                    bg_colour = background(bg, tokens, scheme)
                    ratio = tk.contrast(tk.resolve(f"var({fg})", tokens, scheme), bg_colour)
                    if ratio < minimum:
                        failures.append(f"{where} ({scheme}, {label}): {fg} on {bg} = {ratio:.2f}, needs {minimum}")
        self.assertEqual(failures, [], "\n" + "\n".join(failures))

    def test_more_contrast_reaches_aaa_for_quiet_text(self) -> None:
        tokens = tk.load(VARIANT_SETS["more contrast"])
        failures = []
        for scheme in ("light", "dark"):
            for fg, bg, where in QUIET_TEXT:
                ratio = tk.contrast(tk.resolve(f"var({fg})", tokens, scheme), background(bg, tokens, scheme))
                if ratio < AAA:
                    failures.append(f"{where} ({scheme}): {fg} on {bg} = {ratio:.2f}, needs {AAA}")
        self.assertEqual(failures, [], "\n" + "\n".join(failures))

    def test_every_pair_names_existing_tokens(self) -> None:
        tokens = tk.load(VARIANT_SETS["appbar-brand on"])
        for fg, bg, _, _ in PAIRS:
            for name in [fg, *bg.split(" over ")]:
                self.assertIn(name, tokens)


class ResolverTest(unittest.TestCase):
    def test_light_dark_var_and_mix(self) -> None:
        tokens = {"--a": "#ffffff", "--b": "#000000", "--c": "light-dark(var(--a), var(--b))",
                  "--m": "color-mix(in srgb, var(--a) 50%, var(--b))"}
        self.assertEqual(tk.hex_of(tk.resolve("var(--c)", tokens, "light")), "#ffffff")
        self.assertEqual(tk.hex_of(tk.resolve("var(--c)", tokens, "dark")), "#000000")
        self.assertEqual(tk.hex_of(tk.resolve("var(--m)", tokens, "light")), "#808080")

    def test_contrast_of_black_on_white_is_21(self) -> None:
        self.assertAlmostEqual(tk.contrast((0, 0, 0, 1), (1, 1, 1, 1)), 21.0, places=3)


if __name__ == "__main__":
    unittest.main()
