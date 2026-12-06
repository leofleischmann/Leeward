// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// Leeward installer core: everything that reads or changes a Thunderbird profile.
//
// The install record is specified at the State class below;
// tools/install.sh implements the same for Linux and macOS and must stay in
// step (tests/install runs one contract against both).
//
// Principles:
// - Files are edited as bytes, never decoded: whatever Leeward does not add
//   or remove stays byte-for-byte as it was (BOM, line endings, encoding).
// - Every change is recorded in chrome/leeward/state.tsv, so any later
//   uninstaller undoes exactly that, whatever Leeward version installed it.
// - Changes are written as one transaction: if a step fails, the profile is
//   put back as it was.
// - Nothing outside the profile folder is touched (no registry, no AppData).
//
// C# 5 on purpose: built with the compiler that ships with Windows
// (tools/build_exe.py), so building needs no download and the exe runs on every
// Windows 10 and 11 without installing a runtime.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Web.Script.Serialization;

namespace Leeward.Setup
{
    /// Byte helpers. Lines, prefs and imports are found by ASCII prefixes.
    internal static class Bytes
    {
        public static readonly byte[] Bom = { 0xEF, 0xBB, 0xBF };
        static readonly UTF8Encoding Utf8 = new UTF8Encoding(false);

        public static byte[] Of(string s) { return Utf8.GetBytes(s); }
        public static string Text(byte[] d, int start, int length) { return Utf8.GetString(d, start, length); }

        public static bool At(byte[] d, int i, byte[] p)
        {
            if (i < 0 || i + p.Length > d.Length) return false;
            for (int k = 0; k < p.Length; k++) if (d[i + k] != p[k]) return false;
            return true;
        }

        public static byte[] Splice(byte[] d, int start, int end, byte[] insert)
        {
            var r = new byte[d.Length - (end - start) + insert.Length];
            Buffer.BlockCopy(d, 0, r, 0, start);
            Buffer.BlockCopy(insert, 0, r, start, insert.Length);
            Buffer.BlockCopy(d, end, r, start + insert.Length, d.Length - end);
            return r;
        }

        public static bool Same(byte[] a, byte[] b)
        {
            if (a == null || b == null) return a == b;
            if (a.Length != b.Length) return false;
            for (int i = 0; i < a.Length; i++) if (a[i] != b[i]) return false;
            return true;
        }

        /// The file's line break ("\r\n" or "\n"), or null if it has none.
        public static string Eol(byte[] d)
        {
            int i = Array.IndexOf(d, (byte)'\n');
            if (i < 0) return null;
            return i > 0 && d[i - 1] == '\r' ? "\r\n" : "\n";
        }
    }

    internal struct Line
    {
        public int Start;  // first byte (after a BOM on the first line)
        public int End;    // end of the text, before the line break
        public int Next;   // start of the next line (= End when the file ends without a break)
    }

    internal static class Lines
    {
        public static List<Line> Split(byte[] d)
        {
            var list = new List<Line>();
            int s = Bytes.At(d, 0, Bytes.Bom) ? 3 : 0;
            while (s < d.Length)
            {
                int nl = Array.IndexOf(d, (byte)'\n', s);
                if (nl < 0) { list.Add(new Line { Start = s, End = d.Length, Next = d.Length }); break; }
                int end = nl > s && d[nl - 1] == '\r' ? nl - 1 : nl;
                list.Add(new Line { Start = s, End = end, Next = nl + 1 });
                s = nl + 1;
            }
            return list;
        }

        public static string Text(byte[] d, Line l) { return Bytes.Text(d, l.Start, l.End - l.Start); }

        /// Removes a line with its break. A last line without a break takes the
        /// break before it, so the file ends exactly as before the line was added.
        public static byte[] Remove(byte[] d, Line l)
        {
            if (l.Next == l.End && l.End == d.Length && l.Start > 0 && d[l.Start - 1] == '\n')
            {
                int s = l.Start - 1;
                if (s > 0 && d[s - 1] == '\r') s--;
                return Bytes.Splice(d, s, d.Length, new byte[0]);
            }
            return Bytes.Splice(d, l.Start, l.Next, new byte[0]);
        }

        /// Puts a line first (after a BOM and an @charset rule, which must stay
        /// first), so an @import line precedes every other rule as CSS requires.
        public static byte[] InsertFirst(byte[] d, string text, string defaultEol)
        {
            if (d == null || d.Length == 0) return Bytes.Of(text + defaultEol);
            string eol = Bytes.Eol(d) ?? defaultEol;
            int pos = Bytes.At(d, 0, Bytes.Bom) ? 3 : 0;
            var lines = Split(d);
            if (lines.Count > 0 && Text(d, lines[0]).TrimStart().StartsWith("@charset", StringComparison.Ordinal))
            {
                if (lines[0].Next == lines[0].End) return Bytes.Splice(d, d.Length, d.Length, Bytes.Of(eol + text));
                pos = lines[0].Next;
            }
            return Bytes.Splice(d, pos, pos, Bytes.Of(text + eol));
        }

        /// Removes the first line equal to text; if the user edited it, the
        /// first @import line that still loads the same url.
        public static byte[] RemoveImport(byte[] d, string text, out bool found)
        {
            found = false;
            if (d == null) return null;
            var lines = Split(d);
            foreach (var l in lines)
                if (Text(d, l) == text) { found = true; return Remove(d, l); }
            string url = UrlOf(text);
            if (url == null) return d;
            foreach (var l in lines)
            {
                string t = Text(d, l).Trim();
                if (t.StartsWith("@import", StringComparison.Ordinal) && t.Contains(url)) { found = true; return Remove(d, l); }
            }
            return d;
        }

