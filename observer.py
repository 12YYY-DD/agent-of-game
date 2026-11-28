import json
import math
from dataclasses import dataclass

from PIL import Image


TRANSITIONS = {
    "entry": ("open", "claimable"),
    "claimable": ("claim", "reward"),
    "reward": ("redispatch", "dispatch"),
    "dispatch": ("confirm", "in_progress"),
}
REAL_GAME_TRANSITIONS = {
    "entry": ("open", ("claimable", "in_progress")),
    "claimable": ("claim", ("reward", "in_progress")),
    "reward": ("dismiss_reward", ("in_progress",)),
}
STATES = (*TRANSITIONS, "in_progress", "unknown")
SCENES = ("world_or_battle", "other_ui", "main_menu", "reward_popup", "delegation")
BUTTON_TEXT = {
    "entry": {"委托", "打开委托", "进入委托", "委托入口"},
    "claimable": {"领取", "领取奖励", "一键领取", "领取全部", "全部领取"},
    "reward": {"再次派遣", "重新派遣", "一键派遣", "点击空白处关闭"},
    "dispatch": {"确认派遣", "开始派遣", "派遣", "确认"},
}
DELEGATION_TITLE_KEYWORDS = ("委托", "派遣")
ENTRY_TITLES = ("任务总览",)
REWARD_POPUP_TITLES = ("获得物品",)
NON_DELEGATION_TITLES = (
    "每日实训", "星际和平指南", "连接提示", "货币战争", "规则说明",
    "跃迁", "背包", "商店", "角色", "编队", "设置", "智库", "书架", "成就", "短信", "无名勋礼",
)
ROUTER_SCHEMA = {
    "type": "object",
    "properties": {
        "heading": {"type": ["string", "null"]},
        "scene": {"enum": list(SCENES)},
    },
    "required": ["heading", "scene"],
    "additionalProperties": False,
}
DELEGATION_STATES = ("claimable", "reward", "dispatch", "in_progress", "unknown")
BOX_SCHEMA = {
    "anyOf": [
        {"type": "null"},
        {"type": "array", "items": {"type": "integer"}, "minItems": 4, "maxItems": 4},
    ]
}
DELEGATION_SCHEMA = {
    "type": "object",
    "properties": {
        "button_text": {"type": ["string", "null"]},
        "state": {"enum": list(DELEGATION_STATES)},
        "box": BOX_SCHEMA,
    },
    "required": ["button_text", "state", "box"],
    "additionalProperties": False,
}
LOCATION_SCHEMA = {
    "type": "object",
    "properties": {"box": BOX_SCHEMA},
    "required": ["box"],
    "additionalProperties": False,
}
WORLD_ENTRY_SCHEMA = {
    "type": "object",
    "properties": {
        "button_text": {"type": ["string", "null"]},
        "entry_kind": {"enum": ["f_prompt", "phone_icon", "none"]},
        "box": BOX_SCHEMA,
    },
    "required": ["button_text", "entry_kind", "box"],
    "additionalProperties": False,
}
DAILY_CARD_SCHEMA = {
    "type": "object",
    "properties": {
        "button_texts": {"anyOf": [{"type": "null"}, {"type": "string", "maxLength": 48}]},
        "has_claim": {"type": "boolean"},
        "box": BOX_SCHEMA,
    },
    "required": ["button_texts", "has_claim", "box"],
    "additionalProperties": False,
}
DAILY_BAR_SCHEMA = {
    "type": "object",
    "properties": {
        "activity": {"type": ["integer", "null"]},
        "claimable_label": {"type": ["string", "null"]},
        "box": BOX_SCHEMA,
    },
    "required": ["activity", "claimable_label", "box"],
    "additionalProperties": False,
}
VERIFY_BUTTON_SCHEMA = {
    "type": "object",
    "properties": {
        "button_text": {"type": ["string", "null"]},
        "box": BOX_SCHEMA,
    },
    "required": ["button_text", "box"],
    "additionalProperties": False,
}
VERIFY_CHEST_SCHEMA = {
    "type": "object",
    "properties": {
        "chest_text": {"type": ["string", "null"]},
        "is_claimable": {"type": "boolean"},
        "box": BOX_SCHEMA,
    },
    "required": ["chest_text", "is_claimable", "box"],
    "additionalProperties": False,
}
DAILY_FORBIDDEN_TITLES = (
    "生存索引", "生存指引", "生存", "模拟宇宙", "差分宇宙", "逐光捡金", "行动摘要", "旷宇纷争",
    "战术训练", "战意奔涌", "忘却之庭", "虚构叙事", "末日幻影", "异相仲裁", "教程",
    "委托", "规则说明", "连接提示", "货币战争", "跃迁", "背包", "商店", "角色",
    "编队", "设置", "智库", "书架", "成就", "短信", "无名勋礼",
)
DAILY_TITLE_KEYWORDS = ("每日实训", "星际和平指南")
DAILY_CLAIM_LABELS = {"领取", "领取奖励"}

ROUTE_PROMPT = """客观判断这张截图属于哪类画面，不要猜测画面里没有的内容。
1. heading：抄出画面左上角页面名，或画面中央弹窗/卡片的大标题（例如「委托」「获得物品」「规则说明」「每日实训」「星际和平指南」「任务总览」「委托已完成」「委托奖励已领取」「待确认派遣」「委托进行中」「连接提示」；忽略窗口最上方小眉标「本地练习·委托工作台」）；若无页面标题（如大世界、战斗、手机主菜单）填 null。
2. scene（五选一）：
- world_or_battle：3D 大世界探索（角色站立/跑图/NPC/F交互）或战斗画面。
- other_ui：其他功能界面或说明弹窗，如「星际和平指南 / 每日实训」「规则说明」「连接提示」、背包、角色、商店、跃迁、设置等。
- main_menu：游戏手机主菜单（右侧包含商店、好友、委托、成就、跃迁、背包等多图标网格）或「任务总览」入口页（仅有进入「委托」的按钮）。
- reward_popup：领奖结算弹窗（画面上方中央写着「获得物品」，下方写着「点击空白处关闭」）。
- delegation：已进入专属「委托」界面（左上角写着「委托」，或中央卡片标题为「委托已完成」「委托奖励已领取」「待确认派遣」「委托进行中」）。
输出 JSON。"""


