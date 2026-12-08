using System;
using System.Collections.Generic;
using System.Globalization;
using System.Windows;
using System.Windows.Media;

namespace ClawdPet
{
    // Agent 工作感应 + 电脑操作感应
    public partial class PetWindow
    {
        static readonly Brush LaptopBr = Solid(255, 0x3B, 0x3A, 0x37);
        static readonly Brush LaptopEdgeBr = Solid(255, 0x5A, 0x58, 0x54);
        static readonly Brush ScreenBr = Solid(255, 0x16, 0x16, 0x18);
        static readonly Brush GlowBr = Solid(255, 0x8F, 0xD3, 0xFF);
        static readonly Brush GreenBr = Solid(255, 0x7C, 0xE3, 0x8B);
        static readonly Brush RedBr = Solid(255, 0xE5, 0x48, 0x4D);
        static readonly Brush PaperBr = Solid(255, 0xFA, 0xF8, 0xF2);
        static readonly Brush InkBr = Solid(255, 0x9A, 0x96, 0x8C);
        static readonly Brush GlobeBr = Solid(255, 0x4C, 0x9B, 0xE8);
        static readonly Brush LandBr = Solid(255, 0x6C, 0xC4, 0x6C);
        static readonly Brush BoardBr = Solid(255, 0xA8, 0x74, 0x3F);
        static readonly Brush ChipBg = Solid(220, 0x1F, 0x1E, 0x1D);
        static readonly Brush ChipFg = Solid(255, 0xF5, 0xF2, 0xEA);
        static readonly Brush ChipDot = Solid(255, 0xD9, 0x77, 0x57);
        static readonly Pen LensPen = MakeLensPen();
        static Pen MakeLensPen()
        {
            Pen p = new Pen(Solid(255, 0x3B, 0x3A, 0x37), 2.2);
            p.Freeze();
            return p;
        }

        ClaudeWatcher watcher;
        readonly Senses senses = new Senses();
        bool agentOn = true, chipOn = true, sensesOn = true, fullHide = true;
        bool agentBusy, typingAlong, userSleep, hiddenFull;
        double agentPollT, toolSayT, errSayT, typeSayT, buddySayT, typingQuietT;
        int lastActive;
        string workView = "think";   // think edit terminal read web subagent plan wait other
        DateTime agentStartedAt = DateTime.UtcNow;

        string L(string key)
        {
            string[] arr;
            if (AgentLines.Lines.TryGetValue(key, out arr) && arr.Length > 0) return arr[rnd.Next(arr.Length)];
            return null;
        }

        void SayKey(string key, double secs)
        {
            if (hiddenFull) return;
            string s = L(key);
            if (s != null) Say(s, secs);
        }

        void InitAgent()
        {
            watcher = new ClaudeWatcher(ClaudeWatcher.DefaultRoot());
        }

        static string ShortTool(string tool)
        {
            if (string.IsNullOrEmpty(tool)) return "";
            if (tool.StartsWith("mcp__"))
            {
                int i = tool.LastIndexOf("__");
                if (i > 4 && i + 2 < tool.Length) tool = tool.Substring(i + 2);
            }
            return tool.Length > 16 ? tool.Substring(0, 15) + "…" : tool;
        }

        static string Clock(double secs)
        {
            int s = (int)Math.Max(0, secs);
            return s >= 3600 ? (s / 3600) + ":" + ((s / 60) % 60).ToString("00") + ":" + (s % 60).ToString("00")
                             : (s / 60) + ":" + (s % 60).ToString("00");
        }

