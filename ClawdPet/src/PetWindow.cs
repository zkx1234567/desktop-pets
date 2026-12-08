using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

namespace ClawdPet
{
    public enum Act { Idle, Look, Walk, Jump, Wave, Dance, Sleep, Think, Drag, Fall, Land, Happy, Work, Talk, Oops }

    class Particle
    {
        public string Ch;
        public double X, Y, Vx, Vy, Age, Life, Size;
        public Brush Br;
    }

    class PetView : FrameworkElement
    {
        public PetWindow Pet;
        protected override void OnRender(DrawingContext dc)
        {
            if (Pet != null) Pet.Draw(dc);
        }
    }

    public partial class PetWindow : Window
    {
        [StructLayout(LayoutKind.Sequential)]
        struct POINT { public int X, Y; }
        [DllImport("user32.dll")]
        static extern bool GetCursorPos(out POINT p);
        [DllImport("user32.dll")]
        static extern int GetWindowLong(IntPtr hwnd, int index);
        [DllImport("user32.dll")]
        static extern int SetWindowLong(IntPtr hwnd, int index, int value);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        static extern uint RegisterWindowMessage(string name);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        static extern IntPtr FindWindow(string cls, string title);
        [DllImport("user32.dll")]
        static extern bool PostMessage(IntPtr hwnd, uint msg, IntPtr wp, IntPtr lp);
        [DllImport("user32.dll")]
        static extern bool IsWindow(IntPtr hwnd);

        static Brush Solid(byte a, byte r, byte g, byte b)
        {
            SolidColorBrush x = new SolidColorBrush(Color.FromArgb(a, r, g, b));
            x.Freeze();
            return x;
        }

        static readonly Brush BodyBr = Solid(255, 0xD9, 0x77, 0x57);
        static readonly Brush EyeBr = Solid(255, 0x1F, 0x1E, 0x1D);
        static readonly Brush HitBr = Solid(1, 0, 0, 0);
        static readonly Brush ShadowBr = Solid(60, 0, 0, 0);
        static readonly Brush BubbleBg = Solid(255, 0xFF, 0xFD, 0xF7);
        static readonly Brush BubbleFg = Solid(255, 0x2B, 0x2A, 0x27);
        static readonly Brush HeartBr = Solid(255, 0xE5, 0x48, 0x4D);
        static readonly Brush ZBr = Solid(255, 0xF0, 0xEE, 0xE6);
        static readonly Brush StarBr = Solid(255, 0xFF, 0xD0, 0x40);
        static readonly Pen BubblePen = MakePen();
        static readonly Typeface TextFace = new Typeface("Microsoft YaHei UI");
        static readonly Typeface SymFace = new Typeface("Segoe UI Symbol");

        static Pen MakePen()
        {
            Pen p = new Pen(BodyBr, 1.5);
            p.Freeze();
            return p;
        }

        const double BottomPad = 26;
        const double HopMax = 46;

        readonly PetView view = new PetView();
        readonly Random rnd = new Random();
        readonly List<Particle> parts = new List<Particle>();
        readonly System.Diagnostics.Stopwatch sw = new System.Diagnostics.Stopwatch();
        readonly string cfgDir;
        DispatcherTimer timer;
        System.Windows.Forms.NotifyIcon tray;

        // 设置
        double S = 6;
        bool roamOn = true, waterOn = false;
        double savedX = double.NaN;

        // 状态
        double dpi = 1;
        double W, H;
        double px, py, ground, leftB, rightB;
        Act act = Act.Idle;
        double actT, actDur, vy, hop, walkTarget, lastT, spawnT;
        int dir = 1;
        double idleT = 2.5, blinkT = 2, blinkHold, chatT = 150;
        int lookDx, lookDy;
        bool pressed, dragging;
        int clicks;
        double downCx, downCy, downPx, downPy;
        string bubble;
        double bubbleT, bubbleDur;
        DateTime? pomoEnd;
        DateTime nextWater = DateTime.Now.AddMinutes(45);
        int lastHour = -1;

        // 伙伴：Codex 桌宠。两边用同一条注册消息互相广播位置（1）和事件（2）
        uint linkMsg;
        IntPtr peer = IntPtr.Zero;
        double peerX, peerY, peerSeen = -10, peerFindT = -10, peerTellT, meetT, reactCool;
        int peerFlags;
        bool seeking, chasing, napping, dropped, peerWasHere;
        int seekKind, chaseKind = 22;
        double walkMul = 1;
        double chaseT, peerSince;
        static readonly string[] Hands = { "石头", "剪刀", "布" };
        readonly List<KeyValuePair<double, Action>> later = new List<KeyValuePair<double, Action>>();
        // 与 Codex lines.py 里的 TALKS 一一对应，这里只存 Clawd 说的第 2、4 句
        static readonly string[][] Talks = {
            new string[] { "数不清啦，你呢？", "那我们是好搭档～" },
            new string[] { "我是 Clawd，不是螃蟹！", "……这是手！" },
            new string[] { "嘘，别打扰 ta", "(小声) 好～" },
            new string[] { "你的蓝色也很酷！", "不要，我喜欢当我自己" },
            new string[] { "我是……像素块？", "嘿嘿，谢谢～" },
            new string[] { "有一点点…", "你软软的，真好" },
            new string[] { "别别别！", "吓死像素了……" },
            new string[] { "你不就是云吗", "哈哈哈哈" },
            new string[] { "我们去提醒 ta", "该睡觉啦！" },
            new string[] { "过了吗？", "太棒了，击掌！" },
            new string[] { "最喜欢了", "那我们一起守着 ta" },
            new string[] { "不会，你呢？", "那你怎么老是掉下来" }
        };

        public PetWindow()
        {
            cfgDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "ClawdPet");
            Title = "Clawd";
            WindowStyle = WindowStyle.None;
            AllowsTransparency = true;
            Background = Brushes.Transparent;
            ShowInTaskbar = false;
            Topmost = true;
            ResizeMode = ResizeMode.NoResize;
            LoadSettings();
            ApplySize();
            InitAgent();

            view.Pet = this;
            view.SnapsToDevicePixels = true;
            Content = view;
            view.MouseLeftButtonDown += OnDown;
            view.MouseLeftButtonUp += OnUp;
            view.MouseRightButtonUp += delegate { ShowMenu(); };
            Loaded += OnLoaded;
        }

        void ApplySize()
        {
            W = Math.Max(260, 14 * S + 60);
            H = 10 * S + BottomPad + HopMax + 112;
            Width = W;
            Height = H;
        }

        // ───────────── 启动 / 退出 ─────────────

