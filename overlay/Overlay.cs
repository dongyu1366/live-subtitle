// Floating subtitle overlay: transparent, always-on-top WPF window fed by SSE.
// Locked  = click-through (does not block the video underneath).
// Unlocked = draggable; wheel changes font size, Shift+wheel changes width. Layout is saved on lock.
// Build with the .NET Framework csc.exe that ships with Windows (see overlay/build.ps1).
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Net.Http;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Effects;
using System.Windows.Threading;
using SD = System.Drawing;
using WinForms = System.Windows.Forms;

class Msg { public string ja; public string zh; }

class OverlayWindow : Window
{
    [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr h, int i);
    [DllImport("user32.dll")] static extern int SetWindowLong(IntPtr h, int i, int v);
    const int GWL_EXSTYLE = -20, WS_EX_TRANSPARENT = 0x20, WS_EX_TOOLWINDOW = 0x80, WS_EX_NOACTIVATE = 0x08000000;

    static readonly string Dir = Path.Combine(Environment.GetEnvironmentVariable("LOCALAPPDATA"), "LiveSubtitle");
    static readonly string LayoutFile = Path.Combine(Dir, "layout.txt");

    readonly string url;
    readonly Queue<Msg> queue = new Queue<Msg>();
    readonly DispatcherTimer timer = new DispatcherTimer();
    readonly TextBlock zh = new TextBlock(), ja = new TextBlock(), hint = new TextBlock();
    readonly Border box = new Border(), frame = new Border();
    bool busy, hiding, showJa = true, editMode;
    double fontSize;
    WinForms.ToolStripMenuItem lockItem;

    public OverlayWindow(string url, double widthRatio, double bottom, double font)
    {
        this.url = url;
        fontSize = font;
        WindowStyle = WindowStyle.None; AllowsTransparency = true; Background = System.Windows.Media.Brushes.Transparent;
        Topmost = true; ShowInTaskbar = false; ResizeMode = ResizeMode.NoResize; ShowActivated = false;
        double sw = SystemParameters.PrimaryScreenWidth, sh = SystemParameters.PrimaryScreenHeight;
        Width = sw * widthRatio; Left = (sw - Width) / 2; Top = sh - font * 4.5 - bottom;
        LoadLayout();
        ApplyFont();
        ClampToScreen();

        zh.FontFamily = new System.Windows.Media.FontFamily("Microsoft JhengHei");
        zh.FontWeight = FontWeights.Bold; zh.Foreground = System.Windows.Media.Brushes.White;
        zh.TextWrapping = TextWrapping.Wrap; zh.TextAlignment = TextAlignment.Center;
        zh.Effect = new DropShadowEffect { ShadowDepth = 0, BlurRadius = 6, Color = Colors.Black, Opacity = 1 };
        ja.FontFamily = new System.Windows.Media.FontFamily("Yu Gothic UI");
        ja.Foreground = new SolidColorBrush(System.Windows.Media.Color.FromRgb(220, 220, 220));
        ja.TextWrapping = TextWrapping.Wrap; ja.TextAlignment = TextAlignment.Center;
        ja.Effect = new DropShadowEffect { ShadowDepth = 0, BlurRadius = 4, Color = Colors.Black, Opacity = 1 };

        var stack = new StackPanel(); stack.Children.Add(zh); stack.Children.Add(ja);
        box.Child = stack; box.Padding = new Thickness(18, 6, 18, 8); box.CornerRadius = new CornerRadius(10);
        box.Background = new SolidColorBrush(System.Windows.Media.Color.FromArgb(120, 0, 0, 0));
        box.HorizontalAlignment = HorizontalAlignment.Center; box.VerticalAlignment = VerticalAlignment.Bottom;
        box.Visibility = Visibility.Hidden;

        hint.Text = "Drag to move  |  Wheel: font size  |  Shift+Wheel: width  |  Tray: Lock";
        hint.Foreground = System.Windows.Media.Brushes.Yellow; hint.FontSize = 14; hint.Margin = new Thickness(8, 4, 8, 0);
        hint.HorizontalAlignment = HorizontalAlignment.Left; hint.VerticalAlignment = VerticalAlignment.Top;
        hint.Visibility = Visibility.Collapsed;

        var root = new Grid();
        root.Children.Add(frame); root.Children.Add(hint); root.Children.Add(box);
        Content = root;
        SetEditVisuals(false);

        MouseLeftButtonDown += (s, e) => { if (editMode) { try { DragMove(); } catch (Exception) { } } };
        MouseWheel += (s, e) =>
        {
            if (!editMode) return;
            if (Keyboard.Modifiers == ModifierKeys.Shift)
                Width = Math.Max(300, Math.Min(SystemParameters.VirtualScreenWidth, Width + (e.Delta > 0 ? 100 : -100)));
            else { fontSize = Math.Max(14, Math.Min(120, fontSize + (e.Delta > 0 ? 2 : -2))); ApplyFont(); }
        };

        timer.Tick += (s, e) => OnTick();
        SourceInitialized += (s, e) => SetClickThrough(true);
        Loaded += (s, e) => Task.Run(() => Listen());
        MakeTray();
    }

