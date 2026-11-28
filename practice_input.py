import ctypes
from ctypes import wintypes


VK_ALT = 0x12
VK_LEFT_ALT = 0xA4
VK_F = 0x46


class MouseInput(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class KeyboardInput(ctypes.Structure):
    _fields_ = [("key", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class InputData(ctypes.Union):
    _fields_ = [("mouse", MouseInput), ("keyboard", KeyboardInput)]


class Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("data", InputData)]


class CursorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("cursor", wintypes.HANDLE), ("position", wintypes.POINT)]


def keyboard_event(key, release=False):
    return Input(1, InputData(keyboard=KeyboardInput(key=key, flags=0x0002 if release else 0)))


class PracticeWindowInput:
    def __init__(self, canvas, user32, width, height):
        self.canvas = canvas
        self.user32 = user32
        self.width = width
        self.height = height
        self.pressed_keys = set()
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetAncestor.restype = wintypes.HWND
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.WindowFromPoint.argtypes = [wintypes.POINT]
        user32.WindowFromPoint.restype = wintypes.HWND
        user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
        user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        user32.GetCursorInfo.argtypes = [ctypes.POINTER(CursorInfo)]
        user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
        user32.GetAsyncKeyState.restype = wintypes.SHORT
        user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(Input), ctypes.c_int]
        user32.SendInput.restype = wintypes.UINT
        self.window = user32.GetAncestor(canvas.winfo_id(), 2)
        if not self.window:
            raise RuntimeError("无法识别练习窗口。")

    def has_focus(self):
        return self.user32.GetForegroundWindow() == self.window

    def capture_region(self):
        return {"left": self.canvas.winfo_rootx(), "top": self.canvas.winfo_rooty(),
                "width": self.width, "height": self.height}

    def owns_point(self, x, y):
        hit = self.user32.WindowFromPoint(wintypes.POINT(x, y))
        return bool(hit) and self.user32.GetAncestor(hit, 2) == self.window

    def cursor_visible(self):
        info = CursorInfo(size=ctypes.sizeof(CursorInfo))
        if not self.has_focus() or not self.user32.GetCursorInfo(ctypes.byref(info)):
            return None
        if info.flags & 0x2 or not self.owns_point(info.position.x, info.position.y):
            return None
        return bool(info.flags & 0x1 and info.cursor)

    def key_down(self, key):
        return bool(self.user32.GetAsyncKeyState(key) & 0x8000)

    def hold_alt(self):
        if not self.has_focus() or self.key_down(VK_ALT):
            return False
        if self.send(keyboard_event(VK_LEFT_ALT)) != 1:
            return False
        self.pressed_keys.add(VK_LEFT_ALT)
        return True

    def tap_f(self):
        if not self.has_focus() or self.key_down(VK_ALT) or self.key_down(VK_F):
            return False
        sent = self.send(keyboard_event(VK_F), keyboard_event(VK_F, release=True))
        if sent == 1:
            self.pressed_keys.add(VK_F)
            self.release_keys()
        return sent == 2

    def release_keys(self):
        for key in tuple(self.pressed_keys):
            if self.send(keyboard_event(key, release=True)) == 1:
                self.pressed_keys.remove(key)
        return not self.pressed_keys

    def click(self, position, region):
        x, y = position
        if not (0 <= x < self.width and 0 <= y < self.height):
            return False
        if region != self.capture_region():
            return False
        screen_x, screen_y = region["left"] + x, region["top"] + y
        if not self.has_focus() or not self.owns_point(screen_x, screen_y):
            return False
        if not self.user32.SetCursorPos(screen_x, screen_y):
            return False
        actual = wintypes.POINT()
        if not self.user32.GetCursorPos(ctypes.byref(actual)):
            return False
        if (actual.x, actual.y) != (screen_x, screen_y):
            return False
        if not self.has_focus() or not self.owns_point(screen_x, screen_y):
            return False
        sent = self.send(Input(0, InputData(mouse=MouseInput(flags=0x0002))),
                         Input(0, InputData(mouse=MouseInput(flags=0x0004))))
        if sent == 1:
            self.send(Input(0, InputData(mouse=MouseInput(flags=0x0004))))
        return sent == 2

    def send(self, *events):
        return self.user32.SendInput(len(events), (Input * len(events))(*events), ctypes.sizeof(Input))