        void OnLoaded(object sender, RoutedEventArgs e)
        {
            PresentationSource src = PresentationSource.FromVisual(this);
            if (src != null && src.CompositionTarget != null) dpi = src.CompositionTarget.TransformToDevice.M11;
            IntPtr hwnd = new WindowInteropHelper(this).Handle;
            SetWindowLong(hwnd, -20, GetWindowLong(hwnd, -20) | 0x80); // 不出现在 Alt+Tab
            linkMsg = RegisterWindowMessage("DesktopPetLink.v1");
            HwndSource hs = HwndSource.FromHwnd(hwnd);
            if (hs != null) hs.AddHook(LinkHook);

            Rect wa = SystemParameters.WorkArea;
            px = double.IsNaN(savedX) ? wa.Right - 240 : savedX;
            if (px < wa.Left + 60 || px > wa.Right - 60) px = wa.Right - 240;
            py = wa.Top + 80; // 从天而降登场
            ground = wa.Bottom;
            SetAct(Act.Fall);

            InitTray();

            sw.Start();
            timer = new DispatcherTimer(DispatcherPriority.Render);
            timer.Interval = TimeSpan.FromMilliseconds(30);
            timer.Tick += delegate
            {
                double now = sw.Elapsed.TotalSeconds;
                double dt = Math.Min(0.1, now - lastT);
                lastT = now;
                Step(dt);
            };
            timer.Start();

            int h = DateTime.Now.Hour;
            string hi = h < 5 ? "夜深了，还不睡呀？" : h < 11 ? "早上好！今天也加油～" : h < 14 ? "中午好，记得吃饭！" : h < 18 ? "下午好呀～" : h < 23 ? "晚上好！" : "夜深了，早点休息哦";
            Say(hi + "\n双击我报时，右键有菜单", 6);
        }

        void Quit()
        {
            SaveSettings();
            if (tray != null) { tray.Visible = false; tray.Dispose(); }
            Application.Current.Shutdown();
        }

        void LoadSettings()
        {
            try
            {
                string f = Path.Combine(cfgDir, "settings.txt");
                if (!File.Exists(f)) return;
                foreach (string line in File.ReadAllLines(f))
                {
                    int i = line.IndexOf('=');
                    if (i < 0) continue;
                    string k = line.Substring(0, i).Trim(), v = line.Substring(i + 1).Trim();
                    double d;
                    if (k == "scale" && double.TryParse(v, NumberStyles.Float, CultureInfo.InvariantCulture, out d) && d >= 3 && d <= 12) S = d;
                    else if (k == "roam") roamOn = v == "1";
                    else if (k == "water") waterOn = v == "1";
                    else if (k == "agent") agentOn = v == "1";
                    else if (k == "chip") chipOn = v == "1";
                    else if (k == "senses") sensesOn = v == "1";
                    else if (k == "fullhide") fullHide = v == "1";
                    else if (k == "x" && double.TryParse(v, NumberStyles.Float, CultureInfo.InvariantCulture, out d)) savedX = d;
                }
            }
            catch { }
        }

        void SaveSettings()
        {
            try
            {
                Directory.CreateDirectory(cfgDir);
                CultureInfo c = CultureInfo.InvariantCulture;
                File.WriteAllLines(Path.Combine(cfgDir, "settings.txt"), new string[] {
                    "scale=" + S.ToString(c),
                    "roam=" + (roamOn ? "1" : "0"),
                    "water=" + (waterOn ? "1" : "0"),
                    "agent=" + (agentOn ? "1" : "0"),
                    "chip=" + (chipOn ? "1" : "0"),
                    "senses=" + (sensesOn ? "1" : "0"),
                    "fullhide=" + (fullHide ? "1" : "0"),
                    "x=" + Math.Round(px).ToString(c)
                });
            }
            catch { }
        }

        // ───────────── 和 Codex 互动 ─────────────

        double Now { get { return sw.Elapsed.TotalSeconds; } }
        bool PeerHere { get { return Now - peerSeen < 1.5; } }
        bool Free { get { return act != Act.Drag && act != Act.Fall && !pressed; } }

        IntPtr LinkHook(IntPtr hwnd, int msg, IntPtr wp, IntPtr lp, ref bool handled)
        {
            if (linkMsg == 0 || (uint)msg != linkMsg) return IntPtr.Zero;
            handled = true;
            long w = wp.ToInt64(), l = lp.ToInt64();
            int code = (int)(w & 0xff);
            if (code == 1)
            {
                bool fresh = !PeerHere;
                if (fresh) peerSince = Now;
                peerWasHere = true;
                peerX = (short)(l & 0xffff) / dpi;
                peerY = (short)((l >> 16) & 0xffff) / dpi;
                peerFlags = (int)((w >> 8) & 0xff);
                peerSeen = Now;
                if (fresh && Now > 4 && act != Act.Sleep && Free) Say("Codex 来啦！", 3);
            }
            else if (code == 2) OnPeerEvent((int)((w >> 8) & 0xff), (int)((w >> 16) & 0xff));
            return IntPtr.Zero;
        }

        void SendEvent(int kind, int arg)
        {
            if (peer != IntPtr.Zero && linkMsg != 0)
                PostMessage(peer, linkMsg, new IntPtr(2 | (kind << 8) | (arg << 16)), IntPtr.Zero);
        }

        void After(double secs, Action a)
        {
            later.Add(new KeyValuePair<double, Action>(Now + secs, a));
        }

        void Link(double dt)
        {
            double now = Now;
            if (now - peerFindT > 2 || (peer != IntPtr.Zero && !IsWindow(peer)))
            {
                peerFindT = now;
                peer = FindWindow("BlueCloudDesktop", "Blue Cloud Desktop");
            }
            if (peer != IntPtr.Zero && now - peerTellT > 0.2)
            {
                peerTellT = now;
                int flags = (act == Act.Sleep ? 1 : 0) | (act == Act.Drag || pressed ? 2 : 0) | (act == Act.Fall || act == Act.Jump ? 4 : 0) | (agentBusy ? 8 : 0);
                int x = (int)Math.Round(px * dpi), y = (int)Math.Round(py * dpi);
                long pos = (long)(uint)((x & 0xffff) | ((y & 0xffff) << 16));
                PostMessage(peer, linkMsg, new IntPtr(1 | (flags << 8)), new IntPtr(pos));
            }
            for (int i = later.Count - 1; i >= 0; i--)
            {
                if (later[i].Key > now) continue;
                Action a = later[i].Value;
                later.RemoveAt(i);
                if (Free) a();
            }
            if (PeerHere) BuddyCheer();
            if (!PeerHere)
            {
                seeking = false; chasing = false; meetT = 0;
                if (peerWasHere)
                {
                    peerWasHere = false;
                    if (now - peerSince > 10 && Free && act != Act.Sleep) Say("Codex 走了吗？", 2.5);
                }
            }
            if (chasing)
            {
                // 你追我跑：追到 Codex 身边就算抓到，太久追不上就认输
                chaseT -= dt;
                double gap = peerX - px;
                if (!Free) chasing = false;
                else if (Math.Abs(gap) < 110)
                {
                    chasing = false;
                    SetAct(Act.Happy);
                    Say(chaseKind == 33 ? "找到你啦！" : "抓到你啦！", 2.4);
                    SendEvent(chaseKind, 0);
                    Spawn("♥", W / 2, H - BottomPad - 10 * S, 0, -45, 1.2, 3 * S + 4, HeartBr);
                }
                else if (chaseT <= 0)
                {
                    chasing = false;
                    SetAct(Act.Idle);
                    Say(chaseKind == 33 ? "出来吧，我认输～" : "呼…追不上…", 2.4);
                    SendEvent(chaseKind + 1, 0);
                }
                else
                {
                    dir = gap > 0 ? 1 : -1;
                    walkTarget = Math.Max(leftB, Math.Min(rightB, peerX - dir * 90));
                    if (act != Act.Walk) SetAct(Act.Walk);
                    meetT = 2;
                }
            }
            if (meetT > 0)
            {
                meetT -= dt;
                lookDx = peerX > px ? 1 : -1;
                lookDy = 0;
                if (act == Act.Idle && idleT < 0.6) idleT = 0.6;
            }
            if (seeking && act != Act.Walk)
            {
                // 走到了（或被打断）：到 Codex 身边就邀请它一起玩
                seeking = false;
                if (Free && Math.Abs(peerX - px) < 260) { meetT = 10; SendEvent(12, seekKind); }
            }
        }

