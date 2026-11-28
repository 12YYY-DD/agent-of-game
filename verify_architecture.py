import gui_agent
from PIL import Image, ImageDraw

import observer
from executor import ActionExecutor, SimulatedInputBackend
from policy import (
    DAILY_TRAINING_WORKFLOW,
    HSR_DELEGATION_WORKFLOW,
    HSR_SIM_WORKFLOW,
    LEGACY_WORKFLOW,
    Decision,
    action_hint_for_workflow,
    decide,
)
from practice_input import VK_ALT, VK_LEFT_ALT
from verifier import RunVerifier


class StubSimulator:
    def __init__(self, width=840, height=448, cursor_mode="visible", delay_until=0.85):
        self.width = width
        self.height = height
        self.cursor_mode = cursor_mode
        self.delay_until = delay_until
        self.alt_held = False
        self.clicked = []
        self.f_count = 0

    def is_cursor_visible(self, now: float, alt_held: bool) -> bool:
        if self.cursor_mode == "visible":
            return True
        if self.cursor_mode == "delayed":
            return now >= self.delay_until
        if self.cursor_mode == "alt":
            return alt_held
        if self.cursor_mode == "always_hidden":
            return False
        return False

    def on_alt_press(self):
        self.alt_held = True

    def on_alt_release(self):
        self.alt_held = False

    def handle_click(self, x: int, y: int, alt_held: bool = False):
        self.clicked.append((x, y, alt_held))
        return True, None

    def handle_f(self):
        self.f_count += 1
        return True, None


def verify_exports_and_observer_invariants():
    required = ("STATES", "TRANSITIONS", "REAL_GAME_TRANSITIONS", "Observation",
                "ask_vision", "box_center", "inside", "save_json", "valid_box")
    for symbol in required:
        assert hasattr(gui_agent, symbol), f"Missing backward-compatible export: {symbol}"

    for schema_name in ("ROUTER_SCHEMA", "DELEGATION_SCHEMA", "LOCATION_SCHEMA", "WORLD_ENTRY_SCHEMA",
                        "DAILY_CARD_SCHEMA", "DAILY_BAR_SCHEMA", "VERIFY_BUTTON_SCHEMA", "VERIFY_CHEST_SCHEMA"):
        schema = getattr(observer, schema_name)
        assert len(schema["properties"]) <= 3, f"{schema_name} has >3 properties"
    card_str_branch = [item for item in observer.DAILY_CARD_SCHEMA["properties"]["button_texts"]["anyOf"]
                       if item.get("type") == "string"][0]
    assert card_str_branch.get("maxLength") == 48

    for size in ((840, 448), (1280, 800), (1760, 1100), (2560, 1600)):
        img = Image.new("RGB", size, "#101820")
        model_img, iw, ih = observer.prepare_model_image(img)
        assert model_img.size == (iw, ih)
        assert iw % 28 == 0 and ih % 28 == 0, (size, iw, ih)
        assert iw * ih >= 1024 * 28 * 28, (size, iw, ih)

    # Verify visual guards distinguish solid gold + red '!' claimable chest from white/orange-check claimed node
    chest_img = Image.new("RGB", (400, 300), "#f2f3f5")
    d = ImageDraw.Draw(chest_img)
    # Claimable: solid gold circle + top-right red '!' badge
    d.ellipse((60, 80, 140, 160), fill="#f5ca56", outline="#e8a825", width=3)
    d.ellipse((126, 72, 152, 98), fill="#e53535")
    assert observer._is_claimable_chest_visual(chest_img, (60, 80, 140, 160)) is True
    # Claimed orange checkmark: hollow white circle + orange ring & checkmark, NO red badge
    d.ellipse((220, 80, 300, 160), fill="#ffffff", outline="#e89a25", width=4)
    d.line([(242, 120), (256, 138), (284, 102)], fill="#e89a25", width=5)
    assert observer._is_claimable_chest_visual(chest_img, (220, 80, 300, 160)) is False

    # Verify yellow claim button fill guard rejects white '前往' and dark '本日活跃度已满'
    btn_img = Image.new("RGB", (400, 200), "#383432")
    bd = ImageDraw.Draw(btn_img)
    bd.rounded_rectangle((20, 60, 140, 110), radius=12, fill="#f5ca56")
    bd.rounded_rectangle((160, 60, 280, 110), radius=12, fill="#eaedf2")
    assert observer._has_yellow_button_fill(btn_img, (20, 60, 140, 110)) is True
    assert observer._has_yellow_button_fill(btn_img, (160, 60, 280, 110)) is False
    assert observer._has_yellow_button_fill(btn_img, (290, 60, 390, 110)) is False


