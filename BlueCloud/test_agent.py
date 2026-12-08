"""Agent / computer-activity sensing tests: python test_agent.py"""
import json
import os
import random
import tempfile
from datetime import datetime
from pathlib import Path

from PIL import Image

from agent_watch import CodexWatcher, category
from pet import Pet

atlas = Image.open(Path(__file__).with_name("spritesheet.png")).convert("RGBA")
AREA = (0, 0, 1600, 900)
CLOCK = datetime(2026, 11, 11, 15, 30)


def run(pet, start, seconds, hz=60, each=None):
    now = start
    for i in range(round(seconds * hz)):
        now = start + (i + 1) / hz
        if each:
            each(pet, now)
        pet.update(now, AREA, (800, 400), 0.0, CLOCK)
        image = pet.render(now)
        assert image is None or image.size == pet.canvas_size
    return now


# --- tool categories -----------------------------------------------------------
assert category("exec", 'await tools.apply_patch("*** Begin Patch")') == "edit"
assert category("exec", 'await tools.exec_command({cmd:"Get-Content a.txt"})') == "read"
assert category("exec", 'await tools.exec_command({cmd:"npm test"})') == "terminal"
assert category("exec", 'await tools.web__run({search_query:[]})') == "web"
assert category("spawn_agent") == "subagent" and category("request_user_input_async") == "ask"
assert category("update_plan") == "plan" and category("view_image") == "read" and category("imagegen") == "edit"
assert category("wait") is None and category("_web_run") == "web"


# --- watcher on a synthetic rollout --------------------------------------------
def rec(kind, payload):
    return json.dumps({"timestamp": "2026-12-08T10:00:00Z", "type": kind, "payload": payload})


lines = [
    rec("session_meta", {"id": "x"}),
    rec("event_msg", {"type": "task_started", "turn_id": "t1"}),
    rec("response_item", {"type": "message", "role": "assistant", "content": []}),
    rec("event_msg", {"type": "task_complete", "turn_id": "t1"}),                      # chat turn
    rec("event_msg", {"type": "task_started", "turn_id": "t2"}),
    rec("response_item", {"type": "reasoning"}),
    rec("response_item", {"type": "custom_tool_call", "name": "exec", "call_id": "c1",
                          "input": 'await tools.exec_command({cmd:"rg foo"})'}),
    rec("response_item", {"type": "custom_tool_call_output", "call_id": "c1", "output": []}),
    rec("response_item", {"type": "custom_tool_call", "name": "exec", "call_id": "c2",
                          "input": 'await tools.apply_patch("x")'}),
    rec("response_item", {"type": "custom_tool_call_output", "call_id": "c2", "output": []}),
    rec("response_item", {"type": "custom_tool_call", "name": "exec", "call_id": "c3",
                          "input": 'await tools.exec_command({cmd:"python build.py"})'}),
    rec("event_msg", {"type": "item_completed", "item": {"type": "CommandExecution", "command": ["python", "build.py"],
                                                          "exit_code": 2}}),
    rec("response_item", {"type": "custom_tool_call_output", "call_id": "c3", "output": []}),
    rec("event_msg", {"type": "task_complete", "turn_id": "t2"}),
    rec("event_msg", {"type": "task_started", "turn_id": "t3"}),
    rec("response_item", {"type": "function_call", "name": "request_user_input_async", "call_id": "c4", "arguments": "{}"}),
    rec("event_msg", {"type": "turn_aborted", "reason": "interrupted"}),
]
folder = tempfile.mkdtemp()
path = os.path.join(folder, "rollout.jsonl")
Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
events = [str(e) for e in CodexWatcher(folder, alive=lambda: True).replay(path) if not str(e).startswith("~")]
assert events == ["thinking", "chat_done", "thinking", "agent_start cat=read tool=read steps=1",
                  "tool cat=edit tool=apply_patch steps=2", "tool cat=terminal tool=shell steps=3",
                  "error cat=terminal tool=shell steps=3", "agent_done cat=terminal tool=shell steps=3",
                  "thinking", "agent_start cat=ask tool=request_user_input_async steps=1",
                  "waiting cat=ask tool=request_user_input_async steps=1", "interrupted cat=ask tool=request_user_input_async steps=1"], events

# live polling: offline when no Codex process, silent replay of what was already there, then new records
alive = [False]
clock = [1000.0]
day = datetime.now()
root = tempfile.mkdtemp()
live_dir = os.path.join(root, f"{day:%Y}", f"{day:%m}", f"{day:%d}")
os.makedirs(live_dir)
live = os.path.join(live_dir, "rollout-live.jsonl")
Path(live).write_text(lines[0] + "\n" + lines[1] + "\n", encoding="utf-8")   # a turn already in progress
os.utime(live, (clock[0], clock[0]))
watcher = CodexWatcher(root, alive=lambda: alive[0], clock=lambda: clock[0])
assert watcher.poll() == [] and not watcher.online
alive[0] = True
clock[0] += 4
got = [str(e) for e in watcher.poll()]
assert got == ["online"] and watcher.phase == "thinking" and watcher.active == 1, (got, watcher.phase)
with open(live, "a", encoding="utf-8") as f:
    f.write(lines[6] + "\n")