        void SeekPeer(int kind)
        {
            if (!PeerHere) { Say("Codex 不在呢……", 2.5); return; }
            Say("我去找 Codex 玩！", 2.2);
            seeking = true;
            chasing = false;
            seekKind = kind;
            dir = peerX > px ? 1 : -1;
            walkTarget = Math.Max(leftB, Math.Min(rightB, peerX - dir * 125));
            SetAct(Act.Walk);
        }

        void OnPeerEvent(int kind, int arg)
        {
            if (!Free) return;
            if (kind == 50 || kind == 51)
            {
                // Codex 那边的 AI 做完了 / 出错了
                if (agentBusy || act == Act.Sleep || Now < reactCool) return;
                reactCool = Now + 8;
                if (kind == 50) { SetAct(Act.Wave); Say("Codex 那边做完啦，辛苦～", 2.6); }
                else { SetAct(Act.Look); Say("Codex 别急，慢慢来", 2.6); }
                return;
            }
            if (agentBusy && kind != 26 && kind != 27 && kind != 22 && kind != 23 && kind != 34) return;   // 在陪主人干活，不出去玩
            if (kind == 26)
            {
                // Codex 从午睡里醒了：一起醒
                if (act == Act.Sleep && napping) { napping = false; SetAct(Act.Idle); Say("唔…一起醒啦", 2.2); }
                return;
            }
            if (kind == 27)
            {
                // Codex 被甩过来撞到我了
                if (act == Act.Sleep) napping = false;
                SetAct(Act.Jump);
                Say("哎哟！谁撞我？", 2.4);
                return;
            }
            if (kind == 34)
            {
                // 捉迷藏里 Codex 自己跑出来了
                if (chasing && chaseKind == 33) { chasing = false; SetAct(Act.Idle); Say("原来你在这儿！", 2.2); }
                return;
            }
            if (kind == 20 || kind == 21 || kind == 24 || kind == 25 || kind == 30 || kind == 32 || kind == 35 || kind == 37 || kind == 38 || kind == 39)
            {
                if (act == Act.Sleep) return;
                meetT = 10;
                reactCool = Now + 9;
                chasing = false;
                SetAct(Act.Idle);
                idleT = 9;
                if (kind == 20)
                {
                    // 猜拳：参数低 2 位是 Codex 出的，高 2 位是我出的（0 石头 1 剪刀 2 布）
                    int theirs = arg & 3, mine = (arg >> 2) & 3;
                    int outcome = (theirs - mine + 3) % 3; // 0 平 1 我赢 2 我输
                    After(0.2, delegate { Say("石头、剪刀、布！", 1.4); });
                    After(0.5, delegate { SetAct(Act.Happy); });
                    After(1.6, delegate { Say(Hands[mine % 3] + "！", 1.3); });
                    if (outcome == 1) After(3.1, delegate { SetAct(Act.Dance); actDur = 2.2; Say("我赢啦！", 2.4); });
                    else if (outcome == 2) After(3.1, delegate { SetAct(Act.Land); Say("呜…再来一次！", 2.4); });
                    else After(3.1, delegate { Say("平手！下次再比", 2.4); });
                }
                else if (kind == 21)
                {
                    Say("站住！别跑～", 2);
                    After(0.9, delegate { chasing = true; chaseKind = 22; chaseT = 9; });
                }
                else if (kind == 24)
                {
                    After(0.3, delegate
                    {
                        SetAct(Act.Happy);
                        Say("贴贴！", 2.4);
                        for (int i = 0; i < 4; i++)
                            Spawn("♥", W / 2 + (rnd.NextDouble() - 0.5) * 10 * S, H - BottomPad - 9 * S, (rnd.NextDouble() - 0.5) * 30, -40 - rnd.NextDouble() * 30, 1.2, 3 * S + 4, HeartBr);
                    });
                }
                else if (kind == 25)
                {
                    After(0.5, delegate { Say("好…呼……", 2); });
                    After(1.0, delegate { SetAct(Act.Sleep); actDur = 22; napping = true; });
                }
                else if (kind == 30)
                {
                    // 赛跑：参数 bit0 = Codex 赢，bit1 = 往右跑
                    bool codexWins = (arg & 1) != 0;
                    int side = (arg & 2) != 0 ? 1 : -1;
                    Say("来呀，谁怕谁！", 1.2);
                    After(1.2, delegate
                    {
                        dir = side;
                        walkTarget = side > 0 ? rightB : leftB;
                        walkMul = codexWins ? 2.4 : 3.8;
                        SetAct(Act.Walk);
                    });
                    After(4.7, delegate { if (act == Act.Walk) SetAct(Act.Idle); });
                    if (codexWins) After(5.4, delegate { Say("呼…你好快！", 2.4); });
                    else After(5.4, delegate { SetAct(Act.Dance); actDur = 2.2; Say("我赢啦！", 2.4); });
                }
                else if (kind == 32)
                {
                    // 捉迷藏：先东张西望，再走过去把 Codex 找出来
                    After(0.9, delegate { SetAct(Act.Look); Say("咦，Codex 呢？", 2.2); });
                    After(3.4, delegate { chasing = true; chaseKind = 33; chaseT = 11; });
                }
                else if (kind == 35)
                {
                    After(0.7, delegate
                    {
                        int from = peerX > px ? 1 : -1;
                        Spawn("★", W / 2 + from * W * 0.42, H - BottomPad - 9 * S, -from * 130, -10, 0.8, 3 * S + 6, StarBr);
                        SetAct(Act.Happy);
                        Say("哇，谢谢！", 2.2);
                    });
                    After(2.8, delegate
                    {
                        int to = peerX > px ? 1 : -1;
                        Spawn("♥", W / 2, H - BottomPad - 9 * S, to * 140, -20, 0.9, 3 * S + 4, HeartBr);
                        Say("回礼～给你爱心", 2.2);
                        SendEvent(36, 0);
                    });
                }
                else if (kind == 37)
                {
                    After(0.5, delegate { SetAct(Act.Dance); actDur = 3.2; Say("♪～啦啦啦", 2.6); });
                }
                else if (kind == 38)
                {
                    After(0.15, delegate { SetAct(Act.Jump); Say("呀！吓我一跳！", 2); });
                    After(2.8, delegate { Say("哼，下次吓回来", 2.2); });
                }
                else
                {
                    // 跟我做：晚半拍学 Codex 挥手、跳、张望
                    After(1.5, delegate { SetAct(Act.Wave); });
                    After(3.6, delegate { SetAct(Act.Jump); });
                    After(4.8, delegate { SetAct(Act.Look); });
                    After(7.9, delegate { Say("嘿嘿，简单～", 2.2); });
                }
                return;
            }
            if (kind >= 1 && kind <= 4)
            {
                // Codex 发起的碰面：1 打招呼 2 聊天 3 击掌 4 跳舞
                if (act == Act.Sleep) return;
                meetT = 10;
                reactCool = Now + 9;
                chasing = false;
                SetAct(Act.Idle);
                idleT = 9;
                if (kind == 1) After(0.7, delegate { SetAct(Act.Wave); Say("嗨，Codex！", 2.2); });
                else if (kind == 2 && arg < Talks.Length)
                {
                    string[] t = Talks[arg];
                    After(1.8, delegate { Say(t[0], 2.6); });
                    After(5.4, delegate { Say(t[1], 2.6); });
                    After(7.2, delegate { Spawn("♥", W / 2, H - BottomPad - 10 * S, 0, -45, 1.2, 3 * S + 4, HeartBr); });
                }
                else if (kind == 3)
                {
                    After(0.6, delegate
                    {
                        SetAct(Act.Jump);
                        for (int i = 0; i < 5; i++)
                            Spawn("✦", W / 2 + (rnd.NextDouble() - 0.5) * 12 * S, H - BottomPad - 9 * S, (rnd.NextDouble() - 0.5) * 90, -50 - rnd.NextDouble() * 50, 0.9, 2.4 * S + 4, StarBr);
                    });
                    After(1.5, delegate { Say("耶！", 1.6); });
                }
                else if (kind == 4) After(0.4, delegate { SetAct(Act.Dance); Say("好呀！♪", 2.2); });
                return;
            }
            if (Now < reactCool || act == Act.Sleep) return;
            reactCool = Now + 6;
            meetT = 4;
            if (kind == 5) { SetAct(Act.Jump); Say("我也要摸摸！", 2.4); }
            else if (kind == 6)
            {
                int hour = DateTime.Now.Hour;
                if (hour >= 23 || hour < 6)
                {
                    Say("那我也睡啦…晚安", 2.4);
                    After(1.6, delegate { SetAct(Act.Sleep); actDur = 150; });
                }
                else Say("嘘……Codex 睡着了", 3);
            }
            else if (kind == 41) { SetAct(Act.Dance); Say("我也来跳！", 2.4); }
            else if (kind == 7) { SetAct(Act.Look); Say("Codex，你没事吧？", 2.6); }
            else if (kind == 8) Say("嘘，Codex 在陪主人专注", 3);
            else if (kind == 9) { SetAct(Act.Dance); Say("Codex 辛苦啦！", 3); }
            else if (kind == 10) { SetAct(Act.Jump); Say("放开 Codex！", 2.4); }
        }

