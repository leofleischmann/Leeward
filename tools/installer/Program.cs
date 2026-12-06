// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// Leeward for Windows: Leeward-Setup-<version>.exe, the stylesheets
// embedded. Without arguments it opens a small window (install, update, repair,
// remove); with --silent it runs without one (scripts, tests), --uninstall
// removes. Any version removes what any other installed (the install record).
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Windows.Forms;

namespace Leeward.Setup
{
    /// Texts in German or English, by the Windows display language.
    internal static class Msg
    {
        public static bool German = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "de";

        static readonly Dictionary<string, string[]> T = new Dictionary<string, string[]>
        {
            // { key, English, German }
            { "state_broken", new[] { "The install record {0} is damaged; Leeward cannot tell what to undo.", "Das Installationsprotokoll {0} ist beschädigt; Leeward kann nicht erkennen, was rückgängig zu machen ist." } },
            { "state_newer", new[] { "A newer Leeward installed this profile. Use the setup of that version or a newer one.", "Eine neuere Leeward-Version hat dieses Profil eingerichtet. Bitte deren Setup oder ein neueres verwenden." } },
            { "running", new[] { "Thunderbird is still running. Close Thunderbird (also its icon in the notification area) and try again.", "Thunderbird läuft noch. Schließe Thunderbird (auch das Symbol im Infobereich) und versuche es erneut." } },
            { "no_profile_dir", new[] { "Profile folder not found: {0}", "Profilordner nicht gefunden: {0}" } },
            { "unknown_version", new[] { "The Thunderbird version of this profile is unknown. Start Thunderbird once with it, then try again.", "Die Thunderbird-Version dieses Profils ist unbekannt. Starte Thunderbird einmal mit diesem Profil und versuche es dann erneut." } },
            { "unsupported", new[] { "Leeward {1} does not support Thunderbird {0} (supported: {2}). Update Thunderbird first; otherwise parts of it may look wrong.", "Leeward {1} unterstützt Thunderbird {0} nicht (unterstützt: {2}). Aktualisiere zuerst Thunderbird; sonst kann es stellenweise falsch aussehen." } },
            { "or_newer", new[] { "{0} or newer", "{0} oder neuer" } },
            { "downgrade", new[] { "Leeward {0} is installed; this file contains the older version {1}.", "Leeward {0} ist installiert; diese Datei enthält die ältere Version {1}." } },
            { "userjs_blocks", new[] { "Your user.js sets {0} differently, so Thunderbird will not load Leeward.", "Deine user.js setzt {0} anders, darum lädt Thunderbird Leeward nicht." } },
            { "leftover", new[] { "Could not delete {0}.", "Konnte {0} nicht löschen." } },
            { "up_to_date", new[] { "Leeward {0} is already installed.", "Leeward {0} ist bereits installiert." } },
            { "installed", new[] { "Leeward {0} is installed. Restart Thunderbird.", "Leeward {0} ist installiert. Starte Thunderbird neu." } },
            { "updated", new[] { "Leeward was updated from {0} to {1}. Restart Thunderbird.", "Leeward wurde von {0} auf {1} aktualisiert. Starte Thunderbird neu." } },
            { "not_installed", new[] { "Leeward is not installed in this profile.", "Leeward ist in diesem Profil nicht installiert." } },
            { "no_record", new[] { "The install record was missing; removed what could be recognised.", "Das Installationsprotokoll fehlte; entfernt wurde, was sich erkennen ließ." } },
            { "removed", new[] { "Leeward ({0}) was removed. Thunderbird looks as before after its next start.", "Leeward ({0}) wurde entfernt. Nach dem nächsten Start sieht Thunderbird wieder aus wie vorher." } },
            { "kept_pref", new[] { "You set {0} to {1} yourself; that stays.", "Du hast {0} selbst auf {1} gestellt; das bleibt so." } },
            { "no_profiles", new[] { "No Thunderbird profile found. Start Thunderbird once, then try again.", "Kein Thunderbird-Profil gefunden. Starte Thunderbird einmal und versuche es dann erneut." } },
            { "nothing_installed", new[] { "Leeward is not installed in any Thunderbird profile.", "Leeward ist in keinem Thunderbird-Profil installiert." } },
            { "no_default", new[] { "No default profile; pass --profile PATH.", "Kein Standardprofil; bitte --profile PFAD angeben." } },
            { "title_setup", new[] { "Install Leeward {0}", "Leeward {0} installieren" } },
            { "title_uninstall", new[] { "Remove Leeward", "Leeward entfernen" } },
            { "intro_setup", new[] { "Leeward gives Thunderbird a more modern design. It only changes files in your Thunderbird profile, and Remove undoes all of it.", "Leeward gibt Thunderbird ein moderneres Design. Es ändert nur Dateien in deinem Thunderbird-Profil, und „Entfernen“ macht alles wieder rückgängig." } },
            { "independent", new[] { "An independent community project, not made by Mozilla.", "Ein unabhängiges Community-Projekt, nicht von Mozilla." } },
            { "intro_uninstall", new[] { "Removes Leeward from the selected profiles. Afterwards everything is as before the install; your own changes stay.", "Entfernt Leeward aus den ausgewählten Profilen. Danach ist alles wie vor der Installation; deine eigenen Änderungen bleiben." } },
            { "profile", new[] { "Thunderbird profile", "Thunderbird-Profil" } },
            { "profiles", new[] { "Profiles with Leeward", "Profile mit Leeward" } },
            { "default", new[] { "default", "Standard" } },
            { "tb", new[] { "Thunderbird {0}", "Thunderbird {0}" } },
            { "tb_unknown", new[] { "Thunderbird version unknown", "Thunderbird-Version unbekannt" } },
            { "st_none", new[] { "Leeward not installed", "Leeward nicht installiert" } },
            { "st_version", new[] { "Leeward {0} installed", "Leeward {0} installiert" } },
            { "recommended", new[] { "Apply the recommended settings", "Empfohlene Einstellungen übernehmen" } },
            { "recommended_more", new[] { "{0}. Set once; you can change them in Thunderbird at any time.", "{0}. Einmal gesetzt; in Thunderbird jederzeit änderbar." } },
            { "install", new[] { "Install", "Installieren" } },
            { "update", new[] { "Update", "Aktualisieren" } },
            { "reinstall", new[] { "Repair", "Reparieren" } },
            { "remove", new[] { "Remove", "Entfernen" } },
            { "cancel", new[] { "Cancel", "Abbrechen" } },
            { "close_tb", new[] { "Close Thunderbird before installing.", "Vor dem Installieren Thunderbird schließen." } },
            { "install_anyway", new[] { "Install anyway?", "Trotzdem installieren?" } },
            { "confirm_remove", new[] { "Remove Leeward from the profile \"{0}\"?", "Leeward aus dem Profil „{0}“ entfernen?" } },
            { "unknown_option", new[] { "unknown option: {0}", "unbekannte Option: {0}" } },
            { "missing_value", new[] { "missing value for {0}", "Wert fehlt für {0}" } },
            { "usage_setup", new[] {
                "Leeward-Setup.exe [--silent] [--uninstall] [--profile PATH] [--root PATH]\n" +
                "                     [--no-recommended-prefs] [--force] [--list] [--version] [--lang de|en]\n" +
                "  without --silent a window opens (install, update, repair, remove).\n" +
                "  --silent installs into --profile or the default profile; with --uninstall it removes\n" +
                "  Leeward from --profile or from every profile it is installed in.\n" +
                "  --root: Thunderbird folder with profiles.ini (default %APPDATA%\\Thunderbird).\n" +
                "  --force: also an unsupported Thunderbird version or an older Leeward.\n" +
                "  Your own look (kept on updates):\n" +
                "    --accent blue|teal|green|purple|berry|orange|graphite|#RRGGBB  --scheme system|light|dark\n" +
                "    --density compact|normal|spacious  --surfaces cards|flat  --corners round|soft|square\n" +
                "    --appbar accent|calm  --folder-icons mono|colour  --contrast normal|more\n" +
                "    --print-css shows the file the colour and corners make.\n" +
                "Exit codes: 0 done, 1 error (nothing changed), 2 usage, 3 Thunderbird running,\n" +
                "4 Thunderbird version not supported, 5 a newer Leeward is installed.",
                "Leeward-Setup.exe [--silent] [--uninstall] [--profile PFAD] [--root PFAD]\n" +
                "                     [--no-recommended-prefs] [--force] [--list] [--version] [--lang de|en]\n" +
                "  ohne --silent öffnet sich ein Fenster (installieren, aktualisieren, reparieren, entfernen).\n" +
                "  --silent installiert in --profile oder das Standardprofil; mit --uninstall entfernt es\n" +
                "  Leeward aus --profile oder aus jedem Profil, in dem es installiert ist.\n" +
                "  --root: Thunderbird-Ordner mit profiles.ini (Standard %APPDATA%\\Thunderbird).\n" +
                "  --force: auch bei nicht unterstützter Thunderbird-Version oder älterer Leeward-Version.\n" +
                "  Eigenes Aussehen (bleibt bei Updates):\n" +
                "    --accent blue|teal|green|purple|berry|orange|graphite|#RRGGBB  --scheme system|light|dark\n" +
                "    --density compact|normal|spacious  --surfaces cards|flat  --corners round|soft|square\n" +
                "    --appbar accent|calm  --folder-icons mono|colour  --contrast normal|more\n" +
                "    --print-css zeigt die Datei, die Farbe und Ecken ergeben.\n" +
                "Rückgabewerte: 0 erledigt, 1 Fehler (nichts geändert), 2 Aufruf, 3 Thunderbird läuft,\n" +
                "4 Thunderbird-Version nicht unterstützt, 5 neuere Leeward-Version installiert." } },
            { "look", new[] { "Look", "Aussehen" } },
            { "look_standard", new[] { "As it comes: blue with round corners", "Wie vorgesehen: blau mit runden Ecken" } },
            { "look_custom", new[] { "Choose my own", "Selbst gestalten" } },
            { "accent", new[] { "Accent colour", "Akzentfarbe" } },
            { "more_colours", new[] { "More colours", "Weitere Farben" } },
            { "look_note", new[] { "Leeward adapts the brightness of the colour so that text stays easy to read.", "Leeward passt die Helligkeit der Farbe an, damit Text gut lesbar bleibt." } },
            { "appbar", new[] { "App bar", "Kopfleiste" } },
            { "customize", new[] { "Customize…", "Anpassen…" } },
            { "customize_title", new[] { "Customize Leeward", "Leeward anpassen" } },
            { "scheme", new[] { "Light or dark", "Hell oder dunkel" } },
            { "density", new[] { "Density", "Dichte" } },
            { "surfaces", new[] { "Surfaces", "Flächen" } },
            { "folder_icons", new[] { "Folder icons", "Ordnersymbole" } },
            { "contrast", new[] { "Contrast", "Kontrast" } },
            { "reset_look", new[] { "Back to standard", "Zurück zum Standard" } },
            { "apply_look", new[] { "Apply", "Übernehmen" } },
            { "theme_decides", new[] { "Thunderbird uses the theme \"{0}\", which decides light or dark. For this choice to work, select the theme \"System – automatic\" in Thunderbird (Add-ons and Themes).", "Thunderbird nutzt das Theme „{0}“, das Hell oder Dunkel festlegt. Damit diese Wahl wirkt, wähle in Thunderbird unter „Add-ons und Themes“ das Theme „System – automatisch“." } },
            { "theme_dark", new[] { "Dark", "Dunkel" } },
            { "theme_light", new[] { "Light", "Hell" } },
            { "theme_other", new[] { "of an add-on", "eines Add-ons" } },
            { "own_colour", new[] { "Own colour", "Eigene Farbe" } },
            { "surfaces_flat", new[] { "Flat", "Flach" } },
            { "surfaces_cards", new[] { "Cards", "Karten" } },
            { "corners_short", new[] { "{0} corners", "Ecken {0}" } },
            { "appbar_calm_short", new[] { "calm app bar", "ruhige Kopfleiste" } },
            { "icons_colour_short", new[] { "coloured folder icons", "farbige Ordnersymbole" } },
            { "contrast_more_short", new[] { "more contrast", "mehr Kontrast" } },
            { "bad_choice", new[] { "{1} is one of {2}, not {0}.", "{1} ist eines von {2}, nicht {0}." } },
            { "corners", new[] { "Corners", "Ecken" } },
            { "preview", new[] { "Preview", "Vorschau" } },
            { "preview_light", new[] { "Light", "Hell" } },
            { "preview_dark", new[] { "Dark", "Dunkel" } },
            { "bad_accent", new[] { "Not a colour: {0} (a name such as green, or #RRGGBB).", "Keine Farbe: {0} (ein Name wie green oder #RRGGBB)." } },
            { "error", new[] { "Something went wrong; nothing was changed.\n\n{0}", "Etwas ist schiefgegangen; es wurde nichts geändert.\n\n{0}" } },
        };

