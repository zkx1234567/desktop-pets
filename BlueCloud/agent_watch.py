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
TAIL = 256 * 1024      # replay this much of a file that was already there when we started
BACKSCAN = 4           # ... and step back up to this many more tails to find the turn start
MAX_READ = 2 * 1024 * 1024    # bytes read from one file per poll (the rest waits for the next poll)
MAX_LINE = 4 * 1024 * 1024    # a longer record is skipped (its head is still checked for call_id)
BIG_LINE = 400_000            # records above this are only scanned for cheap facts
LONG_TASK = 10 * 60

READISH = re.compile(r"^(Get-Content|gc|cat|type|rg|grep|Select-String|sls|findstr|ls|dir|Get-ChildItem|gci|"
                     r"head|tail|sed -n|more|tree|Test-Path|Resolve-Path|Get-Item|Get-Location|pwd|wc|"
                     r"git (status|log|diff|show|ls-files)|cd|Set-Location|Push-Location|Pop-Location|echo|"
                     r"Write-Output|Write-Host|Get-Process|Get-Command|Get-Date|Get-FileHash)\b", re.I)
FILTERS = re.compile(r"^(Select-String|sls|Select-Object|select|Sort-Object|sort|Where-Object|where|\?|"
                     r"Measure-Object|measure|findstr|head|tail|wc|grep|rg|Format-\w+|ft|fl|Out-String|"
                     r"ConvertFrom-Json|ConvertTo-Json|uniq|cut|ForEach-Object|%)", re.I)
WRITES = re.compile(r">|\b(Set-Content|Add-Content|Out-File|Remove-Item|New-Item|Copy-Item|Move-Item|Rename-Item|"
                    r"rm|del|mv|cp|mkdir|Invoke-WebRequest|curl|npm|pip|python|node|git (add|commit|push|checkout|reset))\b",
                    re.I)


SETUP = re.compile(r"^(\[Console\]::\w+|\$OutputEncoding|\$ErrorActionPreference)\s*=", re.I)
CMD_PATTERNS = (re.compile(r'cmd\s*:\s*"((?:[^"\\]|\\.)*)"'),
                re.compile(r"cmd\s*:\s*`((?:[^`\\]|\\.)*)`"),
                re.compile(r"cmd\s*:\s*'((?:[^'\\]|\\.)*)'"),
                re.compile(r'"(?:cmd|command)"\s*:\s*"((?:[^"\\]|\\.)*)"'))


def commands(text):
    """Shell command strings inside an exec tool's JavaScript (or a JSON argument blob)."""
    found = []
    for pattern in CMD_PATTERNS:
        found += pattern.findall(text)
    return found


GLUE = re.compile(r"^(foreach\b|for\s*\(|if\s*\(|elseif\b|else\b|try\b|catch\b|finally\b|[{}()]|@\(|\d|"
                  r"\$\w+(\+\+|--)|\$\w+\s+-(le|lt|ge|gt|eq|ne)\b|continue\b|break\b)", re.I)  # loop plumbing
OUTPUT = re.compile(r"^(''|\"\"|\$[\w:.]+(\[[^\]]*\])*)(\s+-f\s+[\w$.,\[\]\-+ ()]*)?\s*\}*$")  # '{0}' -f $i / $f[$i]


def readish(cmd):
    """True only when every part of a (possibly compound) shell command just reads.
    Errs toward False: anything that could write, delete, install or run code is "terminal"."""
    cmd = cmd.replace("\\n", "\n").replace('\\"', '"').replace("\\\\", "\\")
    cmd = re.sub(r"'[^']*'|\"[^\"]*\"", "''", cmd)   # patterns like 'a|b' must not split the pipeline
    parts = [p.strip() for p in re.split(r";|&&|\|\||\n", cmd) if p.strip()]
    if not parts:
        return False
    for part in parts:
        if WRITES.search(part):
            return False
        if SETUP.match(part) or GLUE.match(part) or OUTPUT.match(part):
            continue
        part = re.sub(r"^\$[\w:]+\s*=\s*", "", part)      # $f = Get-Content ...
        if not part or GLUE.match(part) or OUTPUT.match(part):
            continue
        stages = [s.strip() for s in part.split("|")]
        if not READISH.match(stages[0]) or not all(FILTERS.match(s) for s in stages[1:] if s):
            return False
    return True