        // ───────────── 托盘 ─────────────

        void InitTray()
        {
            try
            {
                System.Drawing.Bitmap bmp = new System.Drawing.Bitmap(32, 32);
                using (System.Drawing.Graphics g = System.Drawing.Graphics.FromImage(bmp))
                using (System.Drawing.SolidBrush body = new System.Drawing.SolidBrush(System.Drawing.Color.FromArgb(0xD9, 0x77, 0x57)))
                using (System.Drawing.SolidBrush eye = new System.Drawing.SolidBrush(System.Drawing.Color.FromArgb(0x1F, 0x1E, 0x1D)))
                {
                    g.Clear(System.Drawing.Color.Transparent);
                    int u = 2, ox = 2, oy = 6;
                    g.FillRectangle(body, ox + 2 * u, oy, 10 * u, 8 * u);
                    g.FillRectangle(body, ox, oy + 4 * u, 14 * u, 2 * u);
                    int[] legs = { 2, 4, 9, 11 };
                    foreach (int lx in legs) g.FillRectangle(body, ox + lx * u, oy + 8 * u, u, 2 * u);
                    g.FillRectangle(eye, ox + 4 * u, oy + 2 * u, u, 2 * u);
                    g.FillRectangle(eye, ox + 9 * u, oy + 2 * u, u, 2 * u);
                }
                tray = new System.Windows.Forms.NotifyIcon();
                tray.Icon = System.Drawing.Icon.FromHandle(bmp.GetHicon());
                tray.Text = "Clawd 桌宠";
                System.Windows.Forms.ContextMenuStrip m = new System.Windows.Forms.ContextMenuStrip();
                m.Items.Add("把 Clawd 叫回来", null, delegate { ComeBack(); });
                m.Items.Add("-");
                m.Items.Add("退出", null, delegate { Quit(); });
                tray.ContextMenuStrip = m;
                tray.DoubleClick += delegate { ComeBack(); };
                tray.Visible = true;
            }
            catch { }
        }

        void ComeBack()
        {
            Rect wa = SystemParameters.WorkArea;
            px = wa.Left + wa.Width / 2;
            py = wa.Top + 80;
            SetAct(Act.Fall);
            Say("我回来啦！", 3);
        }

        void TellTime()
        {
            string[] wd = { "日", "一", "二", "三", "四", "五", "六" };
            DateTime n = DateTime.Now;
            string s = "现在 " + n.ToString("HH:mm") + "\n" + n.Month + "月" + n.Day + "日 星期" + wd[(int)n.DayOfWeek];
            if (pomoEnd.HasValue) s += "\n番茄钟还剩 " + Span(pomoEnd.Value - n);
            SetAct(Act.Wave);
            Say(s, 4);
        }

        static string Span(TimeSpan t)
        {
            if (t.TotalSeconds < 0) t = TimeSpan.Zero;
            if (t.TotalHours >= 1) return (int)t.TotalHours + "小时" + t.Minutes + "分";
            return Math.Max(1, (int)Math.Ceiling(t.TotalMinutes)) + "分钟";
        }

        // ───────────── 交互 ─────────────

        void CursorPos(out double cx, out double cy)
        {
            POINT p;
            GetCursorPos(out p);
            cx = p.X / dpi;
            cy = p.Y / dpi;
        }

        void OnDown(object sender, MouseButtonEventArgs e)
        {
            pressed = true;
            dragging = false;
            clicks = e.ClickCount;
            CursorPos(out downCx, out downCy);
            downPx = px;
            downPy = py;
            view.CaptureMouse();
        }

        void OnUp(object sender, MouseButtonEventArgs e)
        {
            if (!pressed) return;
            pressed = false;
            view.ReleaseMouseCapture();
            if (dragging)
            {
                dragging = false;
                dropped = true;
                vy = 0;
                SetAct(py < ground - 2 ? Act.Fall : Act.Land);
                SaveSettings();
            }
            else if (clicks >= 2) TellTime();
            else Pet();
        }

        static readonly string[] PetLines = { "嘿嘿～", "好舒服～", "再摸摸！", "喜欢你！", "(=^▽^=)", "今天也辛苦啦" };
        static readonly string[] ChatLines = {
            "要不要休息一下眼睛？", "我是 Clawd，不是螃蟹！", "双击我可以报时哦", "右键有更多功能～",
            "写代码记得多保存", "伸个懒腰吧～", "今天的 bug 修完了吗？", "有我陪着你呢", "喝口水吧～"
        };

