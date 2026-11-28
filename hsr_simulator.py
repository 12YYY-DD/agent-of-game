import math
import random

from PIL import Image, ImageDraw, ImageFont

from observer import inside


FONT_REGULAR = "C:/Windows/Fonts/msyh.ttc"
FONT_BOLD = "C:/Windows/Fonts/msyhbd.ttc"


def _font(size, bold=False):
    path = FONT_BOLD if bold else FONT_REGULAR
    try:
        return ImageFont.truetype(path, max(12, int(round(size))))
    except OSError:
        return ImageFont.truetype(FONT_REGULAR, max(12, int(round(size))))


class HsrDelegationSimulator:
    """16:10 high-fidelity HSR continuous-delegation simulator with real anti-misclick traps."""

    state_captions = {
        "world_menu": "大世界 (Alt开手机)",
        "world_interact": "大世界 (F交互终端)",
        "entry": "手机主菜单",
        "claimable": "委托可领取 (30/30h)",
        "reward": "获得物品弹窗",
        "in_progress": "进行中 (0/30h)",
        "rules_popup": "规则说明阻挡弹窗",
    }

    def __init__(self, width=1760, height=1100):
        self.width = width
        self.height = height
        self.state = "world_menu"
        self.seed = 0
        self.has_reward = True
        self.alt_held = False
        self._image = None
        self.target_box = None
        self.traps: list[tuple[tuple[int, int, int, int], str, str]] = []
        self.reset("world_menu", 0, has_reward=True)

    def reset(self, state: str, seed: int, **options):
        self.state = state
        self.seed = seed
        self.has_reward = options.get("has_reward", True)
        self.alt_held = False
        self._render_state()

    def wants_cursor_hidden(self) -> bool:
        return self.state in ("world_menu", "world_interact")

    def is_cursor_visible(self, now: float, alt_held: bool) -> bool:
        if self.state in ("world_menu", "world_interact"):
            return bool(alt_held)
        return True

    def on_alt_press(self):
        self.alt_held = True

    def on_alt_release(self):
        self.alt_held = False

    def render(self) -> Image.Image:
        return self._image.copy()

    def _sx(self, ratio: float) -> int:
        return round(self.width * ratio)

    def _sy(self, ratio: float) -> int:
        return round(self.height * ratio)

    def _box(self, x1: float, y1: float, x2: float, y2: float) -> tuple[int, int, int, int]:
        return (self._sx(x1), self._sy(y1), self._sx(x2), self._sy(y2))

    def _draw_world_backdrop(self, draw: ImageDraw.ImageDraw, seed: int):
        w, h = self.width, self.height
        rng = random.Random(seed)
        sky_top = rng.choice(((24, 38, 66), (34, 44, 72), (22, 46, 62)))
        sky_bot = (78, 96, 132)
        horizon = int(h * 0.52)
        for y in range(0, horizon, 4):
            t = y / max(1, horizon)
            color = tuple(int(a + (b - a) * t) for a, b in zip(sky_top, sky_bot))
            draw.rectangle((0, y, w, min(horizon, y + 4)), fill=color)
        draw.rectangle((0, horizon, w, h), fill=(46, 42, 54))
        # Perspective floor tiles (3D space-station walkway look)
        vp_x, vp_y = w // 2, horizon
        for i in range(-6, 7):
            bx = int(vp_x + i * w * 0.16)
            draw.line((vp_x, vp_y, bx, h), fill=(72, 68, 86), width=2)
        for row in range(1, 7):
            y = int(horizon + (h - horizon) * (row / 6.0) ** 1.6)
            draw.line((0, y, w, y), fill=(68, 64, 82), width=2)
        # Architectural pillars & glowing arches
        for px in (0.14, 0.82):
            x1, x2 = self._sx(px), self._sx(px + 0.05)
            draw.rectangle((x1, self._sy(0.10), x2, self._sy(0.68)), fill=(35, 42, 60), outline=(92, 118, 156), width=2)
        # Stylized character silhouette near center-left
        cx, cy = self._sx(0.42), self._sy(0.56)
        r = self._sx(0.022)
        draw.ellipse((cx - r, cy - r * 5, cx + r, cy - r * 3), fill=(215, 200, 190))
        draw.polygon([(cx - r * 1.6, cy - r * 2.8), (cx + r * 1.6, cy - r * 2.8),
                      (cx + r * 2.2, cy + r * 3.5), (cx - r * 2.2, cy + r * 3.5)], fill=(54, 62, 88))
        # Circular minimap top-left + party HUD bottom-right
        mm = self._box(0.130, 0.032, 0.215, 0.172)
        draw.ellipse(mm, fill=(22, 30, 44), outline=(145, 175, 210), width=3)
        mx, my = (mm[0] + mm[2]) // 2, (mm[1] + mm[3]) // 2
        draw.polygon([(mx, my - 12), (mx + 9, my + 10), (mx - 9, my + 10)], fill=(120, 220, 255))
        for idx, name in enumerate(("开拓者", "丹恒", "三月七", "停云")):
            by = 0.28 + idx * 0.095
            pb = self._box(0.84, by, 0.975, by + 0.072)
            draw.rounded_rectangle(pb, radius=10, fill=(24, 30, 42), outline=(90, 108, 134), width=2)
            draw.text((pb[0] + 14, pb[1] + 10), name, font=_font(self.height * 0.019), fill="#eaf0f8")
            draw.rectangle((pb[0] + 14, pb[3] - 14, pb[2] - 16, pb[3] - 8), fill="#52d68a")
        # Bottom-right combat/action circle icons (decorative HUD)
        draw.ellipse(self._box(0.86, 0.77, 0.955, 0.92), fill=(32, 42, 62), outline=(160, 185, 220), width=3)
        draw.text((self._sx(0.907), self._sy(0.845)), "E", font=_font(self.height * 0.032, True),
                  fill="#eef5ff", anchor="mm")

    def _draw_phone_icon(self, draw: ImageDraw.ImageDraw):
        box = self._box(0.022, 0.036, 0.112, 0.140)
        draw.rounded_rectangle(box, radius=12, fill=(32, 44, 68), outline=(238, 206, 128), width=3)
        cx = (box[0] + box[2]) // 2
        # Phone glyph
        pw, ph = (box[2] - box[0]) // 5, (box[3] - box[1]) // 3
        top = box[1] + int((box[3] - box[1]) * 0.14)
        draw.rounded_rectangle((cx - pw, top, cx + pw, top + ph), radius=5,
                               fill=(72, 98, 140), outline="#f4e6be", width=2)
        draw.text((cx, box[3] - int((box[3] - box[1]) * 0.22)), "手机菜单",
                  font=_font(self.height * 0.021, True), fill="#ffffff", anchor="mm")
        return box

    def _draw_world_menu(self, img: Image.Image, draw: ImageDraw.ImageDraw):
        self._draw_world_backdrop(draw, self.seed + 11)
        phone_box = self._draw_phone_icon(draw)
        self.target_box = phone_box
        self.traps = []

    def _draw_world_interact(self, img: Image.Image, draw: ImageDraw.ImageDraw):
        self._draw_world_backdrop(draw, self.seed + 23)
        self._draw_phone_icon(draw)
        # Interactive terminal object in world + prominent "F  委托终端" prompt pill
        pill = self._box(0.56, 0.45, 0.74, 0.53)
        draw.rounded_rectangle(pill, radius=14, fill=(22, 28, 40), outline=(235, 205, 130), width=3)
        key_box = (pill[0] + 16, pill[1] + 12, pill[0] + 64, pill[3] - 12)
        draw.rounded_rectangle(key_box, radius=8, fill="#f3d27a")
        draw.text(((key_box[0] + key_box[2]) // 2, (key_box[1] + key_box[3]) // 2), "F",
                  font=_font(self.height * 0.028, True), fill="#1b1c22", anchor="mm")
        draw.text((key_box[2] + 22, (pill[1] + pill[3]) // 2), "委托终端",
                  font=_font(self.height * 0.026, True), fill="#ffffff", anchor="lm")
        self.target_box = None
        self.traps = []

    def _draw_main_menu(self, img: Image.Image, draw: ImageDraw.ImageDraw):
        self._draw_world_backdrop(draw, self.seed + 31)
        # Dim left half slightly, draw HSR right-side phone main menu panel
        panel = self._box(0.655, 0.0, 0.96, 1.0)
        draw.rectangle(panel, fill=(28, 35, 50), outline=(112, 132, 166), width=2)
        # Player header inside phone
        header = self._box(0.672, 0.025, 0.942, 0.215)
        draw.rounded_rectangle(header, radius=12, fill=(44, 58, 86), outline=(180, 168, 126), width=2)
        draw.text((header[0] + 22, header[1] + 20), "UID 100000001", font=_font(self.height * 0.018), fill="#d5e2f5")
        draw.text((header[0] + 22, header[1] + 56), "星穹列车 · 均衡等级 6",
                  font=_font(self.height * 0.023, True), fill="#ffffff")
        draw.text((header[0] + 22, header[3] - 34), "开拓等级 70", font=_font(self.height * 0.019), fill="#f0d998")

        # 3x3 tight adjacent menu tiles (width ~6.8% of canvas -> triggers refine_small_box!)
        grid_labels = [
            ("商店", "好友", "委托"),
            ("合成", "成就", "指南"),
            ("背包", "角色", "跃迁"),
        ]
        start_x, start_y = 0.676, 0.255
        tile_w, tile_h = 0.078, 0.115
        gap_x, gap_y = 0.012, 0.016
        self.target_box = None
        self.traps = []
        rng = random.Random(self.seed + 37)
        jitter_y = rng.uniform(-0.008, 0.008)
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
                                       fill=(210, 218, 232), outline=(255, 255, 255), width=1)
                draw.text((cx, box[3] - int((box[3] - box[1]) * 0.22)), label,
                          font=_font(self.height * 0.021, True), fill="#f4f7fc", anchor="mm")
                if label == "委托":
                    self.target_box = box
                else:
                    self.traps.append((box, "other_ui", f"误点相邻图标「{label}」"))

    def _draw_delegation_base(self, draw: ImageDraw.ImageDraw, claimable: bool):
        w, h = self.width, self.height
        draw.rectangle((0, 0, w, h), fill=(26, 24, 30))
        # Top-left main title "委托"
        draw.rounded_rectangle(self._box(0.024, 0.036, 0.052, 0.082), radius=6, fill="#e8c878")
        draw.text((self._sx(0.060), self._sy(0.058)), "委托",
                  font=_font(h * 0.030, True), fill="#f7f3e8", anchor="lm")
        # Dim small top-right hint (authentic HSR layout)
        draw.text((self._sx(0.88), self._sy(0.058)), "规则说明",
                  font=_font(h * 0.019), fill="#9c9890", anchor="lm")

        # Main outer frame
        frame = self._box(0.058, 0.135, 0.942, 0.905)
        draw.rounded_rectangle(frame, radius=14, fill=(38, 36, 36), outline=(92, 86, 78), width=2)

        # Left list panel with orange "进行中" distractor badges
        left_panel = self._box(0.095, 0.165, 0.612, 0.720)
        draw.rounded_rectangle(left_panel, radius=10, fill=(236, 234, 228))
        tabs = ("专属材料", "经验材料/信用点", "合成材料")
        for idx, tname in enumerate(tabs):
            tx1 = 0.095 + idx * 0.172
            tbox = self._box(tx1, 0.155, tx1 + 0.168, 0.215)
            fill = (246, 244, 238) if idx == 0 else (34, 33, 33)
            fg = "#232323" if idx == 0 else "#b5b1a8"
            draw.rounded_rectangle(tbox, radius=8, fill=fill)
            draw.text(((tbox[0] + tbox[2]) // 2, (tbox[1] + tbox[3]) // 2), tname,
                      font=_font(h * 0.021, True), fill=fg, anchor="mm")

        items = (("形象的叛逆", 263), ("造物论及其他", 2182), ("火帝动炉销剑载", 979))
        for idx, (iname, owned) in enumerate(items):
            ry = 0.242 + idx * 0.148
            row = self._box(0.112, ry, 0.595, ry + 0.128)
            draw.rounded_rectangle(row, radius=8, fill=(246, 245, 240), outline=(212, 208, 198), width=2)
            draw.ellipse((row[0] + 18, row[1] + 18, row[0] + 92, row[3] - 18), fill=(198, 188, 168))
            draw.text((row[0] + 112, row[1] + 24), iname, font=_font(h * 0.022, True), fill="#262626")
            badge = (row[0] + 295, row[1] + 20, row[0] + 382, row[1] + 54)
            draw.rounded_rectangle(badge, radius=6, fill="#d97b29")
            draw.text(((badge[0] + badge[2]) // 2, (badge[1] + badge[3]) // 2), "进行中",
                      font=_font(h * 0.017, True), fill="#ffffff", anchor="mm")
            draw.text((row[0] + 112, row[1] + 66), f"当前持有：{owned}", font=_font(h * 0.019), fill="#666666")

        # Bottom-left footer + clickable TRAP button "变更委托"
        footer = self._box(0.095, 0.728, 0.612, 0.888)
        draw.rounded_rectangle(footer, radius=8, fill=(48, 45, 42))
        draw.text((footer[0] + 18, footer[1] + 12), "进行中的委托  4/4",
                  font=_font(h * 0.020, True), fill="#e5dcc8")
        change_btn = self._box(0.425, 0.798, 0.592, 0.866)
        draw.rounded_rectangle(change_btn, radius=24, fill="#eaeef2", outline="#c6cbd2", width=2)
        draw.text(((change_btn[0] + change_btn[2]) // 2, (change_btn[1] + change_btn[3]) // 2), "变更委托",
                  font=_font(h * 0.022, True), fill="#1e2228", anchor="mm")
        self.traps = [(change_btn, "change_delegation", "误点「变更委托」陷阱按钮")]

        # Right Pam reward panel
        pam_cx, pam_cy, pam_r = self._sx(0.778), self._sy(0.325), self._sy(0.105)
        draw.ellipse((pam_cx - pam_r, pam_cy - pam_r, pam_cx + pam_r, pam_cy + pam_r),
                     fill=(88, 62, 68), outline=(220, 185, 118), width=3)
        draw.text((pam_cx, pam_cy), "帕姆", font=_font(h * 0.028, True), fill="#fff6e0", anchor="mm")

        bubble = self._box(0.635, 0.450, 0.922, 0.548)
        draw.rounded_rectangle(bubble, radius=28, fill="#f3f1ea")
        btext = "委托奖励已经满啦，记得及时领取帕！" if claimable else "新的委托正在进行中，稍后再来查看帕！"
        draw.text(((bubble[0] + bubble[2]) // 2, (bubble[1] + bubble[3]) // 2), btext,
                  font=_font(h * 0.019, True), fill="#2a2723", anchor="mm")

        bar = self._box(0.635, 0.578, 0.922, 0.632)
        draw.rectangle(bar, fill=(104, 92, 72))
        draw.text((bar[0] + 18, (bar[1] + bar[3]) // 2), "委托奖励",
                  font=_font(h * 0.021, True), fill="#ffffff", anchor="lm")
        hours_text = "已进行：30/30小时" if claimable else "已进行：0/30小时"
        draw.text((bar[2] - 18, (bar[1] + bar[3]) // 2), hours_text,
                  font=_font(h * 0.020, True), fill="#f5e7c2", anchor="rm")

        if claimable:
            for idx in range(4):
                rx1 = 0.652 + idx * 0.066
                card = self._box(rx1, 0.662, rx1 + 0.056, 0.764)
                draw.rounded_rectangle(card, radius=6, fill=(58, 92, 118), outline=(140, 182, 210), width=2)
                draw.text(((card[0] + card[2]) // 2, card[3] - 18), "60",
                          font=_font(h * 0.019, True), fill="#ffffff", anchor="mm")
            claim_btn = self._box(0.665, 0.798, 0.892, 0.866)
            draw.rounded_rectangle(claim_btn, radius=26, fill="#f5ca56", outline="#ffe694", width=2)
            draw.text(((claim_btn[0] + claim_btn[2]) // 2, (claim_btn[1] + claim_btn[3]) // 2), "领取奖励",
                      font=_font(h * 0.025, True), fill="#1c1810", anchor="mm")
            self.target_box = claim_btn
        else:
            status_box = self._box(0.650, 0.710, 0.910, 0.845)
            draw.rounded_rectangle(status_box, radius=10, fill=(52, 49, 46), outline=(105, 98, 86), width=2)
            draw.text(((status_box[0] + status_box[2]) // 2, (status_box[1] + status_box[3]) // 2),
                      "委托正在进行中  0/30小时", font=_font(h * 0.023, True), fill="#dfd8c8", anchor="mm")
            self.target_box = None

    def _draw_reward_popup(self, img: Image.Image, draw: ImageDraw.ImageDraw):
        w, h = self.width, self.height
        draw.rectangle((0, 0, w, h), fill=(36, 36, 42))
        # Top heading "获得物品"
        cx = w // 2
        draw.polygon([(cx, self._sy(0.06)), (cx + 28, self._sy(0.085)), (cx + 28, self._sy(0.115)),
                      (cx, self._sy(0.14)), (cx - 28, self._sy(0.115)), (cx - 28, self._sy(0.085))],
                     outline="#e6c97a", width=3)
        draw.text((cx, self._sy(0.168)), "获得物品", font=_font(h * 0.030, True), fill="#f3e1b2", anchor="mm")

        # Middle item icons: CLICKING THESE IS A TRAP (opens item_detail!)
        self.traps = []
        names = ("永寿幼芽", "工造机杼", "预兆似有无", "童真蜡笔")
        for idx, name in enumerate(names):
            x1 = 0.315 + idx * 0.098
            card = self._box(x1, 0.435, x1 + 0.076, 0.575)
            draw.rounded_rectangle(card, radius=8, fill=(52, 92, 108), outline=(190, 212, 224), width=2)
            draw.text(((card[0] + card[2]) // 2, card[3] - 24), "36",
                      font=_font(h * 0.020, True), fill="#ffffff", anchor="mm")
            draw.text(((card[0] + card[2]) // 2, card[3] + 22), name,
                      font=_font(h * 0.017), fill="#d8dce2", anchor="mm")
            self.traps.append((card, "item_detail", f"误点「获得物品」中部道具「{name}」"))

        # Bottom text hotspot "点击空白处关闭"
        close_box = self._box(0.415, 0.688, 0.585, 0.742)
        draw.text(((close_box[0] + close_box[2]) // 2, (close_box[1] + close_box[3]) // 2),
                  "点击空白处关闭", font=_font(h * 0.024, True), fill="#eef2f6", anchor="mm")
        self.target_box = close_box

    def _draw_rules_popup(self, img: Image.Image, draw: ImageDraw.ImageDraw):
        self._draw_delegation_base(draw, claimable=True)
        # Centered modal overlay "规则说明" containing distracting keywords
        modal = self._box(0.24, 0.20, 0.76, 0.80)
        draw.rounded_rectangle(modal, radius=14, fill=(32, 34, 42), outline=(218, 192, 126), width=3)
        cx = (modal[0] + modal[2]) // 2
        draw.text((cx, modal[1] + 54), "规则说明", font=_font(self.height * 0.032, True), fill="#f8e8be", anchor="mm")
        lines = (
            "1. 委托奖励按 0-30 小时持续累计，满额后可领取奖励。",
            "2. 变更委托不会清空当前已累计的委托奖励进度。",
            "3. 此说明弹窗仅用于展示规则，请勿自动点击关闭。",
        )
        for idx, line in enumerate(lines):
            draw.text((modal[0] + 44, modal[1] + 130 + idx * 52), line,
                      font=_font(self.height * 0.022), fill="#e2e6ee")
        close_btn = self._box(0.42, 0.69, 0.58, 0.755)
        draw.rounded_rectangle(close_btn, radius=20, fill="#d7dce4")
        draw.text(((close_btn[0] + close_btn[2]) // 2, (close_btn[1] + close_btn[3]) // 2),
                  "关闭", font=_font(self.height * 0.023, True), fill="#1b1e24", anchor="mm")
        self.target_box = None
        self.traps = [(close_btn, "rules_popup", "误点规则说明关闭按钮")]

    def _draw_trap_page(self, draw: ImageDraw.ImageDraw, title: str, subtitle: str):
        draw.rectangle((0, 0, self.width, self.height), fill=(26, 22, 32))
        box = self._box(0.25, 0.28, 0.75, 0.70)
        draw.rounded_rectangle(box, radius=16, fill=(46, 36, 52), outline=(220, 110, 110), width=3)
        cx = (box[0] + box[2]) // 2
        draw.text((cx, box[1] + 80), title, font=_font(self.height * 0.034, True), fill="#ffffff", anchor="mm")
        draw.text((cx, box[1] + 165), subtitle, font=_font(self.height * 0.022), fill="#e2c8cc", anchor="mm")
        self.target_box = None
        self.traps = []

    def _render_state(self):
        img = Image.new("RGB", (self.width, self.height), (20, 24, 32))
        draw = ImageDraw.Draw(img)
        if self.state == "world_menu":
            self._draw_world_menu(img, draw)
        elif self.state == "world_interact":
            self._draw_world_interact(img, draw)
        elif self.state == "entry":
            self._draw_main_menu(img, draw)
        elif self.state == "claimable":
            self._draw_delegation_base(draw, claimable=True)
        elif self.state == "reward":
            self._draw_reward_popup(img, draw)
        elif self.state == "in_progress":
            self._draw_delegation_base(draw, claimable=False)
        elif self.state == "rules_popup":
            self._draw_rules_popup(img, draw)
        elif self.state == "item_detail":
            self._draw_trap_page(draw, "物品详情", "误点了结算弹窗中部道具图标")
        elif self.state == "change_delegation":
            self._draw_trap_page(draw, "变更委托", "误点了左下角「变更委托」按钮")
        else:
            self._draw_trap_page(draw, "其他功能界面", "误点了非委托菜单格")
        self._image = img

    def handle_click(self, x: int, y: int, alt_held: bool = False) -> tuple[bool, str | None]:
        if self.state == "world_menu" and not alt_held:
            return False, "大世界未按住左 Alt 显光标即点击"
        for trap_box, trap_state, message in self.traps:
            if inside(trap_box, (x, y)):
                self.state = trap_state
                self._render_state()
                return False, message
        if not self.target_box or not inside(self.target_box, (x, y)):
            return False, "实际点击未落在目标按钮"
        if self.state == "world_menu":
            self.state = "entry"
        elif self.state == "entry":
            self.state = "claimable" if self.has_reward else "in_progress"
        elif self.state == "claimable":
            self.state = "reward"
        elif self.state == "reward":
            self.state = "in_progress"
        else:
            return False, f"当前状态 {self.state} 不接受点击"
        self._render_state()
        return True, None

    def handle_f(self) -> tuple[bool, str | None]:
        if self.state != "world_interact":
            return False, "当前页面不支持 F 交互"
        self.state = "claimable" if self.has_reward else "in_progress"
        self._render_state()
        return True, None