def verify_policy():
    obs_unknown = observer.Observation("unknown", None, None, 10.0, "{}")
    d = decide(LEGACY_WORKFLOW, obs_unknown)
    assert d.kind == "abort" and d.reason == "页面未确认，已停止", d

    obs_done = observer.Observation("in_progress", None, None, 10.0, "{}")
    d = decide(LEGACY_WORKFLOW, obs_done)
    assert d.kind == "complete", d

    obs_daily_done = observer.Observation("daily_completed", None, None, 10.0, "{}")
    assert decide(DAILY_TRAINING_WORKFLOW, obs_daily_done).kind == "complete"

    obs_no_box = observer.Observation("claimable", None, None, 10.0, "{}")
    assert decide(LEGACY_WORKFLOW, obs_no_box).kind == "abort"

    obs_undef = observer.Observation("world_menu", (10, 10, 50, 50), None, 10.0, "{}")
    assert decide(LEGACY_WORKFLOW, obs_undef).kind == "abort"

    d_world = decide(HSR_SIM_WORKFLOW, obs_undef)
    assert d_world.kind == "click" and d_world.allow_alt_reveal is True and d_world.expected_states == ("entry",)

    obs_f = observer.Observation("world_interact", None, None, 10.0, "{}")
    d_f = decide(HSR_SIM_WORKFLOW, obs_f)
    assert d_f.kind == "tap_f" and d_f.action_name == "interact_f" and "claimable" in d_f.expected_states

    # G1 decoupled action_hint check: same "reward" state maps differently per workflow
    assert action_hint_for_workflow(LEGACY_WORKFLOW)("reward", (0, 0, 10, 10)) == "redispatch"
    assert action_hint_for_workflow(HSR_DELEGATION_WORKFLOW)("reward", (0, 0, 10, 10)) == "dismiss_reward"
    assert action_hint_for_workflow(DAILY_TRAINING_WORKFLOW)("reward", (0, 0, 10, 10)) == "dismiss_reward"


