import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable, Protocol

from keyboard_practice import keep_alt_out_of_window_menu
from observer import box_center
from practice_input import VK_ALT, VK_F, VK_LEFT_ALT


class InputBackend(Protocol):
    def has_focus(self) -> bool: ...
    def capture_region(self) -> dict[str, int]: ...
    def cursor_visible(self) -> bool | None: ...
    def key_down(self, key: int) -> bool: ...
    def hold_alt(self) -> bool: ...
    def tap_f(self) -> bool: ...
    def release_keys(self) -> bool: ...
    def click(self, position: tuple[int, int], region: dict[str, int]) -> bool: ...


def configure_gui_process(user32, disable_ime=True):
    user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    if disable_ime:
        imm32 = ctypes.WinDLL("imm32")
        imm32.ImmDisableIME.argtypes = [wintypes.DWORD]
        imm32.ImmDisableIME.restype = wintypes.BOOL
        thread = ctypes.WinDLL("kernel32").GetCurrentThreadId()
        if not imm32.ImmDisableIME(thread):
            raise RuntimeError("无法初始化本地练习窗口的键盘输入模式。")


def install_alt_menu_guard(hwnd):
    return keep_alt_out_of_window_menu(hwnd)


@dataclass(frozen=True)
class ActionResult:
    status: str  # "running" | "sent" | "failed"
    reason: str | None = None
    cursor_mode: str | None = None  # "direct" | "alt_reveal" | "tap_f"
    sent_position: tuple[int, int] | None = None
    used_alt: bool = False
    keys_released: bool = True


class SimulatedInputBackend:
    """In-memory InputBackend for headless real-VLM benchmarks and virtual-clock tests."""

    def __init__(self, simulator, clock: Callable[[], float]):
        self.simulator = simulator
        self.clock = clock
        self.focused = True
        self.pressed_keys: set[int] = set()
        self.events: list[tuple[str, float, bool]] = []
        self.cursor_override: bool | None = None
        self.force_unknown_cursor = False
        self.last_click: tuple[int, int] | None = None
        self.last_click_result: tuple[bool, str | None] = (False, None)
        self.last_f_result: tuple[bool, str | None] = (False, None)

    def has_focus(self) -> bool:
        return self.focused

    def capture_region(self) -> dict[str, int]:
        return {"left": 0, "top": 0, "width": self.simulator.width, "height": self.simulator.height}

    def cursor_visible(self) -> bool | None:
        if not self.focused or self.force_unknown_cursor:
            return None
        if self.cursor_override is not None:
            return self.cursor_override
        return self.simulator.is_cursor_visible(self.clock(), VK_LEFT_ALT in self.pressed_keys)

    def key_down(self, key: int) -> bool:
        if key == VK_ALT:
            return VK_LEFT_ALT in self.pressed_keys or VK_ALT in self.pressed_keys
        return key in self.pressed_keys

    def hold_alt(self) -> bool:
        if not self.focused or self.key_down(VK_ALT):
            return False
        self.pressed_keys.add(VK_LEFT_ALT)
        self.events.append(("alt-down", self.clock(), True))
        self.simulator.on_alt_press()
        return True

    def tap_f(self) -> bool:
        if not self.focused or self.key_down(VK_ALT) or self.key_down(VK_F):
            return False
        self.events.append(("f", self.clock(), False))
        self.last_f_result = self.simulator.handle_f()
        return True

    def release_keys(self) -> bool:
        if VK_LEFT_ALT in self.pressed_keys:
            self.pressed_keys.remove(VK_LEFT_ALT)
            self.events.append(("alt-up", self.clock(), False))
            self.simulator.on_alt_release()
        self.pressed_keys.clear()
        return True

    def click(self, position: tuple[int, int], region: dict[str, int]) -> bool:
        x, y = position
        if not self.focused or region != self.capture_region():
            return False
        if not (0 <= x < self.simulator.width and 0 <= y < self.simulator.height):
            return False
        alt_held = self.key_down(VK_LEFT_ALT)
        self.events.append(("click", self.clock(), alt_held))
        self.last_click = (x, y)
        self.last_click_result = self.simulator.handle_click(x, y, alt_held=alt_held)
        return True