        void AgentStep(double dt)
        {
            double now = Now;
            if (sensesOn) senses.Update(now, dt);

            agentPollT -= dt;
            if (agentPollT <= 0)
            {
                agentPollT = 0.4;
                if (agentOn && watcher != null)
                {
                    List<AgentEvent> evs;
                    try { evs = watcher.Poll(DateTime.UtcNow); }
                    catch { evs = new List<AgentEvent>(); }
                    foreach (AgentEvent e in evs) OnAgentEvent(e);
                    if (watcher.Active >= 2 && lastActive < 2) SayKey("multi", 3);
                    lastActive = watcher.Active;
                }
            }
            agentBusy = agentOn && watcher != null && watcher.Online && watcher.Phase != "idle";

            // 全屏（看视频/打游戏/演示）时淡出
            bool wantHide = sensesOn && fullHide && senses.Fullscreen;
            if (wantHide != hiddenFull) hiddenFull = wantHide;
            double target = hiddenFull ? 0 : 1;
            if (Math.Abs(Opacity - target) > 0.001) Opacity = Math.Max(0, Math.Min(1, Opacity + Math.Sign(target - Opacity) * dt * 3));

            // 电脑操作感应
            if (sensesOn && !agentBusy)
            {
                if (!typingAlong && senses.Typing && senses.TypingFor > 2.5 && Free && (act == Act.Idle || act == Act.Look))
                {
                    typingAlong = true;
                    SetAct(Act.Work);
                }
                if (typingAlong && senses.TypingFor > 20 && now > typeSayT) { typeSayT = now + 900; SayKey("user_typing", 3); }
                if (!userSleep && senses.Idle > 300 && act == Act.Idle && !pressed)
                {
                    userSleep = true;
                    SetAct(Act.Sleep);
                    actDur = 1e9;
                    SayKey("user_idle_sleep", 3);
                }
            }
            if (userSleep && senses.Idle < 1.5)
            {
                userSleep = false;
                if (act == Act.Sleep) { SetAct(Act.Wave); SayKey("user_back", 3); }
            }
            if (typingAlong)
            {
                typingQuietT = senses.Typing ? 0 : typingQuietT + dt;
                if (typingQuietT > 2 || agentBusy || !sensesOn || act != Act.Work) typingAlong = false;
            }

            // Agent 在干活：原地进入工作姿态
            if (agentBusy && Free && !napping && (act == Act.Idle || act == Act.Look || act == Act.Walk || act == Act.Think || act == Act.Sleep))
            {
                userSleep = false;
                seeking = false; chasing = false;
                SetAct(Act.Work);
            }
            if (act == Act.Work && !agentBusy && !typingAlong) SetAct(Act.Idle);

            if (agentBusy)
            {
                if (watcher.Phase == "waiting") workView = "wait";
                else if (watcher.Phase == "thinking") workView = "think";
                else workView = watcher.Cat == "ask" ? "wait" : string.IsNullOrEmpty(watcher.Cat) ? "other" : watcher.Cat;
            }
            else if (typingAlong) workView = "edit";
        }

        void OnAgentEvent(AgentEvent e)
        {
            double now = Now;
            switch (e.Kind)
            {
                case "online":
                    agentStartedAt = DateTime.UtcNow;
                    if (now < 8) After(7, delegate { SayKey("online", 3); });
                    else SayKey("online", 3);
                    break;
                case "offline":
                    SayKey("offline", 3);
                    break;
                case "thinking":
                    if (rnd.NextDouble() < 0.5) SayKey("thinking", 2.4);
                    break;
                case "agent_start":
                    toolSayT = now + 20;
                    SayKey(rnd.NextDouble() < 0.5 ? "agent_start" : "tool_" + (e.Cat == "other" || e.Cat == "ask" ? "edit" : e.Cat), 2.6);
                    break;
                case "tool":
                    if (now > toolSayT && rnd.NextDouble() < 0.35 && e.Cat != "other" && e.Cat != "ask")
                    {
                        toolSayT = now + 25;
                        SayKey("tool_" + e.Cat, 2.4);
                    }
                    break;
                case "waiting":
                    SayKey("waiting", 4);
                    break;
                case "chat_done":
                    if (Free && watcher.Phase != "waiting") SetAct(Act.Talk);   // 别的会话在等你确认时保持问号
                    SayKey("chat_done", 3);
                    break;
                case "agent_done":
                    if (Free && watcher.Phase != "waiting") SetAct(Act.Happy);
                    Spawn("✔", W / 2, H - BottomPad - 12 * S, 0, -38, 1.4, 3.2 * S + 6, GreenBr);
                    for (int i = 0; i < 4; i++)
                        Spawn("✦", W / 2 + (rnd.NextDouble() - 0.5) * 12 * S, H - BottomPad - 9 * S, (rnd.NextDouble() - 0.5) * 90, -50 - rnd.NextDouble() * 40, 0.9, 2.2 * S + 4, StarBr);
                    {
                        string line = L("agent_done");
                        if (line != null && !hiddenFull) Say(line + "\n" + e.Steps + " 步 · " + Clock(e.Secs), 4);
                    }
                    SendEvent(50, Math.Min(255, e.Steps));
                    break;
                case "error":
                    if (now < errSayT) break;
                    errSayT = now + 12;
                    if (Free && act != Act.Happy) SetAct(Act.Oops);
                    SayKey("error", 2.6);
                    SendEvent(51, 0);
                    break;
                case "denied":
                case "interrupted":
                    if (Free) SetAct(Act.Jump);
                    SayKey("interrupted", 2.6);
                    break;
                case "long_task":
                    SayKey("long_task", 3);
                    break;
            }
        }