    // ---- layout ------------------------------------------------------------------------------
    void ApplyFont()
    {
        zh.FontSize = fontSize; ja.FontSize = fontSize * 0.5;
        Height = fontSize * 4.5;
    }

    void ClampToScreen()
    {
        double vl = SystemParameters.VirtualScreenLeft, vt = SystemParameters.VirtualScreenTop;
        double vw = SystemParameters.VirtualScreenWidth, vh = SystemParameters.VirtualScreenHeight;
        Left = Math.Max(vl - Width + 80, Math.Min(vl + vw - 80, Left));
        Top = Math.Max(vt, Math.Min(vt + vh - 40, Top));
    }

    void LoadLayout()
    {
        try
        {
            if (!File.Exists(LayoutFile)) return;
            var p = File.ReadAllText(LayoutFile).Trim().Split(',');
            var c = CultureInfo.InvariantCulture;
            Left = double.Parse(p[0], c); Top = double.Parse(p[1], c); Width = double.Parse(p[2], c); fontSize = double.Parse(p[3], c);
        }
        catch (Exception ex) { Log("layout load failed: " + ex.Message); }
    }

    void SaveLayout()
    {
        try
        {
            var c = CultureInfo.InvariantCulture;
            File.WriteAllText(LayoutFile, string.Join(",", new[] {
                Left.ToString(c), Top.ToString(c), Width.ToString(c), fontSize.ToString(c) }));
        }
        catch (Exception ex) { Log("layout save failed: " + ex.Message); }
    }

    void ResetLayout()
    {
        try { File.Delete(LayoutFile); } catch (Exception) { }
        double sw = SystemParameters.PrimaryScreenWidth, sh = SystemParameters.PrimaryScreenHeight;
        fontSize = 36; ApplyFont(); Width = sw * 0.8; Left = (sw - Width) / 2; Top = sh - Height - 70;
    }

    // ---- lock / unlock -----------------------------------------------------------------------
    void SetClickThrough(bool on)
    {
        var h = new WindowInteropHelper(this).Handle;
        int ex = GetWindowLong(h, GWL_EXSTYLE) | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE;
        ex = on ? (ex | WS_EX_TRANSPARENT) : (ex & ~WS_EX_TRANSPARENT);
        SetWindowLong(h, GWL_EXSTYLE, ex);
    }

    void SetEditVisuals(bool on)
    {
        if (on)
        {
            frame.BorderBrush = System.Windows.Media.Brushes.Yellow; frame.BorderThickness = new Thickness(2);
            frame.Background = new SolidColorBrush(System.Windows.Media.Color.FromArgb(70, 0, 0, 0));
            hint.Visibility = Visibility.Visible;
        }
        else
        {
            frame.BorderBrush = null; frame.BorderThickness = new Thickness(0);
            frame.Background = null; hint.Visibility = Visibility.Collapsed;
        }
    }

    void ToggleEdit()
    {
        editMode = !editMode;
        timer.Stop();
        if (editMode)
        {
            queue.Clear(); busy = true; hiding = false;
            SetClickThrough(false); SetEditVisuals(true);
            zh.Text = "Subtitle preview / 字幕預覽"; ja.Text = "ここに字幕が表示されます";
            ja.Visibility = showJa ? Visibility.Visible : Visibility.Collapsed;
            box.Visibility = Visibility.Visible;
        }
        else
        {
            ClampToScreen(); SaveLayout();
            SetEditVisuals(false); SetClickThrough(true);
            box.Visibility = Visibility.Hidden; busy = false; hiding = false;
        }
        lockItem.Text = editMode ? "Lock position (click-through)" : "Unlock to move / resize";
    }

