// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// The user's own look, chosen in the setup's "Customize" dialog or on the
// command line. Three kinds of setting:
// - accent colour and corners: token overrides in chrome/leeward/custom.css
//   (loaded first by both stylesheets, kept on updates, removed with Leeward);
// - app bar, flat surfaces, more contrast, folder icons: Leeward's own option
//   prefs (leeward.*; switched live, removed with Leeward);
// - light/dark and density: Thunderbird's own prefs (ui.systemUsesDarkTheme,
//   mail.uidensity), recorded like the recommended prefs, so removing Leeward
//   gives them their previous value.
//
// The accent colour replaces Leeward's blue ramp (--lw-brand-20 ... -160).
// Every step keeps the relative luminance of the blue step it replaces and
// takes the accent's hue and (proportional) chroma, so every contrast the
// design was checked for stays the same (tests/install checks each preset
// against the contrast contract of tests/unit/test_contrast.py).
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;

namespace Leeward.Setup
{
    internal sealed class Look
    {
        public const string Standard = "standard";

        // { id, colour, English, German }; the first is Leeward's own blue.
        public static readonly string[][] Accents =
        {
            new[] { "blue", "#0f6cbd", "Blue", "Blau" },
            new[] { "teal", "#03787c", "Teal", "Petrol" },
            new[] { "green", "#107c10", "Green", "Grün" },
            new[] { "purple", "#7160e8", "Purple", "Violett" },
            new[] { "berry", "#c239b3", "Berry", "Beere" },
            new[] { "orange", "#da3b01", "Orange", "Orange" },
            new[] { "graphite", "#5d5a58", "Graphite", "Graphit" },
        };

        // Choices: { id, English, German }
        public static readonly string[][] CornerChoices =
        {
            new[] { "round", "Round", "Rund" },
            new[] { "soft", "Soft", "Dezent" },
            new[] { "square", "Square", "Eckig" },
        };
        public static readonly string[][] SchemeChoices =
        {
            new[] { "system", "Like Windows", "Wie Windows" },
            new[] { "light", "Light", "Hell" },
            new[] { "dark", "Dark", "Dunkel" },
        };
        public static readonly string[][] DensityChoices =
        {
            new[] { "compact", "Compact", "Kompakt" },
            new[] { "normal", "Normal", "Normal" },
            new[] { "spacious", "Spacious", "Luftig" },
        };

        // Leeward's option prefs (targets.json "features") and Thunderbird's prefs.
        public const string FlatPref = "leeward.flat", ContrastPref = "leeward.contrast",
                            MonoIconsPref = "leeward.mono-folder-icons";
        public const string SchemePref = "ui.systemUsesDarkTheme", DensityPref = "mail.uidensity";
        public static readonly string[] ThunderbirdPrefNames = { SchemePref, DensityPref };

        static readonly Dictionary<string, int[]> Radii = new Dictionary<string, int[]>
        {
            // --lw-radius-sm, -md, -lg, -xl, -2xl; "round" is the design's own.
            { "soft", new[] { 2, 3, 4, 5, 8 } },
            { "square", new[] { 1, 2, 2, 2, 4 } },
        };
        static readonly string[] RadiusTokens = { "sm", "md", "lg", "xl", "2xl" };

        public string Accent = Standard;   // "standard" or "#rrggbb"
        public string Corners = "round";
        public bool AppbarBrand = true;
        public bool Flat;
        public bool Contrast;
        public bool MonoIcons = true;
        public string Scheme = "system";   // Thunderbird's own when "system"
        public string Density = "normal";

        public bool IsStandard
        {
            get
            {
                return Accent == Standard && Corners == "round" && AppbarBrand && !Flat && !Contrast && MonoIcons
                    && Scheme == "system" && Density == "normal";
            }
        }

        public Look Clone() { return (Look)MemberwiseClone(); }

        /// "blue", "green", "#107C10", "107c10" ... -> "standard" or "#rrggbb".
        public static string ParseAccent(string value)
        {
            string v = (value ?? "").Trim().ToLowerInvariant();
            var preset = Accents.FirstOrDefault(a => a[0] == v);
            if (preset != null) v = preset[1];
            if (!v.StartsWith("#", StringComparison.Ordinal)) v = "#" + v;
            if (!Regex.IsMatch(v, "^#[0-9a-f]{6}$")) throw new SetupException(Msg.Get("bad_accent", value), ExitCode.Usage);
            return v == Accents[0][1] ? Standard : v;
        }

