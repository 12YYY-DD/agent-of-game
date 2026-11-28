import math
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageStat

from observer import box_center
from policy import Decision, WorkflowSpec


@dataclass(frozen=True)
class VerificationResult:
    ok: bool
    reason: str | None = None
    mad: float | None = None
    center_distance: float | None = None


def region_mad(image_a: Image.Image | None, image_b: Image.Image | None, box: tuple[int, int, int, int]) -> float | None:
    if image_a is None or image_b is None:
        return None
    if image_a.size != image_b.size:
        return float("inf")
    crop_a = image_a.crop(box).convert("RGB")
    crop_b = image_b.crop(box).convert("RGB")
    diff = ImageChops.difference(crop_a, crop_b)
    means = ImageStat.Stat(diff).mean
    return sum(means) / len(means)


class RunVerifier:
    """Validates expected state-set transitions, action budgets, and same-box no-progress stalls."""

    def __init__(self, spec: WorkflowSpec, stall_distance=24.0, stall_mad=2.0):
        self.spec = spec
        self.stall_distance = stall_distance
        self.stall_mad = stall_mad
        self.actions_taken = 0
        self.expected_states: tuple[str, ...] | None = None
        self.saw_reward_since_last_click = False
        self.last_click_box: tuple[int, int, int, int] | None = None
        self.last_click_image: Image.Image | None = None

    def check_observation(self, obs, image: Image.Image | None = None) -> VerificationResult:
        if obs.state == "unknown":
            return VerificationResult(False, "页面未确认，已停止")
        if self.expected_states is not None and obs.state not in self.expected_states:
            return VerificationResult(False, f"页面与预期不符：预期 {self.expected_states}，观察到 {obs.state}")
        if obs.state == "reward":
            self.saw_reward_since_last_click = True
        if (obs.state not in self.spec.terminal_states and self.last_click_box is not None
                and not self.saw_reward_since_last_click and obs.box is not None):
            ax, ay = box_center(self.last_click_box)
            bx, by = box_center(obs.box)
            dist = math.hypot(bx - ax, by - ay)
            if dist < self.stall_distance:
                mad = region_mad(self.last_click_image, image, obs.box)
                if mad is not None and mad < self.stall_mad:
                    return VerificationResult(False, "连续点击同一区域但界面无变化",
                                              mad=round(mad, 3), center_distance=round(dist, 2))
        return VerificationResult(True)

    def check_action_budget(self, decision: Decision) -> VerificationResult:
        if decision.kind in ("click", "tap_f") and self.actions_taken >= self.spec.max_actions:
            return VerificationResult(False, "按钮未确认或已达到动作上限")
        return VerificationResult(True)

    def record_action(self, decision: Decision, image: Image.Image | None = None):
        self.actions_taken += 1
        self.expected_states = decision.expected_states
        if decision.kind == "click" and decision.target_box is not None:
            self.last_click_box = decision.target_box
            self.last_click_image = image.copy() if image is not None else None
            self.saw_reward_since_last_click = False
        else:
            self.last_click_box = None
            self.last_click_image = None
            self.saw_reward_since_last_click = False

    def build_report(self, *, initial_state, final_window_state, seed, completed, status,
                     keys_released, steps, run_directory, execution_mode):
        passed = bool(completed and final_window_state in self.spec.terminal_states and keys_released)
        return {
            "workflow": self.spec.name,
            "execution_mode": execution_mode,
            "initial_state": initial_state,
            "final_window_state": final_window_state,
            "seed": seed,
            "passed": passed,
            "status": status,
            "actions": self.actions_taken,
            "keys_released": keys_released,
            "steps": steps,
            "run_directory": run_directory,
        }