def category(name, text=""):
    """Map a Codex tool call to a coarse category."""
    name = (name or "").lower()
    text = text if isinstance(text, str) else ""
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
                cmds = commands(text)
                kinds.append("read" if cmds and all(readish(cmd) for cmd in cmds) else "terminal")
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


def _str(value):
    return value if isinstance(value, str) else None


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
        self.dropping = False      # inside an over-long record: discard bytes until its newline
        self.child = False         # a sub-agent thread: its parent session already shows the work
        self.reset(now)
        self.last_record = 0.0
        self.last_grow = now

    def reset(self, now):
        self.phase = "idle"        # idle / thinking / working
        self.cat = self.tool = self.turn_id = None
        self.turn_start = self.tool_since = now
        self.steps = 0
        self.waiting = self.long_said = self.err_said = False
        self.calls = {}            # call_id -> (cat, tool) still running


# ---------------------------------------------------------------- process detection (Toolhelp)
class _ProcessEntry(c.Structure):
    _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("th32ProcessID", w.DWORD),
                ("th32DefaultHeapID", c.c_size_t), ("th32ModuleID", w.DWORD), ("cntThreads", w.DWORD),
                ("th32ParentProcessID", w.DWORD), ("pcPriClassBase", c.c_long), ("dwFlags", w.DWORD),
                ("szExeFile", w.WCHAR * 260)]


def process_names():
    """Lower-case exe names of running processes, or None when the snapshot fails."""
    try:
        k = c.windll.kernel32
    except AttributeError:
        return None
    k.CreateToolhelp32Snapshot.restype = w.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [w.HANDLE, c.POINTER(_ProcessEntry)]
    k.CloseHandle.argtypes = [w.HANDLE]
    snap = k.CreateToolhelp32Snapshot(2, 0)
    if not snap or snap == w.HANDLE(-1).value:
        return None
    names = set()
    entry = _ProcessEntry()
    entry.dwSize = c.sizeof(entry)
    ok = k.Process32FirstW(snap, c.byref(entry))
    while ok:
        names.add(entry.szExeFile.lower())
        ok = k.Process32NextW(snap, c.byref(entry))
    k.CloseHandle(snap)
    return names or None


