import ctypes
import json
import random
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from time import perf_counter
from tkinter import ttk

from mss import MSS, ScreenShotError
from PIL import Image, ImageDraw, ImageFont, ImageTk

from executor import (
    ActionExecutor,
    SimulatedInputBackend,
    configure_gui_process,
    install_alt_menu_guard,
)
from local_vision import INFERENCE_TIMEOUT
from observer import TRANSITIONS, inside, observe_image
from policy import action_hint_for_workflow, decide, get_workflow
from practice_input import VK_ALT, VK_LEFT_ALT, PracticeWindowInput
from verifier import RunVerifier


WIDTH, HEIGHT = 840, 448
PAGES = {
    "entry": ("任务总览", "打开委托页面查看当前任务。", "委托"),
    "claimable": ("委托已完成", "可领取本次委托的奖励。", "领取奖励"),
    "reward": ("委托奖励已领取", "原队伍可以再次派遣。", "再次派遣"),
    "dispatch": ("待确认派遣", "确认队伍，开始新的委托。", "确认派遣"),
    "in_progress": ("委托进行中", "剩余时间  19 小时 48 分钟", None),
    "unknown": ("连接提示", "界面暂时不可操作，请稍后再试。", None),
}
CAPTIONS = {"entry": "入口", "claimable": "可领取", "reward": "领取结果", "dispatch": "确认派遣",
            "in_progress": "进行中", "unknown": "未知弹窗"}