class ActionExecutor:
    """Cooperative non-blocking step-driven executor supporting direct click, Alt reveal, and F tap."""

    def __init__(self, backend: InputBackend, cursor_wait=3.0, alt_wait=1.0, sample_interval=0.06):
        self.backend = backend
        self.cursor_wait = cursor_wait
        self.alt_wait = alt_wait
        self.sample_interval = sample_interval
        self.phase = "idle"
        self.decision = None
        self.region = None
        self.target_pos = None
        self.deadline = 0.0
        self.next_sample = 0.0
        self.hidden_only = True
        self.visible_samples = 0

    @property
    def active(self) -> bool:
        return self.phase != "idle"

    def start(self, decision, region: dict[str, int], now: float) -> ActionResult:
        if not self.backend.has_focus():
            released = self.abort()
            return ActionResult("failed", "失去焦点，已停止", keys_released=released)
        if decision.kind == "tap_f":
            if self.backend.key_down(VK_ALT) or self.backend.key_down(VK_F):
                released = self.abort()
                return ActionResult("failed", "光标或按键状态未确认", keys_released=released)
            if not self.backend.release_keys() or not self.backend.tap_f():
                released = self.abort()
                return ActionResult("failed", "F 交互输入未发送", keys_released=released)
            released = self.backend.release_keys()
            self.phase = "idle"
            return ActionResult("sent", cursor_mode="tap_f", used_alt=False, keys_released=released)
        if decision.kind != "click" or not decision.target_box:
            released = self.abort()
            return ActionResult("failed", "按钮未确认或已达到动作上限", keys_released=released)
        if self.backend.key_down(VK_ALT):
            released = self.abort()
            return ActionResult("failed", "光标或按键状态未确认", keys_released=released)
        self.decision = decision
        self.region = region
        self.target_pos = box_center(decision.target_box)
        self.phase = "observe_cursor"
        self.deadline = now + self.cursor_wait
        self.next_sample = now
        self.hidden_only = True
        self.visible_samples = 0
        return self.poll(now)

    def poll(self, now: float) -> ActionResult:
        if self.phase == "idle":
            return ActionResult("failed", "执行器未启动", keys_released=self.backend.release_keys())
        if not self.backend.has_focus():
            released = self.abort()
            return ActionResult("failed", "失去焦点，已停止", keys_released=released)
        if self.phase == "hold_alt" and now >= self.deadline:
            released = self.abort()
            return ActionResult("failed", "Alt 按住后光标仍未确认", keys_released=released)
        if now < self.next_sample:
            return ActionResult("running")
        self.next_sample = now + self.sample_interval
        visible = self.backend.cursor_visible()
        self.hidden_only &= visible is False
        self.visible_samples = self.visible_samples + 1 if visible is True else 0

        if self.visible_samples >= 2:
            used_alt = self.phase == "hold_alt"
            if self.backend.key_down(VK_ALT) != used_alt:
                released = self.abort()
                return ActionResult("failed", "光标或按键状态未确认", keys_released=released)
            position = self.target_pos
            region = self.region
            self.phase = "idle"
            if not self.backend.click(position, region):
                released = self.abort()
                return ActionResult("failed", "点击被窗口保护拦截", keys_released=released)
            return ActionResult("sent", cursor_mode="alt_reveal" if used_alt else "direct",
                                sent_position=position, used_alt=used_alt, keys_released=not used_alt)

        if self.phase == "observe_cursor" and now >= self.deadline:
            if not self.hidden_only or not self.decision.allow_alt_reveal:
                released = self.abort()
                return ActionResult("failed", "光标或按键状态未确认", keys_released=released)
            if not self.backend.hold_alt():
                released = self.abort()
                return ActionResult("failed", "左 Alt 未发送", keys_released=released)
            self.phase = "hold_alt"
            self.deadline = now + self.alt_wait
            self.visible_samples = 0
            self.next_sample = now + self.sample_interval
            return ActionResult("running")

        return ActionResult("running")

    def release_keys(self) -> bool:
        return self.backend.release_keys()

    def abort(self) -> bool:
        self.phase = "idle"
        self.decision = None
        self.region = None
        self.target_pos = None
        return self.backend.release_keys()
