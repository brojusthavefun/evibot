#!/usr/bin/env python3
"""
EviBot 轻量本地 YOLO 标注工具（直接读写 results/rgbd_captures/ 旁路 .txt）。

特性：
- 直接读取 manifest.jsonl 与 config/yolo_classes.yaml，标签存为与 `_rgb.png` 同目录的 `_rgb.txt`，
  重跑 prepare_yolo_dataset.py --copy-images 时自动随所属采集组同步到 train/val/test，绝不跨集泄漏；
- 快捷键：
  - 数字键 `1..4` (或 Stage-2 `1..8`): 切换当前标注类别
  - 鼠标左键拖拽: 绘制边界框（自动过滤 < 6px 误触）
  - 鼠标右键 / `Z`: 删除最后一个框
  - `C`: 复制上一帧（通常是同组相邻帧）的所有边界框，微调即可
  - `N`: 标记当前帧为明确负样本/纯背景（写入空 `.txt`）并跳到下一帧
  - `Space` / `Enter` / `D` / `Right`: 保存当前帧并下一张
  - `A` / `Left`: 保存并返回上一张
  - `J`: 跳到下一张尚未标注（无 `.txt` 文件）的图像
  - `S`: 仅保存当前帧
"""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import sys
import tkinter as tk
from tkinter import messagebox
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageTk

WORKSPACE_ROOT = Path(__file__).resolve().parents[1]
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from scripts.prepare_yolo_dataset import load_yolo_classes, read_manifest

COLORS = [
    "#22c55e",  # 0 cup_dry
    "#ef4444",  # 1 fallen_cup
    "#06b6d4",  # 2 water_spill
    "#f59e0b",  # 3 floor_obstacle
    "#3b82f6",  # 4 power_off
    "#ec4899",  # 5 power_on
    "#a855f7",  # 6 person_lying
    "#f97316",  # 7 passage_blocked
]


@dataclass
class BBoxItem:
    cls_id: int
    xc: float
    yc: float
    w: float
    h: float

    def to_yolo_line(self) -> str:
        return f"{self.cls_id} {self.xc:.6f} {self.yc:.6f} {self.w:.6f} {self.h:.6f}"


def parse_yolo_file(label_path: Path) -> List[BBoxItem]:
    if not label_path.is_file():
        return []
    boxes: List[BBoxItem] = []
    for raw in label_path.read_text(encoding="utf-8").splitlines():
        parts = raw.strip().split()
        if len(parts) != 5:
            continue
        boxes.append(
            BBoxItem(
                cls_id=int(parts[0]),
                xc=float(parts[1]),
                yc=float(parts[2]),
                w=float(parts[3]),
                h=float(parts[4]),
            )
        )
    return boxes


def write_yolo_file(label_path: Path, boxes: List[BBoxItem]) -> None:
    content = "".join(f"{b.to_yolo_line()}\n" for b in boxes)
    label_path.write_text(content, encoding="utf-8")


def collect_items(
    manifest_path: Path,
    captures_root: Optional[Path] = None,
    *,
    only_unlabeled: bool = False,
) -> List[Dict[str, Any]]:
    base_dir = captures_root if captures_root is not None else manifest_path.parent
    items: List[Dict[str, Any]] = []
    for rec in read_manifest(manifest_path):
        src_name = Path(str(rec.get("rgb_path") or "")).name
        if not src_name:
            continue
        group_subdir = f"{rec['group']}_{rec['target']}_{rec['condition']}"
        img_path = base_dir / group_subdir / src_name
        if not img_path.is_file():
            continue
        lbl_path = img_path.with_suffix(".txt")
        if only_unlabeled and lbl_path.is_file():
            continue
        items.append({"record": rec, "img_path": img_path, "lbl_path": lbl_path})
    return items


