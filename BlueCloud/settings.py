"""Persistent preferences stored in %APPDATA%\\BlueCloud\\settings.json."""
import json
import os
from pathlib import Path

DEFAULTS = {"size": 1, "paused": False, "follow": False, "chat": True, "topmost": True,
            "hourly": True, "social": True, "agent": True, "chip": True, "senses": True, "fullhide": True, "remind": 0, "affinity": 0, "bond": 0, "focus_done": 0, "x": None}


def path():
    return Path(os.environ.get("APPDATA") or Path.home()) / "BlueCloud" / "settings.json"


def load(file=None):
    config = dict(DEFAULTS)
    try:
        stored = json.loads((file or path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return config
    if isinstance(stored, dict):
        for key, default in DEFAULTS.items():
            value = stored.get(key, default)
            if default is None:
                ok = value is None or isinstance(value, (int, float))
            elif isinstance(default, bool):
                ok = isinstance(value, bool)
            else:
                ok = isinstance(value, int) and not isinstance(value, bool)
            if ok:
                config[key] = value
    config["size"] = min(2, max(0, config["size"]))
    if config["remind"] not in (0, 30, 45, 60):
        config["remind"] = 0
    return config


def save(config, file=None):
    target = file or path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(".tmp")
        temporary.write_text(json.dumps(config, ensure_ascii=False, indent=1), encoding="utf-8")
        temporary.replace(target)
        return True
    except OSError:
        return False
