using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Globalization;
using System.IO;
using System.Net;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

public class BuyerControlCenter : Form
{
    private const string Root = @"C:\Users\Administrator\Doubao\chats\2026-12-09\new-chat\reddit-buyer-radar";
    private const string Chrome = @"C:\Users\Administrator\AppData\Local\Google\Chrome\Application\chrome.exe";
    private const string PythonW = @"C:\Users\Administrator\AppData\Local\Doubao\User Data\sandbox_runtime\bases\ca52cca8393ceb2a8741a52854fa7fa0\python\pythonw.exe";
    private const string MailApi = "http://127.0.0.1:8778";

    private readonly Color Ink = Color.FromArgb(18, 51, 63);
    private readonly Color Muted = Color.FromArgb(107, 130, 136);
    private readonly Color Line = Color.FromArgb(226, 234, 236);
    private readonly Color Green = Color.FromArgb(15, 107, 92);
    private readonly Color Red = Color.FromArgb(163, 59, 53);
    private readonly Color Amber = Color.FromArgb(201, 145, 41);
    private readonly Color Bg = Color.FromArgb(243, 247, 248);

    private readonly string[] Keys = new string[] { "hotel_linen", "window_film", "industrial_boiler" };
    private CategoryCard[] cards = new CategoryCard[3];
    private Pill radarPill, aiPill, extPill;
    private Label todayLabel, autoLabel, messageLabel, hintLabel;
    private Button autoButton;
    private System.Windows.Forms.Timer timer;
    private int refreshing;
    private bool autoSend;

    public BuyerControlCenter()
    {
        Text = "采购控制中心";
        ClientSize = new Size(980, 650);
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        BackColor = Bg;
        Font = new Font("Microsoft YaHei UI", 9.5F);
        AutoScaleMode = AutoScaleMode.Dpi;
        DoubleBuffered = true;

        var title = new Label();
        title.Text = "采购控制中心";
        title.SetBounds(24, 14, 300, 34);
        title.Font = new Font("Microsoft YaHei UI", 17F, FontStyle.Bold);
        title.ForeColor = Green;
        Controls.Add(title);

        var subtitle = new Label();
        subtitle.Text = "酒店布草 · 玻璃膜 · 工业锅炉  |  分品类轮转发送，24 小时无人值守";
        subtitle.SetBounds(26, 50, 560, 22);
        subtitle.ForeColor = Muted;
        Controls.Add(subtitle);

        Controls.Add(MakeButton("启动全部", 660, 18, 96, 40, Green, delegate { StartServices(); }));
        autoButton = MakeButton("自动发送：关", 766, 18, 96, 40, Color.FromArgb(96, 118, 116), delegate { ToggleAuto(); });
        Controls.Add(autoButton);
        Controls.Add(MakeButton("紧急停止", 872, 18, 96, 40, Red, delegate { StopSending(); }));

        radarPill = new Pill();
        radarPill.SetBounds(24, 88, 176, 30);
        radarPill.Caption = "采购雷达";
        Controls.Add(radarPill);
        aiPill = new Pill();
        aiPill.SetBounds(212, 88, 176, 30);
        aiPill.Caption = "本地 AI";
        Controls.Add(aiPill);
        extPill = new Pill();
        extPill.SetBounds(400, 88, 176, 30);
        extPill.Caption = "Gmail 扩展";
        Controls.Add(extPill);

        todayLabel = new Label();
        todayLabel.SetBounds(600, 90, 240, 26);
        todayLabel.Font = new Font("Microsoft YaHei UI", 10F, FontStyle.Bold);
        todayLabel.ForeColor = Ink;
        todayLabel.Text = "今日已发 —";
        Controls.Add(todayLabel);

        autoLabel = new Label();
        autoLabel.SetBounds(840, 90, 120, 26);
        autoLabel.Font = new Font("Microsoft YaHei UI", 9F, FontStyle.Bold);
        autoLabel.ForeColor = Muted;
        autoLabel.Text = "—";
        Controls.Add(autoLabel);

        for (int i = 0; i < 3; i++)
        {
            var card = new CategoryCard();
            card.SetBounds(24 + i * 318, 126, 296, 370);
            card.ToggleClicked += delegate(object sender, EventArgs e) { ToggleCategory((CategoryCard)sender); };
            card.SaveClicked += delegate(object sender, EventArgs e) { SaveCategory((CategoryCard)sender); };
            Controls.Add(card);
            cards[i] = card;
        }

        Controls.Add(MakeButton("刷新状态", 24, 508, 110, 38, Color.FromArgb(96, 118, 116), delegate { RefreshStatus(); }));
        Controls.Add(MakeButton("打开采购雷达", 144, 508, 126, 38, Color.FromArgb(96, 118, 116), delegate { OpenUrl("http://127.0.0.1:8777/"); }));
        Controls.Add(MakeButton("打开邮件中心", 280, 508, 126, 38, Color.FromArgb(96, 118, 116), delegate { OpenUrl(MailApi + "/"); }));
        Controls.Add(MakeButton("票据中心", 416, 508, 126, 38, Color.FromArgb(15, 107, 92), delegate { OpenUrl(MailApi + "/docs"); }));
        Controls.Add(MakeButton("打开程序目录", 552, 508, 126, 38, Color.FromArgb(96, 118, 116), delegate { Process.Start("explorer.exe", Root); }));

        messageLabel = new Label();
        messageLabel.SetBounds(24, 556, 930, 24);
        messageLabel.ForeColor = Green;
        messageLabel.Text = "正在连接本机服务…";
        Controls.Add(messageLabel);

        hintLabel = new Label();
        hintLabel.SetBounds(24, 584, 930, 40);
        hintLabel.ForeColor = Muted;
        hintLabel.Text = "每个品类各自有每日额度和发送间隔，谁用得少谁先发；两封之间至少隔 90 秒。\r\n未填发件人姓名与公司名称前，客户外发保持关闭。关闭本窗口不会停止后台。";
        Controls.Add(hintLabel);

        timer = new System.Windows.Forms.Timer();
        timer.Interval = 10000;
        timer.Tick += delegate { RefreshStatus(); };
        timer.Start();
        Shown += delegate
        {
            StartServices();
            RefreshStatus();
        };
    }