        public static string Get(string key, params object[] args)
        {
            string[] t;
            string s = T.TryGetValue(key, out t) ? t[German ? 1 : 0] : key;
            return args.Length == 0 ? s : string.Format(CultureInfo.CurrentCulture, s, args);
        }
    }

    internal sealed class Args
    {
        public bool Silent, Uninstall, List, Help, Version, Force, NoRecommended, PrintCss, RenderCustomize;
        public string Profile, Root, RenderUi, Accent, Corners, Appbar, Scheme, Density, Surfaces, FolderIcons, Contrast;

        public bool HasLook
        {
            get
            {
                return Accent != null || Corners != null || Appbar != null || Scheme != null || Density != null
                    || Surfaces != null || FolderIcons != null || Contrast != null;
            }
        }

        static string[][] Two(string a, string b) { return new[] { new[] { a, a, a }, new[] { b, b, b } }; }

        /// The look from the command line on top of `start` (the installed one).
        public Look Look(Look start)
        {
            var look = start == null ? new Look() : start.Clone();
            if (Accent != null) look.Accent = Setup.Look.ParseAccent(Accent);
            if (Corners != null) look.Corners = Setup.Look.ParseCorners(Corners);
            if (Scheme != null) look.Scheme = Setup.Look.ParseChoice(Setup.Look.SchemeChoices, Scheme, "--scheme");
            if (Density != null) look.Density = Setup.Look.ParseChoice(Setup.Look.DensityChoices, Density, "--density");
            if (Appbar != null) look.AppbarBrand = Setup.Look.ParseChoice(Two("accent", "calm"), Appbar, "--appbar") == "accent";
            if (Surfaces != null) look.Flat = Setup.Look.ParseChoice(Two("cards", "flat"), Surfaces, "--surfaces") == "flat";
            if (FolderIcons != null) look.MonoIcons = Setup.Look.ParseChoice(Two("mono", "colour"), FolderIcons, "--folder-icons") == "mono";
            if (Contrast != null) look.Contrast = Setup.Look.ParseChoice(Two("normal", "more"), Contrast, "--contrast") == "more";
            return look;
        }

