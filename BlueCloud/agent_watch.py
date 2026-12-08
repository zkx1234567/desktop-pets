"""Passive Codex activity sensing: reads ~/.codex/sessions rollout files (read-only, offline).

Mirrors ClawdPet's AgentWatch.cs. Nothing is written anywhere and no hooks are installed; the
watcher only tails the JSONL rollouts Codex already keeps and checks whether a Codex process runs.
Events: online, offline, thinking, agent_start, tool, waiting, chat_done, agent_done, error,
denied, interrupted, long_task.
"""
import ctypes as c
import json
import os
import re
import time
from ctypes import wintypes as w
from datetime import datetime, timedelta

STALE = 15 * 60        # a session with no records for this long no longer counts as active
FORGET = 30 * 60       # stop tracking a file that has not grown for this long
RECENT = 20 * 60       # discover rollouts modified within this window
TAIL = 256 * 1024      # replay this much of a newly found file silently
QUIET_WAIT = 25.0      # a pending edit/other call this quiet probably waits for approval
LONG_TASK = 10 * 60

READISH = re.compile(r"^\s*(Get-Content|gc|cat|type|rg|grep|Select-String|sls|findstr|ls|dir|Get-ChildItem|gci|"
                     r"head|tail|sed -n|more|tree|Test-Path|Resolve-Path|Get-Item|wc|git (status|log|diff|show))\b",
                     re.I)


def category(name, text=""):
    """Map a Codex tool call to a coarse category."""
    name = (name or "").lower()
    text = text or ""
    if name in ("exec", "js", "exec_command", "shell", "local_shell", "container.exec"):
        if name == "js" and "cua" in text:
            return "web"
        found = re.findall(r"tools\.(\w+)", text)
        if name in ("exec_command", "shell", "local_shell", "container.exec"):
            found = ["exec_command"]
        kinds = []
        for tool in found:
            t = tool.lower()
            if "apply_patch" in t or "image_gen" in t or "imagegen" in t:
                kinds.append("edit")
            elif "web" in t or "search" in t or "browser" in t or "cua" in t:
                kinds.append("web")
            elif "spawn_agent" in t or "send_message" in t or "wait_agent" in t or "followup" in t:
                kinds.append("subagent")
            elif "request_user_input" in t:
                kinds.append("ask")
            elif "update_plan" in t or "running_summary" in t:
                kinds.append("plan")
            elif "view_image" in t or "read_thread" in t or "list_threads" in t:
                kinds.append("read")
            elif t in ("exec_command", "write_stdin"):
                cmds = re.findall(r'cmd\s*:\s*"((?:[^"\\]|\\.)*)"', text) or re.findall(r'"cmd"\s*:\s*"((?:[^"\\]|\\.)*)"', text)
                if cmds and all(READISH.match(cmd) for cmd in cmds):
                    kinds.append("read")
                else:
                    kinds.append("terminal")
            elif t.startswith("mcp__"):
                kinds.append("other")
        for kind in ("ask", "edit", "subagent", "web", "terminal", "plan", "read", "other"):
            if kind in kinds:
                return kind
        return "terminal" if name != "js" else "web"
    if "apply_patch" in name or "imagegen" in name or "image_gen" in name:
        return "edit"
    if name in ("_web_run", "web_search", "web_search_call") or "web" in name or "search" in name:
        return "web"
    if name in ("spawn_agent", "send_message", "close_agent", "wait_agent", "followup_task", "resume_agent"):
        return "subagent"
    if name.startswith("request_user_input"):
        return "ask"
    if name in ("update_plan",):
        return "plan"
    if name in ("view_image", "read_file", "list_dir", "grep_files"):
        return "read"
    if name in ("wait", "sleep", "write_stdin"):
        return None                      # keeps whatever it was doing
    return "other"


TOOL_NAMES = {"edit": "apply_patch", "terminal": "shell", "read": "read", "web": "web", "subagent": "agents",
              "plan": "plan", "ask": "ask", "other": "tool"}