def verify_verifier():
    # One-to-many state transition pass & mismatch
    ver = RunVerifier(HSR_DELEGATION_WORKFLOW)
    obs_entry = observer.Observation("entry", (100, 100, 200, 160), "open", 10.0, "{}")
    assert ver.check_observation(obs_entry).ok
    d = decide(HSR_DELEGATION_WORKFLOW, obs_entry)
    ver.record_action(d, Image.new("RGB", (400, 300), "#102030"))
    # Direct shortcut entry -> in_progress is valid in hsr_delegation
    assert ver.check_observation(observer.Observation("in_progress", None, None, 10.0, "{}")).ok

    ver2 = RunVerifier(LEGACY_WORKFLOW)
    ver2.record_action(decide(LEGACY_WORKFLOW, obs_entry))
    mismatch = ver2.check_observation(observer.Observation("in_progress", None, None, 10.0, "{}"))
    assert not mismatch.ok and "页面与预期不符" in mismatch.reason

    # Unknown stop exact message
    unk = ver2.check_observation(observer.Observation("unknown", None, None, 10.0, "{}"))
    assert not unk.ok and unk.reason == "页面未确认，已停止"

    # Max actions budget
    ver3 = RunVerifier(LEGACY_WORKFLOW)
    for _ in range(LEGACY_WORKFLOW.max_actions):
        ver3.record_action(decide(LEGACY_WORKFLOW, obs_entry))
    assert not ver3.check_action_budget(decide(LEGACY_WORKFLOW, obs_entry)).ok

    # Same-box no-progress circuit breaker (daily training multi-card scenario)
    img_same_1 = Image.new("RGB", (400, 300), "#202020")
    ImageDraw.Draw(img_same_1).rectangle((50, 100, 150, 150), fill="#f0c030")
    img_same_2 = img_same_1.copy()
    img_changed = Image.new("RGB", (400, 300), "#202020")
    ImageDraw.Draw(img_changed).rectangle((50, 100, 150, 150), fill="#808080")

    obs_card_1 = observer.Observation("card_claimable", (50, 100, 150, 150), "claim_card", 10.0, "{}")
    d_card = decide(DAILY_TRAINING_WORKFLOW, obs_card_1)

    # Case A: Same box + unchanged pixels + no reward in between -> MUST TRIP
    ver_stall = RunVerifier(DAILY_TRAINING_WORKFLOW)
    ver_stall.record_action(d_card, img_same_1)
    res_trip = ver_stall.check_observation(obs_card_1, img_same_2)
    assert not res_trip.ok and res_trip.reason == "连续点击同一区域但界面无变化", res_trip

    # Case B: Same box + pixels changed (MAD >= 2.0) -> MUST PASS
    ver_change = RunVerifier(DAILY_TRAINING_WORKFLOW)
    ver_change.record_action(d_card, img_same_1)
    assert ver_change.check_observation(obs_card_1, img_changed).ok

    # Case C: Different box (>= 24 px away) + identical screenshot -> MUST PASS
    ver_shift = RunVerifier(DAILY_TRAINING_WORKFLOW)
    ver_shift.record_action(d_card, img_same_1)
    obs_card_2 = observer.Observation("card_claimable", (200, 100, 300, 150), "claim_card", 10.0, "{}")
    assert ver_shift.check_observation(obs_card_2, img_same_2).ok

    # Case D: Same box + identical pixels + passed through "reward" -> MUST PASS
    ver_reward = RunVerifier(DAILY_TRAINING_WORKFLOW)
    ver_reward.record_action(d_card, img_same_1)
    obs_reward = observer.Observation("reward", (120, 240, 280, 280), "dismiss_reward", 10.0, "{}")
    assert ver_reward.check_observation(obs_reward, img_same_1).ok
    assert ver_reward.check_observation(obs_card_1, img_same_2).ok

    # Trace report schema keys
    rep = ver_reward.build_report(
        initial_state="card_claimable", final_window_state="daily_completed", seed=42,
        completed=True, status="ok", keys_released=True, steps=[], run_directory="run-01",
        execution_mode="headless",
    )
    expected_keys = {"workflow", "execution_mode", "initial_state", "final_window_state",
                     "seed", "passed", "status", "actions", "keys_released", "steps", "run_directory"}
    assert expected_keys.issubset(rep.keys()) and rep["passed"] is True


def run_executor_until_done(executor, decision, region, clock, step=0.02, max_time=10.0, hook=None):
    res = executor.start(decision, region, clock[0])
    while res.status == "running" and clock[0] < max_time:
        if hook:
            hook(clock[0])
        clock[0] = round(clock[0] + step, 4)
        res = executor.poll(clock[0])
    return res


