using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Web.Script.Serialization;

namespace ClawdPet
{
    // 一次值得宠物“说一句”的变化
    public class AgentEvent
    {
        public string Kind;   // thinking agent_start tool waiting chat_done agent_done error interrupted long_task
        public string Cat;    // edit terminal read web subagent plan ask other
        public string Tool;
        public int Steps;
        public double Secs;
        public AgentEvent(string kind) { Kind = kind; }
    }

    public class AgentSession
    {
        public string Path;
        public long Offset;
        public byte[] Partial = new byte[0];
        public string Phase = "idle";        // idle / thinking / working
        public string Tool = "", Cat = "";
        public DateTime TurnStart, ToolSince, LastRecord, LastGrow;
        public int Steps;
        public bool Waiting, LongSaid;
        public readonly HashSet<string> Pending = new HashSet<string>();
    }

    // 只读、离线：跟踪 ~/.claude/projects 下正在写入的会话记录，判断 Claude 现在在做什么。
    public class ClaudeWatcher
    {
        const int TailReplay = 256 * 1024;
        const int MaxRead = 8 * 1024 * 1024;
        static readonly TimeSpan Stale = TimeSpan.FromMinutes(15);
        static readonly TimeSpan Forget = TimeSpan.FromMinutes(30);

        readonly string root;
        readonly Dictionary<string, AgentSession> sessions = new Dictionary<string, AgentSession>(StringComparer.OrdinalIgnoreCase);
        readonly JavaScriptSerializer json = new JavaScriptSerializer();
        DateTime nextScan = DateTime.MinValue, nextAlive = DateTime.MinValue;
        bool firstScan = true;
        List<AgentEvent> scanEvs = new List<AgentEvent>();   // 运行中新出现的会话：完整报告，不静默
        static bool lastAlive;

        public bool Online;
        public string Phase = "idle";   // 汇总：idle thinking working waiting
        public string Cat = "", Tool = "";
        public int Active;
        public int Steps;
        public double TurnSecs;
        public Func<bool> AliveCheck;   // 测试时可替换

        public ClaudeWatcher(string root)
        {
            this.root = root;
            json.MaxJsonLength = int.MaxValue;
            json.RecursionLimit = 256;
            AliveCheck = ClaudeRunning;
        }

        public static string DefaultRoot()
        {
            return System.IO.Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".claude", "projects");
        }

        public static bool ClaudeRunning()
        {
            try
            {
                Process[] ps = Process.GetProcessesByName("claude");
                bool any = ps.Length > 0;
                foreach (Process p in ps) p.Dispose();
                lastAlive = any;
                return any;
            }
            catch { return lastAlive; }   // 查不到进程表时保持上一次的判断
        }

        public static string Category(string tool)
        {
            string t = tool ?? "";
            string l = t.ToLowerInvariant();
            if (l == "askuserquestion" || l == "exitplanmode") return "ask";
            if (l == "edit" || l == "write" || l == "multiedit" || l == "notebookedit") return "edit";
            if (l == "bash" || l == "powershell" || l == "bashoutput" || l == "killshell" || l == "monitor" || l.Contains("terminal")) return "terminal";
            if (l == "read" || l == "grep" || l == "glob" || l == "ls" || l == "notebookread" || l == "toolsearch") return "read";
            if (l == "webfetch" || l == "websearch" || l.Contains("browser") || l.Contains("chrome") || l.Contains("navigate")) return "web";
            if (l == "agent" || l == "task" || l == "sendmessage") return "subagent";
            if (l == "todowrite" || l.StartsWith("task") || l.Contains("update_plan") || l == "enterplanmode") return "plan";
            return "other";
        }