@dataclass(frozen=True)
class Observation:
    state: str
    box: tuple[int, int, int, int] | None
    suggested_action: str | None
    elapsed_ms: float
    model_output: str
    button_text: str | None = None
    screen: str | None = None
    page_title: str | None = None


def default_action_hint(state, box):
    action = TRANSITIONS.get(state)
    return action[0] if action and box else None


def clean_text(value):
    if not isinstance(value, str):
        return None
    cleaned = "".join(value.split()).strip("「」『』：:。·")
    if not cleaned or cleaned.lower() in {"null", "none"}:
        return None
    return cleaned


def valid_box(value, width, height):
    if isinstance(value, (list, tuple)) and len(value) == 4 and all(type(n) is int for n in value):
        x1, y1, x2, y2 = value
        if 0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height:
            return x1, y1, x2, y2
    return None


def button_box(value, width, height, max_width_ratio=0.75, max_height_ratio=0.45, min_side=1):
    box = valid_box(value, width, height)
    if (box and box[2] - box[0] <= width * max_width_ratio and box[3] - box[1] <= height * max_height_ratio
            and box[2] - box[0] >= min_side and box[3] - box[1] >= min_side):
        return box
    return None


def box_center(box):
    x1, y1, x2, y2 = box
    return (x1 + x2) // 2, (y1 + y2) // 2


def inside(box, point):
    return box[0] <= point[0] < box[2] and box[1] <= point[1] < box[3]


def read_response(raw):
    try:
        value = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return {}
    return value if isinstance(value, dict) else {}


def is_delegation_title(title):
    if not title:
        return False
    if any(word in title for word in NON_DELEGATION_TITLES) or "任务总览" in title:
        return False
    return any(word in title for word in DELEGATION_TITLE_KEYWORDS)


def prepare_model_image(image):
    width, height = image.size
    if max(width, height) > min(width, height) * 8:
        raise ValueError("请使用完整窗口截图，图片长宽比超出支持范围。")
    area = width * height
    target_area = min(max(area, 1024 * 28**2), 1280 * 840)
    factor = math.sqrt(target_area / area)
    input_size = tuple(math.ceil(side * factor / 28) * 28 for side in (width, height))
    model_image = image.resize(input_size, Image.Resampling.LANCZOS)
    return model_image, input_size[0], input_size[1]


def locate_button(vision, model_image, label, iw, ih):
    prompt = (f"定位画面上文字写着「{label}」的可用按钮或菜单图标（仔细核对文字确实是「{label}」，"
              f"不要框到旁边写着其他文字的相邻格子），只框住该按钮或图标格子本身。"
              f"输入图是 {iw}×{ih} 像素，左上角是 (0,0)，返回边界 box=[左,上,右,下]。"
              "找不到该按钮就返回 null，不要使用整张图的坐标。")
    located, extra_ms = vision.complete(model_image, prompt, LOCATION_SCHEMA)
    return button_box(read_response(located).get("box"), iw, ih), located, extra_ms


def scale_box(box, width, height, iw, ih):
    if not box:
        return None
    return valid_box([round(value * size / model_size) for value, size, model_size in
                      zip(box, (width, height, width, height), (iw, ih, iw, ih))], width, height)