def verify_executor_10_scenarios():
    click_no_alt = Decision("click", "open", (100, 100, 200, 160), ("claimable",), False, "test")
    click_alt = Decision("click", "open_phone", (20, 20, 80, 80), ("entry",), True, "test")
    tap_f = Decision("tap_f", "interact_f", None, ("claimable",), False, "test")

    # 1. Default visible cursor
    clock = [0.0]
    sim = StubSimulator(cursor_mode="visible")
    be = SimulatedInputBackend(sim, lambda: clock[0])
    ex = ActionExecutor(be)
    res = run_executor_until_done(ex, click_no_alt, be.capture_region(), clock)
    assert res.status == "sent" and res.cursor_mode == "direct" and not res.used_alt
    assert len(sim.clicked) == 1 and sim.clicked[0] == (150, 130, False) and clock[0] < 0.2

    # 2. Delayed cursor (hidden until 0.85s) -> no Alt needed
    clock = [0.0]
    sim = StubSimulator(cursor_mode="delayed", delay_until=0.85)
    be = SimulatedInputBackend(sim, lambda: clock[0])
    ex = ActionExecutor(be)
    res = run_executor_until_done(ex, click_alt, be.capture_region(), clock)
    assert res.status == "sent" and res.cursor_mode == "direct" and not res.used_alt
    assert 0.85 <= clock[0] < 3.0 and [e[0] for e in be.events] == ["click"]

    # 3. Hidden cursor + allow_alt_reveal + Alt reveals cursor -> holds Alt, clicks with Alt, releases Alt
    clock = [0.0]
    sim = StubSimulator(cursor_mode="alt")
    be = SimulatedInputBackend(sim, lambda: clock[0])
    ex = ActionExecutor(be)
    res = run_executor_until_done(ex, click_alt, be.capture_region(), clock)
    assert res.status == "sent" and res.cursor_mode == "alt_reveal" and res.used_alt
    assert ex.release_keys() and not be.key_down(VK_ALT)
    assert [e[0] for e in be.events] == ["alt-down", "click", "alt-up"]
    assert be.events[0][1] >= 3.0 and be.events[1][2] is True

    # 4. Hidden cursor + Alt does not reveal -> waits 3s + 1s, aborts & releases Alt, 0 clicks
    clock = [0.0]
    sim = StubSimulator(cursor_mode="always_hidden")
    be = SimulatedInputBackend(sim, lambda: clock[0])
    ex = ActionExecutor(be)
    res = run_executor_until_done(ex, click_alt, be.capture_region(), clock)
    assert res.status == "failed" and res.keys_released and not be.key_down(VK_ALT)
    assert [e[0] for e in be.events] == ["alt-down", "alt-up"] and not sim.clicked
    assert be.events[1][1] - be.events[0][1] >= 0.98

    # 5. Hidden cursor + allow_alt_reveal=False -> fails after 3s without pressing Alt
    clock = [0.0]
    sim = StubSimulator(cursor_mode="always_hidden")
    be = SimulatedInputBackend(sim, lambda: clock[0])
    ex = ActionExecutor(be)
    res = run_executor_until_done(ex, click_no_alt, be.capture_region(), clock)
    assert res.status == "failed" and res.keys_released and be.events == []

    # 6. Unknown cursor (cursor_visible() == None) -> fails without pressing Alt
    clock = [0.0]
    sim = StubSimulator(cursor_mode="visible")
    be = SimulatedInputBackend(sim, lambda: clock[0])
    be.force_unknown_cursor = True
    ex = ActionExecutor(be)
    res = run_executor_until_done(ex, click_alt, be.capture_region(), clock)
    assert res.status == "failed" and res.keys_released and be.events == []

    # 7. F interaction
    clock = [0.0]
    sim = StubSimulator(cursor_mode="always_hidden")
    be = SimulatedInputBackend(sim, lambda: clock[0])
    ex = ActionExecutor(be)
    res = run_executor_until_done(ex, tap_f, be.capture_region(), clock)
    assert res.status == "sent" and res.cursor_mode == "tap_f" and res.keys_released
    assert sim.f_count == 1 and [e[0] for e in be.events] == ["f"]

    # 8. F interaction blocked if Alt already held
    clock = [0.0]
    sim = StubSimulator(cursor_mode="always_hidden")
    be = SimulatedInputBackend(sim, lambda: clock[0])
    be.pressed_keys.add(VK_LEFT_ALT)
    ex = ActionExecutor(be)
    res = run_executor_until_done(ex, tap_f, be.capture_region(), clock)
    assert res.status == "failed" and res.keys_released and not be.key_down(VK_ALT) and sim.f_count == 0

    # 9. Focus loss during Alt hold -> immediate stop with exact message and released keys
    clock = [0.0]
    sim = StubSimulator(cursor_mode="always_hidden")
    be = SimulatedInputBackend(sim, lambda: clock[0])
    ex = ActionExecutor(be)

    def drop_focus_on_alt(_):
        if be.key_down(VK_LEFT_ALT):
            be.focused = False

    res = run_executor_until_done(ex, click_alt, be.capture_region(), clock, hook=drop_focus_on_alt)
    assert res.status == "failed" and res.reason == "失去焦点，已停止"
    assert res.keys_released and not be.key_down(VK_ALT) and not sim.clicked

    # 10. Manual abort during Alt hold -> immediate key release
    clock = [0.0]
    sim = StubSimulator(cursor_mode="always_hidden")
    be = SimulatedInputBackend(sim, lambda: clock[0])
    ex = ActionExecutor(be)
    res = ex.start(click_alt, be.capture_region(), clock[0])
    while res.status == "running" and not be.key_down(VK_LEFT_ALT):
        clock[0] = round(clock[0] + 0.02, 4)
        res = ex.poll(clock[0])
    assert be.key_down(VK_LEFT_ALT)
    assert ex.abort() is True and not be.key_down(VK_ALT) and not sim.clicked


