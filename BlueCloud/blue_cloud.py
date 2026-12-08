"""Standalone Blue Cloud desktop pet: Win32 window, input, tray, menu and control panel."""
import ctypes as c
from ctypes import wintypes as w
from datetime import datetime
from pathlib import Path
import os
import sys
import time

from PIL import Image

import settings
from agent_watch import CodexWatcher
from pet import Pet, SIZE_NAMES
from sprites import ATLAS_SIZE, Sprites

HERE = Path(__file__).parent
atlas = Image.open(HERE / "spritesheet.png").convert("RGBA")
if "--self-test" in sys.argv:
    assert atlas.size == ATLAS_SIZE
    assert all(frame.getchannel("a").getbbox() for frame in Sprites(atlas, 1.0).all_frames())
    probe = Pet(atlas, now=0.0)
    probe.update(0.016)
    image = probe.render(0.016)
    assert image.size == probe.canvas_size and len(image.tobytes("raw", "BGRa")) == image.width * image.height * 4
    print("Sprite frames OK")
    sys.exit()

u, g, k, shell = c.windll.user32, c.windll.gdi32, c.windll.kernel32, c.windll.shell32
LRESULT = c.c_ssize_t
WNDPROC = c.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)


class WindowClass(c.Structure):
    _fields_ = [("style", w.UINT), ("proc", WNDPROC), ("extra", c.c_int), ("window_extra", c.c_int),
                ("instance", w.HINSTANCE), ("icon", w.HANDLE), ("cursor", w.HANDLE),
                ("background", w.HANDLE), ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]


class NotifyIcon(c.Structure):
    _fields_ = [("cbSize", w.DWORD), ("hWnd", w.HWND), ("uID", w.UINT),
                ("uFlags", w.UINT), ("uCallbackMessage", w.UINT), ("hIcon", w.HICON),
                ("szTip", w.WCHAR * 128), ("dwState", w.DWORD), ("dwStateMask", w.DWORD),
                ("szInfo", w.WCHAR * 256), ("uTimeout", w.UINT), ("szInfoTitle", w.WCHAR * 64),
                ("dwInfoFlags", w.DWORD), ("guidItem", c.c_byte * 16), ("hBalloonIcon", w.HICON)]


class LastInput(c.Structure):
    _fields_ = [("cbSize", w.UINT), ("dwTime", w.DWORD)]


class ActivationContext(c.Structure):
    _fields_ = [("cbSize", w.ULONG), ("dwFlags", w.DWORD), ("lpSource", w.LPCWSTR),
                ("wProcessorArchitecture", w.USHORT), ("wLangId", w.USHORT),
                ("lpAssemblyDirectory", w.LPCWSTR), ("lpResourceName", c.c_void_p),
                ("lpApplicationName", w.LPCWSTR), ("hModule", w.HMODULE)]


