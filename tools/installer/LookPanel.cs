// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// The look in the setup window: "as it comes" or "my own", a one-line summary
// and the Customize dialog with every setting and a live preview.
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Linq;
using System.Windows.Forms;

namespace Leeward.Setup
{
    /// The part of the main window: two choices, the summary, "Customize...".
    internal sealed class LookSection : TableLayoutPanel
    {
        readonly Payload payload;
        readonly Func<int, int> S;
        readonly RadioButton standard = new RadioButton(), custom = new RadioButton();
        readonly Label summary = new Label();
        readonly Button customize = new Button();
        Look own = new Look();
        string themeHint;
        bool quiet;

        public LookSection(Payload payload, int width, Func<int, int> scale)
        {
            this.payload = payload;
            S = scale;
            ColumnCount = 1;
            AutoSize = true;
            AutoSizeMode = AutoSizeMode.GrowAndShrink;
            Margin = new Padding(0, 0, 0, S(8));
            standard.Text = Msg.Get("look_standard");
            custom.Text = Msg.Get("look_custom");
            foreach (var r in new[] { standard, custom })
            {
                r.AutoSize = true;
                r.Margin = new Padding(0, 0, 0, S(2));
                Controls.Add(r);
            }
            standard.Checked = true;
            standard.CheckedChanged += delegate { Changed(); };
            custom.CheckedChanged += delegate
            {
                // Choosing "my own" for the first time opens the dialog right away.
                if (!quiet && custom.Checked && own.IsStandard && !Customize()) { quiet = true; standard.Checked = true; quiet = false; }
                Changed();
            };

            var row = new FlowLayoutPanel { AutoSize = true, WrapContents = false, Margin = new Padding(S(18), S(4), 0, 0) };
            summary.AutoSize = true;
            summary.MaximumSize = new Size(width - S(140), 0);
            summary.ForeColor = SystemColors.GrayText;
            summary.Margin = new Padding(0, S(6), S(12), 0);
            customize.Text = Msg.Get("customize");
            customize.AutoSize = true;
            customize.MinimumSize = new Size(S(110), S(30));
            customize.UseVisualStyleBackColor = true;
            customize.Click += delegate { Customize(); Changed(); };
            row.Controls.Add(summary);
            row.Controls.Add(customize);
            Controls.Add(row);
            Changed();
        }

        /// The look to install.
        public Look Value { get { return custom.Checked ? own.Clone() : new Look(); } }

        /// The look installed in the profile, shown as the starting point;
        /// themeHint names a fixed Thunderbird theme that decides light/dark.
        public void Show(Look installed, string themeHint)
        {
            this.themeHint = themeHint;
            quiet = true;
            own = installed.Clone();
            custom.Checked = !installed.IsStandard;
            standard.Checked = installed.IsStandard;
            quiet = false;
            Changed();
        }

        bool Customize()
        {
            using (var dlg = new CustomizeDialog(payload, own, themeHint, S))
            {
                if (dlg.ShowDialog(FindForm()) != DialogResult.OK) return false;
                own = dlg.Value;
                return true;
            }
        }

        void Changed()
        {
            summary.Text = custom.Checked ? own.Summary() : "";
            summary.Parent.Visible = custom.Checked;
        }
    }

    /// Every setting of the look, with a live preview.
    internal sealed class CustomizeDialog : Form
    {
        readonly Payload payload;
        readonly Func<int, int> S;
        readonly Look look;
        readonly List<Swatch> swatches = new List<Swatch>();
        readonly Swatch more;
        readonly PictureBox preview = new PictureBox();
        readonly Dictionary<string, List<RadioButton>> groups = new Dictionary<string, List<RadioButton>>();
        readonly Label themeNote = new Label();
        readonly string themeHint;
        bool quiet;