class Event:
    __slots__ = ("kind", "cat", "tool", "steps", "secs")

    def __init__(self, kind, cat=None, tool=None, steps=0, secs=0.0):
        self.kind, self.cat, self.tool, self.steps, self.secs = kind, cat, tool, steps, secs

    def __repr__(self):
        extra = "".join(f" {k}={getattr(self, k)}" for k in ("cat", "tool", "steps") if getattr(self, k))
        return self.kind + extra


class Session:
    def __init__(self, path, now):
        self.path = path
        self.offset = 0
        self.partial = b""
        self.phase = "idle"        # idle / thinking / working
        self.cat = None
        self.tool = None
        self.turn_start = now
        self.tool_since = now
        self.last_record = 0.0
        self.last_grow = now
        self.steps = 0
        self.waiting = False
        self.long_said = False
        self.pending = set()


# ---------------------------------------------------------------- process detection (Toolhelp)
class _ProcessEntry(c.Structure):
    _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("th32ProcessID", w.DWORD),
                ("th32DefaultHeapID", c.c_size_t), ("th32ModuleID", w.DWORD), ("cntThreads", w.DWORD),
                ("th32ParentProcessID", w.DWORD), ("pcPriClassBase", c.c_long), ("dwFlags", w.DWORD),
                ("szExeFile", w.WCHAR * 260)]


def process_names():
    try:
        k = c.windll.kernel32
    except AttributeError:
        return set()
    k.CreateToolhelp32Snapshot.restype = w.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [w.HANDLE, c.POINTER(_ProcessEntry)]
    k.CloseHandle.argtypes = [w.HANDLE]
    snap = k.CreateToolhelp32Snapshot(2, 0)
    if not snap or snap == w.HANDLE(-1).value:
        return set()
    names = set()
    entry = _ProcessEntry()
    entry.dwSize = c.sizeof(entry)
    ok = k.Process32FirstW(snap, c.byref(entry))
    while ok:
        names.add(entry.szExeFile.lower())
        ok = k.Process32NextW(snap, c.byref(entry))
    k.CloseHandle(snap)
    return names


def codex_running():
    names = process_names()
    return "codex.exe" in names or any(n.startswith("codex") and n.endswith(".exe") and "sandbox" not in n
                                       and "computer-use" not in n for n in names)


def default_root():
    return os.path.join(os.path.expanduser("~"), ".codex", "sessions")