clock[0] += .5
got = [str(e) for e in watcher.poll()]
assert got == ["agent_start cat=read tool=read steps=1"] and watcher.phase == "working" and watcher.cat == "read", got
with open(live, "a", encoding="utf-8") as f:
    f.write(lines[7] + "\n" + lines[3] + "\n")
clock[0] += .5
got = [str(e) for e in watcher.poll()]
assert got[-1].startswith("agent_done") and watcher.phase == "idle", got
alive[0] = False
clock[0] += 4
assert [str(e) for e in watcher.poll()] == ["offline"] and not watcher.sessions


# --- the pet reacts ------------------------------------------------------------
class Ev:
    def __init__(self, kind, cat=None, tool=None, steps=0, secs=0.0):
        self.kind, self.cat, self.tool, self.steps, self.secs = kind, cat, tool, steps, secs


def info(phase="working", cat="edit", tool="apply_patch", active=1, online=True):
    return {"online": online, "phase": phase, "cat": cat, "tool": tool, "active": active, "steps": 3, "turn_secs": 42}


pet = Pet(atlas, 1.0, {}, AREA, 0.0, rng=random.Random(2))
now = run(pet, 0.0, 4)                                  # land first
pet.agent_feed([Ev("thinking")], info("thinking", None, None), now)
now = run(pet, now, .2)
assert pet.actions.name == "agent" and pet.view_now() == "think"
assert pet.link_state()[2] & 8
pet.agent_feed([Ev("agent_start", "edit", "apply_patch", 1)], info(), now)
now = run(pet, now, .3)
assert pet.view_now() == "edit" and "写代码" in pet.status(now) and pet.chip_label().startswith("apply_patch")
pet.agent_feed([], info("working", "terminal", "shell", active=2), now)
now = run(pet, now, .3)
assert pet.view_now() == "terminal" and pet.chip_label().startswith("2 个会话")
pet.agent_feed([Ev("waiting", "ask")], info("waiting", "ask", "ask"), now)
now = run(pet, now, .3)
assert pet.view_now() == "wait" and pet.chip_label() == "等你确认"
pet.agent_feed([Ev("agent_done", "edit", steps=5, secs=70)], info("idle", None, None), now)
assert pet.actions.name == "celebrate" and pet.outbox[-1] == (50, 5)
assert "5 步 · 1:10" in pet.bubble.text
now = run(pet, now, 4)
assert pet.actions.name != "agent" and not pet.link_state()[2] & 8

# chat turn: short talk, no work pose
pet.agent_feed([Ev("thinking")], info("thinking", None, None), now)
now = run(pet, now, .2)
pet.agent_feed([Ev("chat_done")], info("idle", None, None), now)
assert pet.actions.name == "talk"
now = run(pet, now, 3)
assert pet.actions.name != "talk"

# error -> dizzy, with a cooldown
pet.agent_feed([Ev("thinking")], info("thinking", None, None), now)
now = run(pet, now, .2)
pet.agent_feed([Ev("error", "terminal")], info("working", "terminal", "shell"), now)
assert pet.actions.name == "dizzy" and pet.outbox[-1] == (51, 0)
sent = len(pet.outbox)
pet.agent_feed([Ev("error", "terminal")], info("working", "terminal", "shell"), now + 1)
assert len(pet.outbox) == sent
now = run(pet, now, 2.5)
assert pet.actions.name == "agent"                      # back to work after the wobble

# Codex quits: offline ends the work pose; agent sensing off ignores everything
pet.agent_feed([Ev("offline")], None, now)
now = run(pet, now, .2)
assert pet.actions.name != "agent" and not pet.agent_busy
pet.cfg["agent"] = False
pet.agent_feed([Ev("agent_start", "edit")], info(), now)
now = run(pet, now, .2)
assert pet.actions.name != "agent" and not pet.agent_busy
pet.cfg["agent"] = True

# computer senses: typing along, fullscreen hides the pet and mutes bubbles
pet.agent_feed([], None, now)
now = run(pet, now, 6)
pet.actions.cancel()
pet.walking, pet.speed = False, 0.0


def typing(p, t):
    p.senses = {"idle": 0.0, "typing": True, "typing_for": 3.0, "fullscreen": False}
    p.walking, p.speed = False, 0.0