    private Button MakeButton(string text, int x, int y, int w, int h, Color color, EventHandler action)
    {
        var button = new Button();
        button.Text = text;
        button.SetBounds(x, y, w, h);
        button.BackColor = color;
        button.ForeColor = Color.White;
        button.FlatStyle = FlatStyle.Flat;
        button.FlatAppearance.BorderSize = 0;
        button.Cursor = Cursors.Hand;
        button.Font = new Font("Microsoft YaHei UI", 9F, FontStyle.Bold);
        button.Click += action;
        return button;
    }

    private void StartServices()
    {
        try
        {
            messageLabel.ForeColor = Green;
            messageLabel.Text = "正在启动后台服务，请稍候…";
            string watchdog = Path.Combine(Root, "watchdog.py");
            if (!File.Exists(watchdog)) throw new FileNotFoundException("找不到 watchdog.py");
            if (!File.Exists(PythonW)) throw new FileNotFoundException("找不到 Python 运行环境");
            var info = new ProcessStartInfo();
            info.FileName = PythonW;
            info.Arguments = "\"" + watchdog + "\"";
            info.WorkingDirectory = Root;
            info.UseShellExecute = false;
            info.CreateNoWindow = true;
            info.WindowStyle = ProcessWindowStyle.Hidden;
            Process.Start(info);
            if (Process.GetProcessesByName("chrome").Length == 0 && File.Exists(Chrome)) Process.Start(Chrome);
            var once = new System.Windows.Forms.Timer();
            once.Interval = 6000;
            once.Tick += delegate
            {
                once.Stop();
                once.Dispose();
                RefreshStatus();
                messageLabel.Text = "后台检查完成。绿色表示运行正常，红色表示该服务没起来。";
            };
            once.Start();
        }
        catch (Exception ex)
        {
            messageLabel.ForeColor = Red;
            messageLabel.Text = "启动失败：" + ex.Message;
        }
    }