class CodexWatcher:
    def __init__(self, root=None, alive=None, clock=time.time):
        self.root = root or default_root()
        self.alive = alive or codex_running
        self.clock = clock
        self.sessions = {}
        self.online = False
        self.phase, self.cat, self.tool = "idle", None, None
        self.active = self.steps = 0
        self.turn_secs = 0.0
        self.next_alive = self.next_scan = 0.0
        self.first = True

    # ---------------------------------------------------------- polling
    def poll(self, now=None):
        now = self.clock() if now is None else now
        events = []
        if now >= self.next_alive:
            self.next_alive = now + 3
            running = bool(self.alive())
            if running != self.online:
                self.online = running
                events.append(Event("online" if running else "offline"))
                if not running:
                    self.sessions.clear()
                    self.first = True
        if not self.online:
            self.phase, self.active = "idle", 0
            return events
        if now >= self.next_scan:
            self.next_scan = now + 3
            for path in self.discover(now):
                if path not in self.sessions:
                    self.track(path, now)
        for path, s in list(self.sessions.items()):
            self.read(s, now, events)
            if now - s.last_grow > FORGET:
                del self.sessions[path]
                continue
            if s.phase != "idle":
                if s.pending and not s.waiting and now - s.tool_since > QUIET_WAIT and s.cat in ("edit", "other", "plan"):
                    s.waiting = True
                    events.append(Event("waiting", s.cat, s.tool, s.steps))
                if not s.long_said and now - s.turn_start > LONG_TASK:
                    s.long_said = True
                    events.append(Event("long_task", s.cat, s.tool, s.steps, now - s.turn_start))
        self.aggregate(now)
        return events

    def discover(self, now):
        found = []
        today = datetime.now()
        for day in (today, today - timedelta(days=1)):
            folder = os.path.join(self.root, f"{day:%Y}", f"{day:%m}", f"{day:%d}")
            try:
                names = os.listdir(folder)
            except OSError:
                continue
            for name in names:
                if not name.endswith(".jsonl"):
                    continue
                path = os.path.join(folder, name)
                try:
                    if now - os.stat(path).st_mtime < RECENT:
                        found.append(path)
                except OSError:
                    pass
        return found

    def track(self, path, now):
        s = Session(path, now)
        self.sessions[path] = s
        try:
            size = os.stat(path).st_size
        except OSError:
            return s
        s.offset = max(0, size - TAIL)
        skip_first = s.offset > 0
        sink = []
        self.read(s, now, sink, silent=True, skip_first=skip_first)
        return s

    def read(self, s, now, events, silent=False, skip_first=False):
        try:
            size = os.stat(s.path).st_size
        except OSError:
            return
        if size < s.offset:
            s.offset, s.partial = 0, b""
        if size == s.offset:
            return
        try:
            with open(s.path, "rb") as f:
                f.seek(s.offset)
                data = f.read(size - s.offset)
        except OSError:
            return
        s.offset += len(data)
        s.last_grow = now
        data = s.partial + data
        parts = data.split(b"\n")
        s.partial = parts.pop()
        if skip_first and parts:
            parts.pop(0)
        for raw in parts:
            if raw.strip():
                self.line(s, raw, now, events, silent)

    # ---------------------------------------------------------- record interpretation
    def line(self, s, raw, now, events, silent=False):
        if len(raw) > 400_000:
            # giant outputs: only the cheap facts matter
            if b'"custom_tool_call_output"' in raw or b'"function_call_output"' in raw:
                m = re.search(rb'"call_id"\s*:\s*"([^"]+)"', raw)
                if m:
                    s.pending.discard(m.group(1).decode("ascii", "replace"))
                    if s.phase == "working" and not s.pending:
                        s.phase = "thinking"
            return
        try:
            rec = json.loads(raw)
        except ValueError:
            return
        s.last_record = now
        kind = rec.get("type")
        p = rec.get("payload") or {}
        pt = p.get("type")

        def emit(ev):
            if not silent:
                events.append(ev)

        if kind == "event_msg":
            if pt == "task_started":
                s.phase, s.cat, s.tool, s.steps = "thinking", None, None, 0
                s.turn_start = s.tool_since = now
                s.pending.clear()
                s.waiting = s.long_said = False
                emit(Event("thinking"))
            elif pt == "task_complete" and s.phase != "idle":
                emit(Event("chat_done" if s.steps == 0 else "agent_done", s.cat, s.tool, s.steps, now - s.turn_start))
                self.end(s)
            elif pt == "turn_aborted" and s.phase != "idle":
                emit(Event("interrupted", s.cat, s.tool, s.steps))
                self.end(s)
            elif pt in ("error", "stream_error"):
                emit(Event("error", s.cat, s.tool, s.steps))
            elif pt == "item_completed":
                item = p.get("item") or {}
                it = item.get("type")
                if it == "CommandExecution":
                    code = item.get("exit_code")
                    cmd = " ".join(item.get("command") or []) if isinstance(item.get("command"), list) else str(item.get("command") or "")
                    probe = re.search(r"\b(rg|grep|findstr|Select-String|Test-Path)\b", cmd)
                    if isinstance(code, int) and code != 0 and not (code == 1 and probe):
                        emit(Event("error", "terminal", "shell", s.steps))
                elif it == "FileChange" and str(item.get("status", "")).lower() in ("failed", "declined", "rejected"):
                    emit(Event("denied" if "declin" in str(item.get("status")).lower() else "error", "edit", "apply_patch", s.steps))
            elif pt in ("exec_approval_request", "apply_patch_approval_request", "request_user_input"):
                if s.phase != "idle" and not s.waiting:
                    s.waiting = True
                    emit(Event("waiting", s.cat, s.tool, s.steps))
            return
        if kind != "response_item" or s.phase == "idle":
            return
        if pt == "reasoning":
            if not s.pending:
                s.phase = "thinking"
            return
        if pt in ("custom_tool_call", "function_call", "web_search_call", "local_shell_call"):
            name = p.get("name") or ("web_search_call" if pt == "web_search_call" else "shell")
            text = p.get("input") if pt == "custom_tool_call" else p.get("arguments")
            if not isinstance(text, str):
                text = json.dumps(text or p.get("action") or "", ensure_ascii=False)
            cat = category(name, text)
            call = p.get("call_id")
            if call and pt != "web_search_call":
                s.pending.add(call)
            s.tool_since = now
            s.waiting = False
            if cat is None:                       # wait/sleep: still on the previous job
                if s.cat is not None:
                    s.phase = "working"
                return
            s.steps += 1
            s.phase = "working"
            tool = TOOL_NAMES.get(cat, name)
            if name not in ("exec", "js"):
                tool = name.lstrip("_")
            if s.steps == 1:
                emit(Event("agent_start", cat, tool, s.steps))
            elif cat != s.cat:
                emit(Event("tool", cat, tool, s.steps))
            s.cat, s.tool = cat, tool
            if cat == "ask":
                s.waiting = True
                emit(Event("waiting", cat, tool, s.steps))
            return
        if pt in ("custom_tool_call_output", "function_call_output"):
            s.pending.discard(p.get("call_id"))
            s.tool_since = now
            if s.waiting and s.cat == "ask":
                s.waiting = False
            if not s.pending:
                s.phase = "thinking"
            return

    def end(self, s):
        s.phase, s.waiting = "idle", False
        s.pending.clear()

    def aggregate(self, now):
        live = [s for s in self.sessions.values() if s.phase != "idle" and now - s.last_record < STALE]
        self.active = len(live)
        if not live:
            self.phase, self.cat, self.tool, self.steps, self.turn_secs = "idle", None, None, 0, 0.0
            return
        rank = {"waiting": 3, "working": 2, "thinking": 1}
        best = max(live, key=lambda s: (rank["waiting" if s.waiting else s.phase], s.last_record))
        self.phase = "waiting" if best.waiting else best.phase
        self.cat, self.tool, self.steps = best.cat, best.tool, best.steps
        self.turn_secs = now - best.turn_start

    # ---------------------------------------------------------- testing aid
    def replay(self, path, now=None):
        """Feed a whole file and return events plus "~phase:cat" markers after each record."""
        now = self.clock() if now is None else now
        s = Session(path, now)
        out = []
        with open(path, "rb") as f:
            for raw in f:
                evs = []
                self.line(s, raw.rstrip(b"\r\n"), now, evs)
                out.extend(evs)
                marker = f"~{'waiting' if s.waiting else s.phase}:{s.cat}"
                if not out or str(out[-1]) != marker:
                    out.append(marker)
        return out


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        for ev in CodexWatcher(alive=lambda: True).replay(sys.argv[1]):
            if not str(ev).startswith("~") or "-v" in sys.argv:
                print(ev)
    else:
        watcher = CodexWatcher()
        while True:
            for ev in watcher.poll():
                print(time.strftime("%H:%M:%S"), ev)
            print(f"\r{watcher.online} {watcher.phase} {watcher.cat} {watcher.tool} active={watcher.active} "
                  f"steps={watcher.steps} t={watcher.turn_secs:.0f}   ", end="", flush=True)
            time.sleep(.5)
