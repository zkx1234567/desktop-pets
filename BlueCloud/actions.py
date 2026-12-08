"""Small, interruptible companion actions driven by monotonic time."""
INF = float("inf")
DURATIONS = {"sleep": INF, "work": INF, "stretch": 3.0, "celebrate": 2.8, "look": 3.2,
             "wave": 2.4, "think": 3.6, "dizzy": 1.8, "pet": 1.6, "fidget": 1.0,
             "agent": INF, "talk": 2.6}
LABELS = {"sleep": "Codex 睡着了 · 点击唤醒", "work": "Codex 正在陪你专注",
          "stretch": "Codex 正在伸懒腰", "celebrate": "Codex 开心庆祝！",
          "look": "Codex 正在四处张望", "wave": "Codex 在挥手：你好！",
          "think": "Codex 正在思考……", "dizzy": "Codex 摔晕了，缓一缓",
          "pet": "Codex 被摸得很舒服", "fidget": "Codex 正在休息",
          "agent": "Codex 正在干活", "talk": "Codex 在回你的话"}


class Actions:
    def __init__(self):
        self.name = None
        self.started = 0.0

    def begin(self, name, now):
        if name not in DURATIONS:
            raise ValueError(name)
        self.name, self.started = name, now

    def cancel(self):
        self.name = None

    def current(self, now):
        if self.name and now - self.started >= DURATIONS[self.name]:
            self.cancel()
        return self.name

    def elapsed(self, now):
        return now - self.started if self.name else 0.0