        void Pet()
        {
            if (act == Act.Sleep && napping) { napping = false; SendEvent(26, 0); }
            SetAct(Act.Happy);
            SendEvent(5, 0);
            for (int i = 0; i < 3; i++)
                Spawn("♥", W / 2 + (rnd.NextDouble() - 0.5) * 10 * S, H - BottomPad - 9 * S, (rnd.NextDouble() - 0.5) * 30, -40 - rnd.NextDouble() * 30, 1.1, 3 * S + 4, HeartBr);
            if (rnd.NextDouble() < 0.6) Say(PetLines[rnd.Next(PetLines.Length)], 2.2);
        }

        void Say(string text, double secs)
        {
            if (hiddenFull) return;
            bubble = text;
            bubbleT = secs;
            bubbleDur = secs;
        }

        void Spawn(string ch, double x, double y, double vx, double vyy, double life, double size, Brush br)
        {
            Particle p = new Particle();
            p.Ch = ch; p.X = x; p.Y = y; p.Vx = vx; p.Vy = vyy; p.Life = life; p.Size = size; p.Br = br;
            parts.Add(p);
        }

        MenuItem MI(string header, Action onClick)
        {
            MenuItem m = new MenuItem();
            m.Header = header;
            if (onClick != null) m.Click += delegate { onClick(); };
            return m;
        }

        MenuItem Check(string header, bool on, Action onClick)
        {
            MenuItem m = MI(header, onClick);
            m.IsCheckable = true;
            m.IsChecked = on;
            return m;
        }

        void ShowMenu()
        {
            ContextMenu cm = new ContextMenu();
            cm.Items.Add(MI("现在几点", delegate { TellTime(); }));
            MenuItem find = MI("和 Codex 玩", null);
            find.Items.Add(MI("随便玩玩", delegate { SeekPeer(0); }));
            find.Items.Add(MI("聊聊天", delegate { SeekPeer(2); }));
            find.Items.Add(MI("击掌", delegate { SeekPeer(3); }));
            find.Items.Add(MI("一起跳舞", delegate { SeekPeer(4); }));
            find.Items.Add(MI("猜拳", delegate { SeekPeer(20); }));
            find.Items.Add(MI("你追我跑", delegate { SeekPeer(21); }));
            find.Items.Add(MI("贴贴", delegate { SeekPeer(24); }));
            find.Items.Add(MI("一起午睡", delegate { SeekPeer(25); }));
            find.Items.Add(MI("赛跑", delegate { SeekPeer(30); }));
            find.Items.Add(MI("捉迷藏", delegate { SeekPeer(32); }));
            find.Items.Add(MI("送礼物", delegate { SeekPeer(35); }));
            find.Items.Add(MI("一起唱歌", delegate { SeekPeer(37); }));
            find.Items.Add(MI("吓一跳", delegate { SeekPeer(38); }));
            find.Items.Add(MI("跟我做", delegate { SeekPeer(39); }));
            find.IsEnabled = PeerHere;
            cm.Items.Add(find);

            MenuItem acts = MI("做个动作", null);
            acts.Items.Add(MI("打招呼", delegate { SetAct(Act.Wave); Say("嗨～", 1.8); }));
            acts.Items.Add(MI("跳一跳", delegate { SetAct(Act.Jump); }));
            acts.Items.Add(MI("跳舞", delegate { SetAct(Act.Dance); SendEvent(41, 0); }));
            acts.Items.Add(MI("散步", delegate { StartWalk(); }));
            acts.Items.Add(MI("东张西望", delegate { SetAct(Act.Look); }));
            acts.Items.Add(MI("思考", delegate { SetAct(Act.Think); }));
            acts.Items.Add(MI("睡觉", delegate { SetAct(Act.Sleep); actDur = 600; }));
            cm.Items.Add(acts);
            cm.Items.Add(new Separator());

            if (pomoEnd.HasValue)
                cm.Items.Add(MI("取消番茄钟（还剩 " + Span(pomoEnd.Value - DateTime.Now) + "）", delegate { pomoEnd = null; Say("番茄钟已取消", 2.5); }));
            else
                cm.Items.Add(MI("开始番茄钟（25 分钟）", delegate { pomoEnd = DateTime.Now.AddMinutes(25); SendEvent(8, 0); Say("专注 25 分钟，开始！\n到点我会叫你", 4); }));
            cm.Items.Add(Check("久坐喝水提醒（每 45 分钟）", waterOn, delegate
            {
                waterOn = !waterOn;
                nextWater = DateTime.Now.AddMinutes(45);
                SaveSettings();
            }));
            cm.Items.Add(new Separator());

            cm.Items.Add(AgentMenu());
            cm.Items.Add(Check("自由走动", roamOn, delegate { roamOn = !roamOn; SaveSettings(); }));
            MenuItem size = MI("大小", null);
            size.Items.Add(Check("小", S == 4, delegate { SetScale(4); }));
            size.Items.Add(Check("中", S == 6, delegate { SetScale(6); }));
            size.Items.Add(Check("大", S == 8, delegate { SetScale(8); }));
            cm.Items.Add(size);
            bool auto = Startup.Enabled;
            cm.Items.Add(Check("开机自启", auto, delegate
            {
                if (!Startup.Set(!auto)) Say("设置开机自启失败", 3);
                else Say(!auto ? "以后开机我就会出现～" : "已取消开机自启", 3);
            }));
            cm.Items.Add(new Separator());
            cm.Items.Add(MI("退出", delegate { Quit(); }));

            cm.PlacementTarget = view;
            cm.IsOpen = true;
        }

        void SetScale(double s)
        {
            S = s;
            ApplySize();
            SaveSettings();
        }

        // ───────────── 行为 ─────────────

        void SetAct(Act a)
        {
            if (a != Act.Walk) walkMul = 1;
            if (a == Act.Sleep && act != Act.Sleep) SendEvent(6, 0);
            if (a == Act.Drag && act != Act.Drag) SendEvent(10, 0);
            act = a;
            actT = 0;
            spawnT = 0;
            if (a == Act.Idle) idleT = 2 + rnd.NextDouble() * 5;
            else if (a == Act.Dance) actDur = 4.5;
            else if (a == Act.Sleep) actDur = 25 + rnd.NextDouble() * 30;
            else if (a == Act.Fall) vy = 0;
        }

        void StartWalk()
        {
            double dist = 80 + rnd.NextDouble() * 320;
            int d = rnd.Next(2) == 0 ? -1 : 1;
            if (PeerHere && Math.Abs(peerY - py) < 60 && Math.Abs(peerX - px) > 150 && rnd.NextDouble() < 0.3)
            {
                // 偶尔朝 Codex 那边溜达过去
                d = peerX > px ? 1 : -1;
                dist = Math.Abs(peerX - px) - 120;
            }
            if (px + d * dist < leftB || px + d * dist > rightB) d = -d;
            dir = d;
            walkTarget = Math.Max(leftB, Math.Min(rightB, px + d * dist));
            SetAct(Act.Walk);
        }

        void ChooseNext()
        {
            int hour = DateTime.Now.Hour;
            bool night = hour >= 23 || hour < 6;
            double r = rnd.NextDouble();
            if (night && r < 0.4) { SetAct(Act.Sleep); actDur = 120 + rnd.NextDouble() * 180; return; }
            r = rnd.NextDouble();
            if (r < 0.40) { if (roamOn) StartWalk(); else SetAct(Act.Look); }
            else if (r < 0.55) SetAct(Act.Look);
            else if (r < 0.67) SetAct(Act.Jump);
            else if (r < 0.77) SetAct(Act.Wave);
            else if (r < 0.84) { SetAct(Act.Dance); SendEvent(41, 0); }
            else if (r < 0.89) SetAct(Act.Sleep);
            else if (r < 0.95) SetAct(Act.Think);
            else SetAct(Act.Idle);
        }

