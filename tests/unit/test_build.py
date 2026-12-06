"""Tests for tools/build.py: version gate, options, source order, outputs."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import build  # noqa: E402

TARGETS = json.loads((ROOT / "targets.json").read_text(encoding="utf-8"))
STAMP = "2026-01-01 00:00 UTC"


def defaults(**changes: bool) -> dict[str, bool]:
    d = build.feature_defaults(TARGETS, set(), set())
    d.update(changes)
    return d


class VersionTest(unittest.TestCase):
    def test_gate_lists_every_release_string_of_each_major(self) -> None:
        cfg = {"majors": {"161": {}, "162": {}}}
        versions = build.gate_versions(cfg)
        for v in ("161.0", "161.0.1", "161.2.3", "162.0", "162.20.9"):
            self.assertIn(v, versions)
        for v in ("160.0", "163.0", "161.0esr", "161"):
            self.assertNotIn(v, versions)

    def test_esr_versions_have_no_suffix(self) -> None:
        self.assertIn("153.8.1", build.gate_versions({"majors": {"153": {}}}))

    def test_version_range_spans_all_majors(self) -> None:
        self.assertEqual(build.version_range({"majors": {"162": {}, "161": {}}}), ("161.0", "162.*"))

    def test_a_channel_that_takes_newer_versions_has_no_maximum(self) -> None:
        self.assertEqual(build.version_range({"majors": {"161": {}}, "newer": True}), ("161.0", None))

    def test_explicit_gate_versions_win(self) -> None:
        self.assertEqual(build.gate_versions({"majors": {"161": {}}, "gate_versions": ["999.0"]}), ["999.0"])
        self.assertFalse(build.takes_newer({"majors": {"161": {}}, "newer": True, "gate_versions": ["999.0"]}))

    def test_gate_wraps_the_whole_sheet(self) -> None:
        cond = build.gate_condition({"a": {"majors": {"161": {}}, "gate_versions": ["161.0", "161.0.1"]}}, "a")
        out = build.gate(".x { color: red; }", "a", cond, newer=False)
        self.assertTrue(out.splitlines()[1].startswith('@media -moz-pref("extensions.lastAppVersion", "161.0")'))
        self.assertIn(":root { --lw-gate-a: on; }\n.x { color: red; }", out)
        self.assertTrue(out.rstrip().endswith("}"))

    def test_the_newer_channel_applies_where_no_other_channel_does(self) -> None:
        channels = {"esr": {"majors": {"153": {}}}, "rel": {"majors": {"161": {}}, "newer": True}}
        cond = build.gate_condition(channels, "rel")
        self.assertTrue(cond.startswith('not (-moz-pref("extensions.lastAppVersion", "153.0")'), cond[:80])
        self.assertIn('"153.20.9")', cond)
        self.assertNotIn('"161.0")', cond)
        # Alone it needs no gate.
        self.assertIsNone(build.gate_condition({"rel": channels["rel"]}, "rel"))

    def test_the_gates_of_targets_json(self) -> None:
        channels = TARGETS["channels"]
        newer = next(name for name, cfg in channels.items() if cfg.get("newer"))
        listed = [v for name, cfg in channels.items() if name != newer for v in build.gate_versions(cfg)]
        cond = build.gate_condition(channels, newer)
        if not listed:
            self.assertIsNone(cond)
            return
        self.assertTrue(cond.startswith(f'not (-moz-pref("extensions.lastAppVersion", "{listed[0]}")'), cond[:80])
        self.assertEqual(cond.count("-moz-pref("), len(listed))
        for v in listed:
            self.assertIn(f'"{v}")', cond)
        self.assertNotIn(f'"{build.majors(channels[newer])[0]}.0")', cond)


class OptionTest(unittest.TestCase):
    def test_conditions(self) -> None:
        self.assertEqual(build.option_condition("appbar-brand", True), 'not -moz-pref("leeward.appbar-brand", false)')
        self.assertEqual(build.option_condition("compact", False), '-moz-pref("leeward.compact")')

    def test_unknown_feature_is_an_error(self) -> None:
        with self.assertRaises(build.BuildError):
            build.feature_defaults(TARGETS, {"nope"}, set())

    def test_flags_change_defaults(self) -> None:
        self.assertTrue(build.feature_defaults(TARGETS, set(), set())["appbar-brand"])
        self.assertFalse(build.feature_defaults(TARGETS, set(), {"appbar-brand"})["appbar-brand"])


class CollectTest(unittest.TestCase):
    def test_order_layers_variants_adapters(self) -> None:
        files = [f.rel for f in build.collect(TARGETS, "release", defaults(), all_features=True)]
        self.assertEqual(files[:4], ["src/" + layer for layer in TARGETS["layers"]])
        self.assertEqual(files[4], "src/variants/appbar-brand.css")

    def test_theme_leaves_out_disabled_features(self) -> None:
        files = [f.rel for f in build.collect(TARGETS, "release", defaults(**{"appbar-brand": False}),
                                              all_features=False)]
        self.assertNotIn("src/variants/appbar-brand.css", files)

    def test_userchrome_keeps_every_feature(self) -> None:
        files = [f.rel for f in build.collect(TARGETS, "release", defaults(**{"appbar-brand": False}),
                                              all_features=True)]
        self.assertIn("src/variants/appbar-brand.css", files)


class BundleTest(unittest.TestCase):
    def test_pref_bundle_wraps_options(self) -> None:
        d = defaults()
        files = build.collect(TARGETS, "release", d, all_features=True)
        css = build.bundle(TARGETS, "release", files, STAMP, d, with_prefs=True)
        self.assertIn('-moz-pref("leeward.appbar-brand", false)', css)
        self.assertIn("/* ===== src/variants/appbar-brand.css ===== */", css)

    def test_theme_bundle_has_no_pref_conditions(self) -> None:
        d = defaults()
        files = build.collect(TARGETS, "release", d, all_features=False)
        css = build.bundle(TARGETS, "release", files, STAMP, d, with_prefs=False)
        self.assertNotIn("-moz-pref", css)
        self.assertIn("src/variants/appbar-brand.css", css)

    def test_manifest_matches_channel(self) -> None:
        for name, cfg in TARGETS["channels"].items():
            gecko = build.manifest(TARGETS, name)["browser_specific_settings"]["gecko"]
            ms = build.majors(cfg)
            self.assertEqual(gecko["strict_min_version"], f"{ms[0]}.0", name)
            if cfg.get("newer"):
                # This theme stays on in newer Thunderbird versions.
                self.assertNotIn("strict_max_version", gecko, name)
            else:
                self.assertEqual(gecko["strict_max_version"], f"{ms[-1]}.*", name)
        m = build.manifest(TARGETS, "release")
        self.assertEqual(m["theme_experiment"], {"stylesheet": "leeward.css"})
        # Light theme text must be dark, see THEME_LIGHT.
        self.assertEqual(m["theme"]["colors"]["tab_background_text"], "#242424")

    def test_build_info_is_what_the_installers_need(self) -> None:
        channels = TARGETS["channels"]
        info = build.build_info(TARGETS, channels, defaults(), True, STAMP)
        self.assertEqual(info["schema"], 3)
        self.assertEqual({c["name"] for c in info["channels"]}, set(channels))
        for c in info["channels"]:
            cfg = channels[c["name"]]
            self.assertEqual(c["majors"], build.majors(cfg))
            self.assertEqual(c["newer"], bool(cfg.get("newer")))
            # The channel that takes newer versions lists none; the others list theirs.
            self.assertEqual(c["gate_versions"], [] if c["newer"] else build.gate_versions(cfg))
        self.assertTrue(next(c for c in info["channels"] if c["name"] == "release")["newer"])
        self.assertEqual(info["folder"], "chrome/leeward")
        self.assertEqual([i["file"] for i in info["imports"]], ["chrome/userChrome.css", "chrome/userContent.css"])
        for imp in info["imports"]:
            self.assertTrue(imp["line"].startswith('@import url("leeward/'), imp)
            self.assertNotIn("\t", imp["line"])
        prefs = {p["name"]: p for p in info["prefs"]}
        self.assertEqual(prefs["toolkit.legacyUserProfileCustomizations.stylesheets"]["kind"], "required")
        self.assertEqual(prefs["toolkit.legacyUserProfileCustomizations.stylesheets"]["js"], "true")
        self.assertEqual(prefs["mail.addressDisplayFormat"]["js"], "2")
        self.assertEqual(prefs["mail.fixed_width_messages"]["js"], "false")
        self.assertTrue(all(p["why"] and p["why_de"] for p in info["prefs"]))
        brand = TARGETS["features"]["appbar-brand"]
        self.assertEqual(info["options"][0], {"pref": "leeward.appbar-brand", "default": True,
                                              "description": brand["description"],
                                              "description_de": brand["description_de"]})

    def test_channel_gates_do_not_overlap(self) -> None:
        build.check_gates_disjoint(TARGETS["channels"])
        with self.assertRaises(build.BuildError):
            build.check_gates_disjoint({"a": {"majors": {"161": {}}}, "b": {"majors": {"161": {}, "162": {}}}})
        with self.assertRaises(build.BuildError):
            build.check_gates_disjoint({"a": {"majors": {"153": {}}, "newer": True},
                                        "b": {"majors": {"161": {}}, "newer": True}})


class PackageTest(unittest.TestCase):
    """The built userChrome package (needs python -I tools/build.py)."""

    def setUp(self) -> None:
        self.uc = ROOT / "dist" / "userchrome"
        if not (self.uc / "leeward-build.json").exists():
            self.skipTest("no build")

    def test_every_channel_behind_its_own_gate(self) -> None:
        css = (self.uc / "chrome" / "leeward" / "leeward.css").read_text(encoding="utf-8")
        self.assertEqual(css.count("/* Version gate:"), len(TARGETS["channels"]))
        for channel in TARGETS["channels"]:
            self.assertIn(f"Leeward {TARGETS['version']} for {TARGETS['channels'][channel]['label']}", css)
            self.assertEqual(css.count(f":root {{ --lw-gate-{channel}: on; }}"), 1)
        content = (self.uc / "chrome" / "leeward" / "leeward-content.css").read_text(encoding="utf-8")
        self.assertTrue(content.splitlines()[3].startswith("@-moz-document url-prefix("))
        # The user's look loads first in both sheets.
        for sheet in (css, content):
            self.assertEqual(sheet.splitlines()[0], build.CUSTOM_IMPORT)
        # Other add-ons' pages only in userContent.css, each limited to its URL.
        for addon in TARGETS["addons"].values():
            self.assertIn(f'@-moz-document url-prefix("{addon["url"]}") {{', content)
            self.assertNotIn(addon["url"], css)
        custom = (self.uc / "chrome" / "leeward" / "custom.css").read_text(encoding="utf-8")
        self.assertEqual(custom, build.CUSTOM_HEADER)

    def test_plain_text_copies_match_the_manifest(self) -> None:
        info = json.loads((self.uc / "leeward-build.json").read_text(encoding="utf-8"))
        imports = [line.split("\t", 1) for line in (self.uc / "install-imports.tsv").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(imports, [[i["file"], i["line"]] for i in info["imports"]])
        prefs = [line.split("\t")[:3] for line in (self.uc / "install-prefs.tsv").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(prefs, [[p["kind"], p["name"], p["js"]] for p in info["prefs"]])
        gates = (self.uc / "gate-versions.txt").read_text(encoding="utf-8").split()
        self.assertEqual(gates, [v for c in info["channels"] for v in c["gate_versions"]])
        newer = (self.uc / "gate-newer.txt").read_text(encoding="utf-8").split()
        self.assertEqual(newer, [str(min(c["majors"])) for c in info["channels"] if c["newer"]])
        self.assertTrue((self.uc / "BUILD").read_text(encoding="utf-8").startswith(f"Leeward {info['version']} ("))
        options = [line.split("\t") for line in (self.uc / "options.tsv").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(options, [[o["pref"], str(o["default"]).lower(), o["description"], o["description_de"]]
                                   for o in info["options"]])

    def test_texts_in_german_and_english(self) -> None:
        info = json.loads((self.uc / "leeward-build.json").read_text(encoding="utf-8"))
        for p in info["prefs"]:
            self.assertNotEqual(p["why"], p["why_de"], p["name"])
        for o in info["options"]:
            self.assertNotEqual(o["description"], o["description_de"], o["pref"])
        for channel in TARGETS["channels"]:
            theme = ROOT / "dist" / channel / "theme"
            manifest = json.loads((theme / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual((manifest["description"], manifest["default_locale"]), ("__MSG_description__", "en"))
            for locale, key in (("en", "description"), ("de", "description_de")):
                messages = json.loads((theme / "_locales" / locale / "messages.json").read_text(encoding="utf-8"))
                self.assertEqual(messages["description"]["message"], TARGETS[key])

    def test_no_comparison_with_other_products(self) -> None:
        # Leeward describes itself as a more modern design, nothing else.
        for path in [*(ROOT / "src").rglob("*.css"), ROOT / "targets.json", ROOT / "README.md",
                     *(ROOT / "docs").glob("*.md"), *(ROOT / "tools" / "installer").glob("*.cs"),
                     ROOT / "tools" / "install.sh", ROOT / "CHANGELOG.md"]:
            self.assertNotIn("outlook", path.read_text(encoding="utf-8").lower(), path)
        for sheet, line in build.IMPORT_LINES.items():
            self.assertEqual((self.uc / sheet).read_text(encoding="utf-8"), line + "\n")


class TargetsTest(unittest.TestCase):
    def test_every_adapter_and_feature_file_exists(self) -> None:
        for adapter in TARGETS["adapters"]:
            self.assertTrue((ROOT / "src" / "adapters" / "shared" / f"{adapter}.css").exists(), adapter)
        for name, feat in TARGETS["features"].items():
            for f in feat["files"]:
                self.assertTrue((ROOT / "src" / f).exists(), f"{name}: {f}")

    def test_majors_are_numbers_with_a_repository(self) -> None:
        # These repositories move on to the next version: a major in them is pinned to its release tag.
        import fetch_sources  # noqa: PLC0415

        moving = set(fetch_sources.MOVING)
        for channel, cfg in TARGETS["channels"].items():
            for major, src in cfg["majors"].items():
                self.assertTrue(major.isdigit(), f"{channel}: {major}")
                self.assertTrue(src["repository"].startswith("releases/") or src["repository"] == "comm-central")
                self.assertNotEqual(src.get("rev"), "tip", "tip is often a tagging commit without files")
                if src["repository"] in moving:
                    self.assertIn("rev", src, f"{channel}: pin {major} to its release tag")
            for repo in cfg.get("follow", []):
                self.assertIn(repo, moving, f"{channel}: follow {repo}")

    def test_one_channel_takes_newer_versions_from_its_lowest_major_on(self) -> None:
        # Named "release": ci.yml checks it against comm-beta.
        newer = [name for name, cfg in TARGETS["channels"].items() if cfg.get("newer")]
        self.assertEqual(newer, ["release"])
        self.assertEqual(TARGETS["channels"]["release"]["follow"], ["releases/comm-release"])

    def test_labels_and_readme_name_the_lowest_major(self) -> None:
        # Shown in the setup, the bundle and the release notes: a new lowest major needs new words.
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for name, cfg in TARGETS["channels"].items():
            lowest = build.majors(cfg)[0]
            self.assertIn(str(lowest), cfg["label"], name)
            self.assertIn(f"Thunderbird {lowest} or newer" if cfg.get("newer") else cfg["label"], readme, name)


class LogoTest(unittest.TestCase):
    def test_one_drawing_everywhere(self) -> None:
        import logo  # noqa: PLC0415

        self.assertEqual((ROOT / "docs" / "logo.svg").read_text(encoding="utf-8"), logo.svg(),
                         "regenerate with: python -I tools/logo.py --svg docs/logo.svg")
        self.assertEqual(build.ICON_SVG, logo.svg())
        self.assertEqual(build.ICON_SMALL_SVG, logo.svg(small=True))

    def test_icon_images(self) -> None:
        import logo  # noqa: PLC0415

        self.assertEqual(logo.png(32)[:8], b"\x89PNG\r\n\x1a\n")
        for size in (16, 32, 64):
            rows = logo.pixels(size)
            pixels = [row[i:i + 4] for row in rows for i in range(0, len(row), 4)]
            blue = sum(1 for r, g, b, a in pixels if a == 255 and b > 150 and r < 90)
            # Corners transparent (rounded tile), white beside the boat, a visible boat.
            self.assertEqual(rows[0][3], 0, size)
            self.assertEqual(rows[size // 2][4 * (size // 16):4 * (size // 16) + 3], b"\xff\xff\xff", size)
            self.assertGreater(blue, len(pixels) * (0.08 if size <= logo.SMALL else 0.03), size)


if __name__ == "__main__":
    unittest.main()