        public CustomizeDialog(Payload payload, Look current, string themeHint, Func<int, int> scale)
        {
            this.payload = payload;
            S = scale;
            look = current.Clone();
            this.themeHint = themeHint;
            Text = Msg.Get("customize_title");
            Font = SystemFonts.MessageBoxFont;
            AutoScaleMode = AutoScaleMode.None;
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            MinimizeBox = false;
            ShowInTaskbar = false;
            StartPosition = FormStartPosition.CenterParent;
            BackColor = SystemColors.Window;
            AutoSize = true;
            AutoSizeMode = AutoSizeMode.GrowAndShrink;
            quiet = true;

            var root = new TableLayoutPanel
            {
                ColumnCount = 2, RowCount = 2, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink,
                Padding = new Padding(S(24), S(20), S(24), S(16)),
            };
            Controls.Add(root);
            var left = new TableLayoutPanel { ColumnCount = 1, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, Margin = new Padding(0, 0, S(24), 0) };
            root.Controls.Add(left, 0, 0);

            // Colour
            left.Controls.Add(Caption(Msg.Get("accent")));
            var row = Row();
            foreach (var a in Look.Accents)
            {
                string value = a[0] == "blue" ? Look.Standard : a[1];
                var sw = new Swatch(AccentColour(value), Msg.German ? a[3] : a[2], S(26)) { Tag = value };
                sw.Click += delegate { look.Accent = (string)sw.Tag; Changed(); };
                swatches.Add(sw);
                row.Controls.Add(sw);
            }
            more = new Swatch(Color.Empty, Msg.Get("more_colours"), S(26)) { Tag = "" };
            more.Click += delegate { ChooseColour(); };
            row.Controls.Add(more);
            left.Controls.Add(row);
            left.Controls.Add(Hint(Msg.Get("look_note"), S(380)));

            Choice(left, "scheme", Msg.Get("scheme"), Look.SchemeChoices, look.Scheme, v => look.Scheme = v);
            themeNote.ForeColor = Color.FromArgb(0xA4, 0x26, 0x2C);
            themeNote.AutoSize = true;
            themeNote.MaximumSize = new Size(S(380), 0);
            themeNote.Margin = new Padding(0, S(2), 0, 0);
            if (themeHint != null) left.Controls.Add(themeNote);
            Choice(left, "density", Msg.Get("density"), Look.DensityChoices, look.Density, v => look.Density = v);
            Choice(left, "surfaces", Msg.Get("surfaces"),
                   new[] { new[] { "cards", "Cards with space", "Karten mit Abstand" }, new[] { "flat", "Flat", "Flach" } },
                   look.Flat ? "flat" : "cards", v => look.Flat = v == "flat");
            Choice(left, "corners", Msg.Get("corners"), Look.CornerChoices, look.Corners, v => look.Corners = v);
            Choice(left, "appbar", Msg.Get("appbar"),
                   new[] { new[] { "accent", "In the accent colour", "In der Akzentfarbe" }, new[] { "calm", "Calm, like the background", "Ruhig wie der Hintergrund" } },
                   look.AppbarBrand ? "accent" : "calm", v => look.AppbarBrand = v == "accent");
            Choice(left, "icons", Msg.Get("folder_icons"),
                   new[] { new[] { "mono", "One colour", "Einfarbig" }, new[] { "colour", "Coloured (Thunderbird's)", "Farbig (wie Thunderbird)" } },
                   look.MonoIcons ? "mono" : "colour", v => look.MonoIcons = v == "mono");
            Choice(left, "contrast", Msg.Get("contrast"),
                   new[] { new[] { "normal", "Normal", "Normal" }, new[] { "more", "More (darker texts, stronger lines)", "Erhöht (dunklere Texte, kräftigere Linien)" } },
                   look.Contrast ? "more" : "normal", v => look.Contrast = v == "more");

            // Preview
            var right = new TableLayoutPanel { ColumnCount = 1, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, Margin = new Padding(0) };
            right.Controls.Add(Caption(Msg.Get("preview")));
            preview.Size = new Size(S(440), S(470));
            preview.Margin = new Padding(0);
            preview.AccessibleName = Msg.Get("preview");
            preview.Paint += (s, e) => Preview.Draw(e.Graphics, preview.ClientRectangle, look, payload, Font, S);
            right.Controls.Add(preview);
            root.Controls.Add(right, 1, 0);

            // Buttons
            var buttons = new TableLayoutPanel { ColumnCount = 4, AutoSize = true, Dock = DockStyle.Fill, Margin = new Padding(0, S(16), 0, 0) };
            buttons.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            buttons.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            buttons.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            buttons.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            var reset = MakeButton(Msg.Get("reset_look"));
            reset.Click += delegate { Apply(new Look()); };
            var ok = MakeButton(Msg.Get("apply_look"));
            ok.DialogResult = DialogResult.OK;
            var cancel = MakeButton(Msg.Get("cancel"));
            cancel.DialogResult = DialogResult.Cancel;
            reset.Margin = new Padding(0);
            buttons.Controls.Add(reset, 0, 0);
            buttons.Controls.Add(ok, 2, 0);
            buttons.Controls.Add(cancel, 3, 0);
            root.Controls.Add(buttons, 0, 1);
            root.SetColumnSpan(buttons, 2);
            AcceptButton = ok;
            CancelButton = cancel;
            quiet = false;
            Changed();
        }