        static string UrlOf(string importLine)
        {
            int a = importLine.IndexOf('"');
            int b = a < 0 ? -1 : importLine.IndexOf('"', a + 1);
            return b > a ? importLine.Substring(a, b - a + 1) : null;
        }
    }

    /// prefs.js and user.js lines: user_pref("name", value);
    internal static class Prefs
    {
        public const string Stylesheets = "toolkit.legacyUserProfileCustomizations.stylesheets";
        public const string OptionPrefix = "leeward.";
        public const string AppbarOption = "leeward.appbar-brand";

        static bool Is(string text, string name, bool prefixOnly)
        {
            string t = text.TrimStart();
            string p = "user_pref(\"" + name;
            if (!t.StartsWith(p, StringComparison.Ordinal)) return false;
            return prefixOnly || (t.Length > p.Length && t[p.Length] == '"');
        }

        public static bool Find(byte[] d, string name, out Line line)
        {
            line = new Line();
            if (d == null) return false;
            foreach (var l in Lines.Split(d))
                if (Is(Lines.Text(d, l), name, false)) { line = l; return true; }
            return false;
        }

        public static string LineText(byte[] d, string name)
        {
            Line l;
            return Find(d, name, out l) ? Lines.Text(d, l) : null;
        }

        /// The value as written (true, 2, "text"), or null if the pref is not set.
        public static string Value(byte[] d, string name)
        {
            string t = LineText(d, name);
            if (t == null) return null;
            int comma = t.IndexOf("\",", t.IndexOf('"') + 1, StringComparison.Ordinal);
            if (comma < 0) return null;
            string v = t.Substring(comma + 2).Trim();
            if (v.EndsWith(";")) v = v.Substring(0, v.Length - 1).TrimEnd();
            if (v.EndsWith(")")) v = v.Substring(0, v.Length - 1).TrimEnd();
            return v;
        }

        public static string Format(string name, string js) { return "user_pref(\"" + name + "\", " + js + ");"; }

        /// Replaces the pref's line in place, or appends it.
        public static byte[] SetLine(byte[] d, string name, string text, string defaultEol)
        {
            if (d == null) d = new byte[0];
            Line l;
            if (Find(d, name, out l)) return Bytes.Splice(d, l.Start, l.End, Bytes.Of(text));
            string eol = Bytes.Eol(d) ?? defaultEol;
            if (d.Length > 0 && d[d.Length - 1] != '\n') return Bytes.Splice(d, d.Length, d.Length, Bytes.Of(eol + text));
            return Bytes.Splice(d, d.Length, d.Length, Bytes.Of(text + eol));
        }

        public static byte[] Remove(byte[] d, string name)
        {
            Line l;
            while (d != null && Find(d, name, out l)) d = Lines.Remove(d, l);
            return d;
        }

        /// Removes every pref whose name starts with prefix; returns their names.
        public static byte[] RemovePrefix(byte[] d, string prefix, List<string> removed)
        {
            if (d == null) return null;
            bool again = true;
            while (again)
            {
                again = false;
                foreach (var l in Lines.Split(d))
                {
                    string t = Lines.Text(d, l);
                    if (!Is(t, prefix, true)) continue;
                    removed.Add(t.Trim());
                    d = Lines.Remove(d, l);
                    again = true;
                    break;
                }
            }
            return d;
        }

        public static bool Any(byte[] d)
        {
            if (d == null) return false;
            return Lines.Split(d).Any(l => Lines.Text(d, l).TrimStart().StartsWith("user_pref(", StringComparison.Ordinal));
        }
    }

    internal sealed class ImportRecord
    {
        public string File;     // e.g. chrome/userChrome.css
        public bool Created;    // the file did not exist before Leeward
        public string Line;     // the exact line Leeward added
    }

    internal sealed class PrefRecord
    {
        public string Name;
        public string Value;    // value Leeward set, as written in prefs.js
        public string Original; // the line before Leeward, null if the pref was not set
    }

    /// The install record, chrome/leeward/state.tsv: UTF-8, one record per
    /// line, fields separated by tabs (the last field may contain tabs), "#"
    /// starts a comment.
    ///   leeward-state  format                   format number, 1
    ///   version        version                  installed Leeward version
    ///   installer      name and version         what wrote the record
    ///   installed      time (UTC)               first install, kept across updates
    ///   chrome-dir     created|existed          a created chrome folder goes once empty
    ///   prefs-file     created|existed          a created prefs.js goes if no pref is left
    ///   import         created|existed, file, line   the line added first in the file;
    ///                                                a created file goes once empty
    ///   pref           name, value, original line or "-"   the value Leeward set and the
    ///                  line before; on removal the original comes back unless the user
    ///                  changed the value since
    /// The user's own settings (colours, shape) live in the folder's custom.css
    /// and go with the folder. A new format number is needed only when an older
    /// uninstaller could no longer undo an install correctly; older uninstallers
    /// refuse newer formats, newer ones read every older format.
    internal sealed class State
    {
        public const int Format = 1;
        public const string Folder = "chrome/leeward";
        public const string FileName = "state.tsv";