        Rect WorkAreaAt(double x, double y)
        {
            try
            {
                System.Windows.Forms.Screen scr = System.Windows.Forms.Screen.FromPoint(new System.Drawing.Point((int)(x * dpi), (int)(y * dpi)));
                System.Drawing.Rectangle r = scr.WorkingArea;
                return new Rect(r.Left / dpi, r.Top / dpi, r.Width / dpi, r.Height / dpi);
            }
            catch { return SystemParameters.WorkArea; }
        }

        void Step(double dt)
        {
            actT += dt;
            hop = 0;
            double cx, cy;
            CursorPos(out cx, out cy);
            Rect wa = WorkAreaAt(px, py - 20);
            ground = wa.Bottom;
            leftB = wa.Left + 7 * S + 6;
            rightB = wa.Right - 7 * S - 6;

            double ddx = cx - px, ddy = cy - (py - 6 * S);
            lookDx = ddx > 60 ? 1 : ddx < -60 ? -1 : 0;
            lookDy = ddy < -180 ? -1 : 0;

            if (blinkHold > 0) blinkHold -= dt;
            else
            {
                blinkT -= dt;
                if (blinkT <= 0) { blinkHold = 0.13; blinkT = 2 + rnd.NextDouble() * 4; }
            }

            if (pressed)
            {
                if (!dragging && (Math.Abs(cx - downCx) > 5 || Math.Abs(cy - downCy) > 5))
                {
                    dragging = true;
                    SetAct(Act.Drag);
                }
                if (dragging)
                {
                    px = downPx + cx - downCx;
                    py = downPy + cy - downCy;
                }
            }

            AgentStep(dt);

            switch (act)
            {
                case Act.Work:
                    break;
                case Act.Talk:
                    if (actT > 2.6) SetAct(Act.Idle);
                    break;
                case Act.Oops:
                    if (actT > 1.6) SetAct(Act.Idle);
                    break;
                case Act.Idle:
                    if (!pressed)
                    {
                        idleT -= dt;
                        if (idleT <= 0) ChooseNext();
                    }
                    break;
                case Act.Look:
                    if (actT > 2.4) SetAct(Act.Idle);
                    break;
                case Act.Walk:
                    px += dir * 7.5 * S * dt * (chasing ? (chaseKind == 33 ? 2.2 : 3.5) : walkMul);
                    if ((dir > 0 && px >= walkTarget) || (dir < 0 && px <= walkTarget) || px <= leftB || px >= rightB) SetAct(Act.Idle);
                    break;
                case Act.Jump:
                    if (actT > 0.12)
                    {
                        double u = (actT - 0.12) / 0.55;
                        if (u >= 1) SetAct(Act.Land);
                        else hop = 4 * HopMax * u * (1 - u);
                    }
                    break;
                case Act.Wave:
                    if (actT > 1.8) SetAct(Act.Idle);
                    break;
                case Act.Dance:
                    spawnT -= dt;
                    if (spawnT <= 0)
                    {
                        spawnT = 0.45;
                        Spawn(rnd.Next(2) == 0 ? "♪" : "♫", W / 2 + (rnd.Next(2) == 0 ? -1 : 1) * (6 * S + rnd.NextDouble() * 12), H - BottomPad - 9 * S, (rnd.NextDouble() - 0.5) * 24, -32, 1.2, 3 * S + 5, ZBr);
                    }
                    if (actT > actDur) SetAct(Act.Idle);
                    break;
                case Act.Sleep:
                    spawnT -= dt;
                    if (spawnT <= 0)
                    {
                        spawnT = 1.3;
                        Spawn("z", W / 2 + 4 * S, H - BottomPad - 8.5 * S, 9, -20, 2.0, 2.6 * S + 6, ZBr);
                    }
                    if (actT > actDur)
                    {
                        if (napping) { napping = false; Say("睡得真香～", 2.2); }
                        SetAct(Act.Idle);
                    }
                    break;
                case Act.Think:
                    if (actT > 4) SetAct(Act.Idle);
                    break;
                case Act.Drag:
                    if (!dragging) SetAct(Act.Fall);
                    break;
                case Act.Fall:
                    vy += 2600 * dt;
                    py += vy * dt;
                    if (py >= ground)
                    {
                        py = ground;
                        bool hard = vy > 1100;
                        SetAct(Act.Land);
                        if (hard) SendEvent(7, 0);
                        if (hard && bubble == null) Say("哎哟！", 1.5);
                    }
                    break;
                case Act.Land:
                    if (actT > 0.3)
                    {
                        SetAct(Act.Idle);
                        if (dropped)
                        {
                            // 被放到 Codex 身边：打个招呼
                            dropped = false;
                            if (PeerHere && Math.Abs(peerX - px) < 230 && Math.Abs(peerY - py) < 60) { meetT = 10; SendEvent(12, 0); }
                        }
                    }
                    break;
                case Act.Happy:
                    hop = Math.Abs(Math.Sin(actT / 1.1 * Math.PI * 2)) * 14;
                    if (actT > 1.1) SetAct(Act.Idle);
                    break;
            }

            if (act != Act.Drag && act != Act.Fall)
            {
                if (py < ground - 2) SetAct(Act.Fall);
                else py = ground;
                if (px < leftB) px = leftB;
                if (px > rightB) px = rightB;
            }

            // 定时器
            DateTime nowL = DateTime.Now;
            if (pomoEnd.HasValue && nowL >= pomoEnd.Value)
            {
                pomoEnd = null;
                SendEvent(9, 0);
                Say("番茄钟结束！\n休息 5 分钟吧～", 10);
                if (act != Act.Drag && act != Act.Fall) SetAct(Act.Dance);
            }
            if (waterOn && nowL >= nextWater)
            {
                nextWater = nowL.AddMinutes(45);
                Say("坐了 45 分钟啦，\n起来喝口水、活动一下吧！", 10);
                if (act != Act.Drag && act != Act.Fall) SetAct(Act.Wave);
            }
            if (nowL.Minute == 0 && nowL.Hour != lastHour)
            {
                if (lastHour != -1 || nowL.Second < 5) Say("整点啦：" + nowL.ToString("HH:mm"), 4);
                lastHour = nowL.Hour;
            }
            else if (lastHour == -1) lastHour = nowL.Hour;

            Link(dt);

            chatT -= dt;
            if (chatT <= 0)
            {
                chatT = 180 + rnd.NextDouble() * 240;
                if (bubble == null && !agentBusy && (act == Act.Idle || act == Act.Walk || act == Act.Look))
                    Say(ChatLines[rnd.Next(ChatLines.Length)], 4);
            }

            if (bubble != null)
            {
                bubbleT -= dt;
                if (bubbleT <= 0) bubble = null;
            }
            for (int i = parts.Count - 1; i >= 0; i--)
            {
                Particle p = parts[i];
                p.Age += dt;
                p.X += p.Vx * dt;
                p.Y += p.Vy * dt;
                if (p.Age >= p.Life) parts.RemoveAt(i);
            }

            Left = Math.Round(px - W / 2);
            Top = Math.Round(py - H + BottomPad);
            view.InvalidateVisual();
        }