        public static string ParseChoice(string[][] choices, string value, string option)
        {
            string v = (value ?? "").Trim().ToLowerInvariant();
            if (!choices.Any(c => c[0] == v))
                throw new SetupException(Msg.Get("bad_choice", value, option, string.Join(", ", choices.Select(c => c[0]))), ExitCode.Usage);
            return v;
        }

        public static string ParseCorners(string value) { return ParseChoice(CornerChoices, value, "--corners"); }

        /// The look installed in a profile (custom.css and the prefs).
        public static Look Read(string profile)
        {
            var look = new Look();
            string custom = Profile.Abs(profile, State.Folder + "/" + CustomCss.FileName);
            if (File.Exists(custom))
            {
                var m = Regex.Match(File.ReadAllText(custom, Encoding.UTF8), @"leeward-look accent=(standard|#[0-9a-f]{6}) corners=(\w+)");
                if (m.Success)
                {
                    look.Accent = m.Groups[1].Value;
                    look.Corners = CornerChoices.Any(c => c[0] == m.Groups[2].Value) ? m.Groups[2].Value : "round";
                }
            }
            string path = Profile.Abs(profile, "prefs.js");
            byte[] prefs = File.Exists(path) ? File.ReadAllBytes(path) : null;
            look.AppbarBrand = Prefs.Value(prefs, Prefs.AppbarOption) != "false";
            look.Flat = Prefs.Value(prefs, FlatPref) == "true";
            look.Contrast = Prefs.Value(prefs, ContrastPref) == "true";
            look.MonoIcons = Prefs.Value(prefs, MonoIconsPref) != "false";
            string scheme = Prefs.Value(prefs, SchemePref);
            look.Scheme = scheme == "1" ? "dark" : scheme == "0" ? "light" : "system";
            string density = Prefs.Value(prefs, DensityPref);
            look.Density = density == "0" ? "compact" : density == "2" ? "spacious" : "normal";
            return look;
        }

        /// Leeward's option prefs for this look: name -> value, null = remove (the default).
        public List<KeyValuePair<string, string>> OptionPrefs()
        {
            return new List<KeyValuePair<string, string>>
            {
                new KeyValuePair<string, string>(Prefs.AppbarOption, AppbarBrand ? null : "false"),
                new KeyValuePair<string, string>(FlatPref, Flat ? "true" : null),
                new KeyValuePair<string, string>(ContrastPref, Contrast ? "true" : null),
                new KeyValuePair<string, string>(MonoIconsPref, MonoIcons ? null : "false"),
            };
        }

        /// Thunderbird's prefs for this look (recorded): name -> value; absent = Thunderbird's own.
        public List<KeyValuePair<string, string>> ThunderbirdPrefs()
        {
            var list = new List<KeyValuePair<string, string>>();
            if (Scheme != "system") list.Add(new KeyValuePair<string, string>(SchemePref, Scheme == "dark" ? "1" : "0"));
            list.Add(new KeyValuePair<string, string>(DensityPref, Density == "compact" ? "0" : Density == "spacious" ? "2" : "1"));
            return list;
        }

        /// A short description: "Green · Dark · Compact · Flat ...".
        public string Summary()
        {
            var parts = new List<string>();
            var preset = Accents.FirstOrDefault(a => (a[0] == "blue" ? Standard : a[1]) == Accent);
            parts.Add(preset != null ? (Msg.German ? preset[3] : preset[2]) : Msg.Get("own_colour") + " " + Accent.ToUpperInvariant());
            parts.Add(Label(SchemeChoices, Scheme));
            parts.Add(Label(DensityChoices, Density));
            parts.Add(Msg.Get(Flat ? "surfaces_flat" : "surfaces_cards"));
            parts.Add(Msg.Get("corners_short", Label(CornerChoices, Corners).ToLower(CultureInfo.CurrentCulture)));
            if (!AppbarBrand) parts.Add(Msg.Get("appbar_calm_short"));
            if (!MonoIcons) parts.Add(Msg.Get("icons_colour_short"));
            if (Contrast) parts.Add(Msg.Get("contrast_more_short"));
            return string.Join(" · ", parts);
        }

        public static string Label(string[][] choices, string id)
        {
            var c = choices.First(x => x[0] == id);
            return Msg.German ? c[2] : c[1];
        }