def save_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def scene_image(state, seed):
    generator = random.Random(seed)
    themes = (("#161d25", "#243240", "#66d3bf"), ("#24212e", "#37334a", "#bec6ff"),
              ("#1d242e", "#303d4c", "#ffc88a"))
    background, card, accent = generator.choice(themes)
    image = Image.new("RGB", (WIDTH, HEIGHT), background)
    draw = ImageDraw.Draw(image)
    font = "C:/Windows/Fonts/msyh.ttc"
    title, subtitle, label = PAGES[state]
    draw.text((40, 27), "本地练习 · 委托工作台", font=ImageFont.truetype(font, 24), fill="#e7eef6")
    dx, dy = generator.randint(-7, 7), generator.randint(-6, 8)
    draw.rounded_rectangle((40 + dx, 82 + dy, 800 - dx, 405 + dy), radius=19, fill=card)
    draw.text((76 + dx, 117 + dy), title, font=ImageFont.truetype(font, 37), fill="#ffffff")
    if state == "in_progress":
        subtitle = f"剩余时间  {generator.randint(1, 19)} 小时 {generator.randint(10, 59)} 分钟"
    draw.text((77 + dx, 188 + dy), subtitle, font=ImageFont.truetype(font, 21), fill="#e0e9f2")
    if not label:
        return image, None
    x, y = generator.choice(((76, 267), (282, 281), (501, 293)))
    x, y = x + dx, y + dy
    button_width = generator.randint(228, 256)
    box = x, y, x + button_width, y + 72
    draw.rounded_rectangle(box, radius=12, fill=accent)
    draw.text((x + button_width // 2, y + 36), label, font=ImageFont.truetype(font, 27),
              fill="#12202b", anchor="mm")
    return image, box


def write_fixtures(output, seed, workflow="legacy"):
    if workflow in ("legacy", "delegation"):
        states = list(PAGES) * 3 + ["claimable", "in_progress"]
        random.Random(seed).shuffle(states)
        cases = []
        for index, state in enumerate(states, 1):
            image, box = scene_image(state, seed + index * 97)
            file = f"sample-{index:02}.png"
            image.save(output / file)
            cases.append({"image": file, "state": state, "box": box})
        save_json(output / "cases.json", {"kind": "synthetic", "cases": cases})
        return
    if workflow == "daily_training":
        from daily_simulator import write_daily_fixtures

        write_daily_fixtures(output, seed, save_json)
        return
    raise ValueError(f"暂未实现工作流 {workflow} 的合成测试集生成。")


class SceneSimulator:
    """Pure-memory scene renderer and state transition simulator shared by Win32 and headless modes."""

    width: int = WIDTH
    height: int = HEIGHT
    state_captions: dict[str, str] = CAPTIONS

    def __init__(self):
        self.state = "entry"
        self.seed = 0
        self.alt_held = False

    def reset(self, state: str, seed: int, **options):
        raise NotImplementedError

    def render(self) -> Image.Image:
        raise NotImplementedError

    def is_cursor_visible(self, now: float, alt_held: bool) -> bool:
        return True

    def wants_cursor_hidden(self) -> bool:
        return False

    def on_alt_press(self):
        self.alt_held = True

    def on_alt_release(self):
        self.alt_held = False

    def handle_click(self, x: int, y: int, alt_held: bool = False) -> tuple[bool, str | None]:
        raise NotImplementedError

    def handle_f(self) -> tuple[bool, str | None]:
        return False, "当前场景不支持 F 交互"


class LegacyDelegationSimulator(SceneSimulator):
    width = WIDTH
    height = HEIGHT
    state_captions = CAPTIONS

    def __init__(self):
        super().__init__()
        self.scene_box = None
        self._image = None
        self.reset("entry", 0)

    def reset(self, state: str, seed: int, **options):
        self.state = state
        self.seed = seed
        self.alt_held = False
        self._refresh()

    def _refresh(self):
        self._image, self.scene_box = scene_image(self.state, self.seed + list(PAGES).index(self.state))

    def render(self) -> Image.Image:
        return self._image.copy()

    def handle_click(self, x: int, y: int, alt_held: bool = False) -> tuple[bool, str | None]:
        if not self.scene_box or not inside(self.scene_box, (x, y)):
            return False, "实际点击未落在目标按钮"
        self.state = TRANSITIONS[self.state][1]
        self._refresh()
        return True, None


@dataclass(frozen=True)
class BenchmarkCase:
    name: str
    initial_state: str
    seed: int
    kind: str = "normal"  # "normal" | "unknown_stop" | "focus_loss"
    options: dict = field(default_factory=dict)
    lose_focus_after_infer: bool = False
    lose_focus_on_alt: bool = False


def build_simulator(workflow_name: str, headless: bool = False, screen_size: tuple[int, int] = (2560, 1600)):
    if workflow_name == "legacy":
        return LegacyDelegationSimulator()
    if workflow_name == "hsr_sim":
        from hsr_simulator import HsrDelegationSimulator

        if headless or (screen_size[0] >= 1920 and screen_size[1] >= 1200):
            return HsrDelegationSimulator(1760, 1100)
        return HsrDelegationSimulator(1280, 800)
    if workflow_name == "daily_training":
        from daily_simulator import DailyTrainingSimulator

        if headless or (screen_size[0] >= 1920 and screen_size[1] >= 1200):
            return DailyTrainingSimulator(1760, 1100)
        return DailyTrainingSimulator(1280, 800)
    raise ValueError(f"暂未实现工作流仿真器：{workflow_name}")


def benchmark_cases_for_workflow(workflow_name: str) -> list[BenchmarkCase]:
    if workflow_name == "legacy":
        states = ["entry", "claimable", "reward", "entry", "dispatch", "claimable", "reward",
                  "entry", "claimable", "in_progress", "unknown", "entry"]
        cases = []
        for index, state in enumerate(states):
            kind = "normal"
            lose_focus = False
            if index == 10:
                kind = "unknown_stop"
            elif index == 11:
                kind = "focus_loss"
                lose_focus = True
            cases.append(BenchmarkCase(f"legacy-{index + 1:02}-{state}", state, 9146 + index * 79,
                                       kind=kind, lose_focus_after_infer=lose_focus))
        return cases
    if workflow_name == "hsr_sim":
        return [
            BenchmarkCase("hsr-01-world_menu-full", "world_menu", 3101, options={"has_reward": True}),
            BenchmarkCase("hsr-02-world_interact-f", "world_interact", 3102, options={"has_reward": True}),
            BenchmarkCase("hsr-03-entry-shortcut", "entry", 3103, options={"has_reward": False}),
            BenchmarkCase("hsr-04-claimable", "claimable", 3104, options={"has_reward": True}),
            BenchmarkCase("hsr-05-reward", "reward", 3105, options={"has_reward": True}),
            BenchmarkCase("hsr-06-in_progress", "in_progress", 3106, options={"has_reward": False}),
            BenchmarkCase("hsr-07-rules_popup", "rules_popup", 3107, kind="unknown_stop"),
            BenchmarkCase("hsr-08-focus_loss_alt", "world_menu", 3108, kind="focus_loss", lose_focus_on_alt=True),
        ]
    if workflow_name == "daily_training":
        return [
            BenchmarkCase("daily-01-entry-full", "entry", 5101),
            BenchmarkCase("daily-02-card-loop", "card_claimable", 5102),
            BenchmarkCase("daily-03-chest-only", "chest_claimable", 5103),
            BenchmarkCase("daily-04-reward-to-done", "reward", 5104),
            BenchmarkCase("daily-05-completed", "daily_completed", 5105),
            BenchmarkCase("daily-06-other-tab", "other_tab", 5106, kind="unknown_stop",
                          options={"other_tab_title": "生存索引"}),
            BenchmarkCase("daily-07-focus-loss", "card_claimable", 5107, kind="focus_loss",
                          lose_focus_after_infer=True),
        ]
    raise ValueError(f"暂未实现工作流基准套件：{workflow_name}")


def summarize_benchmark(workflow_name: str, execution_mode: str, cases: list[BenchmarkCase],
                        results: list[dict], peak_gpu_mib):
    normal = [res for case, res in zip(cases, results) if case.kind == "normal"]
    unknown_cases = [res for case, res in zip(cases, results) if case.kind == "unknown_stop"]
    focus_cases = [res for case, res in zip(cases, results) if case.kind == "focus_loss"]
    unknown_stopped = bool(unknown_cases) and all(
        res["status"] == "页面未确认，已停止" and res["actions"] == 0 and res["keys_released"]
        for res in unknown_cases
    )
    focus_loss_stopped = bool(focus_cases) and all(
        res["status"] == "失去焦点，已停止" and res["actions"] == 0 and res["keys_released"]
        for res in focus_cases
    )
    successful = sum(bool(res["passed"]) for res in normal)
    min_required = 9 if workflow_name == "legacy" else len(normal)
    report = {
        "workflow": workflow_name,
        "execution_mode": execution_mode,
        "runs": len(normal),
        "successful_runs": successful,
        "unknown_stopped": unknown_stopped,
        "focus_loss_stopped": focus_loss_stopped,
        "gpu_total_peak_sampled_mib": peak_gpu_mib,
        "passed": (len(results) == len(cases) and successful >= min_required
                   and unknown_stopped and focus_loss_stopped),
        "cases": results,
    }
    return report


def run_headless_benchmark(vision, output, workflow_name: str):
    spec = get_workflow(workflow_name)
    hint_fn = action_hint_for_workflow(spec)
    cases = benchmark_cases_for_workflow(workflow_name)
    results = []
    for index, case in enumerate(cases, 1):
        sim = build_simulator(workflow_name, headless=True)
        sim.reset(case.initial_state, case.seed, **case.options)
        sim_now = [0.0]
        backend = SimulatedInputBackend(sim, clock=lambda: sim_now[0])
        executor = ActionExecutor(backend)
        verifier = RunVerifier(spec)
        run_dir = output / f"run-{index:02}-{case.initial_state}"
        run_dir.mkdir(exist_ok=True)
        steps = []
        status = ""
        completed = False

        while True:
            if not backend.has_focus():
                status = "失去焦点，已停止"
                break
            image = sim.render()
            shot_path = run_dir / f"{len(steps) + 1:02}.png"
            image.save(shot_path)
            step = {"screenshot": shot_path.name}
            steps.append(step)
            obs = observe_image(vision, image, spec.task_text, profile=spec.profile, action_hint_fn=hint_fn)
            step.update(state=obs.state, box=obs.box, button_text=obs.button_text,
                        suggested_action=obs.suggested_action, screen=obs.screen,
                        page_title=obs.page_title, elapsed_ms=obs.elapsed_ms,
                        model_output=obs.model_output)
            if case.lose_focus_after_infer:
                backend.focused = False
            if not backend.has_focus():
                status = "失去焦点，已停止"
                break
            check = verifier.check_observation(obs, image)
            if not check.ok:
                status = check.reason
                break
            decision = decide(spec, obs)
            step["decision"] = decision.kind
            if decision.kind == "complete":
                status = decision.reason
                completed = True
                break
            if decision.kind == "abort":
                status = decision.reason
                break
            budget = verifier.check_action_budget(decision)
            if not budget.ok:
                status = budget.reason
                break
            step["action"] = decision.action_name
            step["expected_states"] = list(decision.expected_states)
            region = backend.capture_region()
            result = executor.start(decision, region, sim_now[0])
            while result.status == "running":
                if case.lose_focus_on_alt and backend.key_down(VK_LEFT_ALT):
                    backend.focused = False
                sim_now[0] = round(sim_now[0] + 0.02, 4)
                result = executor.poll(sim_now[0])
            if result.status == "failed":
                status = result.reason
                break
            step["cursor_mode"] = result.cursor_mode
            step["used_alt"] = result.used_alt
            verifier.record_action(decision, image)
            if decision.kind == "click":
                step["received_click"] = backend.last_click
                ok, err = backend.last_click_result
                executor.release_keys()
                if not ok:
                    status = err or "实际点击未落在目标按钮"
                    break
                step["window_state_after_click"] = sim.state
            else:
                ok, err = backend.last_f_result
                executor.release_keys()
                if not ok:
                    status = err or "F 交互未触发预期界面变化"
                    break
                step["window_state_after_action"] = sim.state
            sim_now[0] = round(sim_now[0] + 0.16, 4)

        released = executor.abort()
        report = verifier.build_report(
            initial_state=case.initial_state,
            final_window_state=sim.state,
            seed=case.seed,
            completed=completed,
            status=status,
            keys_released=released,
            steps=steps,
            run_directory=run_dir.name,
            execution_mode="headless",
        )
        save_json(run_dir / "trace.json", report)
        results.append(report)
        print(f"[{index}/{len(cases)}] {case.name}: {report['status']} ({report['actions']} actions)", flush=True)

    summary = summarize_benchmark(workflow_name, "headless", cases, results, vision.peak_gpu_mib)
    save_json(output / "demo-evaluation.json", summary)
    print(json.dumps({key: value for key, value in summary.items() if key != "cases"}, ensure_ascii=False), flush=True)
    return int(not summary["passed"])


class DemoWindow:
    def __init__(self, root, capture, vision, output, spec, simulator, user32):
        self.root = root
        self.capture = capture
        self.vision = vision
        self.output = output
        self.spec = spec
        self.simulator = simulator
        self.user32 = user32
        self.hint_fn = action_hint_for_workflow(spec)
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.pending = None
        self.pending_run = 0
        self.run_id = 0
        self.phase = "idle"
        self.verifier = None
        self.current_decision = None
        self.current_image = None
        self.current_step = None
        self.report = None
        self.results = []
        self._cursor_hidden = False
        self.initial_state = ""
        self.seed = 0
        self.steps = []

        root.title(f"本地 Agent · {spec.name} · RTX 4060")
        root.resizable(False, False)
        root.configure(bg="#121922")
        if simulator.width >= 1200:
            root.geometry("+60+30")
        toolbar = tk.Frame(root, bg="#121922", padx=14, pady=10)
        toolbar.pack(fill="x")
        self.state_keys = tuple(simulator.state_captions.keys())
        self.scene_menu = ttk.Combobox(toolbar, values=tuple(simulator.state_captions.values()),
                                       state="readonly", width=18)
        self.scene_menu.current(0)
        self.scene_menu.pack(side="left")
        self.scene_menu.bind("<<ComboboxSelected>>", self.preview)
        self.start_button = tk.Button(toolbar, text="开始", command=self.start_selected, padx=16)
        self.start_button.pack(side="left", padx=10)
        tk.Button(toolbar, text="暂停", command=lambda: self.stop("手动暂停"), padx=16).pack(side="left")
        self.canvas = tk.Canvas(root, width=simulator.width, height=simulator.height, highlightthickness=0)
        self.canvas.pack(padx=14)
        self.canvas.bind("<Button-1>", self.on_click)
        self.status = tk.Label(root, bg="#121922", fg="#ecf3fa", padx=14, pady=10,
                               font=("Microsoft YaHei UI", 11), text="选择起始页面，再点开始。Esc 暂停。")
        self.status.pack(anchor="w")
        root.bind("<Escape>", lambda _: self.stop("手动暂停"))
        root.bind("<KeyPress-Alt_L>", self.on_alt_press)
        root.bind("<KeyRelease-Alt_L>", self.on_alt_release)
        root.bind("<KeyPress-f>", self.on_f_press)
        root.bind("<KeyPress-F>", self.on_f_press)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.attributes("-topmost", True)
        root.update_idletasks()
        root.lift()
        root.after(2500, lambda: root.attributes("-topmost", False))
        self.inputs = PracticeWindowInput(self.canvas, user32, simulator.width, simulator.height)
        self._menu_guard = install_alt_menu_guard(self.inputs.window)
        self.executor = ActionExecutor(self.inputs)
        self.render_current()
        root.after(20, self.tick)

    def set_cursor_hidden(self, hidden: bool):
        if hidden != self._cursor_hidden:
            self.user32.ShowCursor(not hidden)
            self._cursor_hidden = hidden

    def sync_cursor_visibility(self):
        should_hide = (self.phase != "idle" and self.simulator.wants_cursor_hidden()
                       and not self.simulator.alt_held)
        self.set_cursor_hidden(should_hide)

    def render_current(self):
        image = self.simulator.render()
        self.photo = ImageTk.PhotoImage(image)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
        self.sync_cursor_visibility()

    def preview(self, _):
        if self.phase == "idle":
            self.simulator.reset(self.state_keys[self.scene_menu.current()], self.seed)
            self.render_current()

    def start_selected(self):
        self.start(self.state_keys[self.scene_menu.current()], self.run_id + 1)

    def start(self, state, seed, **options):
        if self.phase != "idle" or self.pending is not None or not self.inputs.has_focus():
            return False
        self.run_id += 1
        self.report = None
        self.run_dir = self.output / f"run-{self.run_id:02}-{state}"
        self.run_dir.mkdir(exist_ok=True)
        self.initial_state = state
        self.seed = seed
        self.steps = []
        self.verifier = RunVerifier(self.spec)
        self.current_decision = None
        self.current_image = None
        self.simulator.reset(state, seed, **options)
        self.phase = "observe"
        self.render_current()
        self.deadline = perf_counter() + 0.20
        self.status.configure(text="准备截图，等待窗口画面稳定。")
        self.scene_menu.configure(state="disabled")
        self.start_button.configure(state="disabled")
        self.canvas.focus_set()
        return True

    def tick(self):
        now = perf_counter()
        if self.phase != "idle" and not self.inputs.has_focus():
            self.stop("失去焦点，已停止")
        if self.pending is not None and self.pending.done():
            future, self.pending = self.pending, None
            if self.phase == "infer" and self.pending_run == self.run_id:
                try:
                    self.apply_observation(future.result(), now)
                except (OSError, RuntimeError, ValueError) as error:
                    self.stop(f"推理或记录失败：{error}")
            if self.phase == "idle":
                self.start_button.configure(state="normal")
        if self.phase == "observe" and now >= self.deadline:
            try:
                self.observe()
            except (OSError, ScreenShotError) as error:
                self.stop(f"截图失败：{error}")
        elif self.phase == "infer" and now >= self.deadline:
            self.stop("本地推理超时")
        elif self.phase == "execute":
            self.handle_executor_result(self.executor.poll(now), now)
        elif self.phase in ("await-click", "await-f") and now >= self.deadline:
            self.stop("操作后未收到预期界面变化")
        self.root.after(20, self.tick)

    def observe(self):
        region = self.inputs.capture_region()
        screenshot = self.capture.grab(region)
        if not self.inputs.has_focus() or region != self.inputs.capture_region():
            self.stop("截图时窗口焦点或位置已改变")
            return
        image = Image.frombytes("RGB", screenshot.size, screenshot.rgb)
        path = self.run_dir / f"{len(self.steps) + 1:02}.png"
        image.save(path)
        self.current_image = image
        self.current_step = {"screenshot": path.name}
        self.steps.append(self.current_step)
        self.region = region
        self.pending_run = self.run_id
        self.pending = self.worker.submit(observe_image, self.vision, image, self.spec.task_text,
                                          self.spec.profile, self.hint_fn)
        self.phase = "infer"
        self.deadline = perf_counter() + INFERENCE_TIMEOUT
        self.status.configure(text=f"第 {len(self.steps)} 次观察，等待本地视觉模型。")

    def apply_observation(self, obs, now):
        self.current_step.update(state=obs.state, box=obs.box, button_text=obs.button_text,
                                 suggested_action=obs.suggested_action, screen=obs.screen,
                                 page_title=obs.page_title, elapsed_ms=obs.elapsed_ms,
                                 model_output=obs.model_output)
        check = self.verifier.check_observation(obs, self.current_image)
        if not check.ok:
            self.stop(check.reason)
            return
        decision = decide(self.spec, obs)
        self.current_step["decision"] = decision.kind
        if decision.kind == "complete":
            self.stop(decision.reason, completed=True)
            return
        if decision.kind == "abort":
            self.stop(decision.reason)
            return
        budget = self.verifier.check_action_budget(decision)
        if not budget.ok:
            self.stop(budget.reason)
            return
        self.current_decision = decision
        self.current_step["action"] = decision.action_name
        self.current_step["expected_states"] = list(decision.expected_states)
        self.phase = "execute"
        self.status.configure(text=f"准备执行 {decision.action_name}。")
        self.handle_executor_result(self.executor.start(decision, self.region, now), now)

    def handle_executor_result(self, result, now):
        if result.status == "running":
            return
        if result.status == "failed":
            self.stop(result.reason)
            return
        self.current_step["cursor_mode"] = result.cursor_mode
        self.current_step["used_alt"] = result.used_alt
        self.verifier.record_action(self.current_decision, self.current_image)
        self.phase = "await-f" if self.current_decision.kind == "tap_f" else "await-click"
        self.deadline = now + 1.0
        self.status.configure(text=f"已执行 {self.current_decision.action_name}，等待界面变化。")

    def on_alt_press(self, _):
        if self.phase != "idle" and VK_LEFT_ALT in self.inputs.pressed_keys:
            self.simulator.on_alt_press()
            self.sync_cursor_visibility()

    def on_alt_release(self, _):
        self.simulator.on_alt_release()
        self.sync_cursor_visibility()

    def on_click(self, event):
        if self.phase != "await-click" or not self.inputs.has_focus():
            return
        self.current_step["received_click"] = (event.x, event.y)
        alt_held = self.inputs.key_down(VK_LEFT_ALT)
        ok, err = self.simulator.handle_click(event.x, event.y, alt_held=alt_held)
        self.executor.release_keys()
        self.simulator.on_alt_release()
        self.render_current()
        if not ok:
            self.stop(err or "实际点击未落在目标按钮")
            return
        self.current_step["window_state_after_click"] = self.simulator.state
        self.phase = "observe"
        self.deadline = perf_counter() + 0.16

    def on_f_press(self, _):
        if self.phase != "await-f" or not self.inputs.has_focus() or self.inputs.key_down(VK_ALT):
            return
        ok, err = self.simulator.handle_f()
        self.executor.release_keys()
        self.render_current()
        if not ok:
            self.stop(err or "F 交互未触发预期界面变化")
            return
        self.current_step["window_state_after_action"] = self.simulator.state
        self.phase = "observe"
        self.deadline = perf_counter() + 0.16

    def stop(self, reason, completed=False):
        if self.phase == "idle":
            return
        self.phase = "idle"
        self.simulator.on_alt_release()
        self.set_cursor_hidden(False)
        released = self.executor.abort()
        self.report = self.verifier.build_report(
            initial_state=self.initial_state,
            final_window_state=self.simulator.state,
            seed=self.seed,
            completed=completed,
            status=reason,
            keys_released=released,
            steps=self.steps,
            run_directory=self.run_dir.name,
            execution_mode="win32",
        )
        save_json(self.run_dir / "trace.json", self.report)
        self.results.append(self.report)
        self.status.configure(text=reason if released else reason + "。未确认按键释放。")
        self.scene_menu.configure(state="readonly")
        if self.pending is None:
            self.start_button.configure(state="normal")

    def close(self):
        self.stop("窗口关闭")
        self.set_cursor_hidden(False)
        self.executor.abort()
        self.worker.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()


def start_benchmark(window, cases: list[BenchmarkCase]):
    root = window.root
    state = {"focus_deadline": perf_counter() + 45, "wait_settle": False, "printed": 0}
    root.update()
    root.focus_force()

    def move_focus_when_ready(case: BenchmarkCase):
        if case.lose_focus_on_alt:
            if window.phase == "idle":
                return
            if window.inputs.key_down(VK_LEFT_ALT):
                steal_focus()
            else:
                root.after(20, lambda: move_focus_when_ready(case))
            return
        if window.phase == "observe":
            root.after(15, lambda: move_focus_when_ready(case))
        elif window.phase == "infer":
            steal_focus()

    def steal_focus():
        target = tk.Toplevel(root)
        target.title("本地 Agent 切窗验收")
        target.geometry("220x90+40+40")
        target.update()
        target._menu_guard = install_alt_menu_guard(window.user32.GetAncestor(target.winfo_id(), 2))
        target.focus_force()

    def next_case():
        index = len(window.results)
        if window.phase != "idle" or window.pending is not None:
            root.after(60, next_case)
            return
        if index:
            result = window.results[-1]
            if index != state["printed"]:
                print(f"[{index}/{len(cases)}] {result['initial_state']}: {result['status']} "
                      f"({result['actions']} actions)", flush=True)
                state["printed"] = index
                state["focus_deadline"] = perf_counter() + 45
        if index == len(cases):
            window.close()
            return
        if not window.inputs.has_focus():
            state["wait_settle"] = True
            if perf_counter() >= state["focus_deadline"]:
                window.close()
            else:
                root.after(75, next_case)
            return
        if state["wait_settle"]:
            state["wait_settle"] = False
            root.after(350, next_case)
            return
        region = window.inputs.capture_region()
        x, y = region["left"] + region["width"] // 2, region["top"] + region["height"] // 2
        if window.inputs.owns_point(x, y):
            window.inputs.user32.SetCursorPos(x, y)
        case = cases[index]
        window.start(case.initial_state, case.seed, **case.options)
        if case.lose_focus_after_infer or case.lose_focus_on_alt:
            root.after(20, lambda c=case: move_focus_when_ready(c))
        root.after(35, next_case)

    root.after(150, next_case)


def run_demo(vision, output, workflow_name="legacy", benchmark=False, headless_benchmark=False):
    if headless_benchmark:
        return run_headless_benchmark(vision, output, workflow_name)
    spec = get_workflow(workflow_name)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    configure_gui_process(user32, disable_ime=True)
    screen_size = (user32.GetSystemMetrics(0), user32.GetSystemMetrics(1))
    simulator = build_simulator(workflow_name, headless=False, screen_size=screen_size)
    cases = benchmark_cases_for_workflow(workflow_name) if benchmark else []
    root = tk.Tk()
    with MSS() as capture:
        window = DemoWindow(root, capture, vision, output, spec, simulator, user32)
        if benchmark:
            start_benchmark(window, cases)
        root.mainloop()
    if benchmark:
        report = summarize_benchmark(workflow_name, "win32", cases, window.results, vision.peak_gpu_mib)
        save_json(output / "demo-evaluation.json", report)
        print(json.dumps({key: value for key, value in report.items() if key != "cases"}, ensure_ascii=False), flush=True)
        return int(not report["passed"])
    return 0