        public string Version = "";
        public string Installer = "";
        public string Installed = "";
        public bool ChromeCreated;
        public bool PrefsCreated;
        public readonly List<ImportRecord> Imports = new List<ImportRecord>();
        public readonly List<PrefRecord> Prefs = new List<PrefRecord>();

        public static string PathIn(string profile) { return Profile.Abs(profile, Folder + "/" + FileName); }

        public ImportRecord Import(string file)
        {
            return Imports.FirstOrDefault(i => string.Equals(i.File, file, StringComparison.OrdinalIgnoreCase));
        }

        public PrefRecord Pref(string name) { return Prefs.FirstOrDefault(p => p.Name == name); }

        public static State Read(string profile)
        {
            string path = PathIn(profile);
            if (!File.Exists(path)) return null;
            var st = new State();
            bool header = false;
            foreach (var raw in File.ReadAllText(path, Encoding.UTF8).Split('\n'))
            {
                string line = raw.TrimEnd('\r');
                if (line.Length == 0 || line[0] == '#') continue;
                string[] f = line.Split(new[] { '\t' }, 5);
                switch (f[0])
                {
                    case "leeward-state":
                        int format;
                        if (f.Length < 2 || !int.TryParse(f[1], out format)) throw new SetupException(Msg.Get("state_broken", path));
                        if (format > Format) throw new SetupException(Msg.Get("state_newer", path));
                        header = true;
                        break;
                    case "version": st.Version = Field(f, 1); break;
                    case "installer": st.Installer = Field(f, 1); break;
                    case "installed": st.Installed = Field(f, 1); break;
                    case "chrome-dir": st.ChromeCreated = Field(f, 1) == "created"; break;
                    case "prefs-file": st.PrefsCreated = Field(f, 1) == "created"; break;
                    case "import":
                        st.Imports.Add(new ImportRecord { Created = Field(f, 1) == "created", File = Field(f, 2), Line = Rest(line, 3) });
                        break;
                    case "pref":
                        string orig = Rest(line, 3);
                        st.Prefs.Add(new PrefRecord { Name = Field(f, 1), Value = Field(f, 2), Original = orig == "-" ? null : orig });
                        break;
                    default:
                        throw new SetupException(Msg.Get("state_broken", path));
                }
            }
            if (!header) throw new SetupException(Msg.Get("state_broken", path));
            return st;
        }

        static string Field(string[] f, int i) { return i < f.Length ? f[i] : ""; }

        /// The rest of the line from field i on (may contain tabs).
        static string Rest(string line, int i)
        {
            int pos = 0;
            for (int k = 0; k < i; k++)
            {
                pos = line.IndexOf('\t', pos);
                if (pos < 0) return "";
                pos++;
            }
            return line.Substring(pos);
        }

        public byte[] Serialize()
        {
            var sb = new StringBuilder();
            sb.Append("# Leeward install record: what its installer changed in this profile, so that any\n");
            sb.Append("# Leeward uninstaller can undo exactly that. Do not edit.\n");
            sb.Append("leeward-state\t").Append(Format).Append('\n');
            sb.Append("version\t").Append(Version).Append('\n');
            sb.Append("installer\t").Append(Installer).Append('\n');
            sb.Append("installed\t").Append(Installed).Append('\n');
            sb.Append("chrome-dir\t").Append(ChromeCreated ? "created" : "existed").Append('\n');
            sb.Append("prefs-file\t").Append(PrefsCreated ? "created" : "existed").Append('\n');
            foreach (var i in Imports)
                sb.Append("import\t").Append(i.Created ? "created" : "existed").Append('\t').Append(i.File).Append('\t').Append(i.Line).Append('\n');
            foreach (var p in Prefs)
                sb.Append("pref\t").Append(p.Name).Append('\t').Append(p.Value).Append('\t').Append(p.Original ?? "-").Append('\n');
            return Bytes.Of(sb.ToString());
        }
    }

    internal sealed class SetupException : Exception
    {
        public readonly int Code;
        public SetupException(string message) : base(message) { Code = 1; }
        public SetupException(string message, int code) : base(message) { Code = code; }
    }

    internal static class ExitCode
    {
        public const int Ok = 0, Error = 1, Usage = 2, Running = 3, Unsupported = 4, Downgrade = 5;
    }

    /// Profile paths and what Thunderbird says about a profile.
    internal static class Profile
    {
        public static string Abs(string profile, string rel) { return Path.Combine(profile, rel.Replace('/', Path.DirectorySeparatorChar)); }

        /// Thunderbird holds parent.lock open without sharing while it uses the
        /// profile (also when it only runs in the notification area).
        public static bool IsRunning(string profile)
        {
            string lockFile = Path.Combine(profile, "parent.lock");
            if (!File.Exists(lockFile)) return false;
            try
            {
                using (new FileStream(lockFile, FileMode.Open, FileAccess.Read, FileShare.None)) { }
                return false;
            }
            catch (IOException) { return true; }
            catch (UnauthorizedAccessException) { return false; }
        }

        /// The Thunderbird version that will open the profile next: the
        /// installed program (application.ini in LastPlatformDir), else the
        /// version that used the profile last.
        public static string ThunderbirdVersion(string profile)
        {
            var compat = Ini.Read(Path.Combine(profile, "compatibility.ini"));
            string dir = Ini.Get(compat, "Compatibility", "LastPlatformDir");
            if (!string.IsNullOrEmpty(dir))
            {
                var app = Ini.Read(Path.Combine(dir, "application.ini"));
                string v = Ini.Get(app, "App", "Version");
                if (!string.IsNullOrEmpty(v)) return v;
            }
            string last = Ini.Get(compat, "Compatibility", "LastVersion");
            return string.IsNullOrEmpty(last) ? null : last.Split('_')[0];
        }