    private static string HttpGet(string url, int timeout)
    {
        var request = (HttpWebRequest)WebRequest.Create(url);
        request.Timeout = timeout;
        request.ReadWriteTimeout = timeout;
        request.Proxy = null;
        using (var response = (HttpWebResponse)request.GetResponse())
        using (var reader = new StreamReader(response.GetResponseStream(), Encoding.UTF8))
            return reader.ReadToEnd();
    }

    private static string HttpPost(string url, string json)
    {
        var request = (HttpWebRequest)WebRequest.Create(url);
        request.Method = "POST";
        request.ContentType = "application/json";
        request.Timeout = 6000;
        request.Proxy = null;
        byte[] data = Encoding.UTF8.GetBytes(json);
        using (var stream = request.GetRequestStream()) stream.Write(data, 0, data.Length);
        using (var response = (HttpWebResponse)request.GetResponse())
        using (var reader = new StreamReader(response.GetResponseStream(), Encoding.UTF8))
            return reader.ReadToEnd();
    }

    private void RefreshStatus()
    {
        if (Interlocked.CompareExchange(ref refreshing, 1, 0) != 0) return;
        ThreadPool.QueueUserWorkItem(delegate
        {
            bool radar = false, ai = false, ext = false;
            Dictionary<string, object> state = null;
            string error = "";
            try { HttpGet("http://127.0.0.1:8777/", 2500); radar = true; }
            catch { }
            try { HttpGet("http://127.0.0.1:11434/api/tags", 2500); ai = true; }
            catch { }
            try
            {
                string json = HttpGet(MailApi + "/api/mail/state", 5000);
                state = Json.Parse(json) as Dictionary<string, object>;
                ext = Json.Bool(state, "extension_online");
            }
            catch (Exception ex) { error = ex.Message; }
            try
            {
                BeginInvoke((MethodInvoker)delegate
                {
                    ApplyState(radar, ai, ext, state, error);
                    refreshing = 0;
                });
            }
            catch { refreshing = 0; }
        });
    }

    private void ApplyState(bool radar, bool ai, bool ext, Dictionary<string, object> state, string error)
    {
        radarPill.Set(radar ? "运行中" : "未运行", radar ? Green : Red);
        aiPill.Set(ai ? "模型就绪" : "未运行", ai ? Green : Red);
        extPill.Set(ext ? "在线" : "未连接", ext ? Green : Red);

        if (state == null)
        {
            messageLabel.ForeColor = Amber;
            messageLabel.Text = "邮件中心未连接（8778）。点“启动全部”拉起后台。" + (error.Length > 0 ? " " + error : "");
            todayLabel.Text = "今日已发 —";
            autoLabel.Text = "—";
            foreach (var c in cards) c.SetOffline();
            return;
        }

        var config = Json.Obj(state, "config");
        autoSend = Json.Bool(config, "auto_send");
        int sent = (int)Json.Num(state, "sent_today");
        int total = (int)Json.Num(config, "daily_limit");
        bool identity = !Json.Bool(state, "missing_identity");
        bool testMode = Json.Str(config, "test_recipient").Length > 0;

        todayLabel.Text = "今日已发 " + sent + " / " + total;
        autoButton.Text = autoSend ? "自动发送：开" : "自动发送：关";
        autoButton.BackColor = autoSend ? Amber : Color.FromArgb(96, 118, 116);
        autoLabel.Text = autoSend ? "外发中" : "已停止";
        autoLabel.ForeColor = autoSend ? Red : Green;

        if (!identity)
        {
            messageLabel.ForeColor = Amber;
            messageLabel.Text = "还差一步：在邮件中心填写真实发件人姓名和公司名称，否则不会外发。";
        }
        else if (testMode)
        {
            messageLabel.ForeColor = Amber;
            messageLabel.Text = "测试隔离已开启：自动邮件只会发到 " + Json.Str(config, "test_recipient") + "。";
        }
        else if (autoSend)
        {
            messageLabel.ForeColor = Green;
            messageLabel.Text = "自动发送已开启；三个品类按各自额度轮转。请保持 Chrome 与 Gmail 登录状态。";
        }
        else
        {
            messageLabel.ForeColor = Green;
            messageLabel.Text = "自动发送关闭，后台采集与回信监控正常运行。";
        }

        var list = Json.List(state, "categories");
        for (int i = 0; i < cards.Length; i++)
        {
            if (list != null && i < list.Count)
            {
                var item = list[i] as Dictionary<string, object>;
                if (item != null) cards[i].Update(item);
            }
            else
            {
                cards[i].Visible = false;
            }
        }
    }