        // 每 0.3–0.5 秒调用一次
        public List<AgentEvent> Poll(DateTime now)
        {
            List<AgentEvent> evs = new List<AgentEvent>();
            if (now >= nextAlive)
            {
                nextAlive = now.AddSeconds(3);
                bool alive = AliveCheck();
                if (alive != Online)
                {
                    Online = alive;
                    evs.Add(new AgentEvent(alive ? "online" : "offline"));
                    if (!alive) foreach (AgentSession s in sessions.Values) Reset(s);
                }
            }
            if (!Online) { Aggregate(now); return evs; }
            if (now >= nextScan) { nextScan = now.AddSeconds(3); Scan(now); evs.AddRange(scanEvs); scanEvs.Clear(); }

            List<string> drop = new List<string>();
            foreach (AgentSession s in sessions.Values)
            {
                Read(s, now, evs, false);
                if (s.Phase != "idle")
                {
                    double quiet = (now - s.LastRecord).TotalSeconds;
                    if (now - s.LastRecord > Stale) { Reset(s); continue; }
                    bool wait = s.Pending.Count > 0 && (s.Cat == "ask" ||
                        (quiet > 25 && (s.Cat == "edit" || s.Cat == "other" || s.Cat == "read" || s.Cat == "plan")));
                    if (wait && !s.Waiting) { AgentEvent e = new AgentEvent("waiting"); e.Tool = s.Tool; e.Cat = s.Cat; evs.Add(e); }
                    s.Waiting = wait;
                    if (!s.LongSaid && s.Steps > 0 && (now - s.TurnStart).TotalMinutes > 10)
                    {
                        s.LongSaid = true;
                        evs.Add(new AgentEvent("long_task"));
                    }
                }
                else if (now - s.LastGrow > Forget) drop.Add(s.Path);
            }
            foreach (string p in drop) sessions.Remove(p);
            Aggregate(now);
            return evs;
        }

        void Reset(AgentSession s)
        {
            s.Phase = "idle"; s.Pending.Clear(); s.Waiting = false; s.Steps = 0; s.Tool = ""; s.Cat = "";
        }

        void Aggregate(DateTime now)
        {
            Active = 0; Phase = "idle"; Cat = ""; Tool = ""; Steps = 0; TurnSecs = 0;
            if (!Online) return;
            int best = 0;
            foreach (AgentSession s in sessions.Values)
            {
                if (s.Phase == "idle") continue;
                Active++;
                int rank = s.Waiting ? 3 : s.Phase == "working" ? 2 : 1;
                if (rank > best || (rank == best && s.LastRecord > now.AddYears(-1) && s.Steps > Steps))
                {
                    best = rank;
                    Phase = s.Waiting ? "waiting" : s.Phase;
                    Cat = s.Cat; Tool = s.Tool; Steps = s.Steps;
                    TurnSecs = (now - s.TurnStart).TotalSeconds;
                }
            }
        }

        void Scan(DateTime now)
        {
            try
            {
                if (!Directory.Exists(root)) return;
                DateTime cutoff = now.AddMinutes(-20);
                foreach (string dir in Directory.GetDirectories(root))
                {
                    if (Directory.GetLastWriteTimeUtc(dir) < now.AddDays(-30) && !firstScan) continue;
                    foreach (string f in Directory.GetFiles(dir, "*.jsonl"))
                    {
                        if (sessions.ContainsKey(f)) continue;
                        DateTime mt;
                        try { mt = File.GetLastWriteTimeUtc(f); } catch { continue; }
                        if (mt < cutoff) continue;
                        Track(f, now);
                    }
                }
            }
            catch { }
            firstScan = false;
        }