        // ───────────── 绘制 ─────────────

        double ox, oy;

        double Snap(double v) { return Math.Round(v * dpi) / dpi; }

        void R(DrawingContext dc, Brush b, double x, double y, double w, double h)
        {
            if (w <= 0 || h <= 0) return;
            double x0 = Snap(ox + x * S), y0 = Snap(oy + y * S), x1 = Snap(ox + (x + w) * S), y1 = Snap(oy + (y + h) * S);
            dc.DrawRectangle(b, null, new Rect(x0, y0, x1 - x0, y1 - y0));
        }

        FormattedText FT(string s, double size, Brush br, Typeface face)
        {
            return new FormattedText(s, CultureInfo.CurrentUICulture, FlowDirection.LeftToRight, face, size, br, dpi);
        }

        public void Draw(DrawingContext dc)
        {
            ox = W / 2 - 7 * S;
            oy = H - BottomPad - 10 * S - hop;

            double bodyDx = 0, bodyDy = 0, la = 0, ra = 0, eyeDx = lookDx, eyeDy = lookDy;
            double[] lift = new double[4];
            int eye = blinkHold > 0 ? 1 : 0; // 0 睁眼 1 眨眼 2 开心 3 睡觉 4 惊讶
            double t = actT;
            int ph;
            bool grounded = true;

            switch (act)
            {
                case Act.Idle:
                    bodyDy = ((int)(t / 0.9)) % 2 == 0 ? 0 : 0.5;
                    break;
                case Act.Look:
                    eyeDx = ((int)(t / 0.6)) % 2 == 0 ? -1 : 1;
                    eyeDy = 0;
                    break;
                case Act.Walk:
                    ph = ((int)(t / 0.14)) % 2;
                    lift[0] = lift[2] = ph == 0 ? 1 : 0;
                    lift[1] = lift[3] = ph == 1 ? 1 : 0;
                    bodyDy = ph == 0 ? 0 : 0.5;
                    la = ph == 0 ? -0.5 : 0.5;
                    ra = -la;
                    eyeDx = dir;
                    eyeDy = 0;
                    break;
                case Act.Jump:
                    if (t < 0.12) bodyDy = 1;
                    else { la = ra = -2; eye = eye == 1 ? 1 : 4; }
                    break;
                case Act.Wave:
                    ra = ((int)(t / 0.18)) % 2 == 0 ? -3.5 : -2;
                    eye = 2;
                    break;
                case Act.Dance:
                    ph = ((int)(t / 0.28)) % 4;
                    bodyDx = ph == 0 ? -1 : ph == 2 ? 1 : 0;
                    bodyDy = ph % 2 == 1 ? 0.5 : 0;
                    la = ph % 2 == 0 ? -2.5 : 1;
                    ra = ph % 2 == 0 ? 1 : -2.5;
                    lift[0] = ph == 1 ? 1 : 0;
                    lift[3] = ph == 3 ? 1 : 0;
                    eye = 2;
                    break;
                case Act.Sleep:
                    bodyDy = 2;
                    la = ra = 0.5;
                    eye = 3;
                    break;
                case Act.Think:
                    ph = ((int)(t / 0.12)) % 2;
                    la = ph == 0 ? -0.5 : 0.5;
                    ra = -la;
                    eyeDx = 0;
                    eyeDy = -1;
                    break;
                case Act.Drag:
                    ph = ((int)(t / 0.2)) % 2;
                    lift[0] = lift[2] = ph == 0 ? -1 : 0;
                    lift[1] = lift[3] = ph == 1 ? -1 : 0;
                    la = ra = -1.5;
                    eye = 4;
                    grounded = false;
                    break;
                case Act.Fall:
                    la = ra = -2.5;
                    eye = 4;
                    lift[0] = lift[1] = lift[2] = lift[3] = -0.5;
                    grounded = false;
                    break;
                case Act.Land:
                    bodyDy = t < 0.14 ? 1.5 : 0.5;
                    la = ra = 0.5;
                    eye = 1;
                    break;
                case Act.Happy:
                    la = ra = -1.5;
                    eye = 2;
                    break;
                case Act.Work:
                case Act.Talk:
                case Act.Oops:
                    AgentPose(ref bodyDx, ref bodyDy, ref la, ref ra, ref eyeDx, ref eyeDy, ref eye, lift);
                    break;
            }

            // 影子
            if (grounded)
            {
                double k = 1 - hop / (HopMax * 2.2);
                dc.DrawEllipse(ShadowBr, null, new Point(W / 2, H - BottomPad + 1), 6.2 * S * k, Math.Max(2, 0.5 * S * k));
            }

            // 点击命中区域（几乎全透明）
            R(dc, HitBr, 0, 0, 14, 10);

            // 腿
            double[] legX = { 2, 4, 9, 11 };
            for (int i = 0; i < 4; i++)
            {
                double top = 8 + bodyDy - 0.2;
                double bottom = 10 - lift[i];
                R(dc, BodyBr, legX[i] + bodyDx, top, 1, bottom - top);
            }
            // 手
            R(dc, BodyBr, 0 + bodyDx, 4 + bodyDy + la, 2.2, 2);
            R(dc, BodyBr, 11.8 + bodyDx, 4 + bodyDy + ra, 2.2, 2);
            // 身体
            R(dc, BodyBr, 2 + bodyDx, bodyDy, 10, 8);

            // 眼睛
            double ey = 2 + bodyDy + eyeDy;
            for (int i = 0; i < 2; i++)
            {
                double ex = (i == 0 ? 4 : 9) + bodyDx + eyeDx;
                if (eye == 0) R(dc, EyeBr, ex, ey, 1, 2);
                else if (eye == 1) R(dc, EyeBr, ex - 0.25, ey + 1, 1.5, 0.5);
                else if (eye == 2)
                {
                    R(dc, EyeBr, ex - 1, ey + 1, 1, 1);
                    R(dc, EyeBr, ex, ey, 1, 1);
                    R(dc, EyeBr, ex + 1, ey + 1, 1, 1);
                }
                else if (eye == 3) R(dc, EyeBr, ex - 0.5, ey + 1.25, 2, 0.5);
                else R(dc, EyeBr, ex, ey - 0.5, 1, 3);
            }

            // 思考时头顶的小火花
            double headTop = oy + bodyDy * S;
            DrawAgentProps(dc, bodyDx, bodyDy, headTop);
            DrawChip(dc);
            if (act == Act.Think)
            {
                FormattedText sp = FT("✻", 3 * S + 4, BodyBr, SymFace);
                double scx = W / 2, scy = headTop - 2.4 * S;
                double ang = ((int)(t / 0.15)) * 30;
                dc.PushTransform(new RotateTransform(ang, scx, scy));
                dc.DrawText(sp, new Point(scx - sp.Width / 2, scy - sp.Height / 2));
                dc.Pop();
            }

            // 粒子
            foreach (Particle p in parts)
            {
                double a = 1 - p.Age / p.Life;
                dc.PushOpacity(Math.Max(0, Math.Min(1, a * 1.6)));
                FormattedText ft = FT(p.Ch, p.Size, p.Br, SymFace);
                // 深色描边保证在浅色壁纸上也看得见
                Geometry g = ft.BuildGeometry(new Point(p.X - ft.Width / 2, p.Y - ft.Height / 2 - hop));
                dc.DrawGeometry(p.Br, OutlinePen, g);
                dc.Pop();
            }

            // 气泡
            if (bubble != null)
            {
                FormattedText ft = FT(bubble, 13, BubbleFg, TextFace);
                ft.MaxTextWidth = 200;
                ft.TextAlignment = TextAlignment.Center;
                double tw = Math.Min(200, ft.WidthIncludingTrailingWhitespace);
                double bw = Math.Max(48, tw + 22), bh = ft.Height + 14;
                double cx = W / 2;
                bool above = act == Act.Think || (act == Act.Work && (workView == "think" || workView == "wait" || workView == "subagent" || (agentBusy && watcher.Active >= 2))) || act == Act.Oops;
                double yb = headTop - 12 - (above ? 4.4 * S : 0);
                double y0 = Math.Round(yb - bh);
                if (y0 < 2) y0 = 2;
                yb = y0 + bh;
                double x0 = Math.Round(cx - bw / 2);
                double fade = Math.Min(1, Math.Min(bubbleT / 0.25, (bubbleDur - bubbleT) / 0.15));
                dc.PushOpacity(Math.Max(0, fade));
                dc.DrawRoundedRectangle(BubbleBg, BubblePen, new Rect(x0, y0, bw, bh), 9, 9);
                StreamGeometry tail = new StreamGeometry();
                using (StreamGeometryContext c = tail.Open())
                {
                    c.BeginFigure(new Point(cx - 6, yb - 1), true, false);
                    c.LineTo(new Point(cx, yb + 7), true, false);
                    c.LineTo(new Point(cx + 6, yb - 1), true, false);
                }
                dc.DrawGeometry(BubbleBg, BubblePen, tail);
                dc.DrawRectangle(BubbleBg, null, new Rect(cx - 5.2, yb - 2.5, 10.4, 2.6));
                dc.DrawText(ft, new Point(x0 + (bw - 200) / 2, y0 + 7));
                dc.Pop();
            }
        }