        /// The chosen look.
        public Look Value { get { return look.Clone(); } }

        Button MakeButton(string text)
        {
            return new Button
            {
                Text = text, AutoSize = true, MinimumSize = new Size(S(96), S(30)), Margin = new Padding(S(8), 0, 0, 0),
                UseVisualStyleBackColor = true,
            };
        }

        void Choice(TableLayoutPanel parent, string key, string caption, string[][] choices, string current, Action<string> set)
        {
            parent.Controls.Add(Caption(caption));
            var row = Row();
            var list = new List<RadioButton>();
            foreach (var c in choices)
            {
                var r = new RadioButton
                {
                    Text = Msg.German ? c[2] : c[1], Tag = c[0], AutoSize = true, Margin = new Padding(0, 0, S(16), 0),
                    Checked = c[0] == current,
                };
                r.CheckedChanged += delegate { if (r.Checked) { set((string)r.Tag); Changed(); } };
                list.Add(r);
                row.Controls.Add(r);
            }
            groups[key] = list;
            parent.Controls.Add(row);
        }

        void Apply(Look values)
        {
            quiet = true;
            look.Accent = values.Accent;
            look.Corners = values.Corners;
            look.AppbarBrand = values.AppbarBrand;
            look.Flat = values.Flat;
            look.Contrast = values.Contrast;
            look.MonoIcons = values.MonoIcons;
            look.Scheme = values.Scheme;
            look.Density = values.Density;
            Select("scheme", look.Scheme);
            Select("density", look.Density);
            Select("surfaces", look.Flat ? "flat" : "cards");
            Select("corners", look.Corners);
            Select("appbar", look.AppbarBrand ? "accent" : "calm");
            Select("icons", look.MonoIcons ? "mono" : "colour");
            Select("contrast", look.Contrast ? "more" : "normal");
            quiet = false;
            Changed();
        }

        void Select(string key, string id) { foreach (var r in groups[key]) r.Checked = (string)r.Tag == id; }

        void Changed()
        {
            if (quiet) return;
            bool preset = swatches.Any(s => (string)s.Tag == look.Accent);
            foreach (var s in swatches) s.Selected = (string)s.Tag == look.Accent;
            more.Selected = !preset;
            more.Fill = preset ? Color.Empty : AccentColour(look.Accent);
            themeNote.Text = themeHint != null && look.Scheme != "system" ? Msg.Get("theme_decides", themeHint) : "";
            themeNote.Visible = themeNote.Text.Length > 0;
            preview.Invalidate();
        }