    private void ToggleAuto()
    {
        try
        {
            HttpPost(MailApi + "/api/mail/settings", "{\"auto_send\":" + (autoSend ? "false" : "true") + "}");
            messageLabel.ForeColor = Green;
            messageLabel.Text = autoSend ? "已关闭自动发送。" : "已开启自动发送（三个品类将按各自额度轮转）。";
            RefreshStatus();
        }
        catch (Exception ex)
        {
            messageLabel.ForeColor = Amber;
            messageLabel.Text = Friendly(ex);
        }
    }

    private void StopSending()
    {
        try
        {
            HttpPost(MailApi + "/api/mail/settings", "{\"auto_send\":false}");
            messageLabel.ForeColor = Green;
            messageLabel.Text = "已紧急关闭客户自动外发；采集和回信监控继续运行。";
            RefreshStatus();
        }
        catch (Exception ex)
        {
            messageLabel.ForeColor = Amber;
            messageLabel.Text = "邮件中心未连接，当前本来就不会外发。" + ex.Message;
        }
    }

    private void ToggleCategory(CategoryCard card)
    {
        try
        {
            string body = "{\"category\":\"" + card.Key + "\",\"enabled\":" + (card.Active ? "false" : "true") + "}";
            string response = HttpPost(MailApi + "/api/mail/category", body);
            ApplyCategoryResponse(response);
            messageLabel.ForeColor = Green;
            messageLabel.Text = card.Label + (card.Active ? " 已停发。" : " 已恢复发送。");
        }
        catch (Exception ex)
        {
            messageLabel.ForeColor = Amber;
            messageLabel.Text = Friendly(ex);
        }
    }

    private void SaveCategory(CategoryCard card)
    {
        try
        {
            string body = "{\"category\":\"" + card.Key + "\",\"daily_limit\":" + card.DailyLimit
                + ",\"min_interval_minutes\":" + card.Interval + ",\"minimum_score\":" + card.MinScore + "}";
            string response = HttpPost(MailApi + "/api/mail/category", body);
            ApplyCategoryResponse(response);
            messageLabel.ForeColor = Green;
            messageLabel.Text = card.Label + " 参数已保存：每日 " + card.DailyLimit + " 封，间隔 " + card.Interval + " 分钟。";
        }
        catch (Exception ex)
        {
            messageLabel.ForeColor = Amber;
            messageLabel.Text = Friendly(ex);
        }
    }

    private void ApplyCategoryResponse(string json)
    {
        var root = Json.Parse(json) as Dictionary<string, object>;
        var list = Json.List(root, "categories");
        if (list == null) return;
        for (int i = 0; i < cards.Length; i++)
        {
            if (i < list.Count)
            {
                var item = list[i] as Dictionary<string, object>;
                if (item != null) cards[i].Update(item);
            }
        }
    }

    private static string Friendly(Exception ex)
    {
        var web = ex as WebException;
        if (web != null && web.Response != null)
        {
            try
            {
                using (var reader = new StreamReader(web.Response.GetResponseStream()))
                {
                    var parsed = Json.Parse(reader.ReadToEnd()) as Dictionary<string, object>;
                    string msg = Json.Str(parsed, "error");
                    if (msg.Length > 0) return "没生效：" + msg;
                }
            }
            catch { }
        }
        return "操作失败：" + ex.Message;
    }

