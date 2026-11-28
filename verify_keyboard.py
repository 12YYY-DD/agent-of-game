import ctypes
import json
import tkinter as tk
from pathlib import Path
from time import perf_counter, sleep
from unittest.mock import patch

from keyboard_practice import ALT_WAIT, CURSOR_WAIT, SCENARIOS, create_keyboard_window, keep_alt_out_of_window_menu
from practice_input import VK_ALT, VK_F, VK_LEFT_ALT


def wait(root, predicate, timeout, message):
    end = perf_counter() + timeout
    while perf_counter() < end:
        root.update()
        if predicate():
            return
        sleep(0.012)
    raise AssertionError(message)


def verify(practice):
    root, inputs = practice.root, practice.inputs
    events = []
    practice.canvas.bindtags(("PracticeVerification", *practice.canvas.bindtags()))

    def log_event(name):
        def callback(_):
            events.append((name, perf_counter(), inputs.key_down(VK_LEFT_ALT)))
        return callback

    for sequence, name in (("<KeyPress-Alt_L>", "alt-down"), ("<KeyRelease-Alt_L>", "alt-up"),
                           ("<KeyPress-f>", "f"), ("<Button-1>", "click")):
        root.bind_class("PracticeVerification", sequence, log_event(name))

    def keys_are_up():
        return not inputs.pressed_keys and not inputs.key_down(VK_ALT) and not inputs.key_down(VK_F)

    def begin(index):
        wait(root, inputs.has_focus, 35, "Bring the keyboard practice window to the foreground")
        region = inputs.capture_region()
        x, y = region["left"] + 160, region["top"] + 100
        assert inputs.owns_point(x, y)
        practice.user32.SetCursorPos(x, y)
        root.update()
        events.clear()
        practice.selection.current(index)
        practice.start()
        assert practice.phase != "idle", practice.status.cget("text")
        return practice.page_started

    report = {}
    scenarios = {
        0: ("click",),
        1: ("click",),
        2: ("alt-down", "click", "alt-up"),
        3: ("alt-down", "alt-up"),
        4: ("f", "click"),
        6: (),
    }
    for index, expected in scenarios.items():
        started = begin(index)
        wait(root, lambda: practice.phase == "idle" and keys_are_up(), 6, "Scenario did not stop")
        root.update()
        names = tuple(name for name, _, _ in events)
        assert names == expected, (index, events, practice.status.cget("text"))
        counts = (practice.alt_count, practice.f_count, practice.click_count)
        assert counts == (names.count("alt-down"), names.count("f"), names.count("click")), counts
        if index == 1:
            assert 0.85 <= events[0][1] - started < CURSOR_WAIT, events
        if index in (2, 3):
            assert events[0][1] - started >= CURSOR_WAIT, events
        if index == 2:
            assert events[1][2], events
        if index == 3:
            assert events[-1][1] - events[0][1] >= ALT_WAIT - 0.08, events
        name = tuple(SCENARIOS.values())[index]
        report[name] = {"events": [[kind, round(at - started, 3), alt] for kind, at, alt in events],
                        "keys_released": keys_are_up()}
        print(name, report[name], flush=True)

    begin(5)
    until = perf_counter() + CURSOR_WAIT + 0.3
    wait(root, lambda: perf_counter() >= until, CURSOR_WAIT + 1, "No-prompt scene did not wait")
    assert practice.phase == "wait-prompt" and not events and keys_are_up(), events
    practice.pause()
    report["no-prompt"] = {"waited": True, "keys_released": keys_are_up()}

    with patch.object(inputs, "cursor_visible", return_value=None):
        begin(0)
        wait(root, lambda: practice.phase == "idle", 4, "Unknown cursor did not pause")
    assert not events and keys_are_up(), events
    report["unknown-cursor"] = {"paused": True, "keys_released": keys_are_up()}

    begin(3)
    wait(root, lambda: practice.phase == "hold-alt" and inputs.key_down(VK_LEFT_ALT), 4, "Alt not held")
    practice.pause()
    wait(root, keys_are_up, 1, "Manual pause left a key held")
    assert practice.phase == "idle" and practice.click_count == 0
    report["pause"] = {"clicks": 0, "keys_released": keys_are_up()}

    begin(3)
    wait(root, lambda: practice.phase == "hold-alt" and inputs.key_down(VK_LEFT_ALT), 4, "Alt not held")
    other = tk.Toplevel(root)
    other.title("Keyboard Practice Focus Check")
    other.geometry("200x110+50+50")
    other.update()
    # Both fixtures share a Tk thread, including its pending standalone Alt menu state.
    other.menu_callback = keep_alt_out_of_window_menu(practice.user32.GetAncestor(other.winfo_id(), 2))
    other.focus_force()
    wait(root, lambda: not inputs.has_focus() and practice.phase == "idle" and keys_are_up(), 1.5,
         "Focus loss did not stop input and release keys")
    assert practice.click_count == 0
    report["focus-loss"] = {"clicks": 0, "keys_released": keys_are_up()}
    other.destroy()
    return report


def main():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    practice = create_keyboard_window(user32)
    root = practice.root
    root.update()
    root.focus_force()
    try:
        report = verify(practice)
    finally:
        practice.close()
    path = Path(__file__).resolve().parent / "artifacts" / "keyboard-verification.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"PASS: {len(report)} scenarios ({path})", flush=True)


if __name__ == "__main__":
    main()