        void ChooseColour()
        {
            using (var dlg = new ColorDialog { FullOpen = true, AnyColor = true })
            {
                if (look.Accent != Look.Standard) dlg.Color = ColorTranslator.FromHtml(look.Accent);
                if (dlg.ShowDialog(this) != DialogResult.OK) return;
                look.Accent = Look.ParseAccent(string.Format("#{0:x2}{1:x2}{2:x2}", dlg.Color.R, dlg.Color.G, dlg.Color.B));
                Changed();
            }
        }

        Color AccentColour(string accent)
        {
            var ramp = new Look { Accent = accent }.Ramp(payload);
            return ColorTranslator.FromHtml(ramp.First(r => r.Key == "brand-80").Value);
        }

        Label Caption(string text)
        {
            return new Label { Text = text, AutoSize = true, Margin = new Padding(0, S(10), 0, S(4)), Font = new Font(Font, FontStyle.Bold) };
        }

        Label Hint(string text, int width)
        {
            return new Label { Text = text, AutoSize = true, MaximumSize = new Size(width, 0), ForeColor = SystemColors.GrayText, Margin = new Padding(0, S(4), 0, 0) };
        }

        FlowLayoutPanel Row()
        {
            return new FlowLayoutPanel { AutoSize = true, WrapContents = false, Margin = new Padding(0) };
        }
    }

    /// A miniature Thunderbird in the colours, shapes and spacing of a look.
    internal static class Preview
    {
        public static void Draw(Graphics g, Rectangle area, Look look, Payload payload, Font font, Func<int, int> S)
        {
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.Clear(SystemColors.Window);
            var ramp = look.Ramp(payload).ToDictionary(r => r.Key, r => r.Value);
            var schemes = look.Scheme == "system" ? new[] { false, true } : new[] { look.Scheme == "dark" };
            int gap = S(10), label = font.Height + S(4);
            int h = (area.Height - gap * (schemes.Length - 1)) / schemes.Length;
            for (int i = 0; i < schemes.Length; i++)
            {
                var r = new Rectangle(area.X, area.Y + i * (h + gap), area.Width, h - label);
                Mock(g, r, schemes[i], look, ramp);
                string text = Msg.Get(schemes[i] ? "preview_dark" : "preview_light");
                var size = g.MeasureString(text, font);
                using (var b = new SolidBrush(SystemColors.GrayText))
                    g.DrawString(text, font, b, r.X + (r.Width - size.Width) / 2, r.Bottom + S(2));
            }
        }

        static Color Hex(string hex) { return ColorTranslator.FromHtml(hex); }

        static Color Mix(string a, double weight, string b)
        {
            var c = Palette.Mix(a, weight, b);
            return Color.FromArgb((int)Math.Round(c[0] * 255), (int)Math.Round(c[1] * 255), (int)Math.Round(c[2] * 255));
        }