        // 伙伴的 Agent 在忙：偶尔给它加油
        void BuddyCheer()
        {
            double now = Now;
            if ((peerFlags & 8) == 0 || agentBusy || !Free || act == Act.Sleep || now < buddySayT || bubble != null) return;
            buddySayT = now + 420 + rnd.NextDouble() * 300;
            lookDx = peerX > px ? 1 : -1;
            SayKey("buddy_working", 3);
        }

        // ───────────── 姿态 ─────────────

        void AgentPose(ref double bodyDx, ref double bodyDy, ref double la, ref double ra, ref double eyeDx, ref double eyeDy, ref int eye, double[] lift)
        {
            double t = actT;
            int ph;
            if (act == Act.Talk)
            {
                ph = ((int)(t / 0.22)) % 4;
                la = ph == 0 ? -1.5 : ph == 2 ? -0.5 : -1;
                ra = ph == 1 ? -1.5 : ph == 3 ? -0.5 : -1;
                bodyDy = ph % 2 == 0 ? 0 : 0.3;
                eye = ((int)(t / 0.5)) % 2 == 0 ? 2 : 0;
                eyeDx = 0; eyeDy = 0;
                return;
            }
            if (act == Act.Oops)
            {
                bodyDx = t < 0.8 ? (((int)(t / 0.06)) % 2 == 0 ? -0.5 : 0.5) : 0;
                la = ra = -2.5;
                eye = 4;
                eyeDx = 0;
                return;
            }
            // Act.Work
            switch (workView)
            {
                case "think":
                    ph = ((int)(t / 0.12)) % 2;
                    la = ph == 0 ? -0.5 : 0.5;
                    ra = -la;
                    eyeDx = 0; eyeDy = -1;
                    break;
                case "edit":
                    ph = ((int)(t / 0.09)) % 2;
                    la = ph == 0 ? 0.6 : 1.2;
                    ra = ph == 0 ? 1.2 : 0.6;
                    eyeDx = 0; eyeDy = 1;
                    bodyDy = 0.3;
                    break;
                case "terminal":
                    ph = ((int)(t / 0.1)) % 2;
                    ra = ph == 0 ? 0.2 : 0.8;
                    la = 0.5;
                    eyeDx = 1; eyeDy = 0;
                    break;
                case "read":
                    la = -1.5;
                    ra = -1 + 0.5 * Math.Sin(t * 3);
                    eyeDx = -1; eyeDy = 0;
                    break;
                case "web":
                    ra = -2.5;
                    la = 0;
                    eyeDx = 1; eyeDy = -1;
                    break;
                case "subagent":
                    ph = ((int)(t / 0.3)) % 2;
                    la = ph == 0 ? -2.5 : -0.5;
                    ra = ph == 0 ? -0.5 : -2.5;
                    eyeDx = 0; eyeDy = -1;
                    break;
                case "plan":
                    la = -1.5;
                    ra = ((int)(t / 0.15)) % 2 == 0 ? -0.5 : 0;
                    eyeDx = -1; eyeDy = 1;
                    break;
                case "wait":
                    ra = ((int)(t / 0.5)) % 2 == 0 ? -3.5 : -3;
                    la = 0.5;
                    eyeDx = 0; eyeDy = 0;
                    bodyDy = Math.Abs(Math.Sin(t * 2.5)) * 0.4;
                    break;
                default:
                    ph = ((int)(t / 0.25)) % 2;
                    la = ph == 0 ? -0.8 : 0;
                    ra = ph == 0 ? 0 : -0.8;
                    eyeDx = 1; eyeDy = 1;
                    break;
            }
            if (agentBusy && watcher.Active >= 2)
            {
                // 多个会话同时在跑：抛接
                ph = ((int)(t / 0.3)) % 2;
                la = ph == 0 ? -2.5 : -0.5;
                ra = ph == 0 ? -0.5 : -2.5;
            }
        }