now = run(pet, now, .3, each=typing)
assert pet.typing_along and pet.view_now() == "edit" and pet.chip_label() is None
pet.senses = {"idle": 0.0, "typing": False, "typing_for": 0.0, "fullscreen": False}
now = run(pet, now, 3)
assert not pet.typing_along and pet.actions.name != "agent"
pet.senses = {"idle": 0.0, "typing": False, "typing_for": 0.0, "fullscreen": True}
now = run(pet, now, 1)
assert pet.hidden_full and pet.full_alpha < .01
pet.say("hello", now)
assert pet.bubble is None
image = pet.render(now + .5) or pet.render(now + .6)
assert image is None or image.getchannel("A").getextrema()[1] <= 3
pet.senses = {"idle": 0.0, "typing": False, "typing_for": 0.0, "fullscreen": False}
now = run(pet, now, 1)
assert not pet.hidden_full and pet.full_alpha > .99

# the buddy's agent is busy: no games are started, and Clawd's done/error events get a reaction
pal = Pet(atlas, 1.0, {"x": 600}, AREA, 0.0, rng=random.Random(5))
now2 = run(pal, 0.0, 4)
pal.next_meet = 0
pal.buddy_state(round(pal.x + pal.W / 2) + 120, round(pal.y + pal.feet), 8, now2)
pal.cheer_next = 0
before = len(pal.outbox)


def keep_buddy(p, t):
    p.buddy_state(round(p.x + p.W / 2) + 120, round(p.y + p.feet), 8, t)


now2 = run(pal, now2, 3, each=keep_buddy)
assert not any(kind in (1, 2, 3, 4, 20, 21, 24, 25, 30, 32, 35, 37, 38, 39) for kind, _ in pal.outbox[before:]), pal.outbox
pal.react_cool = 0
pal.buddy_event(50, 4, now2)
assert pal.actions.name == "wave"

# --- fixes from Codex's review ---------------------------------------------------
from agent_watch import readish, Session

# 5. compound commands only count as reading when every part reads
assert readish("Get-Content a.txt; rg foo | Select-Object -First 3")
assert not readish("Get-Content a.txt; Set-Content b.txt x")
assert not readish("cat a > b") and not readish("ls && python build.py")
assert category("exec", 'await tools.exec_command({cmd:"Get-Content a; Set-Content b 1"})') == "terminal"
# Codex usually passes commands as JS template literals
assert category("exec", "await tools.exec_command({cmd:`$f = Get-Content -LiteralPath .\\\\pet.py\nrg -n foo`})") == "read"
assert category("exec", "await tools.exec_command({cmd:`[Console]::OutputEncoding = 1\nGet-ChildItem -File`})") == "read"
assert category("exec", "await tools.exec_command({cmd:`& .\\\\.venv\\\\Scripts\\\\python.exe -c 1`})") == "terminal"


def feed(records, watcher=None, session=None):
    w_ = watcher or CodexWatcher(folder, alive=lambda: True)
    s_ = session or Session("x", 0.0)
    out = []
    for r in records:
        evs = []
        try:
            w_.line(s_, r.encode() if isinstance(r, str) else r, 5.0, evs)
        except Exception:
            pass
        out += [str(e) for e in evs]
    return out, s_


def start(tid="t1"):
    return rec("event_msg", {"type": "task_started", "turn_id": tid})


def call(cid, text):
    return rec("response_item", {"type": "custom_tool_call", "name": "exec", "call_id": cid, "input": text})


def output(cid):
    return rec("response_item", {"type": "custom_tool_call_output", "call_id": cid, "output": []})


# 2. a completion for another turn is ignored; duration_ms is used for the time
out, s = feed([start("t1"), call("a", "tools.apply_patch(1)"),
               rec("event_msg", {"type": "task_complete", "turn_id": "zzz"})])
assert s.phase != "idle" and not any(e.startswith("agent_done") for e in out)
w2 = CodexWatcher(folder, alive=lambda: True)
evs = []
w2.line(s, rec("event_msg", {"type": "task_complete", "turn_id": "t1", "duration_ms": 269555}).encode(), 5.0, evs)
assert evs[0].kind == "agent_done" and abs(evs[0].secs - 269.555) < 1e-6

# 3. an approval request is cleared once the tool output arrives
out, s = feed([start(), call("a", "tools.apply_patch(1)"),
               rec("event_msg", {"type": "apply_patch_approval_request", "call_id": "a"})])
assert s.waiting and out[-1].startswith("waiting")
feed([output("a")], session=s)
assert not s.waiting and s.phase == "thinking"

# 4. parallel calls: when the newer one ends first, the older one is shown again
out, s = feed([start(), call("a", 'tools.exec_command({cmd:"npm test"})'), call("b", "tools.apply_patch(1)"), output("b")])
assert s.phase == "working" and s.cat == "terminal"
feed([output("a")], session=s)
assert s.phase == "thinking"
out, s = feed([start(), rec("response_item", {"type": "web_search_call", "status": "completed", "action": {}})])
assert s.phase == "thinking" and s.steps == 1 and out[-1].startswith("agent_start cat=web")