    private void OpenUrl(string url)
    {
        try
        {
            if (File.Exists(Chrome)) Process.Start(Chrome, url);
            else Process.Start(url);
        }
        catch (Exception ex)
        {
            MessageBox.Show(this, ex.Message, "打开失败", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        }
    }

    [STAThread]
    public static void Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new BuyerControlCenter());
    }
}

/// <summary>圆角状态胶囊</summary>
public class Pill : Control
{
    private string caption = "";
    private string value = "检查中";
    private Color tone = Color.FromArgb(107, 130, 136);

    public string Caption { get { return caption; } set { caption = value; Invalidate(); } }

    public void Set(string text, Color color)
    {
        value = text;
        tone = color;
        Invalidate();
    }

    public Pill()
    {
        SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer, true);
        BackColor = Color.White;
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        var g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        var rect = new Rectangle(0, 0, Width - 1, Height - 1);
        using (var path = Round(rect, 15))
        {
            using (var brush = new SolidBrush(Color.White)) g.FillPath(brush, path);
            using (var pen = new Pen(Color.FromArgb(226, 234, 236))) g.DrawPath(pen, path);
        }
        using (var dot = new SolidBrush(tone)) g.FillEllipse(dot, 12, Height / 2 - 4, 8, 8);
        using (var font = new Font("Microsoft YaHei UI", 9F))
        using (var text = new SolidBrush(Color.FromArgb(58, 86, 94)))
            g.DrawString(caption, font, text, 26, Height / 2 - 9);
        using (var font = new Font("Microsoft YaHei UI", 9F, FontStyle.Bold))
        using (var text = new SolidBrush(tone))
        {
            var size = g.MeasureString(value, font);
            g.DrawString(value, font, text, Width - size.Width - 12, Height / 2 - size.Height / 2);
        }
    }

    public static GraphicsPath Round(Rectangle rect, int radius)
    {
        var path = new GraphicsPath();
        int d = radius * 2;
        path.AddArc(rect.X, rect.Y, d, d, 180, 90);
        path.AddArc(rect.Right - d, rect.Y, d, d, 270, 90);
        path.AddArc(rect.Right - d, rect.Bottom - d, d, d, 0, 90);
        path.AddArc(rect.X, rect.Bottom - d, d, d, 90, 90);
        path.CloseFigure();
        return path;
    }
}

/// <summary>一个品类一张卡</summary>
public class CategoryCard : Control
{
    public event EventHandler ToggleClicked;
    public event EventHandler SaveClicked;

    private static readonly Color Border = Color.FromArgb(226, 234, 236);
    private static readonly Color Muted = Color.FromArgb(107, 130, 136);
    private static readonly Color Ink = Color.FromArgb(18, 51, 63);
    private static readonly Color Green = Color.FromArgb(15, 107, 92);
    private static readonly Color Red = Color.FromArgb(163, 59, 53);
    private static readonly Color Amber = Color.FromArgb(201, 145, 41);

    private Button toggle, save;
    private NumericUpDown daily, interval, score;
    private string label = "", desc = "", statusText = "", statusTone = "idle";
    private Color accent = Green;
    private int sentToday, dailyLimit, ready, sentTotal, leadTotal, replied, piPending, collecting, needsHuman;

    public string Key { get; set; }
    public string Label { get { return label; } }
    public bool Active { get; set; }
    public int DailyLimit { get { return (int)daily.Value; } }
    public int Interval { get { return (int)interval.Value; } }
    public int MinScore { get { return (int)score.Value; } }

    public CategoryCard()
    {
        Key = "";
        SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer, true);
        BackColor = Color.White;

        toggle = SmallButton("停发本类", 18, 292, 124, 34);
        toggle.Click += delegate { if (ToggleClicked != null) ToggleClicked(this, EventArgs.Empty); };
        Controls.Add(toggle);