        public void Track(string path, DateTime now)
        {
            AgentSession s = new AgentSession();
            s.Path = path; s.LastGrow = now; s.LastRecord = DateTime.MinValue; s.TurnStart = now;
            try
            {
                using (FileStream fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
                    s.Offset = Math.Max(0, fs.Length - TailReplay);
            }
            catch { return; }
            sessions[path] = s;
            if (!firstScan && s.Offset == 0)
            {
                // 刚开的新会话：从头读并照常发事件，短会话的完成也不会漏
                Read(s, now, scanEvs, false);
                return;
            }
            // 静默回放末尾，弄清它现在处于哪一步（不冒气泡）
            Read(s, now, new List<AgentEvent>(), true);
            if (s.Offset > 0 && s.Partial.Length > 0 && s.LastRecord == DateTime.MinValue) s.Partial = new byte[0];
            if (now - s.LastRecord > Stale) Reset(s);
        }

        void Read(AgentSession s, DateTime now, List<AgentEvent> evs, bool silent)
        {
            byte[] chunk;
            try
            {
                using (FileStream fs = new FileStream(s.Path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
                {
                    long len = fs.Length;
                    if (len < s.Offset) { s.Offset = 0; s.Partial = new byte[0]; Reset(s); }
                    if (len == s.Offset) return;
                    long start = s.Offset;
                    if (len - start > MaxRead) { start = len - TailReplay; s.Partial = new byte[0]; }
                    fs.Seek(start, SeekOrigin.Begin);
                    chunk = new byte[len - start];
                    int got = 0;
                    while (got < chunk.Length)
                    {
                        int n = fs.Read(chunk, got, chunk.Length - got);
                        if (n <= 0) break;
                        got += n;
                    }
                    s.Offset = start + got;
                    if (got < chunk.Length) Array.Resize(ref chunk, got);
                }
            }
            catch { return; }
            s.LastGrow = now;
            bool skipFirst = silent && s.Partial.Length == 0 && s.Offset - chunk.Length > 0;
            byte[] buf = s.Partial.Length == 0 ? chunk : Concat(s.Partial, chunk);
            int pos = 0;
            for (int i = 0; i < buf.Length; i++)
            {
                if (buf[i] != (byte)'\n') continue;
                if (skipFirst) { skipFirst = false; pos = i + 1; continue; } // 从文件中间开始读：第一行不完整
                if (i > pos) Line(s, Encoding.UTF8.GetString(buf, pos, i - pos), now, evs, silent);
                pos = i + 1;
            }
            int rest = buf.Length - pos;
            s.Partial = new byte[rest];
            Array.Copy(buf, pos, s.Partial, 0, rest);
        }

        static byte[] Concat(byte[] a, byte[] b)
        {
            byte[] r = new byte[a.Length + b.Length];
            Buffer.BlockCopy(a, 0, r, 0, a.Length);
            Buffer.BlockCopy(b, 0, r, a.Length, b.Length);
            return r;
        }

        static object Get(IDictionary d, string k) { return d != null && d.Contains(k) ? d[k] : null; }
        static string Str(IDictionary d, string k) { object o = Get(d, k); return o as string; }

        DateTime Stamp(IDictionary d, DateTime now)
        {
            string ts = Str(d, "timestamp");
            DateTime t;
            if (ts != null && DateTime.TryParse(ts, null, System.Globalization.DateTimeStyles.AdjustToUniversal | System.Globalization.DateTimeStyles.AssumeUniversal, out t))
                return t > now ? now : t;
            return now;
        }

        // 一行记录 → 状态变化
        public void Line(AgentSession s, string line, DateTime now, List<AgentEvent> evs, bool silent)
        {
            string head = line.Length > 400 ? line.Substring(0, 400) : line;
            bool isUser = head.Contains("\"type\":\"user\"");
            bool isAsst = head.Contains("\"type\":\"assistant\"");
            bool isSys = head.Contains("\"type\":\"system\"");
            if (!isUser && !isAsst && !isSys)
            {
                // type 字段不一定在前 400 字符里，粗略再找一次
                isUser = line.Contains("\"type\":\"user\"") && line.Contains("\"role\":\"user\"");
                isAsst = line.Contains("\"role\":\"assistant\"");
                isSys = line.Contains("\"subtype\":\"stop_hook_summary\"");
                if (!isUser && !isAsst && !isSys) return;
            }
            if (line.Contains("\"isSidechain\":true")) return;

            // 巨大的工具结果：不必完整解析
            if (isUser && line.Length > 200000 && line.Contains("\"tool_result\""))
            {
                s.LastRecord = now;
                foreach (string id in new List<string>(s.Pending)) if (line.Contains(id)) s.Pending.Remove(id);
                if (line.Contains("\"is_error\":true") && !silent) evs.Add(Err(s));
                if (s.Pending.Count == 0 && s.Phase == "working") s.Phase = "thinking";
                s.Waiting = false;
                return;
            }

            IDictionary d;
            try { d = json.DeserializeObject(line) as IDictionary; }
            catch { return; }
            if (d == null) return;
            DateTime ts = Stamp(d, now);
            string type = Str(d, "type");
            if (type == "system")
            {
                if (Str(d, "subtype") == "stop_hook_summary") EndTurn(s, ts, evs, silent, null);
                return;
            }
            if (type != "user" && type != "assistant") return;
            s.LastRecord = ts;
            IDictionary msg = Get(d, "message") as IDictionary;
            object content = Get(msg, "content");

            if (type == "user")
            {
                if (Get(d, "isMeta") is bool && (bool)Get(d, "isMeta")) return;
                string text = null;
                bool results = false;
                if (content is string) text = (string)content;
                else if (content is IList)
                {
                    StringBuilder sb = new StringBuilder();
                    foreach (object o in (IList)content)
                    {
                        IDictionary b = o as IDictionary;
                        string bt = Str(b, "type");
                        if (bt == "tool_result")
                        {
                            results = true;
                            string id = Str(b, "tool_use_id");
                            if (id != null) s.Pending.Remove(id);
                            object ie = Get(b, "is_error");
                            if (ie is bool && (bool)ie)
                            {
                                string body = Flatten(Get(b, "content"));
                                if (body.Contains("doesn't want to proceed") || body.Contains("rejected") || body.Contains("Request interrupted"))
                                {
                                    if (!silent) { AgentEvent e = new AgentEvent("denied"); e.Tool = s.Tool; evs.Add(e); }
                                }
                                else if (!silent) evs.Add(Err(s));
                            }
                        }
                        else if (bt == "text") sb.Append(Str(b, "text"));
                        else if (bt == "image") sb.Append("[image]");
                    }
                    if (!results) text = sb.ToString();
                }
                if (results)
                {
                    s.Waiting = false;
                    if (s.Pending.Count == 0 && s.Phase == "working") s.Phase = "thinking";
                    return;
                }
                if (text == null) return;
                string tt = text.TrimStart();
                if (tt.StartsWith("[Request interrupted"))
                {
                    if (s.Phase != "idle") { if (!silent) evs.Add(new AgentEvent("interrupted")); Reset(s); }
                    return;
                }
                if (tt.Length == 0 || tt.StartsWith("<command-") || tt.StartsWith("<local-command") || tt.StartsWith("<system-reminder") || tt.StartsWith("Caveat:")) return;
                // 新的一回合
                s.Phase = "thinking"; s.TurnStart = ts; s.Steps = 0; s.Pending.Clear(); s.Waiting = false; s.LongSaid = false; s.Tool = ""; s.Cat = "";
                if (!silent) evs.Add(new AgentEvent("thinking"));
                return;
            }

            // assistant
            object apiErr = Get(d, "isApiErrorMessage");
            if (apiErr is bool && (bool)apiErr)
            {
                if (!silent) evs.Add(Err(s));
                EndTurn(s, ts, evs, true, null);
                return;
            }
            if (s.Phase == "idle") { s.Phase = "thinking"; s.TurnStart = ts; s.Steps = 0; }
            if (content is IList)
            {
                foreach (object o in (IList)content)
                {
                    IDictionary b = o as IDictionary;
                    if (Str(b, "type") != "tool_use") continue;
                    string name = Str(b, "name") ?? "";
                    string id = Str(b, "id");
                    if (id != null) s.Pending.Add(id);
                    string cat = Category(name);
                    bool first = s.Steps == 0;
                    bool changed = cat != s.Cat;
                    s.Steps++;
                    s.Phase = "working"; s.Tool = name; s.Cat = cat; s.ToolSince = ts; s.Waiting = false;
                    if (!silent && (first || changed))
                    {
                        AgentEvent e = new AgentEvent(first ? "agent_start" : "tool");
                        e.Tool = name; e.Cat = cat; e.Steps = s.Steps;
                        evs.Add(e);
                    }
                }
            }
            string stop = Str(msg, "stop_reason");
            if (stop == "end_turn" || stop == "stop_sequence" || stop == "max_tokens" || stop == "refusal")
                EndTurn(s, ts, evs, silent, stop);
        }

        AgentEvent Err(AgentSession s)
        {
            AgentEvent e = new AgentEvent("error");
            e.Tool = s.Tool; e.Cat = s.Cat;
            return e;
        }

        void EndTurn(AgentSession s, DateTime ts, List<AgentEvent> evs, bool silent, string stop)
        {
            if (s.Phase == "idle") return;
            if (!silent)
            {
                AgentEvent e = new AgentEvent(s.Steps > 0 ? "agent_done" : "chat_done");
                e.Steps = s.Steps;
                e.Secs = Math.Max(0, (ts - s.TurnStart).TotalSeconds);
                evs.Add(e);
            }
            Reset(s);
        }

        static string Flatten(object o)
        {
            if (o is string) return (string)o;
            StringBuilder sb = new StringBuilder();
            IList l = o as IList;
            if (l != null)
                foreach (object x in l)
                {
                    IDictionary b = x as IDictionary;
                    string t = Str(b, "text");
                    if (t != null) sb.Append(t);
                }
            return sb.ToString();
        }

        // 测试用：把一个文件当作会话从头回放（产生事件）
        public List<AgentEvent> Replay(string path, DateTime now)
        {
            List<AgentEvent> evs = new List<AgentEvent>();
            AgentSession s = new AgentSession();
            s.Path = path; s.LastGrow = now;
            sessions[path] = s;
            Online = true;
            foreach (string line in File.ReadAllLines(path, Encoding.UTF8))
            {
                if (line.Length == 0) continue;
                Line(s, line, now, evs, false);
                Aggregate(now);
                evs.Add(new AgentEvent("~" + Phase + (Cat.Length > 0 ? ":" + Cat : "")));
            }
            return evs;
        }
    }

    // 电脑操作感应：只看“有没有输入”“光标在不在动”“是不是全屏”，不记录按了什么键。
    public class Senses
    {
        [StructLayout(LayoutKind.Sequential)]
        struct LASTINPUTINFO { public uint cbSize; public uint dwTime; }
        [StructLayout(LayoutKind.Sequential)]
        struct PT { public int X, Y; }
        [DllImport("user32.dll")] static extern bool GetLastInputInfo(ref LASTINPUTINFO info);
        [DllImport("user32.dll")] static extern bool GetCursorPos(out PT p);
        [DllImport("kernel32.dll")] static extern uint GetTickCount();
        [DllImport("shell32.dll")] static extern int SHQueryUserNotificationState(out int state);

        uint lastInput;
        int lastX, lastY;
        readonly Queue<double> keyTimes = new Queue<double>();
        double typingSince = -1, fullCheck;
        public double Idle;          // 秒：多久没碰电脑
        public bool Typing;          // 正在连续打字
        public double TypingFor;     // 连续打字了多久
        public double MouseSpeed;    // 像素/秒（平滑）
        public bool Fullscreen;

        public void Update(double now, double dt)
        {
            LASTINPUTINFO li = new LASTINPUTINFO();
            li.cbSize = (uint)Marshal.SizeOf(typeof(LASTINPUTINFO));
            PT p;
            GetCursorPos(out p);
            bool moved = p.X != lastX || p.Y != lastY;
            double dist = Math.Sqrt((double)(p.X - lastX) * (p.X - lastX) + (double)(p.Y - lastY) * (p.Y - lastY));
            if (dt > 0) MouseSpeed += (dist / dt - MouseSpeed) * Math.Min(1, dt * 6);
            lastX = p.X; lastY = p.Y;
            if (GetLastInputInfo(ref li))
            {
                Idle = (uint)(GetTickCount() - li.dwTime) / 1000.0;
                if (li.dwTime != lastInput)
                {
                    if (!moved && lastInput != 0) keyTimes.Enqueue(now);  // 有输入但光标没动：多半是键盘
                    lastInput = li.dwTime;
                }
            }
            while (keyTimes.Count > 0 && now - keyTimes.Peek() > 2.0) keyTimes.Dequeue();
            bool typing = keyTimes.Count >= 5;
            if (typing && typingSince < 0) typingSince = now;
            if (!typing && Idle > 1.5) typingSince = -1;
            Typing = typingSince >= 0;
            TypingFor = Typing ? now - typingSince : 0;
            if (now >= fullCheck)
            {
                fullCheck = now + 1.5;
                int st;
                try { Fullscreen = SHQueryUserNotificationState(out st) == 0 && (st == 2 || st == 3 || st == 4); }
                catch { Fullscreen = false; }
            }
        }
    }
}
