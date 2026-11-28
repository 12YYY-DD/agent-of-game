from dataclasses import dataclass


LEGACY_TASK = "领取已完成的委托，重新派遣，并确认进入进行中状态。"
HSR_DELEGATION_TASK = "进入委托页面，领取已完成委托奖励并关闭结算弹窗，确认进入持续累计进行中状态。"
HSR_SIM_TASK = "从大世界或主菜单进入委托，领取已完成奖励并关闭结算弹窗，确认进入进行中状态。"
DAILY_TRAINING_TASK = "进入星际和平指南每日实训，领取已完成任务卡片与顶部活跃度礼盒，直到 500 活跃度全部领完。"


@dataclass(frozen=True)
class TransitionRule:
    kind: str
    action_name: str
    expected_states: tuple[str, ...]
    allow_alt_reveal: bool = False


@dataclass(frozen=True)
class WorkflowSpec:
    name: str
    profile: str
    task_text: str
    rules: dict[str, TransitionRule]
    terminal_states: frozenset[str]
    max_actions: int


@dataclass(frozen=True)
class Decision:
    kind: str
    action_name: str | None
    target_box: tuple[int, int, int, int] | None
    expected_states: tuple[str, ...]
    allow_alt_reveal: bool
    reason: str


LEGACY_WORKFLOW = WorkflowSpec(
    name="legacy",
    profile="delegation",
    task_text=LEGACY_TASK,
    rules={
        "entry": TransitionRule("click", "open", ("claimable",), False),
        "claimable": TransitionRule("click", "claim", ("reward",), False),
        "reward": TransitionRule("click", "redispatch", ("dispatch",), False),
        "dispatch": TransitionRule("click", "confirm", ("in_progress",), False),
    },
    terminal_states=frozenset({"in_progress"}),
    max_actions=6,
)

HSR_DELEGATION_WORKFLOW = WorkflowSpec(
    name="hsr_delegation",
    profile="delegation",
    task_text=HSR_DELEGATION_TASK,
    rules={
        "entry": TransitionRule("click", "open", ("claimable", "in_progress"), False),
        "claimable": TransitionRule("click", "claim", ("reward", "in_progress"), False),
        "reward": TransitionRule("click", "dismiss_reward", ("in_progress",), False),
    },
    terminal_states=frozenset({"in_progress"}),
    max_actions=6,
)

HSR_SIM_WORKFLOW = WorkflowSpec(
    name="hsr_sim",
    profile="hsr_delegation_sim",
    task_text=HSR_SIM_TASK,
    rules={
        "world_menu": TransitionRule("click", "open_phone", ("entry",), True),
        "world_interact": TransitionRule("tap_f", "interact_f", ("entry", "claimable", "in_progress"), False),
        "entry": TransitionRule("click", "open", ("claimable", "in_progress"), False),
        "claimable": TransitionRule("click", "claim", ("reward", "in_progress"), False),
        "reward": TransitionRule("click", "dismiss_reward", ("in_progress",), False),
    },
    terminal_states=frozenset({"in_progress"}),
    max_actions=6,
)

DAILY_TRAINING_WORKFLOW = WorkflowSpec(
    name="daily_training",
    profile="daily_training",
    task_text=DAILY_TRAINING_TASK,
    rules={
        "entry": TransitionRule("click", "open_guide", ("card_claimable", "chest_claimable", "daily_completed"), False),
        "card_claimable": TransitionRule("click", "claim_card", ("reward", "card_claimable", "chest_claimable", "daily_completed"), False),
        "chest_claimable": TransitionRule("click", "claim_chest", ("reward", "chest_claimable", "daily_completed"), False),
        "reward": TransitionRule("click", "dismiss_reward", ("card_claimable", "chest_claimable", "daily_completed"), False),
    },
    terminal_states=frozenset({"daily_completed"}),
    max_actions=12,
)

WORKFLOWS = {
    "legacy": LEGACY_WORKFLOW,
    "hsr_delegation": HSR_DELEGATION_WORKFLOW,
    "hsr_sim": HSR_SIM_WORKFLOW,
    "daily_training": DAILY_TRAINING_WORKFLOW,
}


def get_workflow(name: str) -> WorkflowSpec:
    if name == "delegation":
        return LEGACY_WORKFLOW
    if name not in WORKFLOWS:
        raise ValueError(f"未知的工作流名称：{name}")
    return WORKFLOWS[name]


def action_hint_for_workflow(spec: WorkflowSpec):
    def hint(state: str, box):
        rule = spec.rules.get(state)
        if rule is None:
            return None
        if rule.kind == "click" and not box:
            return None
        return rule.action_name

    return hint


def decide(spec: WorkflowSpec, obs) -> Decision:
    if obs.state == "unknown":
        return Decision("abort", None, None, (), False, "页面未确认，已停止")
    if obs.state in spec.terminal_states:
        return Decision("complete", None, None, (), False, "已确认目标任务完成")
    if obs.state not in spec.rules:
        return Decision("abort", None, None, (), False, f"未定义的状态：{obs.state}")
    rule = spec.rules[obs.state]
    if rule.kind == "click":
        if not obs.box:
            return Decision("abort", None, None, (), False, "按钮未确认或已达到动作上限")
        return Decision("click", rule.action_name, obs.box, rule.expected_states, rule.allow_alt_reveal,
                        f"执行点击动作：{rule.action_name}")
    if rule.kind == "tap_f":
        return Decision("tap_f", rule.action_name, None, rule.expected_states, False,
                        f"执行交互动作：{rule.action_name}")
    return Decision("abort", None, None, (), False, f"不支持的动作类型：{rule.kind}")