        /// The installed Leeward version, "?" for a damaged record, null if none.
        public static string InstalledVersion(string profile)
        {
            try
            {
                var st = State.Read(profile);
                return st == null ? null : st.Version;
            }
            catch (SetupException) { return "?"; }
        }
    }

    internal sealed class ProfileEntry
    {
        public string Name;
        public string Dir;
        public bool IsDefault;
    }

    internal static class Ini
    {
        public static List<KeyValuePair<string, Dictionary<string, string>>> Read(string path)
        {
            var result = new List<KeyValuePair<string, Dictionary<string, string>>>();
            if (!File.Exists(path)) return result;
            Dictionary<string, string> current = null;
            foreach (var raw in File.ReadAllLines(path, Encoding.UTF8))
            {
                string line = raw.Trim();
                if (line.Length == 0 || line[0] == ';' || line[0] == '#') continue;
                if (line[0] == '[' && line.EndsWith("]"))
                {
                    current = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
                    result.Add(new KeyValuePair<string, Dictionary<string, string>>(line.Substring(1, line.Length - 2), current));
                    continue;
                }
                int eq = line.IndexOf('=');
                if (current != null && eq > 0) current[line.Substring(0, eq).Trim()] = line.Substring(eq + 1).Trim();
            }
            return result;
        }

        public static string Get(List<KeyValuePair<string, Dictionary<string, string>>> ini, string section, string key)
        {
            foreach (var s in ini)
            {
                string v;
                if (string.Equals(s.Key, section, StringComparison.OrdinalIgnoreCase) && s.Value.TryGetValue(key, out v)) return v;
            }
            return null;
        }
    }

    internal static class Thunderbird
    {
        public static string DefaultRoot()
        {
            return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "Thunderbird");
        }

