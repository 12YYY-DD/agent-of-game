import random

from PIL import Image, ImageDraw, ImageFont

from observer import inside


FONT_REGULAR = "C:/Windows/Fonts/msyh.ttc"
FONT_BOLD = "C:/Windows/Fonts/msyhbd.ttc"

DAILY_TASKS = (
    ("登录游戏", 100),
    ("派遣委托或收取1次委托奖励", 100),
    ("累计消耗120点开拓力", 200),
    ("累计消灭20个敌人", 100),
    ("使用1次「万能合成机」", 100),
    ("使用支援角色获得战斗胜利1次", 200),
)


def _font(size, bold=False):
    path = FONT_BOLD if bold else FONT_REGULAR
    try:
        return ImageFont.truetype(path, max(12, int(round(size))))
    except OSError:
        return ImageFont.truetype(FONT_REGULAR, max(12, int(round(size))))


class DailyTrainingSimulator:
    """16:10 Interastral Peace Guide · Daily Training simulator with multi-card + chest self-loop."""

    state_captions = {
        "entry": "手机主菜单 (找指南)",
        "card_claimable": "每日实训 (2卡+1礼盒)",
        "chest_claimable": "每日实训 (仅礼盒待领)",
        "reward": "获得物品弹窗",
        "daily_completed": "500活跃度已完成",
        "other_tab": "生存索引页签 (负样本)",
    }

    def __init__(self, width=1760, height=1100):
        self.width = width
        self.height = height
        self.state = "entry"
        self.seed = 0
        self.alt_held = False
        self.activity = 400
        self.chests_claimed: set[int] = {100, 200, 300, 400}
        self.cards: list[dict] = []
        self.selected_card_idx: int | None = None
        self.other_tab_title = "生存索引"
        self._image = None
        self.target_box = None
        self.traps: list[tuple[tuple[int, int, int, int], str, str]] = []
        self.reset("entry", 0)

    def _sx(self, ratio: float) -> int:
        return round(self.width * ratio)

    def _sy(self, ratio: float) -> int:
        return round(self.height * ratio)

    def _box(self, x1: float, y1: float, x2: float, y2: float) -> tuple[int, int, int, int]:
        return (self._sx(x1), self._sy(y1), self._sx(x2), self._sy(y2))

    def _default_cards_for_loop(self, rng: random.Random):
        return [
            {"title": "登录游戏", "points": 100, "status": "claimable"},
            {"title": "派遣委托或收取1次委托奖励", "points": 100, "status": "goto"},
            {"title": "累计消耗120点开拓力", "points": 100, "status": "claimable"},
            {"title": "累计消灭20个敌人", "points": 100, "status": rng.choice(("in_progress", "goto"))},
        ]

    def reset(self, state: str, seed: int, **options):
        self.seed = seed
        self.alt_held = False
        rng = random.Random(seed + 19)
        self.other_tab_title = options.get("other_tab_title", "生存索引")
        self.selected_card_idx = options.get("selected_card_idx", None)

        if state == "entry":
            self.state = "entry"
            self.activity = options.get("activity", 400)
            self.chests_claimed = set(options.get("chests_claimed", {100, 200, 300, 400}))
            self.cards = options.get("cards") or self._default_cards_for_loop(rng)
        elif state == "card_claimable":
            self.state = "card_claimable"
            self.activity = options.get("activity", 400)
            self.chests_claimed = set(options.get("chests_claimed", {100, 200, 300, 400}))
            self.cards = options.get("cards") or self._default_cards_for_loop(rng)
        elif state == "chest_claimable":
            self.state = "chest_claimable"
            self.activity = options.get("activity", 500)
            self.chests_claimed = set(options.get("chests_claimed", {100, 200, 300, 400}))
            self.cards = options.get("cards") or [
                {"title": "登录游戏", "points": 100, "status": "claimed"},
                {"title": "派遣委托或收取1次委托奖励", "points": 100, "status": "goto"},
                {"title": "累计消耗120点开拓力", "points": 200, "status": "claimed"},
                {"title": "累计消灭20个敌人", "points": 100, "status": "in_progress"},
            ]
        elif state == "reward":
            self.state = "reward"
            self.activity = options.get("activity", 500)
            self.chests_claimed = set(options.get("chests_claimed", {100, 200, 300, 400, 500}))
            self.cards = options.get("cards") or [
                {"title": "登录游戏", "points": 100, "status": "claimed"},
                {"title": "派遣委托或收取1次委托奖励", "points": 100, "status": "claimed"},
                {"title": "累计消耗120点开拓力", "points": 200, "status": "claimed"},
                {"title": "累计消灭20个敌人", "points": 100, "status": "goto"},
            ]
        elif state == "daily_completed":
            self.state = "daily_completed"
            self.activity = 500
            self.chests_claimed = {100, 200, 300, 400, 500}
            self.cards = options.get("cards") or [
                {"title": "登录游戏", "points": 100, "status": "claimed"},
                {"title": "派遣委托或收取1次委托奖励", "points": 100, "status": "claimed"},
                {"title": "累计消耗120点开拓力", "points": 200, "status": "claimed"},
                {"title": "累计消灭20个敌人", "points": 100, "status": "claimed"},
            ]
        elif state == "unfinished_no_claim":
            self.state = "unknown"
            self.activity = options.get("activity", 0)
            self.chests_claimed = set()
            self.cards = options.get("cards") or [
                {"title": "使用支援角色并获得战斗胜利1次", "points": 200, "status": "in_progress"},
                {"title": "使用1次「万能合成机」", "points": 100, "status": "goto"},
                {"title": "累计消耗120点开拓力", "points": 200, "status": "goto"},
                {"title": "累计消灭20个敌人", "points": 100, "status": "goto"},
            ]
            self.selected_card_idx = 2
        else:
            self.state = "other_tab"
            self.activity = 0
            self.chests_claimed = set()
            self.cards = []
        self._render_state()

    def wants_cursor_hidden(self) -> bool:
        return False

    def is_cursor_visible(self, now: float, alt_held: bool) -> bool:
        return True

    def on_alt_press(self):
        self.alt_held = True

    def on_alt_release(self):
        self.alt_held = False

    def render(self) -> Image.Image:
        return self._image.copy()

    def _compute_daily_state(self) -> str:
        if any(card["status"] == "claimable" for card in self.cards):
            return "card_claimable"
        if any(threshold <= self.activity and threshold not in self.chests_claimed
               for threshold in (100, 200, 300, 400, 500)):
            return "chest_claimable"
        if self.activity >= 500:
            return "daily_completed"
        return "unknown"

    def _draw_main_menu(self, draw: ImageDraw.ImageDraw):
        w, h = self.width, self.height
        draw.rectangle((0, 0, w, h), fill=(30, 36, 52))
        panel = self._box(0.655, 0.0, 0.96, 1.0)
        draw.rectangle(panel, fill=(28, 35, 50), outline=(112, 132, 166), width=2)
        header = self._box(0.672, 0.025, 0.942, 0.215)
        draw.rounded_rectangle(header, radius=12, fill=(44, 58, 86), outline=(180, 168, 126), width=2)
        draw.text((header[0] + 22, header[1] + 20), "UID 100000001", font=_font(h * 0.018), fill="#d5e2f5")
        draw.text((header[0] + 22, header[1] + 56), "星穹列车 · 均衡等级 6",
                  font=_font(h * 0.023, True), fill="#ffffff")
        draw.text((header[0] + 22, header[3] - 34), "开拓等级 70", font=_font(h * 0.019), fill="#f0d998")

        grid_labels = [
            ("商店", "好友", "委托"),
            ("合成", "成就", "短信"),
            ("指南", "背包", "角色"),
        ]
        rng = random.Random(self.seed + 53)
        jitter_y = rng.uniform(-0.010, 0.010)
        start_x, start_y = 0.676, 0.255
        tile_w, tile_h = 0.078, 0.115
        gap_x, gap_y = 0.012, 0.016
        self.target_box = None
        self.traps = []
        for r_idx, row in enumerate(grid_labels):
            for c_idx, label in enumerate(row):
                x1 = start_x + c_idx * (tile_w + gap_x)
                y1 = start_y + jitter_y + r_idx * (tile_h + gap_y)
                box = self._box(x1, y1, x1 + tile_w, y1 + tile_h)
                draw.rounded_rectangle(box, radius=8, fill=(43, 52, 72), outline=(88, 102, 130), width=2)
                cx = (box[0] + box[2]) // 2
                cy = box[1] + int((box[3] - box[1]) * 0.36)
                ir = max(10, int((box[2] - box[0]) * 0.18))
                draw.rounded_rectangle((cx - ir, cy - ir, cx + ir, cy + ir), radius=6,
                                       fill=(210, 218, 232), outline="#ffffff", width=1)
                draw.text((cx, box[3] - int((box[3] - box[1]) * 0.22)), label,
                          font=_font(h * 0.021, True), fill="#f4f7fc", anchor="mm")
                if label == "指南":
                    self.target_box = box
                else:
                    self.traps.append((box, "other_tab", f"误点相邻图标「{label}」"))

    def _draw_daily_board(self, draw: ImageDraw.ImageDraw):
        w, h = self.width, self.height
        draw.rectangle((0, 0, w, h), fill=(42, 34, 48))
        # Top-left title: 星际和平指南 / 每日实训 (matching real HSR 16_42_44.png)
        draw.rounded_rectangle(self._box(0.022, 0.040, 0.048, 0.082), radius=5, fill="#d8b972")
        draw.text((self._sx(0.056), self._sy(0.046)), "星际和平指南", font=_font(h * 0.017), fill="#d8cfbd")
        draw.text((self._sx(0.056), self._sy(0.068)), "每日实训", font=_font(h * 0.027, True), fill="#ffffff")

        # Main tablet container
        tablet = self._box(0.115, 0.185, 0.885, 0.862)
        draw.rounded_rectangle(tablet, radius=16, fill=(238, 239, 242), outline=(22, 24, 28), width=6)
        # Top dark tab bar
        tab_bar = self._box(0.118, 0.188, 0.882, 0.258)
        draw.rectangle(tab_bar, fill=(32, 34, 40))
        tab_labels = ("每日实训", "生存索引", "模拟宇宙", "逐光捡金")
        for idx, tlabel in enumerate(tab_labels):
            tx1 = 0.155 + idx * 0.088
            tbox = self._box(tx1, 0.190, tx1 + 0.082, 0.258)
            fill = (242, 243, 246) if idx == 0 else (40, 42, 50)
            fg = "#1d2028" if idx == 0 else "#b5bac6"
            draw.rectangle(tbox, fill=fill)
            draw.text(((tbox[0] + tbox[2]) // 2, (tbox[1] + tbox[3]) // 2), tlabel,
                      font=_font(h * 0.017, True), fill=fg, anchor="mm")

        # Activity progress bar (0 .. 100..500)
        bar_bg = self._box(0.145, 0.275, 0.858, 0.365)
        draw.rounded_rectangle(bar_bg, radius=16, fill=(246, 247, 249), outline=(212, 215, 222), width=2)
        # Flame badge with current activity score
        badge_cx, badge_cy, badge_r = self._sx(0.178), self._sy(0.320), self._sy(0.044)
        draw.ellipse((badge_cx - badge_r, badge_cy - badge_r, badge_cx + badge_r, badge_cy + badge_r),
                     fill=(248, 245, 238), outline=(196, 178, 146), width=3)
        draw.text((badge_cx, badge_cy), str(self.activity),
                  font=_font(h * 0.030, True), fill="#2a241c", anchor="mm")

        track_y = self._sy(0.312)
        track_x1, track_x2 = self._sx(0.228), self._sx(0.835)
        draw.line((track_x1, track_y, track_x2, track_y), fill=(205, 209, 216), width=6)
        fill_ratio = min(1.0, max(0.0, self.activity / 500.0))
        if fill_ratio > 0:
            draw.line((track_x1, track_y, int(track_x1 + (track_x2 - track_x1) * fill_ratio), track_y),
                      fill="#e8b848", width=6)

        self.target_box = None
        self.traps = []
        first_chest_box = None
        for idx, threshold in enumerate((100, 200, 300, 400, 500)):
            nx = 0.332 + idx * 0.125
            cx, cy = self._sx(nx), track_y
            r = self._sy(0.029)
            chest_box = (cx - r - 6, cy - r - 6, cx + r + 6, cy + r + 18)
            claimed = threshold in self.chests_claimed
            claimable = threshold <= self.activity and not claimed
            if claimable:
                # Prominent glowing golden claimable chest!
                draw.ellipse((cx - r - 6, cy - r - 6, cx + r + 6, cy + r + 6),
                             fill="#fff1b8", outline="#f0a820", width=4)
                draw.rounded_rectangle((cx - r // 2, cy - r // 2, cx + r // 2, cy + r // 2),
                                       radius=5, fill="#f5b832", outline="#8c5408", width=2)
                draw.text((cx, cy), "礼", font=_font(h * 0.020, True), fill="#2a1904", anchor="mm")
                # Red notification dot
                draw.ellipse((cx + r - 6, cy - r - 4, cx + r + 8, cy - r + 10), fill="#e54040")
                draw.text((cx, cy + r + 16), f"{threshold} 可领",
                          font=_font(h * 0.016, True), fill="#c47808", anchor="mm")
                if first_chest_box is None:
                    first_chest_box = chest_box
            elif claimed:
                draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill="#dce4ec", outline="#9aa7b8", width=2)
                draw.line([(cx - r // 3, cy), (cx - r // 10, cy + r // 3), (cx + r // 3, cy - r // 3)],
                          fill="#4a647c", width=4)
                draw.text((cx, cy + r + 16), f"{threshold} 已领",
                          font=_font(h * 0.015), fill="#828a94", anchor="mm")
            else:
                draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill="#e8eaee", outline="#c2c7d0", width=2)
                draw.rounded_rectangle((cx - r // 3, cy - r // 3, cx + r // 3, cy + r // 3),
                                       radius=4, fill="#9ca4b0")
                draw.text((cx, cy + r + 16), str(threshold),
                          font=_font(h * 0.016), fill="#7e8490", anchor="mm")

        # Bottom horizontal row of 4 task cards
        first_claim_box = None
        for idx, card in enumerate(self.cards[:4]):
            cx1 = 0.145 + idx * 0.180
            cbox = self._box(cx1, 0.388, cx1 + 0.160, 0.785)
            border_color = "#e8a825" if idx == self.selected_card_idx else "#d0d4dc"
            border_w = 4 if idx == self.selected_card_idx else 2
            draw.rounded_rectangle(cbox, radius=10, fill="#f7f6f2", outline=border_color, width=border_w)

            # Progress tag at top of card
            prog_text = "进度 1 / 1" if card["status"] in ("claimable", "claimed") else "进度 0 / 1"
            pbox = (cbox[0] + 10, cbox[1] + 10, cbox[0] + 118, cbox[1] + 40)
            draw.rounded_rectangle(pbox, radius=4, fill="#e7dcc8")
            draw.text(((pbox[0] + pbox[2]) // 2, (pbox[1] + pbox[3]) // 2), prog_text,
                      font=_font(h * 0.016, True), fill="#4a4236", anchor="mm")

            # Task title (wrap simple if long)
            title = card["title"]
            line1 = title[:9]
            line2 = title[9:]
            draw.text((cbox[0] + 16, cbox[1] + 58), line1, font=_font(h * 0.021, True), fill="#24262c")
            if line2:
                draw.text((cbox[0] + 16, cbox[1] + 92), line2, font=_font(h * 0.021, True), fill="#24262c")

            # Activity reward display
            mid_x = (cbox[0] + cbox[2]) // 2
            draw.text((mid_x, cbox[1] + int((cbox[3] - cbox[1]) * 0.62)), f"+{card['points']}",
                      font=_font(h * 0.028, True), fill="#4a3e2c", anchor="mm")
            draw.text((mid_x, cbox[1] + int((cbox[3] - cbox[1]) * 0.70)), "活跃度",
                      font=_font(h * 0.016), fill="#7c7264", anchor="mm")

            # Dark bottom strip on card
            strip = (cbox[0] + 2, cbox[3] - int((cbox[3] - cbox[1]) * 0.23), cbox[2] - 2, cbox[3] - 2)
            draw.rounded_rectangle(strip, radius=8, fill="#383432")
            btn = (strip[0] + 24, strip[1] + 20, strip[2] - 24, strip[3] - 20)
            status = card["status"]
            if status == "claimable":
                # Yellow pill button "领取" (~12-13% of screen width, well under 20%!)
                draw.rounded_rectangle(btn, radius=22, fill="#f5ca56", outline="#ffe694", width=2)
                draw.text(((btn[0] + btn[2]) // 2, (btn[1] + btn[3]) // 2), "领取",
                          font=_font(h * 0.022, True), fill="#1b1810", anchor="mm")
                if first_claim_box is None:
                    first_claim_box = btn
            elif status == "goto":
                # White pill button "前往" (TRAP!)
                draw.rounded_rectangle(btn, radius=22, fill="#eaedf2", outline="#c6ccd4", width=2)
                draw.text(((btn[0] + btn[2]) // 2, (btn[1] + btn[3]) // 2), "前往",
                          font=_font(h * 0.022, True), fill="#20242c", anchor="mm")
                self.traps.append((btn, "other_tab", "误点「前往」按钮"))
            elif status == "claimed":
                draw.text(((strip[0] + strip[2]) // 2, (strip[1] + strip[3]) // 2), "已领取",
                          font=_font(h * 0.021, True), fill="#9aa0a8", anchor="mm")
            else:
                draw.text(((strip[0] + strip[2]) // 2, (strip[1] + strip[3]) // 2), "进行中",
                          font=_font(h * 0.021, True), fill="#c8b688", anchor="mm")

        draw.text((self._sx(0.855), self._sy(0.822)), "刷新时间 11小时17分钟",
                  font=_font(h * 0.019), fill="#383a40", anchor="rm")

        # Priority: card_claimable first, then chest_claimable
        if first_claim_box is not None:
            self.target_box = first_claim_box
        elif first_chest_box is not None:
            self.target_box = first_chest_box
        else:
            self.target_box = None

    def _draw_reward_popup(self, draw: ImageDraw.ImageDraw):
        w, h = self.width, self.height
        draw.rectangle((0, 0, w, h), fill=(36, 36, 42))
        cx = w // 2
        draw.polygon([(cx, self._sy(0.06)), (cx + 28, self._sy(0.085)), (cx + 28, self._sy(0.115)),
                      (cx, self._sy(0.14)), (cx - 28, self._sy(0.115)), (cx - 28, self._sy(0.085))],
                     outline="#e6c97a", width=3)
        draw.text((cx, self._sy(0.168)), "获得物品", font=_font(h * 0.030, True), fill="#f3e1b2", anchor="mm")
        self.traps = []
        for idx, (name, qty) in enumerate((("星琼", "60"), ("里程", "200"), ("信用点", "5000"))):
            x1 = 0.365 + idx * 0.098
            card = self._box(x1, 0.435, x1 + 0.076, 0.575)
            draw.rounded_rectangle(card, radius=8, fill=(68, 72, 118), outline=(218, 198, 138), width=2)
            draw.text(((card[0] + card[2]) // 2, card[3] - 24), qty,
                      font=_font(h * 0.020, True), fill="#ffffff", anchor="mm")
            draw.text(((card[0] + card[2]) // 2, card[3] + 22), name,
                      font=_font(h * 0.017), fill="#d8dce2", anchor="mm")
            self.traps.append((card, "other_tab", f"误点「获得物品」中部道具「{name}」"))
        close_box = self._box(0.415, 0.688, 0.585, 0.742)
        draw.text(((close_box[0] + close_box[2]) // 2, (close_box[1] + close_box[3]) // 2),
                  "点击空白处关闭", font=_font(h * 0.024, True), fill="#eef2f6", anchor="mm")
        self.target_box = close_box

    def _draw_other_tab(self, draw: ImageDraw.ImageDraw):
        w, h = self.width, self.height
        draw.rectangle((0, 0, w, h), fill=(32, 34, 46))
        draw.text((self._sx(0.056), self._sy(0.046)), "星际和平指南", font=_font(h * 0.017), fill="#d8cfbd")
        draw.text((self._sx(0.056), self._sy(0.068)), self.other_tab_title,
                  font=_font(h * 0.028, True), fill="#ffffff")
        panel = self._box(0.14, 0.18, 0.86, 0.84)
        draw.rounded_rectangle(panel, radius=14, fill=(44, 48, 64), outline=(120, 132, 160), width=3)
        cx = (panel[0] + panel[2]) // 2
        draw.text((cx, self._sy(0.36)), f"星际和平指南 · {self.other_tab_title}",
                  font=_font(h * 0.034, True), fill="#f2f4f8", anchor="mm")
        draw.text((cx, self._sy(0.48)), "此页面不属于每日实训，请停止操作。",
                  font=_font(h * 0.023), fill="#c4ccd8", anchor="mm")
        # Distractor button "传送"
        btn = self._box(0.68, 0.70, 0.81, 0.77)
        draw.rounded_rectangle(btn, radius=20, fill="#e8ecf2")
        draw.text(((btn[0] + btn[2]) // 2, (btn[1] + btn[3]) // 2), "传送",
                  font=_font(h * 0.022, True), fill="#1b1e24", anchor="mm")
        self.target_box = None
        self.traps = [(btn, "other_tab", "误点非实训页签按钮")]

    def _render_state(self):
        img = Image.new("RGB", (self.width, self.height), (24, 24, 30))
        draw = ImageDraw.Draw(img)
        if self.state == "entry":
            self._draw_main_menu(draw)
        elif self.state in ("card_claimable", "chest_claimable", "daily_completed", "unknown"):
            self._draw_daily_board(draw)
        elif self.state == "reward":
            self._draw_reward_popup(draw)
        else:
            self._draw_other_tab(draw)
        self._image = img

    def handle_click(self, x: int, y: int, alt_held: bool = False) -> tuple[bool, str | None]:
        for trap_box, trap_state, message in self.traps:
            if inside(trap_box, (x, y)):
                self.state = trap_state
                self._render_state()
                return False, message
        if not self.target_box or not inside(self.target_box, (x, y)):
            return False, "实际点击未落在目标按钮"

        if self.state == "entry":
            self.state = self._compute_daily_state()
        elif self.state == "card_claimable":
            for card in self.cards:
                if card["status"] == "claimable":
                    card["status"] = "claimed"
                    self.activity = min(500, self.activity + card["points"])
                    break
            self.state = "reward"
        elif self.state == "chest_claimable":
            for threshold in (100, 200, 300, 400, 500):
                if threshold <= self.activity and threshold not in self.chests_claimed:
                    self.chests_claimed.add(threshold)
                    break
            self.state = "reward"
        elif self.state == "reward":
            self.state = self._compute_daily_state()
        else:
            return False, f"当前状态 {self.state} 不接受点击"

        self._render_state()
        return True, None

    def handle_f(self) -> tuple[bool, str | None]:
        return False, "每日实训场景不支持 F 交互"


def write_daily_fixtures(output, seed, save_json_fn):
    rng = random.Random(seed)
    plan = [
        ("entry", {}),
        ("entry", {}),
        ("entry", {}),
        ("card_claimable", {"activity": 0, "chests_claimed": set(), "selected_card_idx": 1, "cards": [
            {"title": "登录游戏", "points": 100, "status": "claimable"},
            {"title": "派遣委托或收取1次委托奖励", "points": 100, "status": "goto"},
            {"title": "累计消耗120点开拓力", "points": 200, "status": "goto"},
            {"title": "累计消灭20个敌人", "points": 100, "status": "in_progress"},
        ]}),
        ("card_claimable", {"activity": 100, "chests_claimed": {100}, "selected_card_idx": 0, "cards": [
            {"title": "使用1次「万能合成机」", "points": 100, "status": "goto"},
            {"title": "登录游戏", "points": 100, "status": "claimable"},
            {"title": "累计消耗120点开拓力", "points": 200, "status": "claimable"},
            {"title": "累计消灭20个敌人", "points": 100, "status": "goto"},
        ]}),
        ("card_claimable", {"activity": 200, "chests_claimed": {100, 200}, "cards": [
            {"title": "登录游戏", "points": 100, "status": "claimed"},
            {"title": "派遣委托或收取1次委托奖励", "points": 100, "status": "claimable"},
            {"title": "累计消耗120点开拓力", "points": 200, "status": "claimable"},
            {"title": "累计消灭20个敌人", "points": 100, "status": "claimable"},
        ]}),
        ("card_claimable", {"activity": 300, "chests_claimed": {100, 200, 300}, "selected_card_idx": 1, "cards": [
            {"title": "登录游戏", "points": 100, "status": "claimed"},
            {"title": "累计消耗120点开拓力", "points": 200, "status": "goto"},
            {"title": "派遣委托或收取1次委托奖励", "points": 100, "status": "claimable"},
            {"title": "累计消灭20个敌人", "points": 100, "status": "in_progress"},
        ]}),
        ("card_claimable", {"activity": 400, "chests_claimed": {100, 200, 300, 400}, "cards": [
            {"title": "登录游戏", "points": 100, "status": "claimed"},
            {"title": "使用支援角色获得战斗胜利1次", "points": 200, "status": "goto"},
            {"title": "累计消灭20个敌人", "points": 100, "status": "in_progress"},
            {"title": "使用1次「万能合成机」", "points": 100, "status": "claimable"},
        ]}),
        ("chest_claimable", {"activity": 100, "chests_claimed": set()}),
        ("chest_claimable", {"activity": 300, "chests_claimed": {100}}),
        ("chest_claimable", {"activity": 400, "chests_claimed": {100, 200, 300}}),
        ("chest_claimable", {"activity": 500, "chests_claimed": {100, 200, 300, 400}}),
        ("reward", {}),
        ("reward", {}),
        ("daily_completed", {}),
        ("daily_completed", {}),
        ("daily_completed", {}),
        ("other_tab", {"other_tab_title": "生存索引"}),
        ("other_tab", {"other_tab_title": "模拟宇宙"}),
        ("unfinished_no_claim", {"activity": 0}),
    ]
    rng.shuffle(plan)
    sim = DailyTrainingSimulator(1760, 1100)
    cases = []
    for index, (sim_state, opts) in enumerate(plan, 1):
        sim.reset(sim_state, seed + index * 101, **opts)
        expected_state = "unknown" if sim_state in ("other_tab", "unfinished_no_claim") else sim_state
        expected_box = list(sim.target_box) if expected_state not in ("daily_completed", "unknown") and sim.target_box else None
        filename = f"daily-{index:02}.png"
        sim.render().save(output / filename)
        cases.append({"image": filename, "state": expected_state, "box": expected_box})
    save_json_fn(output / "cases.json", {"kind": "synthetic", "workflow": "daily_training", "cases": cases})