        static readonly Pen OutlinePen = MakeOutline();
        static Pen MakeOutline()
        {
            Pen p = new Pen(Solid(150, 0x1F, 0x1E, 0x1D), 0.8);
            p.Freeze();
            return p;
        }

        // ───────────── 自检截图（--shots） ─────────────

        public void RenderSheet(string path)
        {
            Act[] acts = (Act[])Enum.GetValues(typeof(Act));
            int cols = 4, rows = (acts.Length + cols - 1) / cols;
            DrawingVisual dv = new DrawingVisual();
            using (DrawingContext dc = dv.RenderOpen())
            {
                dc.DrawRectangle(Solid(255, 0x5B, 0x7C, 0x99), null, new Rect(0, 0, cols * W, rows * H));
                for (int i = 0; i < acts.Length; i++)
                {
                    act = acts[i];
                    actT = act == Act.Jump ? 0.4 : act == Act.Land ? 0.05 : 0.3;
                    hop = act == Act.Jump ? 40 : act == Act.Happy ? 10 : 0;
                    parts.Clear();
                    bubble = null;
                    if (i == 0) { bubble = "早上好！今天也加油～\n双击我报时，右键有菜单"; bubbleT = bubbleDur = 5; bubbleT = 3; }
                    if (act == Act.Wave) { bubble = "嗨～"; bubbleDur = 5; bubbleT = 3; }
                    if (act == Act.Sleep) Spawn("z", W / 2 + 5 * S, H - BottomPad - 10 * S, 0, 0, 2, 2.6 * S + 6, ZBr);
                    if (act == Act.Happy) Spawn("♥", W / 2 - 3 * S, H - BottomPad - 12 * S, 0, 0, 2, 3 * S + 4, HeartBr);
                    if (act == Act.Dance) Spawn("♪", W / 2 + 8 * S, H - BottomPad - 11 * S, 0, 0, 2, 3 * S + 5, ZBr);
                    dc.PushTransform(new TranslateTransform((i % cols) * W, (i / cols) * H));
                    Draw(dc);
                    FormattedText lb = FT(act.ToString(), 12, Brushes.White, TextFace);
                    dc.DrawText(lb, new Point(6, 4));
                    dc.Pop();
                }
            }
            RenderTargetBitmap rtb = new RenderTargetBitmap((int)(cols * W), (int)(rows * H), 96, 96, PixelFormats.Pbgra32);
            rtb.Render(dv);
            PngBitmapEncoder enc = new PngBitmapEncoder();
            enc.Frames.Add(BitmapFrame.Create(rtb));
            using (FileStream fs = File.Create(path)) enc.Save(fs);
        }
    }

    public static class Program
    {
        [STAThread]
        public static void Main(string[] args)
        {
            string logDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "ClawdPet");
            AppDomain.CurrentDomain.UnhandledException += delegate(object s, UnhandledExceptionEventArgs e)
            {
                try
                {
                    Directory.CreateDirectory(logDir);
                    File.AppendAllText(Path.Combine(logDir, "error.log"), DateTime.Now + "\r\n" + e.ExceptionObject + "\r\n\r\n");
                }
                catch { }
            };

            if (args.Length >= 2 && args[0] == "--watch-test")
            {
                // 回放一个会话记录文件，把识别出的事件写到第三个参数指定的文件里
                ClaudeWatcher cw = new ClaudeWatcher(Path.GetDirectoryName(Path.GetFullPath(args[1])));
                List<string> outLines = new List<string>();
                foreach (AgentEvent e in cw.Replay(args[1], DateTime.UtcNow))
                    outLines.Add(e.Kind + (e.Cat != null ? " cat=" + e.Cat : "") + (e.Tool != null ? " tool=" + e.Tool : "") + (e.Steps > 0 ? " steps=" + e.Steps : ""));
                File.WriteAllLines(args.Length >= 3 ? args[2] : "watch-test.txt", outLines.ToArray());
                return;
            }
            if (args.Length >= 2 && args[0] == "--shots")
            {
                RunShots(args[1]);
                return;
            }

            RunPet();
        }

        [System.Runtime.CompilerServices.MethodImpl(System.Runtime.CompilerServices.MethodImplOptions.NoInlining)]
        static void RunShots(string dir)
        {
            Directory.CreateDirectory(dir);
            new PetWindow().RenderSheet(Path.Combine(dir, "poses.png"));
            new PetWindow().RenderAgentSheet(Path.Combine(dir, "agent.png"));
        }

        [System.Runtime.CompilerServices.MethodImpl(System.Runtime.CompilerServices.MethodImplOptions.NoInlining)]
        static void RunPet()
        {
            bool created;
            using (Mutex mutex = new Mutex(true, "ClawdPet_SingleInstance", out created))
            {
                if (!created) return;
                Application app = new Application();
                app.ShutdownMode = ShutdownMode.OnExplicitShutdown;
                PetWindow w = new PetWindow();
                w.Closed += delegate { app.Shutdown(); };
                app.Run(w);
            }
        }
    }
}