        public static Args Parse(string[] argv)
        {
            var a = new Args();
            for (int i = 0; i < argv.Length; i++)
            {
                string s = argv[i];
                switch (s)
                {
                    case "--silent": a.Silent = true; break;
                    case "--uninstall": a.Uninstall = true; break;
                    case "--list": a.List = true; break;
                    case "--force": a.Force = true; break;
                    case "--no-recommended-prefs": a.NoRecommended = true; break;
                    case "--version": a.Version = true; break;
                    case "--help": case "-h": case "/?": a.Help = true; break;
                    case "--lang":
                        Msg.German = Value(argv, ref i) == "de";
                        break;
                    case "--profile": a.Profile = Value(argv, ref i); break;
                    case "--root": a.Root = Value(argv, ref i); break;
                    case "--render-ui": a.RenderUi = Value(argv, ref i); break;
                    case "--accent": a.Accent = Value(argv, ref i); break;
                    case "--corners": a.Corners = Value(argv, ref i); break;
                    case "--appbar": a.Appbar = Value(argv, ref i); break;
                    case "--scheme": a.Scheme = Value(argv, ref i); break;
                    case "--density": a.Density = Value(argv, ref i); break;
                    case "--surfaces": a.Surfaces = Value(argv, ref i); break;
                    case "--folder-icons": a.FolderIcons = Value(argv, ref i); break;
                    case "--contrast": a.Contrast = Value(argv, ref i); break;
                    case "--print-css": a.PrintCss = true; break;
                    case "--render-customize": a.RenderCustomize = true; break;
                    default: throw new SetupException(Msg.Get("unknown_option", s), ExitCode.Usage);
                }
            }
            return a;
        }