for api, args, result in [
    (u.GetDC, [w.HWND], w.HDC),
    (u.ReleaseDC, [w.HWND, w.HDC], c.c_int),
    (g.CreateCompatibleDC, [w.HDC], w.HDC),
    (g.SelectObject, [w.HDC, w.HANDLE], w.HANDLE),
    (g.DeleteObject, [w.HANDLE], w.BOOL),
    (g.DeleteDC, [w.HDC], w.BOOL),
    (g.GetDeviceCaps, [w.HDC, c.c_int], c.c_int),
    (g.CreateDIBSection, [w.HDC, c.c_void_p, w.UINT, c.c_void_p, w.HANDLE, w.DWORD], w.HBITMAP),
    (g.CreateFontW, [c.c_int] * 5 + [w.DWORD] * 8 + [w.LPCWSTR], w.HANDLE),
    (u.UpdateLayeredWindow, [w.HWND, w.HDC, c.c_void_p, c.c_void_p, w.HDC, c.c_void_p, w.DWORD,
                             c.c_void_p, w.DWORD], w.BOOL),
    (k.CreateMutexW, [c.c_void_p, w.BOOL, w.LPCWSTR], w.HANDLE),
    (k.GetModuleHandleW, [w.LPCWSTR], w.HINSTANCE),
    (k.GetTickCount, [], w.DWORD),
    (k.CreateActCtxW, [c.POINTER(ActivationContext)], w.HANDLE),
    (k.ActivateActCtx, [w.HANDLE, c.POINTER(c.c_size_t)], w.BOOL),
    (u.FindWindowW, [w.LPCWSTR, w.LPCWSTR], w.HWND),
    (u.PostMessageW, [w.HWND, w.UINT, w.WPARAM, w.LPARAM], w.BOOL),
    (u.SendMessageW, [w.HWND, w.UINT, w.WPARAM, w.LPARAM], LRESULT),
    (u.DefWindowProcW, [w.HWND, w.UINT, w.WPARAM, w.LPARAM], LRESULT),
    (u.RegisterClassW, [c.POINTER(WindowClass)], w.ATOM),
    (u.CreateWindowExW, [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, c.c_int, c.c_int, c.c_int, c.c_int,
                         w.HWND, w.HMENU, w.HINSTANCE, c.c_void_p], w.HWND),
    (u.DestroyWindow, [w.HWND], w.BOOL),
    (u.SetTimer, [w.HWND, c.c_size_t, w.UINT, c.c_void_p], c.c_size_t),
    (u.ShowWindow, [w.HWND, c.c_int], w.BOOL),
    (u.SetWindowPos, [w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT], w.BOOL),
    (u.AdjustWindowRectEx, [c.POINTER(w.RECT), w.DWORD, w.BOOL, w.DWORD], w.BOOL),
    (u.CreatePopupMenu, [], w.HMENU),
    (u.AppendMenuW, [w.HMENU, w.UINT, c.c_size_t, w.LPCWSTR], w.BOOL),
    (u.TrackPopupMenu, [w.HMENU, w.UINT, c.c_int, c.c_int, c.c_int, w.HWND, c.c_void_p], w.UINT),
    (u.DestroyMenu, [w.HMENU], w.BOOL),
    (u.SetWindowTextW, [w.HWND, w.LPCWSTR], w.BOOL),
    (u.SetForegroundWindow, [w.HWND], w.BOOL),
    (u.SetCapture, [w.HWND], w.HWND),
    (u.LoadImageW, [w.HINSTANCE, w.LPCWSTR, w.UINT, c.c_int, c.c_int, w.UINT], w.HANDLE),
    (u.LoadCursorW, [w.HINSTANCE, c.c_void_p], w.HANDLE),
    (u.GetLastInputInfo, [c.POINTER(LastInput)], w.BOOL),
    (u.RegisterWindowMessageW, [w.LPCWSTR], w.UINT),
    (u.GetClassNameW, [w.HWND, w.LPWSTR, c.c_int], c.c_int),
    (u.IsWindow, [w.HWND], w.BOOL),
    (u.SystemParametersInfoW, [w.UINT, w.UINT, c.c_void_p, w.UINT], w.BOOL),
    (shell.Shell_NotifyIconW, [w.DWORD, c.POINTER(NotifyIcon)], w.BOOL),
]:
    api.argtypes, api.restype = args, result

mutex = k.CreateMutexW(None, False, "Local\\BlueCloudDesktopPet")
if k.GetLastError() == 183:
    existing = u.FindWindowW("BlueCloudDesktop", "Blue Cloud Desktop")
    if existing:
        u.PostMessageW(existing, 0x401, 0, 0x202)
    sys.exit()

u.SetProcessDPIAware()
smoke = "--smoke-test" in sys.argv
screen = u.GetDC(None)
DPI = max(1.0, g.GetDeviceCaps(screen, 88) / 96)
config = settings.load()
if smoke:
    config = dict(settings.DEFAULTS)


def px(value):
    return round(value * DPI)