def refine_small_box(vision, image, coarse_box, label, iw, width_ratio=0.12):
    width, height = image.size
    if not coarse_box or width <= iw * 1.25:
        return coarse_box, "", 0.0
    x1, y1, x2, y2 = coarse_box
    bw, bh = x2 - x1, y2 - y1
    if bw >= width * width_ratio:
        return coarse_box, "", 0.0
    pad_x, pad_y = max(320, bw * 3), max(200, bh * 2)
    cw = min(width, math.ceil((bw + 2 * pad_x) / 28) * 28)
    ch = min(height, math.ceil((bh + 2 * pad_y) / 28) * 28)
    cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
    left = max(0, min(width - cw, cx - cw // 2))
    top = max(0, min(height - ch, cy - ch // 2))
    crop = image.crop((left, top, left + cw, top + ch))
    crop_area = cw * ch
    crop_factor = math.sqrt(min(max(crop_area, 1024 * 28**2), 1280 * 840) / crop_area)
    c_iw = math.ceil(cw * crop_factor / 28) * 28
    c_ih = math.ceil(ch * crop_factor / 28) * 28
    if (c_iw, c_ih) != (cw, ch):
        crop = crop.resize((c_iw, c_ih), Image.Resampling.LANCZOS)
    refined, raw, extra_ms = locate_button(vision, crop, label, c_iw, c_ih)
    local_scaled = scale_box(refined, cw, ch, c_iw, c_ih)
    if not local_scaled:
        return coarse_box, "\n局部精定位：" + raw, extra_ms
    rx1, ry1, rx2, ry2 = local_scaled
    mapped = valid_box([left + rx1, top + ry1, left + rx2, top + ry2], width, height)
    return mapped or coarse_box, "\n局部精定位：" + raw, extra_ms


def _make_observation(state, box, duration, raw, button_text, screen, page_title, hint_fn):
    suggested = hint_fn(state, box) if hint_fn is not None else default_action_hint(state, box)
    return Observation(state, box, suggested, duration, raw, button_text, screen, page_title)


def _observe_reward_popup(vision, image, model_image, iw, ih, route_raw, duration, heading, hint_fn):
    width, height = image.size
    if not heading or not any(word in heading for word in REWARD_POPUP_TITLES):
        return _make_observation("unknown", None, duration, route_raw, None, "other_ui", heading, hint_fn)
    box, located, extra_ms = locate_button(vision, model_image, "点击空白处关闭", iw, ih)
    raw = route_raw + "\n定位结算关闭：" + located
    duration = round(duration + extra_ms, 1)
    scaled = scale_box(box, width, height, iw, ih)
    scaled, zoom_raw, zoom_ms = refine_small_box(vision, image, scaled, "点击空白处关闭", iw)
    raw += zoom_raw
    duration = round(duration + zoom_ms, 1)
    if not scaled:
        return _make_observation("unknown", None, duration, raw, None, "reward_popup", heading, hint_fn)
    return _make_observation("reward", scaled, duration, raw, "点击空白处关闭", "reward_popup", heading, hint_fn)


def _observe_delegation(vision, image, model_image, iw, ih, task, route_raw, duration, heading, scene, hint_fn):
    width, height = image.size
    if heading and any(word in heading for word in NON_DELEGATION_TITLES):
        return _make_observation("unknown", None, duration, route_raw, None, "other_ui", heading, hint_fn)

    # 路由分支 A：领奖结算弹窗（「获得物品」+ 底部「点击空白处关闭」）
    if scene == "reward_popup" or (heading and any(word in heading for word in REWARD_POPUP_TITLES)):
        return _observe_reward_popup(vision, image, model_image, iw, ih, route_raw, duration, heading, hint_fn)

    # 路由分支 B：入口主菜单（手机主菜单 / 任务总览）→ 专项定位「委托」按钮/图标
    if scene == "main_menu" or (heading and any(word in heading for word in ENTRY_TITLES)):
        box, located, extra_ms = locate_button(vision, model_image, "委托", iw, ih)
        raw = route_raw + "\n定位入口：" + located
        duration = round(duration + extra_ms, 1)
        scaled = scale_box(box, width, height, iw, ih)
        scaled, zoom_raw, zoom_ms = refine_small_box(vision, image, scaled, "委托", iw)
        raw += zoom_raw
        duration = round(duration + zoom_ms, 1)
        if not scaled:
            return _make_observation("unknown", None, duration, raw, None, "main_menu", heading, hint_fn)
        return _make_observation("entry", scaled, duration, raw, "委托", "main_menu", heading, hint_fn)

    if scene not in SCENES or scene in ("world_or_battle", "other_ui"):
        return _make_observation("unknown", None, duration, route_raw, None,
                                 scene if scene in SCENES else None, heading, hint_fn)

    # 路由分支 C：专属委托界面 → 必须通过标题白名单校验，再走精简 3 字段识别
    if not is_delegation_title(heading):
        return _make_observation("unknown", None, duration, route_raw, None, "other_ui", heading, hint_fn)

    detail_prompt = f"""读这张委托界面，判断当前在哪一步。任务目标：{task}
只用当前截图的证据。先把实际可用按钮的原文抄到 button_text；无可用目标按钮、或仅有「变更委托」时填 null。
再选择 state：
- claimable：委托有可领取的奖励，画面存在可用的「领取」「领取奖励」或「一键领取」按钮（注意：即使左侧委托列表带有「进行中」标签，只要存在可用「领取奖励」按钮就选 claimable）。
- reward：已领取奖励或奖励结算，按钮为「再次派遣」或「重新派遣」。
- dispatch：待确认的派遣页面，按钮为「确认派遣」或「开始派遣」。
- in_progress：没有可用的领取或派遣按钮，页面显示倒计时、「进行中」或「委托正在进行中」（忽略「变更委托」按钮）。
- unknown：出现阻挡弹窗或信息无法确认。
最后，box 是抄出的同一个可用按钮的外框 [左,上,右,下]。输入图像为 {iw}×{ih} 像素，左上角是 (0,0)。
框住按钮本身，不能用整个窗口或面板代替按钮；无可靠按钮时 box 为 null。输出 JSON。"""
    detail_raw, detail_ms = vision.complete(model_image, detail_prompt, DELEGATION_SCHEMA)
    raw = route_raw + "\n委托观察：" + detail_raw
    duration = round(duration + detail_ms, 1)
    response = read_response(detail_raw)
    state = response.get("state")
    label = clean_text(response.get("button_text"))
    if state not in DELEGATION_STATES:
        return _make_observation("unknown", None, duration, raw, label, "delegation", heading, hint_fn)
    if state == "dispatch" and (not heading or "待确认派遣" not in heading):
        return _make_observation("unknown", None, duration, raw, label, "delegation", heading, hint_fn)
    if state in ("claimable", "reward", "dispatch") and label not in BUTTON_TEXT[state]:
        if label == "变更委托":
            return _make_observation("in_progress", None, duration, raw, label, "delegation", heading, hint_fn)
        return _make_observation("unknown", None, duration, raw, label, "delegation", heading, hint_fn)
    box = None
    if state in BUTTON_TEXT and label in BUTTON_TEXT[state]:
        box = button_box(response.get("box"), iw, ih)
        if box is None:
            box, located, extra_ms = locate_button(vision, model_image, label, iw, ih)
            raw += "\n重新定位：" + located
            duration = round(duration + extra_ms, 1)
    scaled = scale_box(box, width, height, iw, ih)
    if scaled and label:
        scaled, zoom_raw, zoom_ms = refine_small_box(vision, image, scaled, label, iw)
        raw += zoom_raw
        duration = round(duration + zoom_ms, 1)
    return _make_observation(state, scaled, duration, raw, label, "delegation", heading, hint_fn)


def _locate_in_region(vision, image, region_box, label):
    rx1, ry1, rx2, ry2 = region_box
    cw, ch = rx2 - rx1, ry2 - ry1
    crop = image.crop(region_box)
    crop_area = cw * ch
    crop_factor = math.sqrt(min(max(crop_area, 1024 * 28**2), 1280 * 840) / crop_area)
    c_iw = math.ceil(cw * crop_factor / 28) * 28
    c_ih = math.ceil(ch * crop_factor / 28) * 28
    if (c_iw, c_ih) != (cw, ch):
        crop = crop.resize((c_iw, c_ih), Image.Resampling.LANCZOS)
    refined, raw, extra_ms = locate_button(vision, crop, label, c_iw, c_ih)
    local_scaled = scale_box(refined, cw, ch, c_iw, c_ih)
    if not local_scaled:
        return None, raw, extra_ms
    lx1, ly1, lx2, ly2 = local_scaled
    mapped = valid_box([rx1 + lx1, ry1 + ly1, rx1 + lx2, ry1 + ly2], *image.size)
    return mapped, raw, extra_ms


def observe_world_entry(vision, image, model_image, iw, ih, route_raw, duration, heading, hint_fn):
    width, height = image.size
    prompt = f"""读这张大世界探索画面，先把画面中的入口按钮或交互提示文字抄到 button_text，再判断 entry_kind：
- 若画面中央偏右有带按键「F」的交互提示条（如「F 委托终端」「委托终端」），button_text 抄写该提示文字，entry_kind 选 "f_prompt"，box 填 null。
- 否则若画面左上角有写着「手机」或「手机菜单」的菜单图标/按钮，button_text 抄写该按钮上的文字，entry_kind 选 "phone_icon"，box 框住左上角该小按钮本身 [左,上,右,下]。
- 若两者都没有（如战斗画面或无入口），button_text 填 null，entry_kind 选 "none"，box 填 null。
输入图是 {iw}×{ih} 像素，左上角是 (0,0)，不要框住整张图。输出 JSON。"""
    world_raw, extra_ms = vision.complete(model_image, prompt, WORLD_ENTRY_SCHEMA)
    raw = route_raw + "\n大世界入口：" + world_raw
    duration = round(duration + extra_ms, 1)
    resp = read_response(world_raw)
    kind = resp.get("entry_kind")
    label = clean_text(resp.get("button_text"))
    if kind == "f_prompt":
        if label and any(word in label for word in ("委托", "终端", "交互")):
            return _make_observation("world_interact", None, duration, raw, label, "world_or_battle", heading, hint_fn)
        return _make_observation("unknown", None, duration, raw, label, "world_or_battle", heading, hint_fn)
    if kind == "phone_icon":
        if not label or "手机" not in label:
            return _make_observation("unknown", None, duration, raw, label, "world_or_battle", heading, hint_fn)
        target_label = label
        box = button_box(resp.get("box"), iw, ih, max_width_ratio=0.35, max_height_ratio=0.35)
        scaled = scale_box(box, width, height, iw, ih)
        if not scaled:
            quad = (0, 0, min(width, math.ceil(width * 0.45 / 28) * 28),
                    min(height, math.ceil(height * 0.45 / 28) * 28))
            scaled, loc_raw, loc_ms = _locate_in_region(vision, image, quad, target_label)
            raw += "\n左上角定位：" + loc_raw
            duration = round(duration + loc_ms, 1)
        scaled, zoom_raw, zoom_ms = refine_small_box(vision, image, scaled, target_label, iw)
        raw += zoom_raw
        duration = round(duration + zoom_ms, 1)
        if not scaled:
            return _make_observation("unknown", None, duration, raw, label, "world_or_battle", heading, hint_fn)
        return _make_observation("world_menu", scaled, duration, raw, target_label, "world_or_battle", heading, hint_fn)
    return _make_observation("unknown", None, duration, raw, label, "world_or_battle", heading, hint_fn)


def _prepare_crop(image, region_box):
    rx1, ry1, rx2, ry2 = region_box
    cw, ch = rx2 - rx1, ry2 - ry1
    crop = image.crop(region_box)
    crop_area = cw * ch
    crop_factor = math.sqrt(min(max(crop_area, 1024 * 28**2), 1280 * 840) / crop_area)
    c_iw = math.ceil(cw * crop_factor / 28) * 28
    c_ih = math.ceil(ch * crop_factor / 28) * 28
    if (c_iw, c_ih) != (cw, ch):
        crop = crop.resize((c_iw, c_ih), Image.Resampling.LANCZOS)
    return crop, cw, ch, c_iw, c_ih


def _rgb_pixels(crop):
    rgb = crop.convert("RGB")
    return list(rgb.get_flattened_data()) if hasattr(rgb, "get_flattened_data") else list(rgb.getdata())


def _has_yellow_button_fill(image, box, min_ratio=0.35):
    x1, y1, x2, y2 = box
    dx, dy = max(1, (x2 - x1) // 8), max(1, (y2 - y1) // 8)
    inner = image.crop((x1 + dx, y1 + dy, max(x1 + dx + 1, x2 - dx), max(y1 + dy + 1, y2 - dy)))
    pixels = _rgb_pixels(inner)
    if not pixels:
        return False
    gold = sum(1 for r, g, b in pixels if r >= 200 and g >= 155 and (r - b) >= 65)
    return (gold / len(pixels)) >= min_ratio


def _is_claimable_chest_visual(image, box):
    """Distinguish solid-gold claimable chest + top-right red '!' badge from hollow white/orange-check claimed nodes."""
    x1, y1, x2, y2 = box
    bw, bh = x2 - x1, y2 - y1
    dx, dy = max(1, bw // 6), max(1, bh // 6)
    inner = image.crop((x1 + dx, y1 + dy, max(x1 + dx + 1, x2 - dx), max(y1 + dy + 1, y2 - dy)))
    inner_px = _rgb_pixels(inner)
    if not inner_px:
        return False
    gold_fill = sum(1 for r, g, b in inner_px if r >= 200 and g >= 155 and (r - b) >= 65) / len(inner_px)
    white_bg = sum(1 for r, g, b in inner_px if r >= 220 and g >= 220 and b >= 210) / len(inner_px)
    if gold_fill < 0.25 or white_bg > 0.35:
        return False
    # Check top-right corner around the chest circle for the high-saturation red notification badge ('!')
    tr_box = (
        max(0, x1 + bw // 3),
        max(0, y1 - bh // 3),
        min(image.width, x2 + bw // 3),
        min(image.height, y1 + bh // 2),
    )
    if tr_box[2] <= tr_box[0] or tr_box[3] <= tr_box[1]:
        return False
    tr_px = _rgb_pixels(image.crop(tr_box))
    if not tr_px:
        return False
    red_px = sum(1 for r, g, b in tr_px if r >= 180 and g <= 95 and b <= 95 and (r - g) >= 90)
    return red_px >= 15 and (red_px / len(tr_px)) >= 0.012


def _find_leftmost_bar_red_badge(image):
    """Locate leftmost high-saturation red '!' badge inside the daily progress bar chest band (y: 25%-36%)."""
    width, height = image.size
    rgb = image.convert("RGB")
    x_start, x_end = int(width * 0.25), int(width * 0.90)
    y_start, y_end = int(height * 0.25), int(height * 0.36)
    bucket_w = max(24, int(width * 0.04))
    buckets: dict[int, list[tuple[int, int]]] = {}
    for y in range(y_start, y_end, 2):
        for x in range(x_start, x_end, 2):
            r, g, b = rgb.getpixel((x, y))
            if r >= 180 and g <= 95 and b <= 95 and (r - g) >= 90:
                buckets.setdefault(x // bucket_w, []).append((x, y))
    for key in sorted(buckets):
        pts = buckets[key]
        if len(pts) >= 6:
            cx = sum(p[0] for p in pts) // len(pts)
            cy = sum(p[1] for p in pts) // len(pts)
            r = max(24, int(height * 0.032))
            return valid_box(
                [max(int(width * 0.24), cx - int(r * 1.6)), max(0, cy - r // 2),
                 min(width, cx + int(r * 0.5)), min(height, cy + int(r * 1.8))],
                width, height,
            )
    return None


def _verify_single_button_crop(vision, image, coarse_box, max_width_ratio=0.20):
    width, height = image.size
    if not coarse_box:
        return None, None, "", 0.0
    x1, y1, x2, y2 = coarse_box
    bw, bh = x2 - x1, y2 - y1
    pad_x, pad_y = max(44, int(bw * 0.28)), max(44, int(bh * 0.65))
    left = max(0, x1 - pad_x)
    top = max(0, y1 - pad_y)
    right = min(width, x2 + pad_x)
    bottom = min(height, y2 + pad_y)
    crop, cw, ch, c_iw, c_ih = _prepare_crop(image, (left, top, right, bottom))
    prompt = (
        f"读这张单个按钮的局部放大图：先把画面正中央按钮里写着的中文原文抄到 button_text"
        f"（如「领取」「前往」「进行中」「已领取」「本日活跃度已满」）；"
        f"只有当该按钮确为实心黄底黑字且文字正好为「领取」时，精确框住该按钮本身 [左,上,右,下]，否则 box 填 null。"
        f"输入图是 {c_iw}×{c_ih} 像素。输出 JSON。"
    )
    raw, extra_ms = vision.complete(crop, prompt, VERIFY_BUTTON_SCHEMA)
    resp = read_response(raw)
    label = clean_text(resp.get("button_text"))
    refined = button_box(resp.get("box"), c_iw, c_ih, max_width_ratio=0.95, max_height_ratio=0.90)
    local_scaled = scale_box(refined, cw, ch, c_iw, c_ih)
    if not local_scaled:
        return None, label, "\n局部核验：" + raw, extra_ms
    rx1, ry1, rx2, ry2 = local_scaled
    mapped = valid_box([left + rx1, top + ry1, left + rx2, top + ry2], width, height)
    if not mapped or (mapped[2] - mapped[0]) > width * max_width_ratio:
        return None, label, "\n局部核验：" + raw, extra_ms
    if not _has_yellow_button_fill(image, mapped):
        return None, label, "\n局部核验：" + raw + "\n按钮颜色核验：非实心黄底按钮，已拦截", extra_ms
    return mapped, label, "\n局部核验：" + raw, extra_ms


def _verify_single_chest_crop(vision, image, coarse_box):
    width, height = image.size
    if not coarse_box:
        return None, None, "", 0.0
    x1, y1, x2, y2 = coarse_box
    bw, bh = x2 - x1, y2 - y1
    pad_x, pad_y = max(180, bw * 2), max(90, bh)
    left = max(int(width * 0.24), x1 - pad_x)
    top = max(0, y1 - pad_y)
    right = min(width, x2 + pad_x)
    bottom = min(height, y2 + pad_y)
    if right - left < 32 or bottom - top < 32:
        return None, None, "", 0.0
    crop, cw, ch, c_iw, c_ih = _prepare_crop(image, (left, top, right, bottom))
    prompt = (
        f"客观核验这张活跃度礼盒局部放大图，不要猜测图上没有的字：\n"
        f"1. chest_text：照实抄出图中圆圈正下方写着的完整文字或数字。\n"
        f"2. is_claimable：只有当图中存在【实心金黄色圆形底 + 黑色礼盒图标 + 右上角红色感叹号角标】的待领礼盒时填 true；"
        f"如果圆圈是白底或灰底、带橙色或灰色对勾（✓）、灰色未解锁礼盒、或右上角没有红点角标，必须填 false。\n"
        f"3. box：仅当 is_claimable 为 true 时，精确框住那个实心金底且带红点角标的礼盒圆圈本身 [左,上,右,下]；否则填 null。\n"
        f"输入图是 {c_iw}×{c_ih} 像素。输出 JSON。"
    )
    raw, extra_ms = vision.complete(crop, prompt, VERIFY_CHEST_SCHEMA)
    resp = read_response(raw)
    label = clean_text(resp.get("chest_text"))
    is_claimable = resp.get("is_claimable") is True
    if not is_claimable:
        return None, label, "\n礼盒局部核验：" + raw, extra_ms
    refined = button_box(resp.get("box"), c_iw, c_ih, max_width_ratio=0.65, max_height_ratio=0.85, min_side=24)
    local_scaled = scale_box(refined, cw, ch, c_iw, c_ih)
    if not local_scaled:
        return None, label, "\n礼盒局部核验：" + raw, extra_ms
    rx1, ry1, rx2, ry2 = local_scaled
    mapped = valid_box([left + rx1, top + ry1, left + rx2, top + ry2], width, height)
    if not mapped or (mapped[2] - mapped[0]) > width * 0.16 or box_center(mapped)[0] < width * 0.24:
        return None, label, "\n礼盒局部核验：" + raw, extra_ms
    if not _is_claimable_chest_visual(image, mapped):
        return None, label, "\n礼盒局部核验：" + raw + "\n礼盒视觉核验：非实心金底+红点角标，已拦截", extra_ms
    return mapped, label, "\n礼盒局部核验：" + raw, extra_ms


def _has_standalone_claim(texts: str | None) -> bool:
    if not texts:
        return False
    normalized = texts.replace("｜", "|").replace("，", "|").replace(",", "|").replace("、", "|").replace("/", "|")
    tokens = [clean_text(part) for part in normalized.split("|")]
    return any(tok in DAILY_CLAIM_LABELS for tok in tokens if tok)


def _verify_single_menu_tile(vision, image, candidate_box, target_labels):
    width, height = image.size
    x1, y1, x2, y2 = candidate_box
    bw, bh = x2 - x1, y2 - y1
    pad_x, pad_y = max(24, int(bw * 0.25)), max(24, int(bh * 0.25))
    left = max(0, x1 - pad_x)
    top = max(0, y1 - pad_y)
    right = min(width, x2 + pad_x)
    bottom = min(height, y2 + pad_y)
    tile_crop, tcw, tch, t_iw, t_ih = _prepare_crop(image, (left, top, right, bottom))
    verify_prompt = (
        f"读这张单个手机菜单图标方格的局部放大图：\n"
        f"1. button_text：照实抄出画面正中央这个图标方格下方写着的中文名称（如「指南」「短信」「编队」「合成」「委托」「背包」）。\n"
        f"2. box：只有当该方格文字确为「指南」或「星际和平指南」时，精确框住该完整图标方格 [左,上,右,下]；若是其他名称则 box 填 null。\n"
        f"输入图是 {t_iw}×{t_ih} 像素。输出 JSON。"
    )
    verify_raw, verify_ms = vision.complete(tile_crop, verify_prompt, VERIFY_BUTTON_SCHEMA)
    vresp = read_response(verify_raw)
    vlabel = clean_text(vresp.get("button_text"))
    vbox = button_box(vresp.get("box"), t_iw, t_ih, max_width_ratio=0.95, max_height_ratio=0.95, min_side=24)
    vscaled = scale_box(vbox, tcw, tch, t_iw, t_ih)
    mapped = (valid_box([left + vscaled[0], top + vscaled[1], left + vscaled[2], top + vscaled[3]], width, height)
              if vscaled else None)
    if vlabel in target_labels and mapped and (mapped[2] - mapped[0]) <= width * 0.16 and (mapped[3] - mapped[1]) <= height * 0.22:
        return mapped, vlabel, "\n单格核验：" + verify_raw, verify_ms
    return None, vlabel, "\n单格核验：" + verify_raw, verify_ms


def _locate_and_verify_guide_tile(vision, image, route_raw, duration, heading, hint_fn):
    width, height = image.size
    target_labels = {"指南", "星际和平指南"}
    # 裁剪右侧手机菜单面板（x: 58%-98%, y: 18%-96%），避免左侧角色立绘稀释小格分辨率
    menu_region = (int(width * 0.58), int(height * 0.18), int(width * 0.98), int(height * 0.96))
    menu_crop, mcw, mch, m_iw, m_ih = _prepare_crop(image, menu_region)
    locate_prompt = (
        f"定位这张手机右侧菜单面板中文字正好写着「指南」或「星际和平指南」的图标方格"
        f"（仔细核对格内下方文字确为「指南」，绝不要框到上方相邻的「短信」、下方相邻的「编队」或右侧相邻格子），"
        f"只框住「指南」那一个图标方格本身。"
        f"输入图是 {m_iw}×{m_ih} 像素，左上角是 (0,0)，返回边界 box=[左,上,右,下]。找不到返回 null。"
    )
    located_raw, extra_ms = vision.complete(menu_crop, locate_prompt, LOCATION_SCHEMA)
    raw = route_raw + "\n右侧菜单定位指南：" + located_raw
    duration = round(duration + extra_ms, 1)
    box = button_box(read_response(located_raw).get("box"), m_iw, m_ih,
                     max_width_ratio=0.45, max_height_ratio=0.35, min_side=24)
    scaled_local = scale_box(box, mcw, mch, m_iw, m_ih)
    coarse_tile = (valid_box([menu_region[0] + scaled_local[0], menu_region[1] + scaled_local[1],
                              menu_region[0] + scaled_local[2], menu_region[1] + scaled_local[3]], width, height)
                   if scaled_local else None)
    if not coarse_tile:
        return _make_observation("unknown", None, duration, raw, None, "main_menu", heading, hint_fn)

    # 先紧裁剪单格做文字核验（无邻格干扰）
    verified_box, vlabel, vraw, vms = _verify_single_menu_tile(vision, image, coarse_tile, target_labels)
    raw += vraw
    duration = round(duration + vms, 1)
    if verified_box:
        return _make_observation("entry", verified_box, duration, raw, vlabel, "main_menu", heading, hint_fn)

    # 若首轮粗框偏行（如误框到上方「短信」或下方「编队」），展开 3×3 邻域重定位再做单格核验
    x1, y1, x2, y2 = coarse_tile
    bw, bh = x2 - x1, y2 - y1
    pad_x, pad_y = max(180, int(bw * 1.4)), max(220, int(bh * 1.8))
    left = max(int(width * 0.56), x1 - pad_x)
    top = max(int(height * 0.14), y1 - pad_y)
    right = min(width, x2 + pad_x)
    bottom = min(height, y2 + pad_y)
    nb_crop, ncw, nch, n_iw, n_ih = _prepare_crop(image, (left, top, right, bottom))
    avoid = f"（刚才误框到了「{vlabel}」，请避开它）" if vlabel else ""
    retry_prompt = (
        f"在这张手机菜单局部放大图中，重新定位文字正好写着「指南」或「星际和平指南」的图标方格{avoid}，"
        f"只框住「指南」那一个完整方格本身。输入图是 {n_iw}×{n_ih} 像素，返回 box=[左,上,右,下]，找不到返回 null。"
    )
    retry_raw, retry_ms = vision.complete(nb_crop, retry_prompt, LOCATION_SCHEMA)
    raw += "\n邻域重定位指南：" + retry_raw
    duration = round(duration + retry_ms, 1)
    rbox = button_box(read_response(retry_raw).get("box"), n_iw, n_ih,
                      max_width_ratio=0.75, max_height_ratio=0.75, min_side=24)
    rscaled = scale_box(rbox, ncw, nch, n_iw, n_ih)
    recovered = (valid_box([left + rscaled[0], top + rscaled[1], left + rscaled[2], top + rscaled[3]], width, height)
                 if rscaled else None)
    if recovered:
        verified_box, vlabel, vraw, vms = _verify_single_menu_tile(vision, image, recovered, target_labels)
        raw += vraw
        duration = round(duration + vms, 1)
        if verified_box:
            return _make_observation("entry", verified_box, duration, raw, vlabel, "main_menu", heading, hint_fn)
    return _make_observation("unknown", None, duration, raw, vlabel, "main_menu", heading, hint_fn)


def _observe_daily_training(vision, image, model_image, iw, ih, route_raw, duration, heading, scene, hint_fn):
    width, height = image.size

    if scene == "reward_popup" or (heading and any(word in heading for word in REWARD_POPUP_TITLES)):
        return _observe_reward_popup(vision, image, model_image, iw, ih, route_raw, duration, heading, hint_fn)

    if scene == "main_menu":
        return _locate_and_verify_guide_tile(vision, image, route_raw, duration, heading, hint_fn)

    if heading and any(word in heading for word in DAILY_FORBIDDEN_TITLES):
        return _make_observation("unknown", None, duration, route_raw, None, "other_ui", heading, hint_fn)

    if not heading or not any(word in heading for word in DAILY_TITLE_KEYWORDS):
        return _make_observation("unknown", None, duration, route_raw, None,
                                 scene if scene in SCENES else "other_ui", heading, hint_fn)

    # 阶段 2A：在底部按钮带（y: 56%-86%）从左到右逐格读取最多 4 个按钮文字，精准识别黄底「领取」
    card_region = (int(width * 0.10), int(height * 0.56), int(width * 0.90), int(height * 0.86))
    card_crop, ccw, cch, c_iw, c_ih = _prepare_crop(image, card_region)
    card_prompt = (
        f"只看画面底部横排的任务卡片按钮，从左到右逐格核对，严禁脑补或重复输出：\n"
        f"1. button_texts：底部最多 4 个按钮，按从左到右把各按钮文字用「|」隔开，最多输出 4 个词即结束（如「前往」「进行中」「已领取」「本日活跃度已满」「领取」）。\n"
        f"2. has_claim：仅当其中存在【实心亮黄底、黑字且文字正好是「领取」】的按钮时填 true（「已领取」「前往」「进行中」「本日活跃度已满」，以及卡片黄框但白底「前往」一律填 false）。\n"
        f"3. box：仅当 has_claim 为 true 时，框住最左侧第一个实心黄底「领取」按钮本身 [左,上,右,下]（只框单个黄色按钮）；否则填 null。\n"
        f"输入图是 {c_iw}×{c_ih} 像素，左上角是 (0,0)。输出 JSON。"
    )
    card_raw, card_ms = vision.complete(card_crop, card_prompt, DAILY_CARD_SCHEMA)
    raw = route_raw + "\n实训卡片观察：" + card_raw
    duration = round(duration + card_ms, 1)
    card_resp = read_response(card_raw)
    texts = card_resp.get("button_texts") if isinstance(card_resp.get("button_texts"), str) else None
    has_claim = _has_standalone_claim(texts) if texts else (card_resp.get("has_claim") is True)
    if has_claim:
        candidate_boxes = []
        first_box = button_box(card_resp.get("box"), c_iw, c_ih, max_width_ratio=0.28, max_height_ratio=0.45, min_side=16)
        if first_box is not None:
            candidate_boxes.append(first_box)
        for attempt in range(2):
            if attempt == 0 and candidate_boxes:
                local_box = candidate_boxes[0]
            else:
                retry_prompt = (
                    f"定位图中最左侧第一个【实心黄底黑字、文字正好写着「领取」】的单个圆角按钮"
                    f"（绝对不要框选「已领取」、白底「前往」、「进行中」或「本日活跃度已满」）。"
                    f"输入图是 {c_iw}×{c_ih} 像素，返回 box=[左,上,右,下]，找不到填 null。"
                )
                loc_raw, loc_ms = vision.complete(card_crop, retry_prompt, LOCATION_SCHEMA)
                raw += "\n重定位领取：" + loc_raw
                duration = round(duration + loc_ms, 1)
                local_box = button_box(read_response(loc_raw).get("box"), c_iw, c_ih,
                                       max_width_ratio=0.28, max_height_ratio=0.45, min_side=16)
            scaled_local = scale_box(local_box, ccw, cch, c_iw, c_ih)
            mapped = (valid_box([card_region[0] + scaled_local[0], card_region[1] + scaled_local[1],
                                 card_region[0] + scaled_local[2], card_region[1] + scaled_local[3]], width, height)
                      if scaled_local else None)
            if mapped and (mapped[2] - mapped[0]) <= width * 0.20:
                refined, verified_label, verify_raw, verify_ms = _verify_single_button_crop(
                    vision, image, mapped, max_width_ratio=0.20
                )
                raw += verify_raw
                duration = round(duration + verify_ms, 1)
                if verified_label in DAILY_CLAIM_LABELS and refined:
                    return _make_observation("card_claimable", refined, duration, raw, verified_label,
                                             "daily_training", heading, hint_fn)
            if attempt == 0 and not candidate_boxes:
                break

    # 阶段 2B：无可用黄色「领取」卡片 → 在上方活跃度条区域（y: 18%-46%，正常宽长比）检查礼盒与 500 终态
    bar_region = (int(width * 0.11), int(height * 0.18), int(width * 0.90), int(height * 0.46))
    bar_crop, bcw, bch, b_iw, b_ih = _prepare_crop(image, bar_region)
    bar_prompt = (
        f"只看图中的每日实训活跃度进度条（含左侧圆形大数字与右侧 100-500 五个礼盒圆圈），客观回答：\n"
        f"1. activity：读出最左侧圆形徽章里显示的大号当前活跃度数字（如 0、100、200、300、400、500）。\n"
        f"2. claimable_label：检查 100-500 五个礼盒节点中，是否存在【实心金黄色圆形底 + 黑色礼盒 + 右上角红点感叹号】的待领礼盒？"
        f"若存在，把最左侧那个待领礼盒下方的文字或数字抄到 claimable_label；"
        f"若全部礼盒都是白底橙色对勾（✓）、灰色对勾「已领」或灰色未解锁礼盒（没有任何带红点的实心金色礼盒），claimable_label 必须填 null。\n"
        f"3. box：仅当 claimable_label 不为 null 时，框住最左侧那个带红点的实心金色礼盒圆圈本身 [左,上,右,下]；否则填 null。\n"
        f"输入图是 {b_iw}×{b_ih} 像素，左上角是 (0,0)。输出 JSON。"
    )
    bar_raw, bar_ms = vision.complete(bar_crop, bar_prompt, DAILY_BAR_SCHEMA)
    raw += "\n活跃度条观察：" + bar_raw
    duration = round(duration + bar_ms, 1)
    bar_resp = read_response(bar_raw)
    activity = bar_resp.get("activity")
    claimable_label = clean_text(bar_resp.get("claimable_label"))
    if claimable_label and "已领" in claimable_label:
        claimable_label = None
    badge_hint = _find_leftmost_bar_red_badge(image) if (activity is None or (isinstance(activity, int) and activity >= 100)) else None

    if (claimable_label or badge_hint) and (activity is None or (isinstance(activity, int) and activity >= 100)):
        cbox = button_box(bar_resp.get("box"), b_iw, b_ih, max_width_ratio=0.22, max_height_ratio=0.75, min_side=16)
        scaled_bar = scale_box(cbox, bcw, bch, b_iw, b_ih)
        coarse_chest = (valid_box([bar_region[0] + scaled_bar[0], bar_region[1] + scaled_bar[1],
                                   bar_region[0] + scaled_bar[2], bar_region[1] + scaled_bar[3]], width, height)
                        if scaled_bar else None)
        if coarse_chest and box_center(coarse_chest)[0] < width * 0.24:
            coarse_chest = None
        if coarse_chest is None and claimable_label and badge_hint is not None:
            chests_region = (int(width * 0.24), int(height * 0.18), int(width * 0.90), int(height * 0.46))
            chests_crop, hcw, hch, h_iw, h_ih = _prepare_crop(image, chests_region)
            loc_prompt = (
                f"定位这条活跃度节点上最左侧一个【实心金黄色圆形底 + 右上角红点感叹号、下方标着「{claimable_label}」】的待领礼盒圆圈"
                f"（不要框选白底橙色对勾或灰色未解锁圆圈）。输入图是 {h_iw}×{h_ih} 像素，返回 box=[左,上,右,下]，找不到填 null。"
            )
            loc_raw, loc_ms = vision.complete(chests_crop, loc_prompt, LOCATION_SCHEMA)
            raw += "\n定位礼盒：" + loc_raw
            duration = round(duration + loc_ms, 1)
            cbox = button_box(read_response(loc_raw).get("box"), h_iw, h_ih,
                              max_width_ratio=0.25, max_height_ratio=0.75, min_side=16)
            scaled_h = scale_box(cbox, hcw, hch, h_iw, h_ih)
            coarse_chest = (valid_box([chests_region[0] + scaled_h[0], chests_region[1] + scaled_h[1],
                                       chests_region[0] + scaled_h[2], chests_region[1] + scaled_h[3]], width, height)
                            if scaled_h else None)

        candidates = []
        if coarse_chest and (coarse_chest[2] - coarse_chest[0]) <= width * 0.16:
            candidates.append(coarse_chest)
        if badge_hint is not None:
            if not candidates or math.hypot(box_center(candidates[0])[0] - box_center(badge_hint)[0],
                                            box_center(candidates[0])[1] - box_center(badge_hint)[1]) > width * 0.04:
                candidates.append(badge_hint)

        for cand in candidates:
            refined_chest, chest_label, verify_raw, verify_ms = _verify_single_chest_crop(vision, image, cand)
            raw += verify_raw
            duration = round(duration + verify_ms, 1)
            if refined_chest:
                return _make_observation("chest_claimable", refined_chest, duration, raw,
                                         chest_label or claimable_label or "活跃度礼盒",
                                         "daily_training", heading, hint_fn)
    if isinstance(activity, int) and activity >= 500:
        return _make_observation("daily_completed", None, duration, raw, None, "daily_training", heading, hint_fn)
    return _make_observation("unknown", None, duration, raw, None, "daily_training", heading, hint_fn)


def observe_image(vision, image, task, profile="delegation", action_hint_fn=None):
    model_image, iw, ih = prepare_model_image(image)
    route_raw, duration = vision.complete(model_image, ROUTE_PROMPT, ROUTER_SCHEMA)
    route = read_response(route_raw)
    heading = clean_text(route.get("heading"))
    scene = route.get("scene")
    if profile == "delegation":
        return _observe_delegation(vision, image, model_image, iw, ih, task, route_raw, duration,
                                   heading, scene, action_hint_fn)
    if profile == "hsr_delegation_sim":
        if heading and any(word in heading for word in NON_DELEGATION_TITLES):
            return _make_observation("unknown", None, duration, route_raw, None, "other_ui", heading, action_hint_fn)
        is_world_heading = bool(heading and (heading in ("手机", "手机菜单") or "委托终端" in heading))
        if scene == "world_or_battle" or is_world_heading:
            return observe_world_entry(vision, image, model_image, iw, ih, route_raw, duration, heading, action_hint_fn)
        return _observe_delegation(vision, image, model_image, iw, ih, task, route_raw, duration,
                                   heading, scene, action_hint_fn)
    if profile == "daily_training":
        return _observe_daily_training(vision, image, model_image, iw, ih, route_raw, duration,
                                       heading, scene, action_hint_fn)
    raise ValueError(f"未实现的观察 profile：{profile}")


def ask_vision(vision, image, task):
    return observe_image(vision, image, task, profile="delegation")