        static void Mock(Graphics g, Rectangle r, bool dark, Look look, Dictionary<string, string> ramp)
        {
            bool hi = look.Contrast;
            Color app = Hex(dark ? "#1f1f1f" : "#f3f3f3"), pane = Hex(dark ? "#292929" : "#ffffff");
            Color text = Hex(dark ? "#e6e6e6" : "#424242");
            Color muted = Hex(dark ? (hi ? "#8a8a8a" : "#4a4a4a") : (hi ? "#8f8f8f" : "#d6d6d6"));
            Color line = Hex(dark ? (hi ? "#707070" : "#3d3d3d") : (hi ? "#999999" : "#e0e0e0"));
            Color fill = Hex(ramp[dark ? "brand-70" : "brand-80"]);
            Color indicator = Hex(ramp[dark ? "brand-100" : "brand-80"]);
            Color brandText = Hex(ramp[dark ? "brand-110" : "brand-80"]);
            Color selected = dark ? Mix(ramp["brand-80"], 0.28, "#292929") : Mix(ramp["brand-80"], 0.12, "#ffffff");
            Color navSelected = dark ? Mix(ramp["brand-80"], 0.16, "#333333") : Mix(ramp["brand-80"], 0.12, "#ebebeb");
            Color[] folderColours = { Hex("#0f6cbd"), Hex("#8764b8"), Hex("#107c10"), Hex("#eaa300"), Hex("#d13438") };
            float k = r.Width / 220f;
            Func<float, float> u = v => v * k;
            float radius = look.Flat ? 0 : look.PaneRadius * 0.5f * k;
            float paneGap = look.Flat ? 0 : u(5);
            float row = look.Density == "compact" ? 0.82f : look.Density == "spacious" ? 1.22f : 1f;

            using (var path = Round(new RectangleF(r.X, r.Y, r.Width - 1, r.Height - 1), u(6)))
            {
                using (var b = new SolidBrush(app)) g.FillPath(b, path);
                var clip = g.Clip;
                g.SetClip(path);
                using (var b = new SolidBrush(look.AppbarBrand ? fill : app)) g.FillRectangle(b, r.X, r.Y, r.Width, u(18));
                using (var field = Round(new RectangleF(r.X + u(70), r.Y + u(4.5f), u(80), u(9)), Math.Min(u(4.5f), look.PaneRadius * 0.4f * k + u(1))))
                using (var b = new SolidBrush(pane))
                {
                    g.FillPath(b, field);
                    if (!look.AppbarBrand) using (var p = new Pen(line)) g.DrawPath(p, field);
                }
                float top = r.Y + u(18) + paneGap;
                // Folders
                float y = top + u(6);
                for (int i = 0; i < 5; i++)
                {
                    if (i == 1)
                    {
                        using (var sel = Round(new RectangleF(r.X + u(5), y - u(3), u(50), u(10 * row)), look.PaneRadius * 0.3f * k))
                        using (var b = new SolidBrush(navSelected)) g.FillPath(b, sel);
                        using (var b = new SolidBrush(indicator)) g.FillRectangle(b, r.X + u(6), y - u(1), u(2), u(6 * row));
                    }
                    using (var b = new SolidBrush(look.MonoIcons ? (i == 1 ? indicator : muted) : folderColours[i]))
                        g.FillEllipse(b, r.X + u(10), y - u(0.5f), u(4.5f), u(4.5f));
                    Bar(g, r.X + u(17), y, u(i == 1 ? 30 : 26 - i * 2), u(3.5f), i == 1 ? text : muted);
                    y += u(13 * row);
                }
                // Message list and reading pane
                var list = new RectangleF(r.X + u(58), top, u(78), r.Bottom - top - paneGap);
                var read = new RectangleF(list.Right + paneGap, top, r.Right - list.Right - paneGap * 2, r.Bottom - top - paneGap);
                foreach (var card in new[] { list, read })
                {
                    using (var p = Round(card, radius)) using (var b = new SolidBrush(pane)) g.FillPath(b, p);
                    if (look.Flat || hi) using (var p = Round(card, radius)) using (var pen = new Pen(line)) g.DrawPath(pen, p);
                }
                y = list.Y + u(5);
                for (int i = 0; y + u(17 * row) < list.Bottom; i++)
                {
                    var rowRect = new RectangleF(list.X + u(3), y - u(2), list.Width - u(6), u(17 * row));
                    if (i == 1) using (var sel = Round(rowRect, look.PaneRadius * 0.35f * k)) using (var b = new SolidBrush(selected)) g.FillPath(b, sel);
                    if (i == 0 || i == 3) using (var b = new SolidBrush(indicator)) g.FillRectangle(b, rowRect.X + u(1), y, u(2), u(12 * row));
                    Bar(g, list.X + u(9), y + u(1), u(38), u(3.5f), text);
                    Bar(g, list.X + u(9), y + u(7 * row), u(52), u(3.5f), i == 0 || i == 3 ? brandText : muted);
                    y += u(20 * row);
                }
                Bar(g, read.X + u(7), read.Y + u(8), read.Width * 0.7f, u(5.5f), text);
                for (int i = 0; i < 5; i++) Bar(g, read.X + u(7), read.Y + u(22) + i * u(8 * row), read.Width * (i == 4 ? 0.5f : 0.82f), u(3.5f), muted);
                using (var button = Round(new RectangleF(read.X + u(7), read.Bottom - u(17), u(30), u(10)), Math.Min(look.PaneRadius * 0.4f * k, u(5))))
                using (var b = new SolidBrush(fill)) g.FillPath(b, button);
                Bar(g, read.X + u(13), read.Bottom - u(13.5f), u(18), u(3), Color.White);
                g.Clip = clip;
                using (var p = new Pen(line)) g.DrawPath(p, path);
            }
        }

