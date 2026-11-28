import argparse
import ctypes
import json
import math
import random
import statistics
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

import numpy as np
import torch
from mss import MSS, ScreenShotError

from locator import BACKGROUND, CHECKPOINT, COLORS, HEIGHT, RADII, WIDTH, ScreenshotLocator
from practice_input import PracticeWindowInput


@dataclass(frozen=True)
class Ball:
    x: int
    y: int
    radius: int
    color: tuple[int, int, int]


def practice_balls(seed):
    rng = random.Random(seed)
    balls = []
    for index in range(100):
        radius = rng.choice(RADII)
        margin = radius + 2
        if index < 9:
            x = (margin, WIDTH // 2, WIDTH - margin - 1)[index % 3]
            y = (margin, HEIGHT // 2, HEIGHT - margin - 1)[index // 3]
        else:
            x = rng.randrange(margin, WIDTH - margin)
            y = rng.randrange(margin, HEIGHT - margin)
        balls.append(Ball(x, y, radius, rng.choice(COLORS)))
    rng.shuffle(balls)
    return balls


def rgb(color):
    return "#%02x%02x%02x" % color


class PracticeWindow:
    def __init__(self, root, locator, capture, user32, seed, benchmark, report_path):
        self.root = root
        self.locator = locator
        self.capture = capture
        self.balls = practice_balls(seed)
        self.seed = seed
        self.benchmark = benchmark
        self.report_path = report_path
        self.running = False
        self.sent = False
        self.ball = None
        self.results = []
        self.report = None
        root.title("鼠标练习 · RTX 4060")
        root.resizable(False, False)
        root.configure(bg="#13171e")
        header = tk.Frame(root, bg="#13171e", padx=16, pady=12)
        header.pack(fill="x")
        self.score = tk.Label(header, bg="#13171e", fg="#edf3fa", font=("Microsoft YaHei UI", 11))
        self.score.pack(side="left")
        tk.Button(header, text="暂停", command=self.pause, padx=12).pack(side="right", padx=(8, 0))
        tk.Button(header, text="开始 / 继续", command=self.start, padx=12).pack(side="right")
        self.canvas = tk.Canvas(root, width=WIDTH, height=HEIGHT, bg=rgb(BACKGROUND), highlightthickness=0)
        self.canvas.pack(padx=16)
        self.canvas.bind("<Button-1>", self.on_click)
        self.canvas.create_text(WIDTH // 2, HEIGHT // 2, text="点击「开始 / 继续」开始练习",
                                fill="#aab7c8", font=("Microsoft YaHei UI", 14), tags="start-hint")
        self.status = tk.Label(root, bg="#13171e", fg="#aab7c8", padx=16, pady=12,
                               font=("Microsoft YaHei UI", 10))
        self.status.pack(anchor="w")
        self.status.configure(text="点击开始，或按 Esc 暂停练习。")
        self.update_score()
        root.bind("<Escape>", lambda _: self.pause())
        root.attributes("-topmost", True)
        root.update_idletasks()
        root.lift()
        root.after(2500, lambda: root.attributes("-topmost", False))
        self.mouse = PracticeWindowInput(self.canvas, user32, WIDTH, HEIGHT)
        root.after(12, self.tick)

    def start(self):
        if self.running or not self.mouse.has_focus():
            return
        if len(self.results) == len(self.balls):
            self.results.clear()
            self.update_score()
        self.canvas.delete("start-hint")
        self.running = True
        self.ready_at = perf_counter() + 0.25
        self.status.configure(text="练习中 · " + self.locator.gpu)

    def pause(self, reason="已暂停"):
        if not self.running:
            return
        if self.ball is not None and self.sent:
            self.results.append(("interrupted", None))
            self.update_score()
        self.running = False
        self.sent = False
        self.ball = None
        self.canvas.delete("ball")
        self.status.configure(text=reason + "。点击开始继续。")
        if self.benchmark:
            self.finish(reason)

    def show_ball(self, now):
        self.ball = self.balls[len(self.results)]
        self.sent = False
        self.shown_at = now
        self.ready_at = now + 0.065
        self.deadline = now + 2.0
        ball = self.ball
        self.canvas.create_oval(ball.x - ball.radius, ball.y - ball.radius, ball.x + ball.radius,
                               ball.y + ball.radius, fill=rgb(ball.color), outline="", tags="ball")

    def tick(self):
        if self.running:
            try:
                self.advance(perf_counter())
            except (ScreenShotError, RuntimeError) as error:
                self.pause(f"截图或 CUDA 推理失败：{error}")
        self.root.after(12, self.tick)

    def advance(self, now):
        if not self.mouse.has_focus():
            self.pause("窗口失去焦点，已暂停")
            return
        if self.ball is None:
            if now >= self.ready_at:
                self.show_ball(now)
            return
        if now >= self.deadline:
            self.record("timeout")
            return
        if self.sent or now < self.ready_at:
            return
        region = self.mouse.capture_region()
        screenshot = np.array(self.capture.grab(region))
        position = self.locator.center(torch.from_numpy(screenshot))
        if position is None:
            self.pause("未能确认唯一球心，已暂停")
            return
        if not self.mouse.click(position, region):
            self.pause("窗口位置或鼠标状态已变化，已暂停")
            return
        self.sent = True

    def on_click(self, event):
        if not self.running or self.ball is None or not self.sent:
            return
        distance = math.hypot(event.x - self.ball.x, event.y - self.ball.y)
        now = perf_counter()
        if now >= self.deadline:
            self.record("timeout")
        else:
            self.record("hit" if distance <= self.ball.radius else "miss", now - self.shown_at)

    def record(self, outcome, elapsed=None):
        self.results.append((outcome, elapsed))
        self.canvas.delete("ball")
        self.ball = None
        self.sent = False
        self.ready_at = perf_counter() + 0.027
        self.update_score()
        if len(self.results) == len(self.balls):
            self.finish("完成")

    def update_score(self):
        hits = sum(outcome == "hit" for outcome, _ in self.results)
        self.score.configure(text=f"命中 {hits} / {len(self.balls)}     已完成 {len(self.results)}")

    def finish(self, reason):
        self.running = False
        self.status.configure(text=reason)
        clicked = [elapsed for _, elapsed in self.results if elapsed is not None]
        outcomes = [outcome for outcome, _ in self.results]
        self.report = {
            "gpu": self.locator.gpu,
            "locator": "gpu-color-baseline" if self.locator.baseline else "cuda-model",
            "seed": self.seed,
            "targets": len(self.balls),
            "attempted": len(outcomes),
            "hits": outcomes.count("hit"),
            "misses": outcomes.count("miss"),
            "timeouts": outcomes.count("timeout"),
            "interruptions": outcomes.count("interrupted"),
            "median_click_ms": round(statistics.median(clicked) * 1000, 1) if clicked else None,
            "passed": reason == "完成" and outcomes.count("hit") >= 90,
            "status": "complete" if reason == "完成" else reason,
        }
        self.report_path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.report, indent=2)
        self.report_path.write_text(payload + "\n", encoding="utf-8")
        print(payload, flush=True)
        if self.benchmark:
            self.root.after(100, self.root.destroy)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--keyboard", action="store_true", help="打开本地 Alt / F 键鼠练习窗口")
    parser.add_argument("--benchmark", action="store_true")
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--seed", type=int, default=260125)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    if args.keyboard:
        from keyboard_practice import create_keyboard_window

        practice = create_keyboard_window(user32)
        try:
            practice.root.mainloop()
        finally:
            practice.cleanup()
        return 0

    report_path = args.report or CHECKPOINT.parent / ("baseline.json" if args.baseline else "practice.json")
    locator = ScreenshotLocator(baseline=args.baseline)
    root = tk.Tk()
    with MSS() as capture:
        window = PracticeWindow(root, locator, capture, user32, args.seed, args.benchmark, report_path)
        if args.benchmark:
            deadline = perf_counter() + 45
            window.status.configure(text="等待练习窗口进入前台，随后自动开始验收。")

            def start_benchmark():
                if window.mouse.has_focus():
                    window.start()
                elif perf_counter() >= deadline:
                    window.finish("练习窗口未获得焦点")
                else:
                    root.after(75, start_benchmark)

            root.update()
            root.focus_force()
            root.after(75, start_benchmark)
        root.mainloop()
    return int(args.benchmark and not (window.report and window.report["passed"]))


if __name__ == "__main__":
    raise SystemExit(main())