        /// Profiles from profiles.ini. The default is the one the installed
        /// Thunderbird opens ([Install...] Default=, also in installs.ini),
        /// else the one marked Default=1.
        public static List<ProfileEntry> Profiles(string root)
        {
            var ini = Ini.Read(Path.Combine(root, "profiles.ini"));
            string installDefault = null;
            foreach (var s in ini)
                if (s.Key.StartsWith("Install", StringComparison.OrdinalIgnoreCase) && s.Value.ContainsKey("Default"))
                {
                    installDefault = s.Value["Default"];
                    break;
                }
            if (installDefault == null)
                foreach (var s in Ini.Read(Path.Combine(root, "installs.ini")))
                    if (s.Value.ContainsKey("Default")) { installDefault = s.Value["Default"]; break; }

            var list = new List<ProfileEntry>();
            foreach (var s in ini)
            {
                if (!s.Key.StartsWith("Profile", StringComparison.OrdinalIgnoreCase)) continue;
                string rel;
                if (!s.Value.TryGetValue("Path", out rel) || rel.Length == 0) continue;
                string isRel;
                bool relative = !s.Value.TryGetValue("IsRelative", out isRel) || isRel == "1";
                string dir = relative ? Path.Combine(root, rel.Replace('/', Path.DirectorySeparatorChar)) : rel;
                if (!Directory.Exists(dir)) continue;
                string name;
                s.Value.TryGetValue("Name", out name);
                string def;
                bool isDefault = installDefault != null
                    ? string.Equals(rel.Replace('\\', '/'), installDefault.Replace('\\', '/'), StringComparison.OrdinalIgnoreCase)
                    : s.Value.TryGetValue("Default", out def) && def == "1";
                list.Add(new ProfileEntry { Name = string.IsNullOrEmpty(name) ? Path.GetFileName(dir) : name, Dir = Path.GetFullPath(dir), IsDefault = isDefault });
            }
            return list.OrderByDescending(p => p.IsDefault).ToList();
        }
    }

    internal sealed class PrefSpec
    {
        public string Name;
        public string Js;      // value as written in prefs.js
        public bool Required;
        public string Why;     // short label, English
        public string WhyDe;   // short label, German
    }

    /// What a Setup exe installs: the build manifest and files embedded by
    /// tools/build_exe.py. Everything version-specific comes from here, so a
    /// new Leeward or Thunderbird version needs no change in this code.
    internal sealed class Payload
    {
        public string Version;
        public readonly List<KeyValuePair<string, string>> Imports = new List<KeyValuePair<string, string>>();
        public readonly List<KeyValuePair<string, byte[]>> Files = new List<KeyValuePair<string, byte[]>>();
        public readonly List<PrefSpec> Prefs = new List<PrefSpec>();
        /// Channels with the versions they list (label, versions).
        public readonly List<KeyValuePair<string, HashSet<string>>> Channels = new List<KeyValuePair<string, HashSet<string>>>();
        public readonly List<int> Majors = new List<int>();
        /// The channel that takes every other version from its lowest major on (null: none).
        public string NewerLabel;
        public int NewerFrom;
        public readonly List<KeyValuePair<string, string>> Options = new List<KeyValuePair<string, string>>();
        /// The design's brand ramp ("brand-20" -> "#082338" ...), for the user's own accent.
        public readonly List<KeyValuePair<string, string>> Brand = new List<KeyValuePair<string, string>>();
        /// The folder's files that belong to the user once installed (custom.css).
        public readonly HashSet<string> UserFiles = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

        public byte[] DefaultCustomCss { get { return Files.First(f => f.Key == CustomCss.FileName).Value; } }

        public static Payload Load()
        {
            var asm = Assembly.GetExecutingAssembly();
            var p = new Payload();
            var json = (Dictionary<string, object>)new JavaScriptSerializer { MaxJsonLength = int.MaxValue }
                .DeserializeObject(Encoding.UTF8.GetString(Resource(asm, "leeward-build.json")));
            if (Convert.ToInt32(json["schema"], CultureInfo.InvariantCulture) != 3)
                throw new SetupException("payload schema");
            p.Version = (string)json["version"];
            foreach (Dictionary<string, object> i in (object[])json["imports"])
                p.Imports.Add(new KeyValuePair<string, string>((string)i["file"], (string)i["line"]));
            foreach (string f in (object[])json["files"])
                p.Files.Add(new KeyValuePair<string, byte[]>(f, Resource(asm, "files/" + f)));
            foreach (Dictionary<string, object> pr in (object[])json["prefs"])
                p.Prefs.Add(new PrefSpec
                {
                    Name = (string)pr["name"], Js = (string)pr["js"], Required = (string)pr["kind"] == "required",
                    Why = (string)pr["why"], WhyDe = (string)pr["why_de"],
                });
            foreach (Dictionary<string, object> c in (object[])json["channels"])
            {
                var majors = ((object[])c["majors"]).Select(m => Convert.ToInt32(m, CultureInfo.InvariantCulture)).ToList();
                if (c.ContainsKey("newer") && (bool)c["newer"])
                {
                    p.NewerLabel = (string)c["label"];
                    p.NewerFrom = majors.Min();
                    continue;
                }
                p.Channels.Add(new KeyValuePair<string, HashSet<string>>((string)c["label"],
                    new HashSet<string>(((object[])c["gate_versions"]).Cast<string>())));
                p.Majors.AddRange(majors);
            }
            foreach (Dictionary<string, object> o in (object[])json["options"])
                p.Options.Add(new KeyValuePair<string, string>((string)o["pref"], (string)o["description"]));
            foreach (Dictionary<string, object> b in (object[])json["brand"])
                p.Brand.Add(new KeyValuePair<string, string>((string)b["name"], (string)b["value"]));
            foreach (string f in (object[])json["user_files"]) p.UserFiles.Add(f);
            return p;
        }

        static byte[] Resource(Assembly asm, string name)
        {
            // Embedded gzip-compressed by tools/build_exe.py.
            using (var s = asm.GetManifestResourceStream(name))
            {
                if (s == null) throw new SetupException("payload: " + name);
                using (var gz = new GZipStream(s, CompressionMode.Decompress))
                {
                    var ms = new MemoryStream();
                    gz.CopyTo(ms);
                    return ms.ToArray();
                }
            }
        }

        /// Label of the channel whose version gate accepts the version, or
        /// null: a channel that lists it, else the channel that takes newer
        /// versions, from its lowest major on (as tools/build.py gates them).
        public string Channel(string tbVersion)
        {
            if (tbVersion == null) return null;
            foreach (var c in Channels) if (c.Value.Contains(tbVersion)) return c.Key;
            int major;
            if (NewerLabel != null && int.TryParse(tbVersion.Split('.')[0], NumberStyles.None, CultureInfo.InvariantCulture, out major)
                && major >= NewerFrom)
                return NewerLabel;
            return null;
        }

        /// The supported versions for messages, e.g. "153, 161 or newer".
        public string SupportedMajors()
        {
            var parts = Majors.Distinct().OrderBy(m => m).Select(m => m.ToString(CultureInfo.InvariantCulture)).ToList();
            if (NewerLabel != null) parts.Add(Msg.Get("or_newer", NewerFrom));
            return string.Join(", ", parts);
        }
    }

    /// Pending changes to files in the profile, written by Commit() as one
    /// transaction.
    internal sealed class Changes
    {
        readonly string profile;
        readonly Dictionary<string, byte[]> files = new Dictionary<string, byte[]>(StringComparer.OrdinalIgnoreCase);
        readonly List<string> order = new List<string>();
        public Dictionary<string, byte[]> Folder;      // wanted content of chrome/leeward, null = remove it
        public bool KeepFolder = true;                 // false: remove chrome/leeward
        public readonly List<string> CleanupFiles = new List<string>(); // removed after a successful commit
        public readonly List<string> CleanupDirs = new List<string>();
        public bool RemoveChromeIfEmpty;

        public Changes(string profile) { this.profile = profile; }

        public byte[] Read(string rel)
        {
            byte[] b;
            if (files.TryGetValue(rel, out b)) return b;
            string p = Profile.Abs(profile, rel);
            return File.Exists(p) ? File.ReadAllBytes(p) : null;
        }

        public void Write(string rel, byte[] content)
        {
            if (!files.ContainsKey(rel)) order.Add(rel);
            files[rel] = content;
        }

        /// Writes everything or nothing. Returns false if nothing had to change.
        public bool Commit()
        {
            var pending = new List<KeyValuePair<string, byte[]>>();
            foreach (var rel in order)
            {
                string p = Profile.Abs(profile, rel);
                byte[] disk = File.Exists(p) ? File.ReadAllBytes(p) : null;
                if (!Bytes.Same(disk, files[rel])) pending.Add(new KeyValuePair<string, byte[]>(rel, files[rel]));
            }
            string folder = Profile.Abs(profile, State.Folder);
            bool folderChanges = KeepFolder ? !FolderEquals(folder, Folder) : Directory.Exists(folder);
            if (pending.Count == 0 && !folderChanges && CleanupFiles.All(f => !File.Exists(Profile.Abs(profile, f)))
                && CleanupDirs.All(d => !Directory.Exists(Profile.Abs(profile, d))))
                return false;

            string chrome = Profile.Abs(profile, "chrome");
            bool chromeMade = false;
            string staging = folder + ".new", previous = folder + ".old";
            var done = new List<KeyValuePair<string, byte[]>>(); // rel -> content before
            bool swapped = false;
            try
            {
                if (!Directory.Exists(chrome) && (KeepFolder || pending.Any(x => x.Value != null && x.Key.StartsWith("chrome/"))))
                {
                    Directory.CreateDirectory(chrome);
                    chromeMade = true;
                }
                if (KeepFolder && folderChanges)
                {
                    if (Directory.Exists(staging)) Directory.Delete(staging, true);
                    foreach (var f in Folder)
                    {
                        string p = Path.Combine(staging, f.Key.Replace('/', Path.DirectorySeparatorChar));
                        Directory.CreateDirectory(Path.GetDirectoryName(p));
                        File.WriteAllBytes(p, f.Value);
                    }
                }
                foreach (var change in pending)
                {
                    string p = Profile.Abs(profile, change.Key);
                    byte[] before = File.Exists(p) ? File.ReadAllBytes(p) : null;
                    WriteFile(p, change.Value);
                    done.Add(new KeyValuePair<string, byte[]>(change.Key, before));
                }
                if (folderChanges)
                {
                    if (Directory.Exists(previous)) Directory.Delete(previous, true);
                    if (Directory.Exists(folder)) Directory.Move(folder, previous);
                    swapped = true;
                    if (KeepFolder) Directory.Move(staging, folder);
                }
            }
            catch
            {
                for (int i = done.Count - 1; i >= 0; i--)
                {
                    try { WriteFile(Profile.Abs(profile, done[i].Key), done[i].Value); } catch { }
                }
                try
                {
                    if (swapped && !Directory.Exists(folder) && Directory.Exists(previous)) Directory.Move(previous, folder);
                    if (Directory.Exists(staging)) Directory.Delete(staging, true);
                    if (chromeMade && Directory.Exists(chrome) && !Directory.EnumerateFileSystemEntries(chrome).Any()) Directory.Delete(chrome);
                }
                catch { }
                throw;
            }

            // Committed. Leftovers are only reported: the profile is consistent.
            var problems = new List<string>();
            TryDelete(previous, true, problems);
            foreach (var f in CleanupFiles) TryDelete(Profile.Abs(profile, f), false, problems);
            foreach (var d in CleanupDirs) TryDelete(Profile.Abs(profile, d), true, problems);
            if (RemoveChromeIfEmpty && Directory.Exists(chrome) && !Directory.EnumerateFileSystemEntries(chrome).Any())
                TryDelete(chrome, true, problems);
            Leftovers = problems;
            return true;
        }

        public List<string> Leftovers = new List<string>();

        static void TryDelete(string path, bool dir, List<string> problems)
        {
            try
            {
                if (dir && Directory.Exists(path)) Directory.Delete(path, true);
                else if (!dir && File.Exists(path)) File.Delete(path);
            }
            catch (Exception) { problems.Add(path); }
        }

        /// Writes through a temporary file, so a crash never leaves half a file.
        static void WriteFile(string path, byte[] content)
        {
            if (content == null)
            {
                if (File.Exists(path)) File.Delete(path);
                return;
            }
            string tmp = path + ".leeward-tmp";
            File.WriteAllBytes(tmp, content);
            try
            {
                if (File.Exists(path)) File.Replace(tmp, path, null);
                else File.Move(tmp, path);
            }
            finally
            {
                if (File.Exists(tmp)) File.Delete(tmp);
            }
        }

        static bool FolderEquals(string folder, Dictionary<string, byte[]> wanted)
        {
            if (!Directory.Exists(folder)) return wanted == null;
            if (wanted == null) return false;
            var present = Directory.GetFiles(folder, "*", SearchOption.AllDirectories)
                .Select(f => f.Substring(folder.Length + 1).Replace(Path.DirectorySeparatorChar, '/')).ToList();
            if (present.Count != wanted.Count) return false;
            foreach (var f in present)
            {
                byte[] w;
                if (!wanted.TryGetValue(f, out w) || !Bytes.Same(w, File.ReadAllBytes(Path.Combine(folder, f.Replace('/', Path.DirectorySeparatorChar))))) return false;
            }
            return true;
        }
    }

    internal static class PrefsExt
    {
        public static bool Find(byte[] d, string name) { Line l; return Prefs.Find(d, name, out l); }
    }

    internal sealed class Result
    {
        public bool Changed;
        public string Message = "";
        public readonly List<string> Notes = new List<string>();
    }

    internal sealed class InstallOptions
    {
        public bool Recommended = true;
        public bool Force;          // unsupported Thunderbird version, downgrade
        public string InstallerName = "setup";
        public Look Look;           // the user's own look; null keeps the installed one
    }

    internal static class Operations
    {
        static string Eol(byte[] d, string fallback) { return d == null ? fallback : (Bytes.Eol(d) ?? fallback); }

        static void EnsureClosed(string profile)
        {
            if (Profile.IsRunning(profile)) throw new SetupException(Msg.Get("running"), ExitCode.Running);
        }

        public static Result Install(string profile, Payload payload, InstallOptions opts)
        {
            if (!Directory.Exists(profile)) throw new SetupException(Msg.Get("no_profile_dir", profile));
            EnsureClosed(profile);
            var result = new Result();
            string tb = Profile.ThunderbirdVersion(profile);
            if (tb == null && !opts.Force)
                throw new SetupException(Msg.Get("unknown_version"), ExitCode.Unsupported);
            if (tb != null && payload.Channel(tb) == null && !opts.Force)
                throw new SetupException(Msg.Get("unsupported", tb, payload.Version, payload.SupportedMajors()), ExitCode.Unsupported);

            var changes = new Changes(profile);
            State old = State.Read(profile);
            if (old != null && CompareVersions(old.Version, payload.Version) > 0 && !opts.Force)
                throw new SetupException(Msg.Get("downgrade", old.Version, payload.Version), ExitCode.Downgrade);

            var st = new State
            {
                Version = payload.Version,
                Installer = opts.InstallerName + " " + payload.Version,
                Installed = old != null ? old.Installed : DateTime.UtcNow.ToString("yyyy-MM-dd'T'HH:mm:ss'Z'", CultureInfo.InvariantCulture),
                ChromeCreated = old != null ? old.ChromeCreated : !Directory.Exists(Profile.Abs(profile, "chrome")),
            };

            // Stylesheets: one @import line each, first in the file.
            foreach (var imp in payload.Imports)
            {
                byte[] content = changes.Read(imp.Key);
                var rec = old == null ? null : old.Import(imp.Key);
                bool created;
                if (rec != null)
                {
                    bool found;
                    created = rec.Created || content == null;
                    if (rec.Line != imp.Value || !Lines.Split(content ?? new byte[0]).Any(l => Lines.Text(content, l) == imp.Value))
                    {
                        content = Lines.RemoveImport(content, rec.Line, out found);
                        content = Lines.InsertFirst(content, imp.Value, "\n");
                    }
                }
                else
                {
                    created = content == null;
                    content = Lines.InsertFirst(content, imp.Value, "\n");
                }
                changes.Write(imp.Key, content);
                st.Imports.Add(new ImportRecord { File = imp.Key, Created = created, Line = imp.Value });
            }
            if (old != null)
                foreach (var rec in old.Imports.Where(r => !payload.Imports.Any(i => string.Equals(i.Key, r.File, StringComparison.OrdinalIgnoreCase))))
                    UndoImport(changes, rec);

            // Prefs in prefs.js, set once: the user may change them later in
            // Thunderbird. A pref the user's own user.js sets is left to it.
            byte[] prefs = changes.Read("prefs.js");
            byte[] userJs = changes.Read("user.js");
            string eol = Eol(prefs, "\r\n");
            st.PrefsCreated = old != null ? old.PrefsCreated : prefs == null;
            var wanted = payload.Prefs.Where(p => p.Required || opts.Recommended).ToList();
            // Light/dark and density of the user's look are Thunderbird's prefs,
            // recorded like the others. Without a new look they stay as recorded.
            if (opts.Look != null)
                wanted.AddRange(opts.Look.ThunderbirdPrefs().Select(t => new PrefSpec { Name = t.Key, Js = t.Value }));
            else if (old != null)
                wanted.AddRange(old.Prefs.Where(r => Look.ThunderbirdPrefNames.Contains(r.Name))
                    .Select(r => new PrefSpec { Name = r.Name, Js = r.Value }));
            foreach (var spec in wanted.Where(p => PrefsExt.Find(userJs, p.Name)))
            {
                if (spec.Required && Prefs.Value(userJs, spec.Name) != spec.Js) result.Notes.Add(Msg.Get("userjs_blocks", spec.Name));
            }
            wanted = wanted.Where(p => !PrefsExt.Find(userJs, p.Name)).ToList();
            if (old != null)
                foreach (var rec in old.Prefs)
                {
                    var spec = wanted.FirstOrDefault(w => w.Name == rec.Name);
                    if (spec == null) { prefs = UndoPref(prefs, rec, eol, result.Notes); continue; }
                    string cur = Prefs.Value(prefs, rec.Name);
                    if (cur == rec.Value && spec.Js != rec.Value)
                    {
                        prefs = Prefs.SetLine(prefs, rec.Name, Prefs.Format(rec.Name, spec.Js), eol);
                        st.Prefs.Add(new PrefRecord { Name = rec.Name, Value = spec.Js, Original = rec.Original });
                    }
                    else st.Prefs.Add(rec);
                }
            foreach (var spec in wanted.Where(w => st.Pref(w.Name) == null))
            {
                st.Prefs.Add(new PrefRecord { Name = spec.Name, Value = spec.Js, Original = Prefs.LineText(prefs, spec.Name) });
                prefs = Prefs.SetLine(prefs, spec.Name, Prefs.Format(spec.Name, spec.Js), eol);
            }
            // The look's options (app bar, flat, contrast, folder icons) are
            // Leeward's prefs: set when not the default, removed otherwise; they
            // go when Leeward goes.
            if (opts.Look != null)
            {
                foreach (var o in opts.Look.OptionPrefs())
                    prefs = o.Value == null ? Prefs.Remove(prefs, o.Key) : Prefs.SetLine(prefs, o.Key, Prefs.Format(o.Key, o.Value), eol);
                if (prefs != null && prefs.Length == 0 && st.PrefsCreated) prefs = null;
            }
            if (prefs != null) changes.Write("prefs.js", prefs);

            // Leeward's own folder: the stylesheets, the user's look and the record.
            // custom.css is the user's: kept unless a new look was chosen.
            var folder = new Dictionary<string, byte[]>(StringComparer.OrdinalIgnoreCase);
            foreach (var f in payload.Files)
            {
                string installed = Profile.Abs(profile, State.Folder + "/" + f.Key);
                if (f.Key == CustomCss.FileName && opts.Look != null) folder[f.Key] = opts.Look.Css(payload);
                else if (payload.UserFiles.Contains(f.Key) && File.Exists(installed)) folder[f.Key] = File.ReadAllBytes(installed);
                else folder[f.Key] = f.Value;
            }
            folder[State.FileName] = st.Serialize();
            changes.Folder = folder;

            result.Changed = changes.Commit();
            result.Notes.AddRange(changes.Leftovers.Select(l => Msg.Get("leftover", l)));
            if (!result.Changed) result.Message = Msg.Get("up_to_date", payload.Version);
            else if (old == null) result.Message = Msg.Get("installed", payload.Version);
            else result.Message = Msg.Get("updated", old.Version, payload.Version);
            return result;
        }

        public static Result Uninstall(string profile)
        {
            if (!Directory.Exists(profile)) throw new SetupException(Msg.Get("no_profile_dir", profile));
            EnsureClosed(profile);
            var result = new Result();
            var changes = new Changes(profile);
            State st = State.Read(profile);
            string folder = Profile.Abs(profile, State.Folder);
            if (st == null)
            {
                if (!Directory.Exists(folder)) { result.Message = Msg.Get("not_installed"); return result; }
                // The folder without its record (deleted by hand): remove what can
                // be recognised; files and the chrome folder go if nothing else is left.
                st = new State { ChromeCreated = true, Version = "?" };
                foreach (var sheet in new[] { "chrome/userChrome.css", "chrome/userContent.css" })
                {
                    byte[] d = changes.Read(sheet);
                    if (d == null) continue;
                    foreach (var l in Lines.Split(d))
                    {
                        string t = Lines.Text(d, l).Trim();
                        if (t.StartsWith("@import", StringComparison.Ordinal) && t.Contains("\"leeward/"))
                            st.Imports.Add(new ImportRecord { File = sheet, Line = Lines.Text(d, l), Created = true });
                    }
                }
                result.Notes.Add(Msg.Get("no_record"));
            }

            foreach (var rec in st.Imports) UndoImport(changes, rec);

            byte[] prefs = changes.Read("prefs.js");
            if (prefs != null)
            {
                string eol = Eol(prefs, "\r\n");
                foreach (var rec in st.Prefs) prefs = UndoPref(prefs, rec, eol, result.Notes);
                var removed = new List<string>();
                prefs = Prefs.RemovePrefix(prefs, Prefs.OptionPrefix, removed);
                if (st.PrefsCreated && !Prefs.Any(prefs)) prefs = null;
                changes.Write("prefs.js", prefs);
            }
            changes.KeepFolder = false;
            // Left by an install that was cut off (power loss) between its steps.
            changes.CleanupDirs.Add(State.Folder + ".new");
            changes.CleanupDirs.Add(State.Folder + ".old");
            changes.RemoveChromeIfEmpty = st.ChromeCreated;
            result.Changed = changes.Commit();
            result.Notes.AddRange(changes.Leftovers.Select(l => Msg.Get("leftover", l)));
            result.Message = Msg.Get("removed", st.Version);
            return result;
        }

        /// Removes Leeward's line. A file Leeward created goes once it is empty again.
        static void UndoImport(Changes changes, ImportRecord rec)
        {
            byte[] content = changes.Read(rec.File);
            if (content == null) return;
            bool found;
            content = Lines.RemoveImport(content, rec.Line, out found);
            if (rec.Created && content.Length == 0) content = null;
            changes.Write(rec.File, content);
        }

        /// Puts a pref back as it was before Leeward, unless the user has
        /// changed it since. Missing means Thunderbird dropped it (a value equal
        /// to its default is not stored), so the original comes back.
        static byte[] UndoPref(byte[] prefs, PrefRecord rec, string eol, List<string> notes)
        {
            string cur = Prefs.Value(prefs, rec.Name);
            if (cur == null || cur == rec.Value)
                return rec.Original == null ? Prefs.Remove(prefs, rec.Name) : Prefs.SetLine(prefs, rec.Name, rec.Original, eol);
            notes.Add(Msg.Get("kept_pref", rec.Name, cur));
            return prefs;
        }

        public static int CompareVersions(string a, string b)
        {
            var pa = (a ?? "").Split('.');
            var pb = (b ?? "").Split('.');
            for (int i = 0; i < Math.Max(pa.Length, pb.Length); i++)
            {
                int x, y;
                int.TryParse(i < pa.Length ? pa[i] : "0", NumberStyles.Integer, CultureInfo.InvariantCulture, out x);
                int.TryParse(i < pb.Length ? pb[i] : "0", NumberStyles.Integer, CultureInfo.InvariantCulture, out y);
                if (x != y) return x.CompareTo(y);
            }
            return 0;
        }
    }
}