        // 机身前方的道具；在身体之后绘制
        void DrawAgentProps(DrawingContext dc, double bodyDx, double bodyDy, double headTop)
        {
            double t = actT;
            if (act == Act.Oops)
            {
                FormattedText ex = FT("!", 4 * S + 6, RedBr, TextFace);
                dc.DrawText(ex, new Point(W / 2 + 4 * S, headTop - 3 * S - ex.Height / 2 + Math.Sin(t * 20) * 1.5));
                return;
            }
            if (act == Act.Talk)
            {
                FormattedText dots = FT(((int)(t / 0.3)) % 3 == 0 ? "·" : ((int)(t / 0.3)) % 3 == 1 ? "··" : "···", 3 * S + 6, BodyBr, TextFace);
                dc.DrawText(dots, new Point(W / 2 + 6 * S, headTop - 1.5 * S - dots.Height / 2));
                return;
            }
            if (act != Act.Work) return;

            bool juggling = agentBusy && watcher.Active >= 2;
            switch (workView)
            {
                case "think":
                    {
                        FormattedText sp = FT("✻", 3 * S + 4, BodyBr, SymFace);
                        double scx = W / 2, scy = headTop - 2.4 * S;
                        dc.PushTransform(new RotateTransform(((int)(t / 0.15)) * 30, scx, scy));
                        dc.DrawText(sp, new Point(scx - sp.Width / 2, scy - sp.Height / 2));
                        dc.Pop();
                    }
                    break;
                case "edit":
                    // 笔记本：屏幕背面朝外，挡住下半身，只露出眼睛和手
                    R(dc, LaptopBr, 2.6 + bodyDx, 4.6, 8.8, 4.4);
                    R(dc, LaptopEdgeBr, 2.6 + bodyDx, 4.6, 8.8, 0.35);
                    R(dc, LaptopEdgeBr, 1.6 + bodyDx, 9.0, 10.8, 0.7);
                    R(dc, GlowBr, 6.4 + bodyDx, 6.4, 1.2, 1.2);
                    if (((int)(t / 0.6)) % 2 == 0) R(dc, GlowBr, 3.2 + bodyDx, 4.2, 7.6, 0.4);
                    break;
                case "terminal":
                    {
                        double x0 = 14.3, y0 = 1.2;
                        R(dc, LaptopEdgeBr, x0 - 0.3, y0 - 0.3, 6.6, 4.9);
                        R(dc, ScreenBr, x0, y0, 6, 4.3);
                        R(dc, LaptopEdgeBr, x0 + 2.6, y0 + 4.6, 0.8, 3.9);
                        R(dc, LaptopEdgeBr, x0 + 1.4, 9.4, 3.2, 0.6);
                        int scroll = (int)(t / 0.25);
                        for (int i = 0; i < 4; i++)
                        {
                            int k = (scroll + i) * 7 % 5;
                            R(dc, i == 3 ? GlowBr : GreenBr, x0 + 0.5, y0 + 0.5 + i * 0.95, 0.5, 0.5);
                            R(dc, i == 3 ? GlowBr : GreenBr, x0 + 1.3, y0 + 0.5 + i * 0.95, 1.2 + k * 0.7, 0.5);
                        }
                        if (((int)(t / 0.4)) % 2 == 0) R(dc, PaperBr, x0 + 4.6, y0 + 3.35, 0.6, 0.5);
                    }
                    break;
                case "read":
                    {
                        double x0 = -4.2, y0 = 2.6 + bodyDy;
                        R(dc, PaperBr, x0, y0, 3.6, 4.6);
                        for (int i = 0; i < 4; i++) R(dc, InkBr, x0 + 0.5, y0 + 0.7 + i * 0.95, i == 3 ? 1.6 : 2.6, 0.35);
                        double lx = ox + (x0 + 1.8 + 1.1 * Math.Sin(t * 1.7)) * S, ly = oy + (y0 + 2.2 + 0.9 * Math.Sin(t * 2.3)) * S;
                        dc.DrawEllipse(Solid(70, 0x8F, 0xD3, 0xFF), LensPen, new Point(lx, ly), 1.3 * S, 1.3 * S);
                        dc.DrawLine(LensPen, new Point(lx + 0.9 * S, ly + 0.9 * S), new Point(lx + 2.0 * S, ly + 2.0 * S));
                    }
                    break;
                case "web":
                    {
                        double gx = ox + 16.5 * S, gy = headTop - 1.0 * S, r = 2.3 * S;
                        dc.DrawEllipse(GlobeBr, null, new Point(gx, gy), r, r);
                        double sw = Math.Sin(t * 2.2);
                        dc.DrawEllipse(LandBr, null, new Point(gx + sw * r * 0.45, gy - r * 0.2), r * 0.38, r * 0.3);
                        dc.DrawEllipse(LandBr, null, new Point(gx - sw * r * 0.3, gy + r * 0.45), r * 0.3, r * 0.22);
                        Pen meridian = new Pen(Solid(150, 0xFF, 0xFF, 0xFF), 1);
                        dc.DrawEllipse(null, meridian, new Point(gx, gy), Math.Abs(Math.Cos(t * 2.2)) * r, r);
                        dc.DrawLine(meridian, new Point(gx - r, gy), new Point(gx + r, gy));
                    }
                    break;
                case "subagent":
                    if (!juggling) DrawJuggle(dc, headTop, 3, true);
                    break;
                case "plan":
                    {
                        double x0 = -4.0, y0 = 2.2 + bodyDy;
                        R(dc, BoardBr, x0, y0, 3.8, 5.2);
                        R(dc, PaperBr, x0 + 0.4, y0 + 0.6, 3.0, 4.3);
                        R(dc, InkBr, x0 + 1.3, y0 + 0.2, 1.2, 0.6);
                        int done = ((int)(t / 0.8)) % 4;
                        for (int i = 0; i < 3; i++)
                        {
                            R(dc, i < done ? GreenBr : InkBr, x0 + 0.8, y0 + 1.3 + i * 1.2, 0.6, 0.6);
                            R(dc, InkBr, x0 + 1.7, y0 + 1.45 + i * 1.2, 1.3, 0.3);
                        }
                    }
                    break;
                case "wait":
                    {
                        FormattedText q = FT("?", 4 * S + 6, BodyBr, TextFace);
                        double qy = headTop - 3.2 * S - q.Height / 2 - Math.Abs(Math.Sin(t * 3)) * 6;
                        dc.DrawText(q, new Point(W / 2 + 3.5 * S, qy));
                    }
                    break;
                default:
                    {
                        FormattedText gear = FT("⚙", 4 * S + 4, LaptopEdgeBr, SymFace);
                        double gx = ox + 16 * S, gy = oy + 4 * S;
                        dc.PushTransform(new RotateTransform(t * 90, gx, gy));
                        dc.DrawText(gear, new Point(gx - gear.Width / 2, gy - gear.Height / 2));
                        dc.Pop();
                    }
                    break;
            }
            if (juggling) DrawJuggle(dc, headTop, Math.Min(4, watcher.Active), false);
        }