# Command identifiers shared by the context menu and the control panel.
(TOGGLE, QUIT, GREET, SLEEP, STRETCH, CELEBRATE, LOOK, WAKE, THINK, HOME, PANEL,
 FOLLOW, CHAT, TOPMOST, HOURLY) = range(101, 116)
SEEK, SOCIAL = 116, 117
AGENT, CHIP, SENSES, FULLHIDE = 170, 171, 172, 173
PLAY0 = 150
GAMES = [(0, "随便玩玩"), (2, "聊聊天"), (3, "击掌"), (4, "一起跳舞"), (20, "猜拳"), (21, "你追我跑"),
         (24, "贴贴"), (25, "一起午睡"), (30, "赛跑"), (32, "捉迷藏"), (35, "送礼物"), (37, "一起唱歌"),
         (38, "吓一跳"), (39, "跟我做")]
SIZE0, REMIND0, FOCUS25, FOCUS50, FOCUS_STOP = 120, 130, 140, 141, 142
REMIND_CHOICES = (0, 30, 45, 60)
ACTIONS = {SLEEP: "sleep", STRETCH: "stretch", CELEBRATE: "celebrate", LOOK: "look", THINK: "think"}
SWITCHES = {TOGGLE: "paused", FOLLOW: "follow", CHAT: "chat", TOPMOST: "topmost", HOURLY: "hourly", SOCIAL: "social",
            AGENT: "agent", CHIP: "chip", SENSES: "senses", FULLHIDE: "fullhide"}


def run(command):
    now = time.perf_counter()
    if command == TOGGLE:
        pet.toggle_pause(now)
    elif command == QUIT:
        u.DestroyWindow(hwnd)
        return
    elif command == GREET:
        pet.wake(now)
        pet.greet(now, "你好呀！")
    elif command in ACTIONS:
        pet.do(ACTIONS[command], now)
        if command == CELEBRATE:
            pet.send(41)                                # invite the buddy to dance along
    elif command == WAKE:
        pet.wake(now)
    elif command == HOME:
        pet.home(now)
    elif command == SEEK:
        pet.seek(now)
    elif PLAY0 <= command < PLAY0 + len(GAMES):
        pet.seek(now, GAMES[command - PLAY0][0])
    elif command == PANEL:
        u.ShowWindow(panel, 9)
        u.SetForegroundWindow(panel)
    elif command in SWITCHES:
        pet.toggle(SWITCHES[command], now)
        if command == TOPMOST:
            apply_topmost()
    elif SIZE0 <= command < SIZE0 + len(SIZE_NAMES):
        pet.set_size(command - SIZE0)
    elif REMIND0 <= command < REMIND0 + len(REMIND_CHOICES):
        pet.set_remind(REMIND_CHOICES[command - REMIND0], now)
    elif command in (FOCUS25, FOCUS50):
        pet.start_focus(25 if command == FOCUS25 else 50, now)
    elif command == FOCUS_STOP:
        pet.stop_focus(now)
    sync_panel()


def apply_topmost():
    u.SetWindowPos(hwnd, w.HWND(-1 if config["topmost"] else -2), 0, 0, 0, 0, 0x13)