        /// The brand ramp for the accent, or the design's own.
        public List<KeyValuePair<string, string>> Ramp(Payload payload)
        {
            return Accent == Standard ? payload.Brand : Palette.Ramp(payload.Brand, Accent);
        }

        /// custom.css for this look. The standard look is the package's file.
        public byte[] Css(Payload payload)
        {
            if (Accent == Standard && Corners == "round") return payload.DefaultCustomCss;
            var sb = new StringBuilder();
            sb.Append(CustomCss.Header(Accent, Corners));
            // Leeward's own documents (chrome, about:) and nothing else: not
            // e-mails, not web pages. !important: this file loads before the
            // design, whose tokens it overrides.
            sb.Append("@-moz-document url-prefix(\"chrome://\"), url-prefix(\"about:\") {\n  :root {\n");
            if (Accent != Standard)
                foreach (var step in Ramp(payload))
                    sb.Append("    --lw-").Append(step.Key).Append(": ").Append(step.Value).Append(" !important;\n");
            if (Corners != "round")
                for (int i = 0; i < RadiusTokens.Length; i++)
                    sb.Append("    --lw-radius-").Append(RadiusTokens[i]).Append(": ")
                      .Append(Radii[Corners][i].ToString(CultureInfo.InvariantCulture)).Append("px !important;\n");
            sb.Append("  }\n}\n");
            return Bytes.Of(sb.ToString());
        }

        /// Pane radius in px for the preview.
        public int PaneRadius { get { return Corners == "round" ? 12 : Radii[Corners][4]; } }
    }

    /// chrome/leeward/custom.css: the user's look. The package ships it with the
    /// header only (tools/build.py writes the same header).
    internal static class CustomCss
    {
        public const string FileName = "custom.css";

        public static string Header(string accent, string corners)
        {
            return "/* Leeward: your own look, made by the setup (or by you). Updates keep this\n"
                 + " * file; removing Leeward removes it.\n"
                 + " * leeward-look accent=" + accent + " corners=" + corners + " */\n";
        }
    }

    /// Colour maths: sRGB, OKLab/OKLCh (Björn Ottosson) and WCAG luminance.
    internal static class Palette
    {
        public static double[] Rgb(string hex)
        {
            return new[] { 1, 3, 5 }.Select(i => int.Parse(hex.Substring(i, 2), NumberStyles.HexNumber) / 255.0).ToArray();
        }

        public static string Hex(double[] rgb)
        {
            return "#" + string.Concat(rgb.Select(c => ((int)Math.Round(Math.Max(0, Math.Min(1, c)) * 255))
                .ToString("x2", CultureInfo.InvariantCulture)));
        }

        static double ToLinear(double c) { return c <= 0.04045 ? c / 12.92 : Math.Pow((c + 0.055) / 1.055, 2.4); }
        static double ToGamma(double c) { return c <= 0.0031308 ? 12.92 * c : 1.055 * Math.Pow(c, 1 / 2.4) - 0.055; }

        public static double[] Linear(double[] rgb) { return rgb.Select(ToLinear).ToArray(); }
        public static double[] Gamma(double[] lin) { return lin.Select(c => ToGamma(Math.Max(0, Math.Min(1, c)))).ToArray(); }

        /// WCAG relative luminance of linear RGB.
        public static double Luminance(double[] lin) { return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]; }

        static double Cbrt(double x) { return x < 0 ? -Math.Pow(-x, 1.0 / 3) : Math.Pow(x, 1.0 / 3); }

        public static double[] Oklab(double[] lin)
        {
            double l = Cbrt(0.4122214708 * lin[0] + 0.5363325363 * lin[1] + 0.0514459929 * lin[2]);
            double m = Cbrt(0.2119034982 * lin[0] + 0.6806995451 * lin[1] + 0.1073969566 * lin[2]);
            double s = Cbrt(0.0883024619 * lin[0] + 0.2817188376 * lin[1] + 0.6299787005 * lin[2]);
            return new[]
            {
                0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
                1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
                0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s,
            };
        }

        public static double[] LinearFromOklab(double L, double a, double b)
        {
            double l = L + 0.3963377774 * a + 0.2158037573 * b;
            double m = L - 0.1055613458 * a - 0.0638541728 * b;
            double s = L - 0.0894841775 * a - 1.2914855480 * b;
            l = l * l * l; m = m * m * m; s = s * s * s;
            return new[]
            {
                4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
                -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
                -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s,
            };
        }

        static bool InGamut(double[] lin) { return lin.All(c => c >= -1e-7 && c <= 1 + 1e-7); }

