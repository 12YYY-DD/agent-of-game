import argparse
import ctypes
import json
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from PIL import Image, ImageOps, ImageTk

from gui_agent import STATES, save_json, valid_box


WORKFLOW_CONFIGS = {
    "delegation": {
        "states": STATES,
        "labels": {
            "entry": "1 入口 (entry)",
            "claimable": "2 可领取 (claimable)",
            "reward": "3 领取结算 (reward)",
            "dispatch": "4 确认派遣 (dispatch)",
            "in_progress": "5 进行中 (in_progress)",
            "unknown": "6 无关/弹窗 (unknown)",
        },
        "no_box": {"in_progress", "unknown"},
    },
    "daily_training": {
        "states": ("entry", "card_claimable", "chest_claimable", "reward", "daily_completed", "unknown"),
        "labels": {
            "entry": "1 入口 (entry)",
            "card_claimable": "2 卡片可领 (card_claimable)",
            "chest_claimable": "3 礼盒可领 (chest_claimable)",
            "reward": "4 领取结算 (reward)",
            "daily_completed": "5 500已满 (daily_completed)",
            "unknown": "6 无关/未达标 (unknown)",
        },
        "no_box": {"daily_completed", "unknown"},
    },
}
STATE_LABELS = WORKFLOW_CONFIGS["delegation"]["labels"]
NO_BOX_STATES = WORKFLOW_CONFIGS["delegation"]["no_box"]
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp"}
MAX_PREVIEW_W, MAX_PREVIEW_H = 1120, 680


def load_existing(manifest_path, allowed_states=STATES):
    if not manifest_path.is_file():
        return {}
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}
    records = {}
    for item in data.get("cases", []):
        name = item.get("image")
        state = item.get("state")
        if isinstance(name, str) and state in allowed_states:
            records[name] = {"state": state, "box": item.get("box")}
    return records


def build_manifest(images, annotations, workflow="delegation"):
    cfg = WORKFLOW_CONFIGS[workflow]
    allowed_states = cfg["states"]
    no_box_states = cfg["no_box"]
    cases = []
    for path in images:
        entry = annotations.get(path.name)
        if entry and entry.get("state") in allowed_states:
            box = None if entry["state"] in no_box_states else entry.get("box")
            cases.append({"image": path.name, "state": entry["state"], "box": box})
    manifest = {"kind": "game", "cases": cases}
    if workflow != "delegation":
        manifest["workflow"] = workflow
    return manifest