        save = SmallButton("保存参数", 148, 292, 100, 34);
        save.Click += delegate { if (SaveClicked != null) SaveClicked(this, EventArgs.Empty); };
        Controls.Add(save);

        daily = Num(54, 254, 46);
        interval = Num(140, 254, 46);
        score = Num(234, 254, 38);
        Controls.Add(daily);
        Controls.Add(interval);
        Controls.Add(score);
    }

    private Button SmallButton(string text, int x, int y, int w, int h)
    {
        var b = new Button();
        b.Text = text;
        b.SetBounds(x, y, w, h);
        b.FlatStyle = FlatStyle.Flat;
        b.FlatAppearance.BorderSize = 0;
        b.BackColor = Color.FromArgb(236, 243, 243);
        b.ForeColor = Color.FromArgb(51, 85, 95);
        b.Font = new Font("Microsoft YaHei UI", 8.5F, FontStyle.Bold);
        b.Cursor = Cursors.Hand;
        return b;
    }

    private NumericUpDown Num(int x, int y, int w)
    {
        var n = new NumericUpDown();
        n.SetBounds(x, y, w, 26);
        n.Minimum = 0;
        n.Maximum = 240;
        n.Font = new Font("Microsoft YaHei UI", 8.5F);
        n.BorderStyle = BorderStyle.FixedSingle;
        n.TextAlign = HorizontalAlignment.Center;
        return n;
    }

    public void SetOffline()
    {
        statusText = "离线";
        statusTone = "bad";
        Invalidate();
    }

    public void Update(Dictionary<string, object> d)
    {
        Key = Json.Str(d, "key");
        label = Json.Str(d, "label");
        desc = Json.Str(d, "desc");
        string accentText = Json.Str(d, "accent");
        try { if (accentText.StartsWith("#")) accent = ColorTranslator.FromHtml(accentText); } catch { }
        Active = Json.Bool(d, "enabled");
        sentToday = (int)Json.Num(d, "sent_today");
        dailyLimit = (int)Json.Num(d, "daily_limit");
        ready = (int)Json.Num(d, "ready");
        sentTotal = (int)Json.Num(d, "sent_total");
        leadTotal = (int)Json.Num(d, "lead_total");
        replied = (int)Json.Num(d, "replied");
        piPending = (int)Json.Num(d, "pi_pending");
        collecting = (int)Json.Num(d, "collecting");
        needsHuman = (int)Json.Num(d, "needs_human");
        statusText = Json.Str(d, "status_text");
        statusTone = Json.Str(d, "status_tone");

        daily.Maximum = 50;
        daily.Value = Clamp(dailyLimit, 1, 50);
        interval.Maximum = 240;
        interval.Value = Clamp((int)Json.Num(d, "min_interval_minutes"), 0, 240);
        score.Maximum = 100;
        score.Value = Clamp((int)Json.Num(d, "minimum_score"), 0, 100);

        toggle.Text = Active ? "停发本类" : "恢复发送";
        toggle.BackColor = Active ? Color.FromArgb(236, 243, 243) : accent;
        toggle.ForeColor = Active ? Color.FromArgb(51, 85, 95) : Color.White;
        Visible = true;
        Invalidate();
    }

    private static int Clamp(int value, int lo, int hi)
    {
        if (value < lo) return lo;
        if (value > hi) return hi;
        return value;
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        var g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;

        var rect = new Rectangle(0, 0, Width - 1, Height - 1);
        using (var brush = new SolidBrush(Color.White)) g.FillRectangle(brush, rect);
        using (var pen = new Pen(Border)) g.DrawRectangle(pen, rect);
        using (var brush = new SolidBrush(accent)) g.FillRectangle(brush, 1, 1, 4, Height - 2);

        using (var font = new Font("Microsoft YaHei UI", 12.5F, FontStyle.Bold))
        using (var brush = new SolidBrush(Ink))
            g.DrawString(label.Length > 0 ? label : "读取中…", font, brush, 18, 12);

        // 状态徽标
        Color tone = Green, back = Color.FromArgb(232, 245, 240);
        if (statusTone == "done") { tone = Muted; back = Color.FromArgb(238, 243, 244); }
        else if (statusTone == "off") { tone = Red; back = Color.FromArgb(252, 236, 235); }
        else if (statusTone == "bad") { tone = Red; back = Color.FromArgb(252, 236, 235); }
        else if (statusTone == "idle") { tone = Amber; back = Color.FromArgb(253, 246, 228); }
        if (statusText.Length > 0)
        {
            using (var font = new Font("Microsoft YaHei UI", 8.5F, FontStyle.Bold))
            {
                var size = g.MeasureString(statusText, font);
                var box = new Rectangle(Width - (int)size.Width - 28, 14, (int)size.Width + 16, 22);
                using (var path = Pill.Round(box, 11))
                using (var brush = new SolidBrush(back)) g.FillPath(brush, path);
                using (var brush = new SolidBrush(tone)) g.DrawString(statusText, font, brush, box.X + 8, box.Y + 4);
            }
        }

        using (var font = new Font("Microsoft YaHei UI", 8.5F))
        using (var brush = new SolidBrush(Muted))
            g.DrawString(desc, font, brush, 18, 44);

        // 进度条
        var track = new Rectangle(18, 74, Width - 40, 8);
        using (var path = Pill.Round(track, 4))
        using (var brush = new SolidBrush(Color.FromArgb(238, 243, 244))) g.FillPath(brush, path);
        if (dailyLimit > 0 && sentToday > 0)
        {
            int w = (int)((Width - 40) * Math.Min(1.0, (double)sentToday / dailyLimit));
            if (w > 4)
            {
                var fill = new Rectangle(18, 74, w, 8);
                using (var path = Pill.Round(fill, 4))
                using (var brush = new SolidBrush(accent)) g.FillPath(brush, path);
            }
        }

        DrawKpi(g, "今日已发", sentToday + " / " + dailyLimit, 18, 92, accent);
        DrawKpi(g, "待发送", ready.ToString(), 152, 92, Ink);
        DrawKpi(g, "雷达线索", leadTotal.ToString(), 18, 140, Ink);
        DrawKpi(g, "累计已发", sentTotal.ToString(), 152, 140, Ink);
        DrawKpi(g, "回信客户", replied.ToString(), 18, 188, Ink);
        DrawKpi(g, "待报价/PI", piPending.ToString(), 152, 188, piPending > 0 ? Red : Ink);

        using (var pen = new Pen(Border)) { pen.DashStyle = DashStyle.Dash; g.DrawLine(pen, 18, 240, Width - 22, 240); }

        using (var font = new Font("Microsoft YaHei UI", 8F))
        using (var brush = new SolidBrush(Muted))
        {
            g.DrawString("每日", font, brush, 18, 259);
            g.DrawString("封", font, brush, 102, 259);
            g.DrawString("间隔", font, brush, 116, 259);
            g.DrawString("分", font, brush, 188, 259);
            g.DrawString("门槛", font, brush, 200, 259);
            g.DrawString("分", font, brush, 276, 259);
        }

        using (var font = new Font("Microsoft YaHei UI", 8F))
        using (var brush = new SolidBrush(Muted))
            g.DrawString("需求沟通中 " + collecting + "  ·  人工接管 " + needsHuman, font, brush, 18, 340);
    }

    private void DrawKpi(Graphics g, string caption, string value, int x, int y, Color color)
    {
        using (var font = new Font("Microsoft YaHei UI", 8F))
        using (var brush = new SolidBrush(Muted))
            g.DrawString(caption, font, brush, x, y);
        using (var font = new Font("Microsoft YaHei UI", 13F, FontStyle.Bold))
        using (var brush = new SolidBrush(color))
            g.DrawString(value, font, brush, x, y + 16);
    }
}