        static string Value(string[] argv, ref int i)
        {
            if (i + 1 >= argv.Length) throw new SetupException(Msg.Get("missing_value", argv[i]), ExitCode.Usage);
            return argv[++i];
        }
    }

    internal static class Program
    {
        static string Usage { get { return Msg.Get("usage_setup"); } }

        [STAThread]
        static int Main(string[] argv)
        {
            // UTF-8 for scripts and tests that read the output (umlauts in German);
            // without a console (the window) the streams lead nowhere.
            Console.SetOut(new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false)) { AutoFlush = true });
            Console.SetError(new StreamWriter(Console.OpenStandardError(), new UTF8Encoding(false)) { AutoFlush = true });
            Args args;
            try { args = Args.Parse(argv); }
            catch (SetupException e) { Console.Error.WriteLine(e.Message); Console.Error.WriteLine(Usage); return e.Code; }
            bool gui = !args.Silent && !args.List && !args.Help && !args.Version && !args.PrintCss;
            // Rendering for tests and docs shows nothing, not even an error box.
            bool boxes = gui && args.RenderUi == null;
            try
            {
                if (args.Help) { Console.WriteLine(Usage); return ExitCode.Ok; }
                if (args.Version) { Console.WriteLine(ThisVersion()); return ExitCode.Ok; }
                if (args.PrintCss)
                {
                    Console.Write(Encoding.UTF8.GetString(args.Look(null).Css(Payload.Load())));
                    return ExitCode.Ok;
                }
                string root = args.Root ?? Thunderbird.DefaultRoot();
                if (args.List) return List(root);
                if (gui) return Gui(args, root);
                return Silent(args, root);
            }
            catch (SetupException e)
            {
                if (boxes) MessageBox.Show(e.Message, "Leeward", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                else Console.Error.WriteLine(e.Message);
                return e.Code;
            }
            catch (Exception e)
            {
                string text = Msg.Get("error", e.Message);
                if (boxes) MessageBox.Show(text, "Leeward", MessageBoxButtons.OK, MessageBoxIcon.Error);
                else Console.Error.WriteLine(text);
                return ExitCode.Error;
            }
        }

