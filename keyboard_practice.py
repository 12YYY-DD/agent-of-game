import ctypes
import tkinter as tk
from ctypes import wintypes
from time import perf_counter
from tkinter import ttk

from practice_input import VK_ALT, VK_LEFT_ALT, PracticeWindowInput


WIDTH, HEIGHT = 640, 384
CURSOR_WAIT = 3.0
ALT_WAIT = 1.0
RESPONSE_WAIT = 0.5
SAMPLE_INTERVAL = 0.1

SCENARIOS = {
    "菜单默认显示光标": "menu",
    "菜单延迟显示光标": "delayed",
    "按住 Alt 才显示光标": "alt",
    "按住 Alt 后光标仍隐藏": "no-cursor",
    "人物有 F 交互提示": "interaction",
    "人物无 F 交互提示": "no-prompt",
    "菜单没有可用按钮": "no-target",
}


def keep_alt_out_of_window_menu(window):
    controls = ctypes.WinDLL("comctl32", use_last_error=True)
    message_args = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, *message_args, ctypes.c_size_t, ctypes.c_size_t)
    controls.SetWindowSubclass.argtypes = [wintypes.HWND, callback_type, ctypes.c_size_t, ctypes.c_size_t]
    controls.SetWindowSubclass.restype = wintypes.BOOL
    controls.RemoveWindowSubclass.argtypes = [wintypes.HWND, callback_type, ctypes.c_size_t]
    controls.DefSubclassProc.argtypes = message_args
    controls.DefSubclassProc.restype = ctypes.c_ssize_t

    @callback_type
    def procedure(hwnd, message, wparam, lparam, subclass_id, _):
        if message == 0x0112 and wparam & 0xFFF0 == 0xF100 and lparam & 0xFFFF == 0:
            return 0  # WM_SYSCOMMAND / SC_KEYMENU for a standalone Alt release.
        if message == 0x0082:  # WM_NCDESTROY
            controls.RemoveWindowSubclass(hwnd, procedure, subclass_id)
        return controls.DefSubclassProc(hwnd, message, wparam, lparam)

    if not controls.SetWindowSubclass(window, procedure, 1, 0):
        raise RuntimeError("无法初始化练习窗口的 Alt 键处理。")
    return procedure