# 6. many failing commands in one turn wobble once
fail = rec("event_msg", {"type": "item_completed", "item": {"type": "CommandExecution", "command": ["x"], "exit_code": 3}})
out, s = feed([start(), call("a", 'tools.exec_command({cmd:"x"})'), fail, fail, fail])
assert sum(e.startswith("error") for e in out) == 1

# 10. odd but valid JSON never breaks the stream
out, s = feed([start(), "[]", '"str"', rec("response_item", "oops"),
               json.dumps({"type": "response_item", "payload": {"type": "custom_tool_call", "name": "exec",
                                                                  "call_id": ["x"], "input": 5}}),
               rec("event_msg", {"type": "item_completed", "item": {"type": "CommandExecution", "command": [1, 2],
                                                                     "exit_code": 0}}),
               "{broken", call("c", "tools.apply_patch(2)")])
assert s.cat == "edit" and s.phase == "working"

# 7 + 1 + 8 in live polling: sub-agent threads are folded away, a session that starts and ends
# between two scans is still reported, and an unreadable process table keeps the last state
alive2 = [True]
clock2 = [5000.0]
root2 = tempfile.mkdtemp()
d2 = os.path.join(root2, f"{day:%Y}", f"{day:%m}", f"{day:%d}")
os.makedirs(d2)
w3 = CodexWatcher(root2, alive=lambda: alive2[0], clock=lambda: clock2[0])
assert [str(e) for e in w3.poll()] == ["online"]
child = os.path.join(d2, "rollout-child.jsonl")
Path(child).write_text(rec("session_meta", {"id": "c", "thread_source": "subagent"}) + "\n" + start() + "\n"
                       + call("a", "tools.apply_patch(1)") + "\n", encoding="utf-8")
quick = os.path.join(d2, "rollout-quick.jsonl")
Path(quick).write_text("\n".join([lines[0], start("q"), call("a", 'tools.exec_command({cmd:"rg x"})'), output("a"),
                                  rec("event_msg", {"type": "task_complete", "turn_id": "q", "duration_ms": 4000})]) + "\n",
                       encoding="utf-8")
for f_ in (child, quick):
    os.utime(f_, (clock2[0], clock2[0]))
clock2[0] += 3.5
got = [str(e) for e in w3.poll()]
assert any(e.startswith("agent_done") for e in got) and w3.active == 0, got
alive2[0] = None
clock2[0] += 3.5
assert w3.poll() == [] and w3.online

# 9. an over-long record is skipped without losing the records after it
w4 = CodexWatcher(root2, alive=lambda: True)
s4 = Session(os.path.join(root2, "big.jsonl"), 0.0)
huge = rec("response_item", {"type": "custom_tool_call_output", "call_id": "a", "output": "x" * (5 * 1024 * 1024)})
Path(s4.path).write_text("\n".join([start(), call("a", "tools.apply_patch(1)"), huge,
                                    call("b", 'tools.exec_command({cmd:"npm test"})')]) + "\n", encoding="utf-8")
for _ in range(6):
    w4.read(s4, 1.0, [])
assert s4.cat == "terminal" and list(s4.calls) == ["b"], (s4.cat, s4.calls)

# 11. while another session waits for the user, a finished one does not steal the pose
pet.agent_feed([Ev("thinking")], info("thinking", None, None), now)
now = run(pet, now, .2)
pet.agent_feed([Ev("agent_done", "edit", steps=2, secs=5)], info("waiting", "ask", "ask"), now)
now = run(pet, now, .2)
assert pet.actions.name == "agent" and pet.view_now() == "wait"
pet.agent_feed([], info("idle", None, None), now)
now = run(pet, now, 4)

# 12. typing company resumes after being interrupted by a pat
pet.actions.cancel()
pet.walking, pet.speed = False, 0.0
now = run(pet, now, .3, each=typing)
assert pet.typing_along
pet.actions.begin("pet", now)
now = run(pet, now, .1, each=typing)
assert not pet.typing_along
now = run(pet, now, 2.5, each=typing)
assert pet.typing_along and pet.actions.name == "agent"
pet.senses = None
now = run(pet, now, 3)

# sheet renders every view
import agent_sheet
for view in agent_sheet.VIEWS:
    assert agent_sheet.frame(atlas, view).size

print("PASS: agent categories, watcher replay/poll/offline, work poses, chat talk, error, typing, fullscreen, buddy, "
      "review fixes (compound commands, turn ids, approvals, parallel calls, sub-agents, odd records, huge lines)")