class YoloAnnotatorApp:
    def __init__(
        self,
        root: tk.Tk,
        items: List[Dict[str, Any]],
        classes: List[Dict[str, Any]],
        scale: float = 1.5,
    ) -> None:
        self.root = root
        self.items = items
        self.classes = classes
        self.cls_names = {int(c["id"]): str(c["name"]) for c in classes}
        self.scale = scale
        self.idx = 0
        self.cur_cls = int(classes[0]["id"])
        self.boxes: List[BBoxItem] = []
        self.prev_boxes: List[BBoxItem] = []
        self.drag_start: Optional[Tuple[int, int]] = None
        self.drag_rect_id: Optional[int] = None
        self.photo: Optional[ImageTk.PhotoImage] = None
        self.img_w = 640
        self.img_h = 480

        self.root.title("EviBot YOLO Annotator")
        self._build_ui()
        self._bind_keys()
        self._jump_first_unlabeled()

    def _build_ui(self) -> None:
        top = tk.Frame(self.root, padx=8, pady=6)
        top.pack(fill=tk.X)
        self.info_var = tk.StringVar()
        tk.Label(top, textvariable=self.info_var, font=("Consolas", 10, "bold"), anchor="w").pack(fill=tk.X)

        cls_bar = tk.Frame(self.root, padx=8, pady=4)
        cls_bar.pack(fill=tk.X)
        self.cls_buttons: Dict[int, tk.Button] = {}
        for idx, c in enumerate(self.classes):
            cid = int(c["id"])
            btn = tk.Button(
                cls_bar,
                text=f"[{idx + 1}] {cid}:{c['name']}",
                command=lambda k=cid: self.set_class(k),
                padx=8,
                pady=3,
            )
            btn.pack(side=tk.LEFT, padx=3)
            self.cls_buttons[cid] = btn

        self.canvas = tk.Canvas(
            self.root,
            width=int(640 * self.scale),
            height=int(480 * self.scale),
            bg="#111827",
            cursor="crosshair",
        )
        self.canvas.pack(padx=8, pady=4)

        bottom = tk.Frame(self.root, padx=8, pady=6)
        bottom.pack(fill=tk.X)
        actions = [
            ("Prev [A]", self.prev_item),
            ("Next+Save [D/Space]", self.next_item),
            ("Next Unlabeled [J]", self.jump_unlabeled),
            ("Copy Prev Boxes [C]", self.copy_prev_boxes),
            ("Mark Negative Empty [N]", self.mark_negative),
            ("Undo Box [Z]", self.undo_box),
            ("Save [S]", self.save_current),
        ]
        for label, cb in actions:
            tk.Button(bottom, text=label, command=cb, padx=6, pady=3).pack(side=tk.LEFT, padx=3)

    def _bind_keys(self) -> None:
        self.canvas.bind("<ButtonPress-1>", self._on_mouse_down)
        self.canvas.bind("<B1-Motion>", self._on_mouse_move)
        self.canvas.bind("<ButtonRelease-1>", self._on_mouse_up)
        self.canvas.bind("<Button-3>", lambda _e: self.undo_box())
        self.root.bind("<Left>", lambda _e: self.prev_item())
        self.root.bind("a", lambda _e: self.prev_item())
        self.root.bind("<Right>", lambda _e: self.next_item())
        self.root.bind("d", lambda _e: self.next_item())
        self.root.bind("<space>", lambda _e: self.next_item())
        self.root.bind("<Return>", lambda _e: self.next_item())
        self.root.bind("c", lambda _e: self.copy_prev_boxes())
        self.root.bind("n", lambda _e: self.mark_negative())
        self.root.bind("z", lambda _e: self.undo_box())
        self.root.bind("<BackSpace>", lambda _e: self.undo_box())
        self.root.bind("s", lambda _e: self.save_current())
        self.root.bind("j", lambda _e: self.jump_unlabeled())
        for i, c in enumerate(self.classes[:9]):
            self.root.bind(str(i + 1), lambda _e, cid=int(c["id"]): self.set_class(cid))

    def set_class(self, cid: int) -> None:
        self.cur_cls = cid
        for k, btn in self.cls_buttons.items():
            color = COLORS[k % len(COLORS)]
            if k == cid:
                btn.configure(relief=tk.SUNKEN, bg=color, fg="#ffffff")
            else:
                btn.configure(relief=tk.RAISED, bg="#e5e7eb", fg="#111827")

    def _jump_first_unlabeled(self) -> None:
        for i, item in enumerate(self.items):
            if not item["lbl_path"].is_file():
                self.load_index(i)
                return
        self.load_index(0)

    def load_index(self, idx: int) -> None:
        self.idx = max(0, min(idx, len(self.items) - 1))
        item = self.items[self.idx]
        img = Image.open(item["img_path"]).convert("RGB")
        self.img_w, self.img_h = img.size
        disp = img.resize((int(self.img_w * self.scale), int(self.img_h * self.scale)), Image.BILINEAR)
        self.photo = ImageTk.PhotoImage(disp)
        self.canvas.configure(width=disp.width, height=disp.height)
        self.boxes = parse_yolo_file(item["lbl_path"])
        self.set_class(self.cur_cls)
        self._redraw()

    def _redraw(self) -> None:
        self.canvas.delete("all")
        if self.photo is not None:
            self.canvas.create_image(0, 0, anchor=tk.NW, image=self.photo)
        cw = self.img_w * self.scale
        ch = self.img_h * self.scale
        for b in self.boxes:
            x1 = (b.xc - b.w / 2.0) * cw
            y1 = (b.yc - b.h / 2.0) * ch
            x2 = (b.xc + b.w / 2.0) * cw
            y2 = (b.yc + b.h / 2.0) * ch
            color = COLORS[b.cls_id % len(COLORS)]
            self.canvas.create_rectangle(x1, y1, x2, y2, outline=color, width=2)
            name = self.cls_names.get(b.cls_id, str(b.cls_id))
            self.canvas.create_text(x1 + 4, max(10, y1 + 8), anchor=tk.W, text=f"{b.cls_id}:{name}", fill=color, font=("Consolas", 10, "bold"))

        item = self.items[self.idx]
        rec = item["record"]
        labeled = sum(1 for it in self.items if it["lbl_path"].is_file())
        status = "SAVED" if item["lbl_path"].is_file() else "UNLABELED"
        self.info_var.set(
            f"[{self.idx + 1}/{len(self.items)} | 已标 {labeled}/{len(self.items)} | {status}] "
            f"{rec.get('group')} {rec.get('scene')}/{rec.get('target')} ({rec.get('condition')}) "
            f"boxes={len(self.boxes)} min_d={rec.get('depth_min_m')}m"
        )

    def _on_mouse_down(self, event: tk.Event) -> None:
        self.drag_start = (event.x, event.y)
        self.drag_rect_id = self.canvas.create_rectangle(
            event.x, event.y, event.x, event.y, outline=COLORS[self.cur_cls % len(COLORS)], width=2, dash=(4, 2)
        )

    def _on_mouse_move(self, event: tk.Event) -> None:
        if self.drag_start and self.drag_rect_id is not None:
            self.canvas.coords(self.drag_rect_id, self.drag_start[0], self.drag_start[1], event.x, event.y)

    def _on_mouse_up(self, event: tk.Event) -> None:
        if not self.drag_start:
            return
        x0, y0 = self.drag_start
        x1, y1 = event.x, event.y
        self.drag_start = None
        self.drag_rect_id = None
        cw = self.img_w * self.scale
        ch = self.img_h * self.scale
        bx0, bx1 = max(0.0, min(x0, x1)), min(cw, max(x0, x1))
        by0, by1 = max(0.0, min(y0, y1)), min(ch, max(y0, y1))
        if (bx1 - bx0) < 6.0 or (by1 - by0) < 6.0:
            self._redraw()
            return
        self.boxes.append(
            BBoxItem(
                cls_id=self.cur_cls,
                xc=((bx0 + bx1) / 2.0) / cw,
                yc=((by0 + by1) / 2.0) / ch,
                w=(bx1 - bx0) / cw,
                h=(by1 - by0) / ch,
            )
        )
        self._redraw()

    def save_current(self, *, allow_empty: bool = False) -> bool:
        item = self.items[self.idx]
        if not self.boxes and not allow_empty and not item["lbl_path"].is_file():
            return False
        write_yolo_file(item["lbl_path"], self.boxes)
        self.prev_boxes = list(self.boxes)
        self._redraw()
        return True

    def undo_box(self) -> None:
        if self.boxes:
            self.boxes.pop()
            self._redraw()

    def copy_prev_boxes(self) -> None:
        if not self.prev_boxes:
            return
        self.boxes = [BBoxItem(b.cls_id, b.xc, b.yc, b.w, b.h) for b in self.prev_boxes]
        self._redraw()

    def mark_negative(self) -> None:
        self.boxes = []
        self.save_current(allow_empty=True)
        if self.idx + 1 < len(self.items):
            self.load_index(self.idx + 1)

    def prev_item(self) -> None:
        self.save_current()
        if self.idx > 0:
            self.load_index(self.idx - 1)

    def next_item(self) -> None:
        self.save_current()
        if self.idx + 1 < len(self.items):
            self.load_index(self.idx + 1)
        else:
            messagebox.showinfo("Done", "已到最后一张样本！")

    def jump_unlabeled(self) -> None:
        self.save_current()
        for offset in range(1, len(self.items) + 1):
            cand = (self.idx + offset) % len(self.items)
            if not self.items[cand]["lbl_path"].is_file():
                self.load_index(cand)
                return
        messagebox.showinfo("All Labeled", "当前列表已全部存在 .txt 标注文件！")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=WORKSPACE_ROOT / "results/rgbd_captures/manifest.jsonl")
    parser.add_argument("--classes", type=Path, default=WORKSPACE_ROOT / "config/yolo_classes.yaml")
    parser.add_argument("--stage", choices=["stage1", "stage2"], default="stage1")
    parser.add_argument("--only-unlabeled", action="store_true")
    parser.add_argument("--scale", type=float, default=1.5)
    args = parser.parse_args(argv)

    classes = load_yolo_classes(args.classes, stage=args.stage)
    items = collect_items(args.manifest, only_unlabeled=args.only_unlabeled)
    if not items:
        print("[Annotate] 未找到可标注图像。")
        return 0
    root = tk.Tk()
    YoloAnnotatorApp(root, items, classes, scale=args.scale)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