/// <summary>够用的极简 JSON 解析（对象/数组/字符串/数字/布尔）</summary>
public static class Json
{
    public static object Parse(string text)
    {
        int i = 0;
        return ReadValue(text, ref i);
    }

    public static Dictionary<string, object> Obj(Dictionary<string, object> d, string key)
    {
        object v;
        if (d != null && d.TryGetValue(key, out v)) return v as Dictionary<string, object>;
        return null;
    }

    public static List<object> List(Dictionary<string, object> d, string key)
    {
        object v;
        if (d != null && d.TryGetValue(key, out v)) return v as List<object>;
        return null;
    }

    public static string Str(Dictionary<string, object> d, string key)
    {
        object v;
        if (d != null && d.TryGetValue(key, out v) && v != null) return Convert.ToString(v, CultureInfo.InvariantCulture);
        return "";
    }

    public static double Num(Dictionary<string, object> d, string key)
    {
        object v;
        if (d != null && d.TryGetValue(key, out v) && v != null)
        {
            if (v is double) return (double)v;
            double parsed;
            if (double.TryParse(Convert.ToString(v, CultureInfo.InvariantCulture), NumberStyles.Any, CultureInfo.InvariantCulture, out parsed)) return parsed;
        }
        return 0;
    }

    public static bool Bool(Dictionary<string, object> d, string key)
    {
        object v;
        if (d != null && d.TryGetValue(key, out v) && v != null) return v is bool && (bool)v;
        return false;
    }