class LabelWindow:
    def __init__(self, root, directory, workflow="delegation"):
        self.root = root
        self.directory = directory
        self.workflow = workflow
        cfg = WORKFLOW_CONFIGS[workflow]
        self.states = cfg["states"]
        self.state_labels = cfg["labels"]
        self.no_box_states = cfg["no_box"]
        self.manifest_path = directory / "cases.json"
        self.images = sorted(path for path in directory.iterdir()
                             if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES)
        if not self.images:
            raise ValueError(f"目录中未找到图片文件：{directory}")
        self.annotations = load_existing(self.manifest_path, self.states)
        self.index = 0
        self.scale = 1.0
        self.orig_size = (1, 1)
        self.drag_start = None
        self.rect_id = None
        self.dot_id = None
        self.state_var = tk.StringVar(value="")

        root.title(f"实图验收标注工具 ({workflow}) · {directory.name}")
        root.configure(bg="#121922")

        top = tk.Frame(root, bg="#121922", padx=12, pady=8)
        top.pack(fill="x")
        self.header = tk.Label(top, bg="#121922", fg="#ecf3fa", font=("Microsoft YaHei UI", 11, "bold"))
        self.header.pack(side="left")
        tk.Button(top, text="上一张 (A)", command=lambda: self.step(-1), padx=10).pack(side="right", padx=4)
        tk.Button(top, text="下一张 (D)", command=lambda: self.step(1), padx=10).pack(side="right", padx=4)
        tk.Button(top, text="清空框 (C)", command=self.clear_box, padx=10).pack(side="right", padx=4)
        tk.Button(top, text="保存 cases.json (S)", command=self.save_now, padx=12).pack(side="right", padx=8)

        bar = tk.Frame(root, bg="#1b2430", padx=12, pady=6)
        bar.pack(fill="x")
        for state in self.states:
            tk.Radiobutton(
                bar, text=self.state_labels[state], variable=self.state_var, value=state,
                command=self.on_state_change, bg="#1b2430", fg="#ecf3fa", selectcolor="#29384a",
                activebackground="#1b2430", activeforeground="#ffffff", font=("Microsoft YaHei UI", 10),
            ).pack(side="left", padx=8)

        self.canvas = tk.Canvas(root, bg="#0c1118", highlightthickness=0, cursor="crosshair")
        self.canvas.pack(padx=12, pady=8)
        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)

        self.status = tk.Label(root, bg="#121922", fg="#b8d0e8", padx=12, pady=8,
                               font=("Microsoft YaHei UI", 10))
        self.status.pack(anchor="w")

        for idx, state in enumerate(self.states, 1):
            root.bind(str(idx), lambda _, s=state: self.select_state(s))
        root.bind("<Left>", lambda _: self.step(-1))
        root.bind("<Right>", lambda _: self.step(1))
        root.bind("a", lambda _: self.step(-1))
        root.bind("d", lambda _: self.step(1))
        root.bind("c", lambda _: self.clear_box())
        root.bind("s", lambda _: self.save_now())
        root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.show_current()

    def current_path(self):
        return self.images[self.index]

    def current_entry(self):
        return self.annotations.setdefault(self.current_path().name, {"state": None, "box": None})

    def show_current(self):
        path = self.current_path()
        with Image.open(path) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
        width, height = image.size
        self.orig_size = (width, height)
        self.scale = min(MAX_PREVIEW_W / width, MAX_PREVIEW_H / height, 1.0)
        disp_w, disp_h = max(1, round(width * self.scale)), max(1, round(height * self.scale))
        preview = image.resize((disp_w, disp_h), Image.Resampling.LANCZOS)
        self.photo = ImageTk.PhotoImage(preview)
        self.canvas.configure(width=disp_w, height=disp_h)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
        self.rect_id = None
        self.dot_id = None

        entry = self.annotations.get(path.name)
        self.state_var.set(entry["state"] if entry and entry.get("state") in self.states else "")
        if entry and entry.get("box"):
            self.draw_orig_box(entry["box"])
        self.refresh_labels()

    def refresh_labels(self):
        path = self.current_path()
        entry = self.annotations.get(path.name) or {}
        labeled = sum(1 for item in self.annotations.values() if item.get("state") in self.states)
        self.header.configure(
            text=f"[{self.index + 1}/{len(self.images)}] {path.name} ({self.orig_size[0]}×{self.orig_size[1]})"
                 f" · 已标注 {labeled}/{len(self.images)}"
        )
        state = entry.get("state") or "未选"
        box = entry.get("box")
        hint = "鼠标左键拖拽框选按钮；数字键 1-6 选状态，A/D 切图，C 清空框，S 保存。"
        self.status.configure(text=f"当前状态：{state} | 原图坐标框：{box}    （{hint}）")

    def select_state(self, state):
        self.state_var.set(state)
        self.on_state_change()

    def on_state_change(self):
        state = self.state_var.get()
        if state not in self.states:
            return
        entry = self.current_entry()
        entry["state"] = state
        if state in self.no_box_states:
            entry["box"] = None
            self.clear_canvas_box()
        self.write_manifest()
        self.refresh_labels()

    def clear_canvas_box(self):
        if self.rect_id:
            self.canvas.delete(self.rect_id)
            self.rect_id = None
        if self.dot_id:
            self.canvas.delete(self.dot_id)
            self.dot_id = None

    def clear_box(self):
        entry = self.current_entry()
        entry["box"] = None
        self.clear_canvas_box()
        self.write_manifest()
        self.refresh_labels()

    def draw_disp_box(self, x1, y1, x2, y2):
        self.clear_canvas_box()
        self.rect_id = self.canvas.create_rectangle(x1, y1, x2, y2, outline="#16e6a2", width=3)
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        self.dot_id = self.canvas.create_oval(cx - 4, cy - 4, cx + 4, cy + 4, fill="#16e6a2", outline="#102018")

    def draw_orig_box(self, box):
        x1, y1, x2, y2 = [coord * self.scale for coord in box]
        self.draw_disp_box(x1, y1, x2, y2)

    def on_press(self, event):
        self.drag_start = (event.x, event.y)

    def on_drag(self, event):
        if not self.drag_start:
            return
        x1, y1 = self.drag_start
        self.draw_disp_box(min(x1, event.x), min(y1, event.y), max(x1, event.x), max(y1, event.y))

    def on_release(self, event):
        if not self.drag_start:
            return
        sx, sy = self.drag_start
        self.drag_start = None
        x1, x2 = sorted((sx, event.x))
        y1, y2 = sorted((sy, event.y))
        if x2 - x1 < 4 or y2 - y1 < 4:
            return
        width, height = self.orig_size
        orig = [
            max(0, min(width, round(x1 / self.scale))),
            max(0, min(height, round(y1 / self.scale))),
            max(0, min(width, round(x2 / self.scale))),
            max(0, min(height, round(y2 / self.scale))),
        ]
        box = valid_box(orig, width, height)
        if not box:
            self.clear_canvas_box()
            return
        entry = self.current_entry()
        entry["box"] = list(box)
        self.draw_orig_box(entry["box"])
        self.write_manifest()
        self.refresh_labels()

    def step(self, delta):
        self.index = (self.index + delta) % len(self.images)
        self.show_current()

    def write_manifest(self):
        manifest = build_manifest(self.images, self.annotations, workflow=self.workflow)
        save_json(self.manifest_path, manifest)
        return manifest

    def save_now(self):
        manifest = self.write_manifest()
        self.status.configure(
            text=f"已保存到 {self.manifest_path}（共 {len(manifest['cases'])} 条有效标注）。"
        )

    def on_close(self):
        self.write_manifest()
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description="星铁实图验收 cases.json 本地拖框标注工具")
    parser.add_argument("directory", nargs="?", type=Path, help="包含待标注截图的文件夹路径")
    parser.add_argument("--workflow", default="delegation", choices=tuple(WORKFLOW_CONFIGS))
    args = parser.parse_args()
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (OSError, AttributeError):
        pass
    root = tk.Tk()
    directory = args.directory
    if directory is None:
        root.withdraw()
        selected = filedialog.askdirectory(title="选择待标注的星铁截图文件夹")
        if not selected:
            root.destroy()
            return 0
        directory = Path(selected)
        root.deiconify()
    try:
        LabelWindow(root, directory, workflow=args.workflow)
    except ValueError as error:
        messagebox.showerror("无法打开标注目录", str(error))
        root.destroy()
        return 1
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