def show_menu(owner):
    point = w.POINT()
    u.GetCursorPos(c.byref(point))
    checked = lambda on: 8 if on else 0
    menu, acts, sizes, remind, focus, games, agent = (u.CreatePopupMenu() for _ in range(7))
    u.AppendMenuW(agent, 1, 0, pet.agent_menu_state())
    u.AppendMenuW(agent, 0x800, 0, None)
    u.AppendMenuW(agent, checked(config["agent"]), AGENT, "感应 Codex 工作状态")
    u.AppendMenuW(agent, checked(config["chip"]), CHIP, "显示状态标签")
    u.AppendMenuW(agent, checked(config["senses"]), SENSES, "感应电脑操作（打字、离开、回来）")
    u.AppendMenuW(agent, checked(config["fullhide"]), FULLHIDE, "全屏时自动隐藏")
    for index, (_, label) in enumerate(GAMES):
        u.AppendMenuW(games, 0, PLAY0 + index, label)
    for command, label in [(SLEEP, "睡觉"), (WAKE, "唤醒"), (STRETCH, "伸懒腰"), (CELEBRATE, "开心庆祝"),
                           (LOOK, "四处张望"), (THINK, "思考一下")]:
        u.AppendMenuW(acts, 0, command, label)
    for index, label in enumerate(SIZE_NAMES):
        u.AppendMenuW(sizes, checked(config["size"] == index), SIZE0 + index, label)
    u.AppendMenuW(remind, checked(config["hourly"]), HOURLY, "整点报时")
    u.AppendMenuW(remind, 0x800, 0, None)
    for index, minutes in enumerate(REMIND_CHOICES):
        label = f"每 {minutes} 分钟提醒休息" if minutes else "不提醒休息"
        u.AppendMenuW(remind, checked(config["remind"] == minutes), REMIND0 + index, label)
    u.AppendMenuW(focus, 0, FOCUS25, "开始专注 25 分钟")
    u.AppendMenuW(focus, 0, FOCUS50, "开始专注 50 分钟")
    u.AppendMenuW(focus, 0 if pet.focusing else 1, FOCUS_STOP, "结束专注")
    u.AppendMenuW(menu, 0, GREET, "挥手打招呼")
    u.AppendMenuW(menu, 0x10 | (0 if pet.buddy else 1), games, "和 Clawd 玩")
    u.AppendMenuW(menu, 0x10, acts, "动作")
    u.AppendMenuW(menu, 0x10, focus, "专注计时")
    u.AppendMenuW(menu, 0x10, remind, "提醒")
    u.AppendMenuW(menu, 0x10, agent, "Agent 感应")
    u.AppendMenuW(menu, 0x800, 0, None)
    u.AppendMenuW(menu, checked(config["paused"]), TOGGLE, "暂停巡游")
    u.AppendMenuW(menu, checked(config["follow"]), FOLLOW, "跟随鼠标")
    u.AppendMenuW(menu, checked(config["chat"]), CHAT, "气泡对话")
    u.AppendMenuW(menu, checked(config["social"]), SOCIAL, "和 Clawd 互动")
    u.AppendMenuW(menu, checked(config["topmost"]), TOPMOST, "窗口置顶")
    u.AppendMenuW(menu, 0x10, sizes, "大小")
    u.AppendMenuW(menu, 0x800, 0, None)
    u.AppendMenuW(menu, 0, HOME, "回到桌面底部")
    u.AppendMenuW(menu, 0, PANEL, "打开控制面板")
    u.AppendMenuW(menu, 0, QUIT, "退出 Codex")
    u.SetForegroundWindow(owner)
    choice = u.TrackPopupMenu(menu, 0x102, point.x, point.y, 0, owner, None)
    u.PostMessageW(owner, 0, 0, 0)
    u.DestroyMenu(menu)
    if choice:
        run(choice)


def cursor():
    point = w.POINT()
    u.GetCursorPos(c.byref(point))
    return point.x, point.y


def client_point(lp):
    return c.c_short(lp & 0xffff).value, c.c_short((lp >> 16) & 0xffff).value


def inside(rect, point):
    return rect is not None and rect[0] <= point[0] < rect[2] and rect[1] <= point[1] < rect[3]