    private static void Ws(string s, ref int i) { while (i < s.Length && char.IsWhiteSpace(s[i])) i++; }

    private static object ReadValue(string s, ref int i)
    {
        Ws(s, ref i);
        if (i >= s.Length) return null;
        char c = s[i];
        if (c == '{') return ReadObject(s, ref i);
        if (c == '[') return ReadArray(s, ref i);
        if (c == '"') return ReadString(s, ref i);
        if (s.Substring(i).StartsWith("true")) { i += 4; return true; }
        if (s.Substring(i).StartsWith("false")) { i += 5; return false; }
        if (s.Substring(i).StartsWith("null")) { i += 4; return null; }
        int start = i;
        while (i < s.Length && ("+-0123456789.eE".IndexOf(s[i]) >= 0)) i++;
        double number;
        double.TryParse(s.Substring(start, i - start), NumberStyles.Any, CultureInfo.InvariantCulture, out number);
        return number;
    }

    private static Dictionary<string, object> ReadObject(string s, ref int i)
    {
        var result = new Dictionary<string, object>();
        i++;
        while (i < s.Length)
        {
            Ws(s, ref i);
            if (i < s.Length && s[i] == '}') { i++; return result; }
            if (i < s.Length && s[i] == ',') { i++; continue; }
            string key = ReadString(s, ref i);
            Ws(s, ref i);
            if (i < s.Length && s[i] == ':') i++;
            result[key] = ReadValue(s, ref i);
        }
        return result;
    }

    private static List<object> ReadArray(string s, ref int i)
    {
        var result = new List<object>();
        i++;
        while (i < s.Length)
        {
            Ws(s, ref i);
            if (i < s.Length && s[i] == ']') { i++; return result; }
            if (i < s.Length && s[i] == ',') { i++; continue; }
            result.Add(ReadValue(s, ref i));
        }
        return result;
    }

    private static string ReadString(string s, ref int i)
    {
        var sb = new StringBuilder();
        if (i < s.Length && s[i] == '"') i++;
        while (i < s.Length)
        {
            char c = s[i];
            if (c == '"') { i++; break; }
            if (c == '\\' && i + 1 < s.Length)
            {
                i++;
                char n = s[i];
                if (n == 'n') sb.Append('\n');
                else if (n == 'r') sb.Append('\r');
                else if (n == 't') sb.Append('\t');
                else if (n == 'u' && i + 4 < s.Length)
                {
                    int code = int.Parse(s.Substring(i + 1, 4), NumberStyles.HexNumber, CultureInfo.InvariantCulture);
                    sb.Append((char)code);
                    i += 4;
                }
                else sb.Append(n);
                i++;
                continue;
            }
            sb.Append(c);
            i++;
        }
        return sb.ToString();
    }
}