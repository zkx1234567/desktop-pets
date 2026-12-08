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

# sheet renders every view
import agent_sheet
for view in agent_sheet.VIEWS:
    assert agent_sheet.frame(atlas, view).size

print("PASS: agent categories, watcher replay/poll/offline, work poses, chat talk, error, typing, fullscreen, buddy")