        static void Bar(Graphics g, float x, float y, float w, float h, Color c)
        {
            using (var p = Round(new RectangleF(x, y, w, h), h / 2)) using (var b = new SolidBrush(c)) g.FillPath(b, p);
        }

        static GraphicsPath Round(RectangleF r, float radius)
        {
            var p = new GraphicsPath();
            if (radius < 0.5f) { p.AddRectangle(r); return p; }
            float d = Math.Min(radius * 2, Math.Min(r.Width, r.Height));
            p.AddArc(r.X, r.Y, d, d, 180, 90);
            p.AddArc(r.Right - d, r.Y, d, d, 270, 90);
            p.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
            p.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
            p.CloseFigure();
            return p;
        }
    }

    /// A round colour button; Empty fill shows a "+" for "more colours".
    internal sealed class Swatch : Control
    {
        Color fill;
        bool selected;

        public Swatch(Color fill, string name, int size)
        {
            this.fill = fill;
            AccessibleName = name;
            AccessibleRole = AccessibleRole.RadioButton;
            Size = new Size(size, size);
            Margin = new Padding(0, 0, size / 4, 0);
            Cursor = Cursors.Hand;
            TabStop = true;
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint
                     | ControlStyles.SupportsTransparentBackColor | ControlStyles.Selectable, true);
            BackColor = Color.Transparent;
            new ToolTip().SetToolTip(this, name);
        }

        public Color Fill { get { return fill; } set { fill = value; Invalidate(); } }
        public bool Selected { get { return selected; } set { selected = value; Invalidate(); } }

        protected override void OnKeyDown(KeyEventArgs e)
        {
            if (e.KeyCode == Keys.Space || e.KeyCode == Keys.Enter) OnClick(EventArgs.Empty);
            base.OnKeyDown(e);
        }

        protected override void OnGotFocus(EventArgs e) { Invalidate(); base.OnGotFocus(e); }
        protected override void OnLostFocus(EventArgs e) { Invalidate(); base.OnLostFocus(e); }

        protected override void OnPaint(PaintEventArgs e)
        {
            var g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            float ring = Width / 13f;
            var outer = new RectangleF(ring / 2, ring / 2, Width - ring - 1, Height - ring - 1);
            var inner = RectangleF.Inflate(outer, -ring * 1.6f, -ring * 1.6f);
            if (fill.IsEmpty)
            {
                using (var p = new Pen(SystemColors.GrayText, Math.Max(1, ring * 0.7f)))
                {
                    g.DrawEllipse(p, inner);
                    float cx = Width / 2f, cy = Height / 2f, arm = inner.Width / 4;
                    g.DrawLine(p, cx - arm, cy, cx + arm, cy);
                    g.DrawLine(p, cx, cy - arm, cx, cy + arm);
                }
            }
            else using (var b = new SolidBrush(fill)) g.FillEllipse(b, inner);
            if (selected || Focused)
                using (var p = new Pen(selected ? SystemColors.WindowText : SystemColors.Highlight, ring)) g.DrawEllipse(p, outer);
        }
    }
}