@WNDPROC
def on_message(window, msg, wp, lp):
    state = globals()
    if "pet" not in state or "panel" not in state:
        return u.DefWindowProcW(window, msg, wp, lp)
    now = time.perf_counter()
    if msg == link_message:                             # the other pet: 1 = state, 2 = event
        if wp & 0xff == 1:
            pet.buddy_state(c.c_short(lp & 0xffff).value, c.c_short((lp >> 16) & 0xffff).value,
                            (wp >> 8) & 0xff, now)
        elif wp & 0xff == 2:
            pet.buddy_event((wp >> 8) & 0xff, (wp >> 16) & 0xff, now)
        return 0
    if msg == taskbar_created:
        shell.Shell_NotifyIconW(0, c.byref(tray))
        return 0
    if msg == 0x401:                                    # tray icon / second launch
        if lp == 0x202:
            run(PANEL)
        elif lp == 0x205:
            show_menu(hwnd)
        return 0
    if window == panel:
        if msg == 0x10:                                 # WM_CLOSE hides to the tray
            u.ShowWindow(panel, 0)
            return 0
        if msg == 0x111:
            run(wp & 0xffff)
            return 0
        return u.DefWindowProcW(window, msg, wp, lp)
    if msg == 0x201:                                    # left button down
        if inside(pet.bubble_rect, client_point(lp)):
            pet.dismiss_bubble(now)
            return 0
        pet.grab(*cursor(), now)
        u.SetCapture(window)
        return 0
    if msg == 0x200:                                    # mouse move
        if pet.dragging:
            pet.drag(*cursor(), now)
        elif inside(pet.sprite_rect(), client_point(lp)):
            pet.hover(cursor()[0], now)
        return 0
    if msg in (0x202, 0x215):                           # button up / capture lost
        if pet.dragging:
            pet.release(now)
            if msg == 0x202:
                u.ReleaseCapture()
        return 0
    if msg == 0x203:                                    # double click
        run(TOGGLE)
        return 0
    if msg == 0x205:                                    # right button up
        show_menu(window)
        return 0
    if msg == 0x113:
        if wp == 2:
            print("Transitions:", pet.transitions, "distance:", round(abs(pet.x - initial_x)), flush=True)
            u.DestroyWindow(window)
        else:
            tick()
        return 0
    if msg == 0x16 and wp:                              # WM_ENDSESSION
        persist(force=True)
        return 0
    if msg == 2:
        u.PostQuitMessage(0)
        return 0
    return u.DefWindowProcW(window, msg, wp, lp)


def enable_visual_styles():
    """Borrow shell32's manifest so panel controls use the modern theme."""
    try:
        context = ActivationContext()
        context.cbSize = c.sizeof(context)
        context.dwFlags = 0x8
        context.lpSource = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", "shell32.dll")
        context.lpResourceName = 124
        handle = k.CreateActCtxW(c.byref(context))
        if handle and handle != w.HANDLE(-1).value:
            cookie = c.c_size_t()
            k.ActivateActCtx(handle, c.byref(cookie))
            c.windll.comctl32.InitCommonControls()
    except (OSError, AttributeError):
        pass


instance = k.GetModuleHandleW(None)
arrow = u.LoadCursorW(None, 32512)
pet_class = WindowClass(8, on_message, 0, 0, instance, None, arrow, None, None, "BlueCloudDesktop")
panel_class = WindowClass(0, on_message, 0, 0, instance, None, arrow, 16, None, "BlueCloudPanel")
if not u.RegisterClassW(c.byref(pet_class)) or not u.RegisterClassW(c.byref(panel_class)):
    raise RuntimeError("Could not register pet window")
taskbar_created = u.RegisterWindowMessageW("TaskbarCreated")
link_message = u.RegisterWindowMessageW("DesktopPetLink.v1")
area = w.RECT()
u.SystemParametersInfoW(48, 0, c.byref(area), 0)


def work_area():
    u.SystemParametersInfoW(48, 0, c.byref(area), 0)
    return area.left, area.top, area.right, area.bottom


hwnd = u.CreateWindowExW(0x80000 | 0x80 | 8, pet_class.name, "Blue Cloud Desktop", 0x80000000,
                         0, 0, 10, 10, None, None, instance, None)
if not hwnd:
    raise RuntimeError("Could not create pet window")

