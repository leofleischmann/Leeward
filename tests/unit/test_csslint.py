"""Tests for tools/csslint.py: each rule fires, and src/ is clean."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import csslint  # noqa: E402

PRIMITIVES = ":root { --lw-blue: #0f6cbd; --lw-space-8: 8px; }"
SEMANTIC = ":root { --lw-fg-brand: var(--lw-blue); }"


def lint(adapter: str, extra: dict[str, str] | None = None) -> list[str]:
    sources = {"tokens/primitives.css": PRIMITIVES, "tokens/semantic.css": SEMANTIC,
               "adapters/shared/x.css": adapter}
    sources.update(extra or {})
    return csslint.lint_sources(sources)


class LintTest(unittest.TestCase):
    def test_clean_adapter_passes(self) -> None:
        self.assertEqual(lint("#a { color: var(--lw-fg-brand) !important; margin: var(--lw-space-8) !important; }"), [])

    def test_missing_important(self) -> None:
        self.assertTrue(any("missing !important" in p for p in lint("#a { color: var(--lw-fg-brand); }")))

    def test_undefined_token(self) -> None:
        # The bug class that once left four broken references in a release.
        problems = lint("#a { color: var(--lw-fg-brand) !important; border-color: var(--lw-row-divider) !important; }")
        self.assertIn("src/adapters/shared/x.css: --lw-row-divider is used but never defined", problems)

    def test_unused_semantic_token(self) -> None:
        problems = lint("#a { margin: var(--lw-space-8) !important; }")
        self.assertIn("src/tokens/semantic.css: --lw-fg-brand is defined but never used", problems)

    def test_unused_primitive_is_allowed(self) -> None:
        problems = lint("#a { color: var(--lw-fg-brand) !important; }")
        self.assertFalse(any("--lw-space-8" in p for p in problems))

    def test_colour_primitive_in_adapter(self) -> None:
        problems = lint("#a { color: var(--lw-fg-brand) !important; background: var(--lw-blue) !important; }")
        self.assertTrue(any("colour primitive --lw-blue" in p for p in problems))

    def test_colour_literal_in_adapter(self) -> None:
        for value in ("#fff", "rgba(0, 0, 0, 0.1)", "oklch(50% 0.1 200)"):
            with self.subTest(value=value):
                problems = lint(f"#a {{ color: var(--lw-fg-brand) !important; background: {value} !important; }}")
                self.assertTrue(any("colour literal" in p for p in problems))

    def test_data_uri_is_not_a_colour_literal(self) -> None:
        css = ("#a { color: var(--lw-fg-brand) !important; "
               "mask: url(\"data:image/svg+xml,%3Csvg fill='%23fff'/%3E\") !important; }")
        self.assertFalse(any("colour literal" in p for p in lint(css)))

    def test_literal_font_size(self) -> None:
        problems = lint("#a { color: var(--lw-fg-brand) !important; font-size: 0.9rem !important; }")
        self.assertTrue(any("font size not from a token" in p for p in problems))

    def test_important_in_tokens(self) -> None:
        problems = lint("#a { color: var(--lw-fg-brand) !important; }",
                        {"variants/v.css": ":root { --lw-fg-brand: var(--lw-blue) !important; }"})
        self.assertTrue(any("no !important in tokens" in p for p in problems))

    def test_moz_document_and_import(self) -> None:
        problems = lint('@import url("a.css"); @-moz-document url-prefix("about:") { #a { color: var(--lw-fg-brand) !important; } }')
        self.assertTrue(any("@import" in p for p in problems))
        self.assertTrue(any("@-moz-document" in p for p in problems))

    def test_unbalanced_brackets(self) -> None:
        self.assertTrue(any("unbalanced" in p for p in lint("#a { color: var(--lw-fg-brand) !important;")))

    def test_repository_sources_are_clean(self) -> None:
        self.assertEqual(csslint.lint_sources(csslint.read_sources()), [])


if __name__ == "__main__":
    unittest.main()