def codex_running():
    """True/False, or None when we could not tell (keep the previous state then).
    Only the main codex.exe counts (desktop app or CLI), not runner/sandbox/helper processes."""
    names = process_names()
    return None if names is None else "codex.exe" in names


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
        self.scanned = False       # after the first scan, new files are live sessions: report them in full

    # ---------------------------------------------------------- polling
    def poll(self, now=None):
        now = self.clock() if now is None else now
        events = []
        if now >= self.next_alive:
            self.next_alive = now + 3
            running = self.alive()
            if running is not None and bool(running) != self.online:
                self.online = bool(running)
                events.append(Event("online" if running else "offline"))
                if not running:
                    self.sessions.clear()
                    self.scanned = False
        if not self.online:
            self.phase, self.active = "idle", 0
            return events
        if now >= self.next_scan:
            self.next_scan = now + 3
            for path in self.discover(now):
                if path not in self.sessions:
                    self.track(path, now, events)
            self.scanned = True
        for path, s in list(self.sessions.items()):
            if s.child:
                continue
            self.read(s, now, events)
            if now - s.last_grow > FORGET:
                del self.sessions[path]
                continue
            if s.phase != "idle" and not s.long_said and now - s.turn_start > LONG_TASK:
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

    def track(self, path, now, events):
        s = Session(path, now)
        self.sessions[path] = s
        try:
            size = os.stat(path).st_size
            with open(path, "rb") as f:
                head = f.read(256 * 1024)
        except OSError:
            return s
        meta = head.split(b"\n", 1)[0] if b"\n" in head else head
        if re.search(rb'"thread_source"\s*:\s*"subagent"', meta) or re.search(rb'"source"\s*:\s*\{\s*"subagent"', meta):
            s.child = True
            return s
        if self.scanned and size <= TAIL:
            self.read(s, now, events)            # a session that just started: tell its whole story
            return s
        # already running when we looked: replay quietly to learn the current phase. When the tail
        # starts in the middle of a turn, step further back until a turn boundary is found.
        start = max(0, size - TAIL)
        for _ in range(BACKSCAN):
            if start == 0:
                break
            try:
                with open(path, "rb") as f:
                    f.seek(start)
                    chunk = f.read(size - start)
            except OSError:
                break
            if b'"task_started"' in chunk or b'"task_complete"' in chunk or b'"turn_aborted"' in chunk:
                break
            start = max(0, start - TAIL)
        s.offset = start
        s.dropping = start > 0                    # the first line is cut: skip it
        while s.offset < size:
            before = s.offset
            self.read(s, now, [], silent=True)
            if s.offset == before:
                break
        return s

    def read(self, s, now, events, silent=False):
        try:
            size = os.stat(s.path).st_size
        except OSError:
            return
        if size < s.offset:                       # truncated or replaced: start over
            s.offset, s.partial, s.dropping = 0, b"", False
            s.reset(now)
        if size == s.offset:
            return
        try:
            with open(s.path, "rb") as f:
                f.seek(s.offset)
                data = f.read(min(size - s.offset, MAX_READ))
        except OSError:
            return
        s.offset += len(data)
        s.last_grow = now
        if s.dropping:
            cut = data.find(b"\n")
            if cut < 0:
                return
            data, s.dropping = data[cut + 1:], False
        data = s.partial + data
        parts = data.split(b"\n")
        s.partial = parts.pop()
        if len(s.partial) > MAX_LINE:
            self.big(s, s.partial[:4096], now)    # we will never parse it; act on what its head says
            s.partial, s.dropping = b"", True
        for raw in parts:
            if not raw.strip():
                continue
            try:
                self.line(s, raw, now, events, silent)
            except Exception:                     # one odd record must not lose the rest
                continue

    # ---------------------------------------------------------- record interpretation
    def big(self, s, raw, now):
        """Huge records are tool outputs or images: only the call bookkeeping matters."""
        s.last_record = now
        if b'_call_output"' in raw:
            m = re.search(rb'"call_id"\s*:\s*"([^"]+)"', raw)
            self.finish_call(s, m.group(1).decode("ascii", "replace") if m else None, now)

    def finish_call(self, s, call, now):
        if call is not None:
            s.calls.pop(call, None)
        else:
            s.calls.clear()
        s.tool_since = now
        s.waiting = False
        if s.phase == "idle":
            return
        if s.calls:                               # parallel calls: show the newest one still running
            s.cat, s.tool = list(s.calls.values())[-1]
            s.phase = "working"
        else:
            s.phase = "thinking"

    def line(self, s, raw, now, events, silent=False):
        if len(raw) > BIG_LINE:
            self.big(s, raw[:4096], now)
            return
        rec = json.loads(raw)
        if not isinstance(rec, dict):
            return
        s.last_record = now
        kind = rec.get("type")
        p = rec.get("payload")
        if not isinstance(p, dict):
            return
        pt = p.get("type")

        def emit(ev):
            if not silent:
                events.append(ev)

        def secs():
            ms = p.get("duration_ms")
            return ms / 1000 if isinstance(ms, (int, float)) and ms >= 0 else now - s.turn_start

        if kind == "event_msg":
            same_turn = not (_str(p.get("turn_id")) and s.turn_id and p.get("turn_id") != s.turn_id)
            if pt == "task_started":
                s.reset(now)
                s.phase, s.turn_id = "thinking", _str(p.get("turn_id"))
                emit(Event("thinking"))
            elif pt == "task_complete" and s.phase != "idle" and same_turn:
                emit(Event("chat_done" if s.steps == 0 else "agent_done", s.cat, s.tool, s.steps, secs()))
                s.reset(now)
            elif pt == "turn_aborted" and s.phase != "idle" and same_turn:
                emit(Event("interrupted", s.cat, s.tool, s.steps, secs()))
                s.reset(now)
            elif pt == "error" and s.phase != "idle":
                emit(Event("error", s.cat, s.tool, s.steps))        # stream_error is a retry: ignored
            elif pt == "item_completed" and s.phase != "idle":
                item = p.get("item")
                if not isinstance(item, dict):
                    return
                it = item.get("type")
                if it == "CommandExecution" and not s.err_said:
                    code = item.get("exit_code")
                    command = item.get("command")
                    cmd = " ".join(str(x) for x in command) if isinstance(command, list) else str(command or "")
                    probe = re.search(r"\b(rg|grep|findstr|Select-String|Test-Path|diff|fc)\b", cmd)
                    if isinstance(code, int) and not isinstance(code, bool) and code != 0 and not (code == 1 and probe):
                        s.err_said = True                           # one wobble per turn is plenty
                        emit(Event("error", "terminal", "shell", s.steps))
                elif it == "FileChange":
                    status = str(item.get("status", "")).lower()
                    if "declin" in status or "reject" in status:
                        emit(Event("denied", "edit", "apply_patch", s.steps))
                    elif "fail" in status and not s.err_said:
                        s.err_said = True
                        emit(Event("error", "edit", "apply_patch", s.steps))
            elif pt in ("exec_approval_request", "apply_patch_approval_request", "request_user_input",
                        "elicitation_request") and s.phase != "idle":
                if not s.waiting:
                    s.waiting = True
                    emit(Event("waiting", s.cat, s.tool, s.steps))
            return
        if kind != "response_item" or s.phase == "idle":
            return
        if pt == "reasoning":
            if not s.calls:
                s.phase = "thinking"
            return
        if pt in ("custom_tool_call", "function_call", "web_search_call", "local_shell_call"):
            name = _str(p.get("name")) or ("web_search_call" if pt == "web_search_call" else "shell")
            text = p.get("input") if pt == "custom_tool_call" else p.get("arguments")
            if not isinstance(text, str):
                text = json.dumps(text if text is not None else p.get("action") or "", ensure_ascii=False)
            cat = category(name, text)
            call = _str(p.get("call_id"))
            s.tool_since = now
            if cat is None:                       # wait/sleep/poll: still on the previous job
                if s.calls:
                    s.phase = "working"
                return
            s.steps += 1
            tool = TOOL_NAMES.get(cat, name) if name in ("exec", "js") else name.lstrip("_")
            done_already = pt == "web_search_call" and str(p.get("status", "")).lower() == "completed"
            if s.steps == 1:
                emit(Event("agent_start", cat, tool, s.steps))
            elif cat != s.cat:
                emit(Event("tool", cat, tool, s.steps))
            s.cat, s.tool = cat, tool
            if not done_already:
                s.calls[call or f"anon{s.steps}"] = (cat, tool)
                s.phase = "working"
            if cat == "ask" and not s.waiting:
                s.waiting = True
                emit(Event("waiting", cat, tool, s.steps))
            return
        if pt in ("custom_tool_call_output", "function_call_output", "local_shell_call_output"):
            self.finish_call(s, _str(p.get("call_id")), now)

    def aggregate(self, now):
        live = [s for s in self.sessions.values()
                if not s.child and s.phase != "idle" and now - s.last_record < STALE]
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
                try:
                    self.line(s, raw.rstrip(b"\r\n"), now, evs)
                except Exception:
                    continue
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