        // 头顶抛接：分身（小 Clawd）或代表会话的小球
        void DrawJuggle(DrawingContext dc, double headTop, int n, bool minis)
        {
            double t = actT;
            for (int i = 0; i < n; i++)
            {
                double u = (t / 1.2 + (double)i / n) % 1.0;
                double x = W / 2 + Math.Cos(u * Math.PI * 2) * 5.5 * S;
                double y = headTop - 1.5 * S - Math.Abs(Math.Sin(u * Math.PI * 2)) * 5 * S;
                double s = S * 0.45;
                if (minis)
                {
                    dc.DrawRectangle(BodyBr, null, new Rect(x - 2 * s, y - 1.4 * s, 4 * s, 2.8 * s));
                    dc.DrawRectangle(EyeBr, null, new Rect(x - 1.1 * s, y - 0.7 * s, 0.6 * s, 0.9 * s));
                    dc.DrawRectangle(EyeBr, null, new Rect(x + 0.5 * s, y - 0.7 * s, 0.6 * s, 0.9 * s));
                }
                else
                {
                    Brush b = i % 3 == 0 ? BodyBr : i % 3 == 1 ? GlobeBr : StarBr;
                    dc.DrawEllipse(b, OutlinePen, new Point(x, y), 1.4 * s + 2, 1.4 * s + 2);
                }
            }
        }

        // 状态小标签：显示在脚下
        void DrawChip(DrawingContext dc)
        {
            if (!chipOn || !agentBusy || act != Act.Work) return;
            string label;
            if (watcher.Phase == "waiting") label = "等你确认";
            else if (watcher.Phase == "thinking") label = watcher.Steps > 0 ? "思考中 · 第 " + watcher.Steps + " 步" : "思考中";
            else label = ShortTool(watcher.Tool) + " · " + Clock(watcher.TurnSecs);
            if (watcher.Active >= 2) label = watcher.Active + " 个会话 · " + label;
            FormattedText ft = FT(label, 11, ChipFg, TextFace);
            double w = ft.Width + 22, h = ft.Height + 6;
            double x = Math.Round(W / 2 - w / 2), y = Math.Round(H - BottomPad + 5);
            dc.DrawRoundedRectangle(ChipBg, null, new Rect(x, y, w, h), h / 2, h / 2);
            Brush dot = watcher.Phase == "waiting" ? RedBr : watcher.Phase == "thinking" ? StarBr : ((int)(actT / 0.5)) % 2 == 0 ? ChipDot : GreenBr;
            dc.DrawEllipse(dot, null, new Point(x + 9, y + h / 2), 2.6, 2.6);
            dc.DrawText(ft, new Point(x + 16, y + 3));
        }