        static string ThisVersion()
        {
            return System.Reflection.Assembly.GetExecutingAssembly().GetName().Version.ToString(3);
        }

        static int List(string root)
        {
            foreach (var p in Thunderbird.Profiles(root))
            {
                string installed = Profile.InstalledVersion(p.Dir);
                Console.WriteLine(string.Join("\t", p.Name, p.Dir, p.IsDefault ? "default" : "-",
                    Profile.ThunderbirdVersion(p.Dir) ?? "-", installed ?? "-"));
            }
            return ExitCode.Ok;
        }

        static void Print(Result r)
        {
            Console.WriteLine(r.Message);
            foreach (var n in r.Notes) Console.WriteLine("  " + n);
        }

        static int Silent(Args args, string root)
        {
            if (!args.Uninstall)
            {
                string profile = args.Profile;
                if (profile == null)
                {
                    var def = Thunderbird.Profiles(root).FirstOrDefault(p => p.IsDefault);
                    if (def == null) throw new SetupException(Msg.Get("no_default"), ExitCode.Usage);
                    profile = def.Dir;
                }
                Console.WriteLine(profile);
                Print(Operations.Install(profile, Payload.Load(), new InstallOptions
                {
                    Recommended = !args.NoRecommended, Force = args.Force, InstallerName = "Leeward-Setup",
                    Look = args.HasLook ? args.Look(Look.Read(profile)) : null,
                }));
                return ExitCode.Ok;
            }
            var targets = args.Profile != null
                ? new List<string> { args.Profile }
                : Thunderbird.Profiles(root).Where(p => Profile.InstalledVersion(p.Dir) != null).Select(p => p.Dir).ToList();
            if (targets.Count == 0) { Console.WriteLine(Msg.Get("nothing_installed")); return ExitCode.Ok; }
            foreach (var t in targets)
            {
                Console.WriteLine(t);
                Print(Operations.Uninstall(t));
            }
            return ExitCode.Ok;
        }