    // ---- tray --------------------------------------------------------------------------------
    void MakeTray()
    {
        var tray = new WinForms.NotifyIcon { Icon = SD.SystemIcons.Information, Text = "Live Subtitle", Visible = true };
        var menu = new WinForms.ContextMenuStrip();
        lockItem = new WinForms.ToolStripMenuItem("Unlock to move / resize");
        lockItem.Click += (s, e) => Dispatcher.Invoke(new Action(ToggleEdit));
        tray.DoubleClick += (s, e) => Dispatcher.Invoke(new Action(ToggleEdit));
        var toggle = new WinForms.ToolStripMenuItem("Show original (Japanese)") { Checked = true, CheckOnClick = true };
        toggle.CheckedChanged += (s, e) => Dispatcher.Invoke(new Action(() => { showJa = toggle.Checked; ja.Visibility = showJa ? Visibility.Visible : Visibility.Collapsed; }));
        var reset = new WinForms.ToolStripMenuItem("Reset position");
        reset.Click += (s, e) => Dispatcher.Invoke(new Action(ResetLayout));
        var exit = new WinForms.ToolStripMenuItem("Exit");
        exit.Click += (s, e) => { tray.Visible = false; Environment.Exit(0); };
        menu.Items.AddRange(new WinForms.ToolStripItem[] { lockItem, toggle, reset, new WinForms.ToolStripSeparator(), exit });
        tray.ContextMenuStrip = menu;
    }

    // ---- subtitle queue ----------------------------------------------------------------------
    void Enqueue(Msg m)
    {
        if (editMode) return;
        queue.Enqueue(m);
        while (queue.Count > 6) queue.Dequeue();   // far behind: drop oldest
        if (!busy || hiding) Next();
    }

    void OnTick()
    {
        timer.Stop();
        if (editMode) return;
        if (hiding) { box.Visibility = Visibility.Hidden; hiding = false; busy = false; }
        else Next();
    }

    void Next()
    {
        timer.Stop();
        busy = true;
        if (queue.Count == 0)
        {
            hiding = true;                       // keep last line briefly, then hide
            timer.Interval = TimeSpan.FromMilliseconds(2500);
            timer.Start();
            return;
        }
        hiding = false;
        var m = queue.Dequeue();
        zh.Text = m.zh; ja.Text = m.ja;
        ja.Visibility = showJa ? Visibility.Visible : Visibility.Collapsed;
        box.Visibility = Visibility.Visible;
        double ms = Math.Max(1300, 130 * (m.zh ?? "").Length);
        if (queue.Count >= 3) ms = 700; else if (queue.Count >= 1) ms *= 0.7;
        timer.Interval = TimeSpan.FromMilliseconds(ms);
        timer.Start();
    }

    // ---- SSE ---------------------------------------------------------------------------------
    static void Log(string m)
    {
        try { File.AppendAllText(Path.Combine(Dir, "overlay.log"), DateTime.Now.ToString("HH:mm:ss ") + m + "\r\n"); } catch (Exception) { }
    }

    async void Listen()
    {
        var js = new JavaScriptSerializer();
        var http = new HttpClient(); http.Timeout = Timeout.InfiniteTimeSpan;
        while (true)
        {
            try
            {
                using (var st = await http.GetStreamAsync(url))
                using (var rd = new StreamReader(st))
                {
                    string line;
                    while ((line = await rd.ReadLineAsync()) != null)
                    {
                        if (!line.StartsWith("data: ")) continue;
                        var d = js.Deserialize<Dictionary<string, object>>(line.Substring(6));
                        var m = new Msg { ja = d.ContainsKey("ja") ? d["ja"] as string : "", zh = d.ContainsKey("zh") ? d["zh"] as string : "" };
                        Dispatcher.Invoke(new Action(() => Enqueue(m)));
                    }
                }
            }
            catch (Exception ex) { Log(ex.GetType().Name + ": " + ex.Message); }
            await Task.Delay(2000);   // server not up yet or dropped: retry
        }
    }
}

static class Program
{
    [STAThread]
    static void Main(string[] args)
    {
        string url = "http://localhost:8765/events"; double width = 0.8, bottom = 70, font = 36;
        for (int i = 0; i + 1 < args.Length; i += 2)
        {
            if (args[i] == "--url") url = args[i + 1];
            else if (args[i] == "--width") width = double.Parse(args[i + 1], CultureInfo.InvariantCulture);
            else if (args[i] == "--bottom") bottom = double.Parse(args[i + 1], CultureInfo.InvariantCulture);
            else if (args[i] == "--font") font = double.Parse(args[i + 1], CultureInfo.InvariantCulture);
        }
        Directory.CreateDirectory(Path.Combine(Environment.GetEnvironmentVariable("LOCALAPPDATA"), "LiveSubtitle"));
        var app = new Application();
        app.Run(new OverlayWindow(url, width, bottom, font));
    }
}