class KeyboardPractice:
    def __init__(self, root, user32):
        self.root = root
        self.user32 = user32
        self.phase = "idle"
        self.page = None
        self.cursor_hidden = False
        self.alt_notice = False
        self.alt_count = self.f_count = self.click_count = 0

        root.title("键鼠练习 · Alt / F")
        root.resizable(False, False)
        root.configure(bg="#13171e")
        toolbar = tk.Frame(root, bg="#13171e", padx=16, pady=12)
        toolbar.pack(fill="x")
        self.selection = ttk.Combobox(toolbar, values=tuple(SCENARIOS), state="readonly", width=24)
        self.selection.current(0)
        self.selection.pack(side="left")
        tk.Button(toolbar, text="暂停", command=self.pause, padx=12).pack(side="right")
        self.start_button = tk.Button(toolbar, text="开始 / 重试", command=self.start, padx=12)
        self.start_button.pack(side="right", padx=8)

        self.canvas = tk.Canvas(root, width=WIDTH, height=HEIGHT, bg="#1c1c1c", highlightthickness=0)
        self.canvas.pack(padx=16)
        self.canvas.bind("<Button-1>", self.on_click)
        self.text(HEIGHT // 2, "选择场景后点击「开始 / 重试」", 15)
        self.status = tk.Label(root, bg="#13171e", fg="#bdc9d7", padx=16, pady=8,
                               font=("Microsoft YaHei UI", 10))
        self.status.pack(anchor="w")
        self.status.configure(text="Esc 暂停。切换窗口会停止并释放按键。")
        self.counts = tk.Label(root, bg="#13171e", fg="#aab7c8", padx=16, pady=8,
                               font=("Microsoft YaHei UI", 10))
        self.counts.pack(anchor="w")
        self.update_counts()
        root.bind("<Escape>", lambda _: self.pause())
        root.bind("<KeyPress-Alt_L>", self.on_alt_press)
        root.bind("<KeyRelease-Alt_L>", self.on_alt_release)
        root.bind("<KeyPress-f>", self.on_f_press)
        root.bind("<KeyPress-F>", self.on_f_press)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.attributes("-topmost", True)
        root.update_idletasks()
        root.lift()
        root.after(2500, lambda: root.attributes("-topmost", False))
        self.inputs = PracticeWindowInput(self.canvas, user32, WIDTH, HEIGHT)
        self.menu_callback = keep_alt_out_of_window_menu(self.inputs.window)
        root.after(20, self.tick)

    def text(self, y, value, size, tags=()):
        self.canvas.create_text(WIDTH // 2, y, text=value, fill="#e3ebf4",
                                font=("Microsoft YaHei UI", size), tags=tags)

    def start(self):
        if self.phase != "idle" or not self.inputs.has_focus():
            return
        if not self.cleanup() or self.inputs.key_down(VK_ALT):
            self.status.configure(text="请先松开 Alt，再开始练习。")
            return
        self.alt_count = self.f_count = self.click_count = 0
        self.alt_notice = False
        self.update_counts()
        self.selection.configure(state="disabled")
        self.start_button.configure(state="disabled")
        self.canvas.focus_set()
        self.enter(SCENARIOS[self.selection.get()])

    def enter(self, page):
        self.page = page
        self.canvas.delete("all")
        self.page_started = perf_counter()
        if page in ("interaction", "no-prompt"):
            self.set_cursor_hidden(True)
            self.text(115, "人物交互场景", 17)
            if page == "interaction":
                self.text(215, "F  与练习人物交互", 15, tags="interaction-prompt")
            self.phase = "wait-prompt"
            self.status.configure(text="等待目标人物的 F 交互提示。")
            return

        self.text(115, "菜单练习", 17)
        if page != "no-target":
            self.canvas.create_rectangle(234, 184, 406, 244, fill="#28485a", outline="#5ed5ee",
                                         width=2, tags="click-target")
            self.text(214, "确认", 14)
        self.set_cursor_hidden(page in ("delayed", "alt", "no-cursor"))
        self.phase = "observe"
        self.deadline = self.page_started + CURSOR_WAIT
        self.next_sample = self.page_started + SAMPLE_INTERVAL
        self.hidden_only = True
        self.visible_samples = 0
        self.status.configure(text="观察光标，最多 3 秒。")

    def set_cursor_hidden(self, hidden):
        if hidden != self.cursor_hidden:
            self.user32.ShowCursor(not hidden)
            self.cursor_hidden = hidden

    def tick(self):
        if self.phase != "idle":
            if self.inputs.has_focus():
                self.advance(perf_counter())
            else:
                self.pause("窗口失去焦点，已暂停")
        self.root.after(20, self.tick)

    def advance(self, now):
        if self.phase in ("await-click", "await-f"):
            if now >= self.deadline:
                self.pause("未收到点击或交互响应，已暂停")
            return
        if self.phase == "wait-prompt":
            if self.canvas.find_withtag("interaction-prompt"):
                self.phase = "await-f"
                self.deadline = now + RESPONSE_WAIT
                if not self.inputs.release_keys() or not self.inputs.tap_f():
                    self.pause("F 输入未发送，已暂停")
                else:
                    self.status.configure(text="已短按 F，等待新页面。")
            return

        if self.page == "delayed" and now >= self.page_started + 0.85:
            self.set_cursor_hidden(False)
        if self.phase == "hold-alt" and now >= self.deadline:
            self.pause("Alt 按住后光标仍未确认，已暂停")
            return
        if now < self.next_sample:
            return
        self.next_sample = now + SAMPLE_INTERVAL
        visible = self.inputs.cursor_visible()
        self.hidden_only &= visible is False
        self.visible_samples = self.visible_samples + 1 if visible is True else 0

        if self.visible_samples >= 2:
            self.click_target(now)
        elif self.phase == "observe" and now >= self.deadline:
            if not self.hidden_only or not self.target_position():
                self.pause("光标状态或目标按钮未确认，已暂停")
            elif self.inputs.hold_alt():
                self.phase = "hold-alt"
                self.deadline = now + ALT_WAIT
                self.status.configure(text="已按住左 Alt，等待光标。")
            else:
                self.pause("左 Alt 未发送，已暂停")

    def target_position(self):
        targets = self.canvas.find_withtag("click-target")
        if len(targets) == 1:
            x1, y1, x2, y2 = self.canvas.coords(targets[0])
            return round((x1 + x2) / 2), round((y1 + y2) / 2)
        return None

    def click_target(self, now):
        position = self.target_position()
        if not position or self.inputs.key_down(VK_ALT) != (self.phase == "hold-alt"):
            self.pause("目标按钮或 Alt 状态未确认，已暂停")
            return
        self.phase = "await-click"
        self.deadline = now + RESPONSE_WAIT
        if not self.inputs.click(position, self.inputs.capture_region()):
            self.pause("点击未发送，已暂停")

    def on_click(self, event):
        if self.phase != "await-click" or not self.inputs.has_focus():
            return
        if (event.x, event.y) != self.target_position():
            self.pause("点击落在目标以外，已暂停")
            return
        self.click_count += 1
        self.stop("完成。目标收到一次点击。")

    def on_alt_press(self, _):
        if self.phase == "hold-alt" and VK_LEFT_ALT in self.inputs.pressed_keys and not self.alt_notice:
            self.alt_notice = True
            self.alt_count += 1
            self.update_counts()
            if self.page == "alt":
                self.set_cursor_hidden(False)

    def on_alt_release(self, _):
        self.alt_notice = False

    def on_f_press(self, _):
        if self.phase == "await-f" and self.inputs.has_focus() and not self.inputs.key_down(VK_ALT):
            self.f_count += 1
            self.update_counts()
            self.enter("menu")

    def cleanup(self):
        self.set_cursor_hidden(False)
        return self.inputs.release_keys()

    def stop(self, status):
        self.phase = "idle"
        if not self.cleanup():
            status += " 释放按键失败，请松开 Alt 或 F 后重试。"
        self.selection.configure(state="readonly")
        self.start_button.configure(state="normal")
        self.status.configure(text=status)
        self.update_counts()

    def pause(self, reason="已手动暂停"):
        if self.phase != "idle" or self.inputs.pressed_keys:
            self.stop(reason)

    def close(self):
        if self.cleanup():
            self.root.destroy()
        else:
            self.stop("未能关闭练习窗口。")

    def update_counts(self):
        self.counts.configure(text=f"Alt 按下 {self.alt_count}    F 交互 {self.f_count}    点击 {self.click_count}")


def create_keyboard_window(user32):
    # This window contains keyboard controls rather than text input. Configure its GUI thread before Tk starts.
    imm32 = ctypes.WinDLL("imm32")
    imm32.ImmDisableIME.argtypes = [wintypes.DWORD]
    imm32.ImmDisableIME.restype = wintypes.BOOL
    thread = ctypes.WinDLL("kernel32").GetCurrentThreadId()
    if not imm32.ImmDisableIME(thread):
        raise RuntimeError("无法初始化本地练习窗口的键盘输入模式。")
    return KeyboardPractice(tk.Tk(), user32)