def verify_hsr_simulator_traps():
    from hsr_simulator import HsrDelegationSimulator

    sim = HsrDelegationSimulator(1760, 1100)
    # 1. World menu click without Alt held must fail
    sim.reset("world_menu", 1)
    cx, cy = observer.box_center(sim.target_box)
    ok, err = sim.handle_click(cx, cy, alt_held=False)
    assert not ok and "Alt" in err
    ok, _ = sim.handle_click(cx, cy, alt_held=True)
    assert ok and sim.state == "entry"

    # 2. Entry tile width must be < 12% so refine_small_box genuinely activates at 1760x1100
    assert (sim.target_box[2] - sim.target_box[0]) < sim.width * 0.12
    trap_box, _, _ = sim.traps[0]
    tx, ty = observer.box_center(trap_box)
    ok, _ = sim.handle_click(tx, ty)
    assert not ok and sim.state == "other_ui"

    # 3. Claimable "变更委托" trap
    sim.reset("claimable", 2)
    tx, ty = observer.box_center(sim.traps[0][0])
    ok, _ = sim.handle_click(tx, ty)
    assert not ok and sim.state == "change_delegation"

    # 4. Reward popup middle item icon trap
    sim.reset("reward", 3)
    tx, ty = observer.box_center(sim.traps[0][0])
    ok, _ = sim.handle_click(tx, ty)
    assert not ok and sim.state == "item_detail"

    # 5. World F interaction directly enters claimable
    sim.reset("world_interact", 4, has_reward=True)
    ok, _ = sim.handle_f()
    assert ok and sim.state == "claimable"


def verify_daily_simulator_and_label_tool():
    from pathlib import Path
    import label_cases
    from daily_simulator import DailyTrainingSimulator

    sim = DailyTrainingSimulator(1760, 1100)
    # Full multi-step self-loop: entry -> card1 -> reward -> card2 -> reward -> chest -> reward -> daily_completed
    sim.reset("entry", 5001)
    cx, cy = observer.box_center(sim.target_box)
    ok, _ = sim.handle_click(cx, cy)
    assert ok and sim.state == "card_claimable"

    # Clicking "前往" trap must fail!
    trap_box, _, _ = sim.traps[0]
    tx, ty = observer.box_center(trap_box)
    ok, _ = sim.handle_click(tx, ty)
    assert not ok

    # Reset and walk full chain cleanly
    sim.reset("card_claimable", 5002)
    assert (sim.target_box[2] - sim.target_box[0]) < sim.width * 0.20
    # Card 1 -> reward -> card 2 -> reward -> chest -> reward -> daily_completed
    expected_sequence = ["reward", "card_claimable", "reward", "chest_claimable", "reward", "daily_completed"]
    for exp in expected_sequence:
        cx, cy = observer.box_center(sim.target_box)
        ok, err = sim.handle_click(cx, cy)
        assert ok and sim.state == exp, (exp, ok, err, sim.state)

    # label_cases daily_training manifest builder
    manifest = label_cases.build_manifest(
        [Path("a.png"), Path("b.png")],
        {"a.png": {"state": "card_claimable", "box": [1, 2, 3, 4]},
         "b.png": {"state": "daily_completed", "box": [1, 2, 3, 4]}},
        workflow="daily_training",
    )
    assert manifest["workflow"] == "daily_training"
    assert manifest["cases"][0]["box"] == [1, 2, 3, 4]
    assert manifest["cases"][1]["box"] is None


def main():
    verify_exports_and_observer_invariants()
    verify_policy()
    verify_verifier()
    verify_executor_10_scenarios()
    verify_hsr_simulator_traps()
    verify_daily_simulator_and_label_tool()
    print("PASS: verify_architecture (exports, observer invariants, policy, verifier, 10 executor scenarios, hsr_sim + daily_training traps)")


if __name__ == "__main__":
    main()