        static int Gui(Args args, string root)
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            var profiles = Thunderbird.Profiles(root);
            // --uninstall: the same window without the payload, only for removing.
            Payload payload = args.Uninstall ? null : Payload.Load();
            if (payload == null)
                profiles = profiles.Where(p => Profile.InstalledVersion(p.Dir) != null).ToList();
            else
            {
                // Only profiles Thunderbird has used: a fresh install leaves an empty
                // "default" profile next to "default-release" that it never opens.
                var used = profiles.Where(p => Profile.ThunderbirdVersion(p.Dir) != null).ToList();
                if (used.Count > 0) profiles = used;
            }
            if (args.RenderUi == null && profiles.Count == 0)
            {
                MessageBox.Show(Msg.Get(payload == null ? "nothing_installed" : "no_profiles"), "Leeward",
                    MessageBoxButtons.OK, MessageBoxIcon.Information);
                return ExitCode.Ok;
            }
            using (var form = new MainForm(payload, profiles, args.HasLook ? args.Look(null) : null))
            {
                if (args.RenderUi != null)
                {
                    if (args.RenderCustomize && payload != null) form.RenderCustomize(args.RenderUi); else form.Render(args.RenderUi);
                    return ExitCode.Ok;
                }
                Application.Run(form);
                return form.Code;
            }
        }
    }

    /// The one window: install (with a payload) or remove (without).
    internal sealed class MainForm : Form
    {
        readonly Payload payload;
        readonly List<ProfileEntry> profiles;
        readonly ComboBox profileBox = new ComboBox();
        readonly CheckedListBox profileList = new CheckedListBox();
        readonly Label status = new Label(), note = new Label(), detail = new Label(), single = new Label();
        readonly CheckBox recommended = new CheckBox();
        readonly LookSection look;
        readonly Look startLook;
        string shownProfile;
        readonly Button primary = new Button(), remove = new Button(), cancel = new Button();
        readonly float scale;
        public int Code = Setup.ExitCode.Ok;

        bool Installing { get { return payload != null; } }

        public MainForm(Payload payload, List<ProfileEntry> profiles, Look startLook)
        {
            this.payload = payload;
            this.profiles = profiles;
            this.startLook = startLook;
            using (var g = CreateGraphics()) scale = g.DpiX / 96f;
            Font = SystemFonts.MessageBoxFont;
            AutoScaleMode = AutoScaleMode.None;
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            MinimizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            AutoSize = true;
            AutoSizeMode = AutoSizeMode.GrowAndShrink;
            BackColor = SystemColors.Window;
            Text = Installing ? Msg.Get("title_setup", payload.Version) : Msg.Get("title_uninstall");
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch (Exception) { }

            int width = S(460);
            var layout = new TableLayoutPanel
            {
                ColumnCount = 1, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink,
                Padding = new Padding(S(24), S(20), S(24), S(16)),
            };
            Controls.Add(layout);

            var header = new FlowLayoutPanel { AutoSize = true, WrapContents = false, Margin = new Padding(0, 0, 0, S(12)) };
            if (Icon != null)
                header.Controls.Add(new PictureBox
                {
                    Image = new Icon(Icon, S(40), S(40)).ToBitmap(), SizeMode = PictureBoxSizeMode.Zoom,
                    Size = new Size(S(40), S(40)), Margin = new Padding(0, 0, S(12), 0),
                });
            header.Controls.Add(new Label
            {
                Text = Installing ? "Leeward " + payload.Version : Msg.Get("title_uninstall"),
                Font = new Font(Font.FontFamily, 15f), AutoSize = true, Margin = new Padding(0, S(6), 0, 0),
            });
            layout.Controls.Add(header);

            layout.Controls.Add(Wrapped(new Label(), Msg.Get(Installing ? "intro_setup" : "intro_uninstall"), width, S(4)));
            layout.Controls.Add(Wrapped(new Label { ForeColor = SystemColors.GrayText }, Msg.Get("independent"), width, S(16)));
            layout.Controls.Add(new Label
            {
                Text = Msg.Get(Installing ? "profile" : "profiles"), AutoSize = true,
                Font = new Font(Font, FontStyle.Bold), Margin = new Padding(0, 0, 0, S(4)),
            });

            if (Installing && profiles.Count == 1)
            {
                // One profile (the usual case): no choice to offer.
                layout.Controls.Add(Wrapped(single, Describe(profiles[0]), width, S(2)));
            }
            else if (Installing)
            {
                profileBox.DropDownStyle = ComboBoxStyle.DropDownList;
                profileBox.Width = width;
                profileBox.Margin = new Padding(0, 0, 0, S(4));
                foreach (var p in profiles) profileBox.Items.Add(Describe(p));
                profileBox.SelectedIndexChanged += delegate { UpdateView(); };
                layout.Controls.Add(profileBox);
            }
            else
            {
                profileList.Width = width;
                profileList.Height = S(22) * Math.Max(2, Math.Min(6, profiles.Count)) + S(4);
                profileList.CheckOnClick = true;
                profileList.IntegralHeight = false;
                profileList.Margin = new Padding(0, 0, 0, S(4));
                foreach (var p in profiles) profileList.Items.Add(Describe(p) + " – " + InstalledText(p), true);
                profileList.ItemCheck += delegate { BeginInvoke((MethodInvoker)UpdateView); };
                layout.Controls.Add(profileList);
            }

            status.ForeColor = SystemColors.GrayText;
            layout.Controls.Add(Wrapped(status, "", width, S(12)));

            if (Installing)
            {
                recommended.Text = Msg.Get("recommended");
                recommended.Checked = true;
                recommended.AutoSize = true;
                recommended.Margin = new Padding(0, 0, 0, 0);
                layout.Controls.Add(recommended);
                var whys = payload.Prefs.Where(p => !p.Required).Select(p => Msg.German ? p.WhyDe : p.Why).ToList();
                detail.ForeColor = SystemColors.GrayText;
                layout.Controls.Add(Wrapped(detail, Msg.Get("recommended_more", string.Join(" · ", whys)), width - S(18), S(12)));
                detail.Margin = new Padding(S(18), 0, 0, S(12));

                layout.Controls.Add(new Label
                {
                    Text = Msg.Get("look"), AutoSize = true,
                    Font = new Font(Font, FontStyle.Bold), Margin = new Padding(0, 0, 0, S(4)),
                });
                look = new LookSection(payload, width, S);
                layout.Controls.Add(look);
            }

            note.ForeColor = Color.FromArgb(0xA4, 0x26, 0x2C);
            layout.Controls.Add(Wrapped(note, "", width, S(8)));

            var buttons = new FlowLayoutPanel
            {
                FlowDirection = FlowDirection.RightToLeft, AutoSize = true, Width = width,
                Anchor = AnchorStyles.Right, WrapContents = false, Margin = new Padding(0, S(8), 0, 0),
            };
            foreach (var b in new[] { cancel, primary, remove })
            {
                b.AutoSize = true;
                b.MinimumSize = new Size(S(96), S(30));
                b.Margin = new Padding(S(8), 0, 0, 0);
                b.UseVisualStyleBackColor = true;
            }
            cancel.Text = Msg.Get("cancel");
            // DialogResult alone closes only a modal dialog; this window is the application.
            cancel.Click += delegate { Close(); };
            remove.Text = Msg.Get("remove");
            buttons.Controls.Add(cancel);
            buttons.Controls.Add(primary);
            if (Installing) buttons.Controls.Add(remove);
            layout.Controls.Add(buttons);
            AcceptButton = primary;
            CancelButton = cancel;
            primary.Click += delegate { Act(false); };
            remove.Click += delegate { Act(true); };

            if (Installing && profiles.Count > 1) profileBox.SelectedIndex = 0;
            UpdateView();
        }

        int S(int px) { return (int)Math.Round(px * scale); }

        static Label Wrapped(Label l, string text, int width, int bottom)
        {
            l.Text = text;
            l.AutoSize = true;
            l.MaximumSize = new Size(width, 0);
            l.Margin = new Padding(0, 0, 0, bottom);
            return l;
        }

        static string Describe(ProfileEntry p)
        {
            string tb = Profile.ThunderbirdVersion(p.Dir);
            return p.Name + (p.IsDefault ? " (" + Msg.Get("default") + ")" : "") + " – " + (tb == null ? Msg.Get("tb_unknown") : Msg.Get("tb", tb));
        }

        static string InstalledText(ProfileEntry p)
        {
            string v = Profile.InstalledVersion(p.Dir);
            return v == null ? Msg.Get("st_none") : Msg.Get("st_version", v);
        }

        /// The name of a fixed Thunderbird theme (it decides light or dark), or null.
        static string ThemeHint(string profile)
        {
            string path = Profile.Abs(profile, "prefs.js");
            string id = File.Exists(path) ? Prefs.Value(File.ReadAllBytes(path), "extensions.activeThemeID") : null;
            if (id == null) return null;
            id = id.Trim('"');
            if (id == "default-theme@mozilla.org") return null;
            if (id == "thunderbird-compact-dark@mozilla.org") return Msg.Get("theme_dark");
            if (id == "thunderbird-compact-light@mozilla.org") return Msg.Get("theme_light");
            return Msg.Get("theme_other");
        }

        ProfileEntry Selected
        {
            get
            {
                if (profiles.Count == 1) return profiles[0];
                return profileBox.SelectedIndex >= 0 ? profiles[profileBox.SelectedIndex] : null;
            }
        }

        /// Status line, warnings and button texts for the current selection.
        void UpdateView()
        {
            if (!Installing)
            {
                primary.Text = Msg.Get("remove");
                primary.Enabled = profileList.CheckedIndices.Count > 0;
                status.Text = "";
                note.Text = profiles.Any(p => Profile.IsRunning(p.Dir)) ? Msg.Get("running") : "";
                note.Visible = note.Text.Length > 0;
                return;
            }
            var sel = Selected;
            if (sel == null) { primary.Enabled = false; return; }
            string installed = Profile.InstalledVersion(sel.Dir);
            // The look shown is the profile's own (or the one from the command line).
            if (sel.Dir != shownProfile)
            {
                shownProfile = sel.Dir;
                look.Show(startLook ?? Look.Read(sel.Dir), ThemeHint(sel.Dir));
            }
            status.Text = InstalledText(sel);
            remove.Visible = installed != null;
            if (installed == null) primary.Text = Msg.Get("install");
            else if (installed == payload.Version) primary.Text = Msg.Get("reinstall");
            else primary.Text = Msg.Get("update");
            primary.Enabled = true;
            string tb = Profile.ThunderbirdVersion(sel.Dir);
            var warnings = new List<string>();
            if (Profile.IsRunning(sel.Dir)) warnings.Add(Msg.Get("close_tb"));
            if (tb == null) warnings.Add(Msg.Get("unknown_version"));
            else if (payload.Channel(tb) == null) warnings.Add(Msg.Get("unsupported", tb, payload.Version, payload.SupportedMajors()));
            note.Text = string.Join("\n", warnings);
            note.Visible = note.Text.Length > 0;
            // An existing install shows whether it has the recommended settings.
            if (installed != null)
            {
                try
                {
                    var st = State.Read(sel.Dir);
                    if (st != null) recommended.Checked = st.Prefs.Any(r => payload.Prefs.Any(p => !p.Required && p.Name == r.Name));
                }
                catch (SetupException) { }
            }
        }

        void Act(bool removing)
        {
            var results = new List<string>();
            try
            {
                if (Installing && !removing)
                {
                    var sel = Selected;
                    var opts = new InstallOptions { Recommended = recommended.Checked, InstallerName = "Leeward-Setup", Look = look.Value };
                    while (true)
                    {
                        try
                        {
                            results.Add(Format(Operations.Install(sel.Dir, payload, opts)));
                            break;
                        }
                        catch (SetupException e)
                        {
                            if (!Ask(e, ref opts.Force)) return;
                        }
                    }
                }
                else
                {
                    var targets = Installing
                        ? new List<ProfileEntry> { Selected }
                        : profileList.CheckedIndices.Cast<int>().Select(i => profiles[i]).ToList();
                    if (Installing && MessageBox.Show(this, Msg.Get("confirm_remove", targets[0].Name), Text,
                            MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
                    foreach (var t in targets)
                    {
                        bool force = false;
                        while (true)
                        {
                            try
                            {
                                results.Add((targets.Count > 1 ? t.Name + ": " : "") + Format(Operations.Uninstall(t.Dir)));
                                break;
                            }
                            catch (SetupException e)
                            {
                                if (!Ask(e, ref force)) return;
                            }
                        }
                    }
                }
            }
            catch (Exception e)
            {
                MessageBox.Show(this, Msg.Get("error", e.Message), Text, MessageBoxButtons.OK, MessageBoxIcon.Error);
                Code = Setup.ExitCode.Error;
                UpdateView();
                return;
            }
            MessageBox.Show(this, string.Join("\n\n", results), Text, MessageBoxButtons.OK, MessageBoxIcon.Information);
            Close();
        }

        /// Asks what to do about a refusal; true = try again (force set if the
        /// user confirmed an unsupported version or a downgrade).
        bool Ask(SetupException e, ref bool force)
        {
            if (e.Code == Setup.ExitCode.Running)
                return MessageBox.Show(this, e.Message, Text, MessageBoxButtons.RetryCancel, MessageBoxIcon.Warning) == DialogResult.Retry;
            if (e.Code == Setup.ExitCode.Unsupported || e.Code == Setup.ExitCode.Downgrade)
            {
                if (MessageBox.Show(this, e.Message + "\n\n" + Msg.Get("install_anyway"), Text, MessageBoxButtons.YesNo,
                        MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) return false;
                force = true;
                return true;
            }
            MessageBox.Show(this, e.Message, Text, MessageBoxButtons.OK, MessageBoxIcon.Error);
            return false;
        }

        static string Format(Result r)
        {
            return r.Notes.Count == 0 ? r.Message : r.Message + "\n\n" + string.Join("\n", r.Notes.Select(n => "• " + n));
        }

        /// Draws the window into a PNG without showing it (tests and docs).
        public void Render(string path) { RenderForm(this, path); }

        /// The Customize dialog for the selected profile, drawn the same way.
        public void RenderCustomize(string path)
        {
            using (var dlg = new CustomizeDialog(payload, startLook ?? Look.Read(Selected.Dir), ThemeHint(Selected.Dir), S))
                RenderForm(dlg, path);
        }

        static void RenderForm(Form form, string path)
        {
            form.StartPosition = FormStartPosition.Manual;
            form.Location = new Point(-32000, -32000);
            form.ShowInTaskbar = false;
            CreateHandles(form);
            form.PerformLayout();
            form.Size = form.PreferredSize;
            using (var bmp = new Bitmap(form.Width, form.Height))
            {
                form.DrawToBitmap(bmp, new Rectangle(Point.Empty, form.Size));
                bmp.Save(path, ImageFormat.Png);
            }
        }

        static void CreateHandles(Control c)
        {
            var h = c.Handle;
            foreach (Control child in c.Controls) CreateHandles(child);
        }
    }
}