# ---------------------------------------------------------------- control panel
enable_visual_styles()
PANEL_STYLE = 0x00CA0000
frame = w.RECT(0, 0, px(324), px(464))
u.AdjustWindowRectEx(c.byref(frame), PANEL_STYLE, False, 0)
panel = u.CreateWindowExW(0, panel_class.name, "Codex 桌宠控制", PANEL_STYLE, px(80), px(80),
                          frame.right - frame.left, frame.bottom - frame.top, None, None, instance, None)
if not panel:
    raise RuntimeError("Could not create control panel")
icon_path = str(HERE / "blue_cloud.ico")
for kind, size in ((0, 16), (1, 32)):
    u.SendMessageW(panel, 0x80, kind, u.LoadImageW(None, icon_path, 1, px(size), px(size), 0x10) or 0)
ui_font = g.CreateFontW(-px(13), 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0, "Microsoft YaHei UI")
bold_font = g.CreateFontW(-px(15), 0, 0, 0, 600, 0, 0, 0, 1, 0, 0, 5, 0, "Microsoft YaHei UI")


def control(kind, label, style, x, y, width, height, identifier=0, face=None):
    handle = u.CreateWindowExW(0, kind, label, 0x50000000 | style, px(x), px(y), px(width), px(height),
                               panel, identifier or None, instance, None)
    if not handle:
        raise RuntimeError("Could not create panel control")
    u.SendMessageW(handle, 0x30, face or ui_font, 1)
    return handle


status = control("STATIC", "Codex 正在休息", 0, 16, 12, 292, 24, face=bold_font)
summary = control("STATIC", "", 0, 16, 38, 292, 20)
for row, pair in enumerate([((GREET, "挥手打招呼"), (THINK, "思考一下")), ((SLEEP, "睡觉"), (WAKE, "唤醒")),
                            ((STRETCH, "伸懒腰"), (CELEBRATE, "开心庆祝")), ((LOOK, "四处张望"), (HOME, "回到底部"))]):
    for column, (identifier, label) in enumerate(pair):
        control("BUTTON", label, 0, 16 + column * 150, 68 + row * 36, 142, 30, identifier)