        // 右键菜单
        System.Windows.Controls.MenuItem AgentMenu()
        {
            System.Windows.Controls.MenuItem m = MI("Agent 感应", null);
            string state = !agentOn ? "已关闭" : watcher == null || !watcher.Online ? "Claude 未打开（感应暂停）"
                : watcher.Phase == "idle" ? "Claude 在线，空闲中" : "Claude 正在工作（" + watcher.Active + " 个会话）";
            System.Windows.Controls.MenuItem st = MI(state, null);
            st.IsEnabled = false;
            m.Items.Add(st);
            m.Items.Add(new System.Windows.Controls.Separator());
            m.Items.Add(Check("感应 Claude 工作状态", agentOn, delegate { agentOn = !agentOn; if (!agentOn) agentBusy = false; SaveSettings(); }));
            m.Items.Add(Check("显示状态标签", chipOn, delegate { chipOn = !chipOn; SaveSettings(); }));
            m.Items.Add(Check("感应电脑操作（打字、离开、回来）", sensesOn, delegate { sensesOn = !sensesOn; if (!sensesOn) { hiddenFull = false; typingAlong = false; } SaveSettings(); }));
            m.Items.Add(Check("全屏时自动隐藏", fullHide, delegate { fullHide = !fullHide; SaveSettings(); }));
            return m;
        }

        // --shots：Agent 状态一览
        public void RenderAgentSheet(string path)
        {
            string[] views = { "think", "edit", "terminal", "read", "web", "subagent", "plan", "wait", "other", "multi", "talk", "oops" };
            int cols = 4, rows = (views.Length + cols - 1) / cols;
            watcher = new ClaudeWatcher(ClaudeWatcher.DefaultRoot());
            watcher.Online = true;
            DrawingVisual dv = new DrawingVisual();
            using (DrawingContext dc = dv.RenderOpen())
            {
                dc.DrawRectangle(Solid(255, 0x5B, 0x7C, 0x99), null, new Rect(0, 0, cols * W, rows * H));
                for (int i = 0; i < views.Length; i++)
                {
                    string v = views[i];
                    parts.Clear(); bubble = null; hop = 0; actT = 0.45; blinkHold = 0;
                    agentBusy = true;
                    watcher.Active = v == "multi" ? 3 : 1;
                    watcher.Phase = v == "think" ? "thinking" : v == "wait" ? "waiting" : "working";
                    watcher.Tool = v == "edit" ? "Edit" : v == "terminal" ? "Bash" : v == "read" ? "Grep" : v == "web" ? "WebSearch" : v == "subagent" ? "Agent" : v == "plan" ? "TodoWrite" : "mcp__x__tool";
                    watcher.TurnSecs = 83; watcher.Steps = 7;
                    act = v == "talk" ? Act.Talk : v == "oops" ? Act.Oops : Act.Work;
                    workView = v == "multi" ? "edit" : v;
                    lookDx = 0; lookDy = 0;
                    dc.PushTransform(new TranslateTransform((i % cols) * W, (i / cols) * H));
                    Draw(dc);
                    FormattedText lb = FT(v, 12, Brushes.White, TextFace);
                    dc.DrawText(lb, new Point(6, 4));
                    dc.Pop();
                }
            }
            System.Windows.Media.Imaging.RenderTargetBitmap rtb = new System.Windows.Media.Imaging.RenderTargetBitmap((int)(cols * W), (int)(rows * H), 96, 96, PixelFormats.Pbgra32);
            rtb.Render(dv);
            System.Windows.Media.Imaging.PngBitmapEncoder enc = new System.Windows.Media.Imaging.PngBitmapEncoder();
            enc.Frames.Add(System.Windows.Media.Imaging.BitmapFrame.Create(rtb));
            using (System.IO.FileStream fs = System.IO.File.Create(path)) enc.Save(fs);
        }
    }
}