        /// Lightness L, hue h, at most chroma c, reduced until it fits sRGB.
        static double[] At(double L, double c, double h)
        {
            double ca = Math.Cos(h), sa = Math.Sin(h);
            double[] lin = LinearFromOklab(L, c * ca, c * sa);
            if (InGamut(lin)) return lin;
            double lo = 0, hi = c;
            for (int i = 0; i < 30; i++)
            {
                double mid = (lo + hi) / 2;
                if (InGamut(LinearFromOklab(L, mid * ca, mid * sa))) lo = mid; else hi = mid;
            }
            return LinearFromOklab(L, lo * ca, lo * sa);
        }

        /// The colour of hue h and chroma (at most) c whose luminance is y.
        static double[] WithLuminance(double h, double c, double y)
        {
            double lo = 0, hi = 1;
            for (int i = 0; i < 50; i++)
            {
                double mid = (lo + hi) / 2;
                if (Luminance(At(mid, c, h)) < y) lo = mid; else hi = mid;
            }
            return At((lo + hi) / 2, c, h);
        }

        /// The design's ramp re-coloured with the accent: same luminance per
        /// step, the accent's hue, chroma in proportion to the accent's.
        public static List<KeyValuePair<string, string>> Ramp(List<KeyValuePair<string, string>> brand, string accent)
        {
            // Tints are mixed in sRGB, which darkens some hues more than blue:
            // the brand text on its own selection tint is checked, and the
            // dark steps darkened (the light ones lightened) until it reads.
            double darker = 1, lighter = 1;
            List<KeyValuePair<string, string>> ramp = null;
            for (int attempt = 0; attempt < 60; attempt++)
            {
                ramp = Build(brand, accent, darker, lighter);
                var c = ramp.ToDictionary(r => r.Key, r => r.Value);
                bool light = Contrast(c["brand-80"], Tint(c["brand-80"], 0.12, "#ffffff")) >= MinText
                          && Contrast(c["brand-70"], Tint(c["brand-80"], 0.12, "#ffffff")) >= MinText;
                bool dark = Contrast(c["brand-110"], Tint(c["brand-80"], 0.28, "#292929")) >= MinText;
                if (light && dark) break;
                if (!light) darker *= 0.97;
                if (!dark) lighter *= 1.03;
            }
            return ramp;
        }

        const double MinText = 4.6;   // WCAG AA 4.5, with room for rounding

        static List<KeyValuePair<string, string>> Build(List<KeyValuePair<string, string>> brand, string accent,
                                                        double darker, double lighter)
        {
            double[] acc = Oklab(Linear(Rgb(accent)));
            double accChroma = Math.Sqrt(acc[1] * acc[1] + acc[2] * acc[2]);
            double hue = Math.Atan2(acc[2], acc[1]);
            double[] ref80 = Oklab(Linear(Rgb(brand.First(b => b.Key == "brand-80").Value)));
            double k = accChroma / Math.Sqrt(ref80[1] * ref80[1] + ref80[2] * ref80[2]);
            var result = new List<KeyValuePair<string, string>>();
            foreach (var step in brand)
            {
                double[] lin = Linear(Rgb(step.Value));
                double[] lab = Oklab(lin);
                double chroma = Math.Sqrt(lab[1] * lab[1] + lab[2] * lab[2]) * k;
                int n = int.Parse(step.Key.Substring("brand-".Length), CultureInfo.InvariantCulture);
                double y = Math.Min(1, Luminance(lin) * (n <= 80 ? darker : lighter));
                result.Add(new KeyValuePair<string, string>(step.Key, Hex(Gamma(WithLuminance(hue, chroma, y)))));
            }
            return result;
        }

        static string Tint(string a, double weight, string b) { return Hex(Mix(a, weight, b)); }

        /// WCAG contrast ratio of two colours.
        public static double Contrast(string a, string b)
        {
            double la = Luminance(Linear(Rgb(a))), lb = Luminance(Linear(Rgb(b)));
            return (Math.Max(la, lb) + 0.05) / (Math.Min(la, lb) + 0.05);
        }

        /// a over b, weight of a in 0..1 (color-mix in srgb).
        public static double[] Mix(string a, double weight, string b)
        {
            double[] x = Rgb(a), y = Rgb(b);
            return new[] { 0, 1, 2 }.Select(i => x[i] * weight + y[i] * (1 - weight)).ToArray();
        }
    }
}