checks = {}
for index, (identifier, label) in enumerate([(TOGGLE, "暂停巡游"), (FOLLOW, "跟随鼠标"), (CHAT, "气泡对话"),
                                             (HOURLY, "整点报时"), (TOPMOST, "窗口置顶"), (SOCIAL, "和 Clawd 互动"),
                                             (AGENT, "感应 Codex 工作"), (CHIP, "显示状态标签"),
                                             (SENSES, "感应电脑操作"), (FULLHIDE, "全屏时隐藏")]):
    checks[identifier] = control("BUTTON", label, 3, 20 + index % 2 * 150, 218 + index // 2 * 26, 138, 22, identifier)
focus_button = control("BUTTON", "开始专注 25 分钟", 0, 16, 356, 142, 30, FOCUS25)
control("BUTTON", "结束专注", 0, 166, 356, 142, 30, FOCUS_STOP)
control("BUTTON", "退出 Codex", 0, 16, 394, 292, 30, QUIT)
control("STATIC", "单击互动 · 来回抚摸 · 按住拖动可抛出 · 右键更多", 0, 16, 436, 300, 20)


def sync_panel():
    for identifier, handle in checks.items():
        u.SendMessageW(handle, 0xF1, 1 if config[SWITCHES[identifier]] else 0, 0)


# ---------------------------------------------------------------- tray icon
tray = NotifyIcon()
tray.cbSize = c.sizeof(tray)
tray.hWnd = hwnd
tray.uID = 1
tray.uFlags = 7
tray.uCallbackMessage = 0x401
tray.hIcon = u.LoadImageW(None, icon_path, 1, px(16), px(16), 0x10)
tray.szTip = "Codex 桌宠 · 点击打开控制，右键菜单"
if not shell.Shell_NotifyIconW(0, c.byref(tray)):
    raise RuntimeError("Could not create tray icon")


def balloon(title, text):
    tray.uFlags = 7 | 0x10
    tray.szInfoTitle, tray.szInfo, tray.dwInfoFlags = title[:63], text[:255], 1
    shell.Shell_NotifyIconW(1, c.byref(tray))
    tray.uFlags = 7


# ---------------------------------------------------------------- layered surface
memory = g.CreateCompatibleDC(screen)
origin = w.POINT(0, 0)
blend = (c.c_ubyte * 4)(0, 0, 255, 1)
bitmap = previous = None
bits = c.c_void_p()
surface = (0, 0)


def allocate(size):
    global bitmap, previous, surface
    info = (c.c_uint32 * 10)(40, size[0], (-size[1]) & 0xffffffff, 1 | (32 << 16), 0, 0, 0, 0, 0, 0)
    fresh = g.CreateDIBSection(memory, info, 0, c.byref(bits), None, 0)
    if not fresh:
        raise RuntimeError("Could not allocate layered window bitmap")
    old = g.SelectObject(memory, fresh)
    if bitmap:
        g.DeleteObject(bitmap)
    else:
        previous = old
    bitmap, surface = fresh, size


def user_idle():
    info = LastInput(c.sizeof(LastInput), 0)
    if not u.GetLastInputInfo(c.byref(info)):
        return None
    return ((k.GetTickCount() - info.dwTime) & 0xffffffff) / 1000


class Senses:
    """Computer activity from GetLastInputInfo + cursor: typing, idle time, fullscreen apps."""

    def __init__(self):
        self.last_input = None
        self.last_cursor = None
        self.keys = []
        self.typing_since = None
        self.next_full = 0.0
        self.fullscreen = False
        self.state = {"idle": 0.0, "typing": False, "typing_for": 0.0, "fullscreen": False}

    def update(self, now):
        info = LastInput(c.sizeof(LastInput), 0)
        idle = 0.0
        if u.GetLastInputInfo(c.byref(info)):
            idle = ((k.GetTickCount() - info.dwTime) & 0xffffffff) / 1000
            here = cursor()
            if self.last_input is not None and info.dwTime != self.last_input and here == self.last_cursor:
                self.keys.append(now)                 # input without mouse motion: most likely a key
            self.last_input, self.last_cursor = info.dwTime, here
        self.keys = [t for t in self.keys if now - t < 2.0]
        typing = len(self.keys) >= 5 or (self.typing_since is not None and self.keys and now - self.keys[-1] < 1.2)
        if typing and self.typing_since is None:
            self.typing_since = now
        elif not typing:
            self.typing_since = None
        if now >= self.next_full:
            self.next_full = now + 1.0
            state = c.c_int(0)
            try:
                if shell.SHQueryUserNotificationState(c.byref(state)) == 0:
                    self.fullscreen = state.value in (2, 3, 4)
            except (OSError, AttributeError):
                self.fullscreen = False
        self.state = {"idle": idle, "typing": typing,
                      "typing_for": now - self.typing_since if self.typing_since is not None else 0.0,
                      "fullscreen": self.fullscreen}
        return self.state


def find_peer():
    """ClawdPet is a WPF window titled "Clawd"; check the class so we never talk to a stranger."""
    handle = u.FindWindowW(None, "Clawd")
    if handle:
        name = c.create_unicode_buffer(128)
        u.GetClassNameW(handle, name, 128)
        if name.value.startswith("HwndWrapper[ClawdPet"):
            return handle
    return None


def link(now):
    """Tell the other pet where we are (5 Hz) and deliver queued events."""
    global peer, peer_checked, peer_told
    if now - peer_checked > 2 or (peer and not u.IsWindow(peer)):
        peer, peer_checked = find_peer(), now
    if not peer:
        pet.outbox.clear()
        return
    if now - peer_told > .2:
        peer_told = now
        x, y, flags = pet.link_state()
        u.PostMessageW(peer, link_message, 1 | flags << 8, (x & 0xffff) | (y & 0xffff) << 16)
    while pet.outbox:
        kind, arg = pet.outbox.pop(0)
        u.PostMessageW(peer, link_message, 2 | kind << 8 | arg << 16, 0)


def persist(force=False):
    global saved_at
    if smoke or not (force or pet.dirty):
        return
    now = time.perf_counter()
    if force or now - saved_at > 2:
        settings.save(config)
        pet.dirty = False
        saved_at = now


pet = Pet(atlas, DPI, config, work_area(), time.perf_counter(), fast=smoke)
senses = Senses()
watcher = None if smoke else CodexWatcher()
watch_next = 0.0
saved_at = 0.0
peer, peer_checked, peer_told = None, -10.0, 0.0
first = True
shown = {"status": "", "summary": "", "tip": "", "pos": None}


def sense(now):
    """Agent + computer sensing: watcher every 0.4 s, input every tick."""
    global watch_next
    if smoke:
        return
    pet.senses = senses.update(now) if config["senses"] else None
    if now >= watch_next:
        watch_next = now + .4
        if config["agent"]:
            try:
                events = watcher.poll()
                info = {"online": watcher.online, "phase": watcher.phase, "cat": watcher.cat, "tool": watcher.tool,
                        "active": watcher.active, "steps": watcher.steps, "turn_secs": watcher.turn_secs}
            except Exception:                        # never let a bad rollout line take the pet down
                events, info = [], None
            pet.agent_feed(events, info, now)
        else:
            if watcher.online:
                watcher.online = False
                watcher.sessions.clear()
            pet.agent_feed([], None, now)


def tick():
    global first
    now = time.perf_counter()
    sense(now)
    pet.update(now, work_area(), cursor(), None if smoke else user_idle(), datetime.now())
    if pet.canvas_size != surface:
        allocate(pet.canvas_size)
        pet.last_key = None
    image = pet.render(now)
    position = pet.window_pos()
    if image is not None:
        data = image.tobytes("raw", "BGRa")
        c.memmove(bits, data, len(data))
        point, size = w.POINT(*position), w.SIZE(*surface)
        ok = u.UpdateLayeredWindow(hwnd, screen, c.byref(point), c.byref(size), memory,
                                   c.byref(origin), 0, blend, 2)
        if first and not ok:
            raise RuntimeError("Could not present layered window")
        first = False
    elif position != shown["pos"]:
        u.SetWindowPos(hwnd, None, position[0], position[1], 0, 0, 0x15)
    shown["pos"] = position
    label, detail = pet.status(now), pet.summary()
    if label != shown["status"]:
        shown["status"] = label
        u.SetWindowTextW(status, label)
        tip = f"Codex 桌宠 · {label}"
        if tip != shown["tip"] and (pet.actions.name != "work" or label.endswith("00")):
            shown["tip"] = tip
            tray.szTip = tip[:127]
            shell.Shell_NotifyIconW(1, c.byref(tray))
    if detail != shown["summary"]:
        shown["summary"] = detail
        u.SetWindowTextW(summary, detail)
    if not smoke:
        link(now)
    while pet.notifications:
        balloon(*pet.notifications.pop(0))
    persist()


try:
    sync_panel()
    tick()
    u.ShowWindow(hwnd, 4)
    apply_topmost()
    u.SetTimer(hwnd, 1, 15, None)
    if smoke:
        initial_x = pet.x
        u.SetTimer(hwnd, 2, 1200, None)
    message = w.MSG()
    while u.GetMessageW(c.byref(message), None, 0, 0) > 0:
        u.TranslateMessage(c.byref(message))
        u.DispatchMessageW(c.byref(message))
finally:
    persist(force=True)
    shell.Shell_NotifyIconW(2, c.byref(tray))
    if bitmap:
        g.SelectObject(memory, previous)
        g.DeleteObject(bitmap)
    g.DeleteDC(memory)
    u.ReleaseDC(None, screen)
