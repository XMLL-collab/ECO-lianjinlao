"""ECO-lianjinlao desktop app. Run python desktop/app.py from a source checkout."""

import ctypes
import json
import os
import queue
import sys
import threading
import time
from datetime import datetime
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import design as ui
from design import (
    box,
    label,
    button,
    entry,
    combo,
    px,
    font,
    BASE,
    INK,
    LINE,
    SIDE,
    PANEL,
    PAPER,
    S_TEXT,
    ACCENT,
    MUTED,
    RED,
    GREEN,
    GOLD,
    NAVY,
)
import service as api
from vault import CredentialStore, VaultError
from preferences import Preferences, FIELDS
from chat import Chat


def packrow(parent, top=0, bottom=0):
    row = box(parent)
    row.pack(fill="x", pady=(px(top), px(bottom)))
    return row


def divider(parent, color):
    box(parent, color, height=px(1)).pack(fill="x")


def money(value):
    return f"¥{Decimal(value):,.2f}"


def title_counts(row):
    return "  +  ".join(f"{k}×{n}" for k, n in row["counts"].items())


def clean_key(raw):
    # Accept either the full PEM, a bare base64 body, or literal escaped newlines.
    lines = raw.strip("\ufeff \r\n\t").replace("\\n", "\n").splitlines()
    if any("ENCRYPTED" in line or "PUBLIC KEY" in line for line in lines):
        raise api.UserError("请选择未加密的 RSA 私钥文件。")
    return "".join("".join(line.split()) for line in lines if not line.strip().startswith("-----"))


class PoolPicker(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.mode = app.mode
        self.limit = 8 if self.mode == "pink" else 10
        pools = api.engine.catalog(self.mode)
        self.keys = sorted(k for k, p in pools.items() if self.mode == "pink" or p["kind"] == "knife")
        self.selected = {k: tk.BooleanVar(value=k in app.pools[self.mode]) for k in self.keys}
        self.title("选择收藏品" if self.mode == "pink" else "选择刀池")
        self.configure(bg=PAPER)
        self.transient(app.root)
        self.geometry(f"{px(500)}x{min(px(590),app.root.winfo_screenheight()-px(100))}")
        self.minsize(px(380), px(350))
        inner = box(self)
        inner.pack(fill="both", expand=True, padx=px(22), pady=px(18))
        label(inner, self.title(), 20, INK, True).pack(fill="x")
        info = (
            "最多勾选 8 个收藏品，搜索范围越大，查询越久。"
            if self.mode == "pink"
            else "已固定死手、二代和三代手套池，请再选至少一个刀池。"
        )
        label(inner, info, 12, MUTED).pack(fill="x", pady=px(7))
        search = tk.Entry(inner, font=font(14), bd=0, bg=BASE, relief="flat")
        search.pack(fill="x", ipady=px(6), pady=(px(4), px(8)))
        bottom = box(inner)
        bottom.pack(side="bottom", fill="x", pady=(px(12), 0))
        self.summary = label(bottom, "", 13, MUTED)
        self.summary.pack(side="left")
        button(bottom, "确定", self.commit, "dark").pack(side="right")
        button(bottom, "清空", self.clear).pack(side="right", padx=px(10))
        holder = box(inner)
        holder.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(holder, bg=PAPER, highlightthickness=0)
        scroll = ttk.Scrollbar(holder, command=self.canvas.yview)
        scroll.pack(side="right", fill="y")
        self.canvas.pack(fill="both", expand=True, side="left")
        self.canvas.configure(yscrollcommand=scroll.set)
        body = box(holder)
        self.canvas.create_window(0, 0, anchor="nw", window=body)
        body.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.bind("<MouseWheel>", lambda e: self.canvas.yview_scroll(-int(e.delta / 120), "units"))

        def render(*_):
            for w in body.winfo_children():
                w.destroy()
            query = search.get().strip().lower()
            for k in self.keys:
                names = " ".join(f"{s['zh']} {s['name']}" for s in pools[k]["inputs"])
                if query not in (k + " " + names).lower():
                    continue
                tk.Checkbutton(
                    body,
                    text=k,
                    variable=self.selected[k],
                    command=self.summary_text,
                    bg=PAPER,
                    fg=INK,
                    activebackground=BASE,
                    selectcolor=PAPER,
                    font=font(14),
                    padx=px(7),
                    pady=px(5),
                    anchor="w",
                    cursor="hand2",
                ).pack(fill="x")
            self.canvas.yview_moveto(0)

        search.bind("<KeyRelease>", render)
        render()
        self.summary_text()
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Return>", lambda e: self.commit())
        self.grab_set()
        search.focus_set()

    def summary_text(self):
        n = sum(v.get() for v in self.selected.values())
        self.summary.config(
            text=f"已选 {n} / {self.limit} 个", fg=RED if not 1 <= n <= self.limit else GREEN
        )

    def clear(self):
        for v in self.selected.values():
            v.set(False)
        self.summary_text()

    def commit(self):
        chosen = [k for k in self.keys if self.selected[k].get()]
        if not 1 <= len(chosen) <= self.limit:
            messagebox.showinfo("选择范围", f"请选择 1 至 {self.limit} 个池。", parent=self)
            return
        self.app.pools[self.mode] = chosen if self.mode == "pink" else [*api.engine.GLOVES, *chosen]
        self.app.update_pools()
        self.destroy()


class App:
    def __init__(self, root, store=None):
        self.root = root
        self.store = store if store is not None else CredentialStore()
        self.has_saved = False
        root.title("ECO 炼金佬    /    CS2 自动配炉")
        root.configure(bg=BASE)
        w, h = root.winfo_screenwidth(), root.winfo_screenheight()
        width = min(px(1584), w - px(36))
        height = min(px(850), h - px(95))
        root.geometry(f"{width}x{height}+{max(0,(w-width)//2)}+{max(0,(h-height)//2-px(25))}")
        root.minsize(min(px(965), width), min(px(620), height))
        icon = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "app.ico"
        if icon.exists():
            root.iconbitmap(str(icon))
        ui.styles(root)
        try:
            path = self.store.path.with_name("preferences.json")
        except VaultError:
            path = None
        self.preferences = Preferences(path)
        restored = self.preferences.saved
        self.mode = restored["mode"]
        self.pools = {k: v.copy() for k, v in restored["pools"].items()}
        self.save_timer = None
        self.dirty = False
        self.compact = False
        self.result_settings = None
        self.result_badge = None
        self.data = None
        self.running = False
        self.rows = []
        self.selected = 0
        self.tab = "inputs"
        self.cancel = threading.Event()
        self.queue = queue.Queue()
        self.partner = tk.StringVar()
        self.private = tk.StringVar()
        for field in FIELDS:
            setattr(self, field, tk.StringVar(value=restored[field]))
        self.sidebar()
        self.content()
        self.restore_auth()
        self.partner.trace_add("write", self.auth_edited)
        self.private.trace_add("write", self.auth_edited)
        self.set_mode(self.mode)
        self.chat = Chat(self)
        self.chat.note.config(
            text=self.preferences.note,
            fg=GREEN if self.preferences.note.startswith(("已恢复", "参数自动")) else GOLD,
        )
        root.update_idletasks()
        self.chat.set_visible(width >= px(1230))
        root.bind("<Configure>", lambda e: self.layout() if e.widget is root else None, add="+")
        for field in FIELDS:
            getattr(self, field).trace_add("write", self.schedule_save)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.poll_timer = self.root.after(100, self.poll)
        self.preview_timer = self.root.after(
            180, lambda: self.start(True) if not self.data and not self.running else None
        )

    def snapshot(self):
        values = {k: getattr(self, k).get() for k in FIELDS}
        return dict(**values, mode=self.mode, pools={k: v.copy() for k, v in self.pools.items()})

    def schedule_save(self, *_):
        if not hasattr(self, "chat"):
            return
        self.dirty = True
        if self.save_timer is not None:
            self.root.after_cancel(self.save_timer)
        self.save_timer = self.root.after(400, self.flush_settings)
        if self.data and self.result_badge and self.snapshot() == self.result_settings:
            self.badge.config(**self.result_badge)
        elif self.data and self.snapshot() != self.result_settings:
            text = (
                "上次演示 · 参数已变"
                if self.data["source"] == "synthetic demo"
                else "上次挂价 · 参数已变"
            )
            self.badge.config(text=text, fg=GOLD, bg="#fff0cc")

    def flush_settings(self):
        if self.save_timer is not None:
            self.root.after_cancel(self.save_timer)
            self.save_timer = None
        if self.dirty:
            self.preferences.save(self.snapshot())
            self.chat.note.config(
                text=self.preferences.note,
                fg=GREEN if self.preferences.note.startswith(("参数已", "已恢复", "参数自动")) else GOLD,
            )
            self.dirty = False

    def apply_settings(self, values):
        for field in FIELDS:
            getattr(self, field).set(values[field])
        self.pools = {k: v.copy() for k, v in values["pools"].items()}
        if self.mode != values["mode"]:
            self.set_mode(values["mode"], preview=False)
        else:
            self.update_pools()
        self.flush_settings()

    def layout(self):
        self.chat.layout()
        width = self.root.winfo_width()
        compact = width - (px(321) if self.chat.panel.winfo_manager() == "pack" else 0) < px(1190)
        if self.compact != compact:
            self.compact = compact
            self.stats(self.rows[self.selected] if self.rows else None)
            self.center.pack_configure(padx=px(13 if compact else 21))
            self.set_plan_columns()

    def sidebar(self):
        rail = box(self.root, SIDE, width=px(316))
        rail.pack(side="left", fill="y")
        rail.pack_propagate(False)
        top = box(rail)
        top.pack(fill="x", padx=px(20), pady=px(19))
        ui.logo(top).pack(side="left", padx=(0, px(10)))
        label(top, "ECO 炼金佬", 21, PAPER, True).pack(fill="x")
        label(top, "CS2  /  TRADE-UP      v" + api.VERSION, 11, S_TEXT).pack(fill="x")
        divider(rail, PANEL)
        actions = box(rail)
        actions.pack(side="bottom", fill="x", padx=px(22), pady=px(15))
        self.start_btn = button(actions, "一键自动配炉", lambda: self.start(False), "cta", 16, 46)
        self.start_btn.pack(fill="x")
        self.offline_btn = button(actions, "运行离线演示", lambda: self.start(True), "nav", 13, 34)
        self.offline_btn.pack(fill="x", pady=(px(7), 0))
        self.progress = ttk.Progressbar(actions, style="Search.Horizontal.TProgressbar", maximum=1)
        self.status = label(
            actions, "仅查询行情，不会购买或执行汰换", 12, S_TEXT, wraplength=px(270), justify="left"
        )
        self.status.pack(fill="x", pady=(px(10), 0))
        shell = box(rail)
        shell.pack(fill="both", expand=True)
        cv = tk.Canvas(shell, bg=SIDE, bd=0, highlightthickness=0)
        self.scroller = cv
        bar = ttk.Scrollbar(shell, command=cv.yview)

        def scroll_show(first, last):
            bar.set(first, last)
            if float(first) <= 0 and float(last) >= 1:
                bar.pack_forget()
            elif not bar.winfo_manager():
                bar.pack(side="right", fill="y", before=cv)

        cv.config(yscrollcommand=scroll_show)
        cv.pack(fill="both", expand=True)
        inside = box(cv, SIDE)
        anchor = cv.create_window(0, 0, window=inside, anchor="nw")
        cv.bind("<Configure>", lambda e: cv.itemconfig(anchor, width=e.width))
        inside.bind("<Configure>", lambda e: cv.config(scrollregion=cv.bbox("all")))

        def wheel(e):
            if str(e.widget).startswith(str(cv)) and cv.yview() != (0.0, 1.0):
                cv.yview_scroll(-int(e.delta / 120), "units")

        self.root.bind("<MouseWheel>", wheel, add="+")
        form = box(inside)
        form.pack(fill="x", padx=px(22), pady=px(12))
        self.form = form
        self.mode_area = packrow(form, 0, 9)
        self.pool_header = packrow(form, 2, 4)
        label(self.pool_header, "查询范围", 13, S_TEXT).pack(side="left")
        self.change = button(self.pool_header, "选择范围  ›", lambda: PoolPicker(self), "link", 13, 24)
        self.change.pack(side="right")
        self.pool_text = label(form, "", 14, PAPER, True, wraplength=px(253), justify="left")
        self.pool_text.pack(fill="x")
        first = self.pair(form, "单炉预算 (元)", "计划炉数")
        self.amount = entry(first[0], self.budget)
        self.amount.pack(fill="x")
        combo(first[1], self.count, range(1, 21)).pack(fill="x")
        second = self.pair(form, "卖出费率 (%)", "")
        entry(second[0], self.fee).pack(fill="x")
        self.dynamic = second[1]
        label(form, "排序偏好", 13, S_TEXT).pack(fill="x", pady=(px(12), px(5)))
        combo(form, self.sort, api.SORT).pack(fill="x")
        packrow(form, 17)
        divider(form, "#2d455b")
        account = packrow(form, 13, 6)
        label(account, "ECO 开放平台", 15, PAPER, True).pack(side="left")
        button(account, "清空输入", self.clear, "link", 12, 23).pack(side="right")
        label(form, "Partner ID", 13, S_TEXT).pack(fill="x", pady=(0, px(4)))
        self.id_entry = entry(form, self.partner)
        self.id_entry.pack(fill="x")
        keyrow = packrow(form, 8, 3)
        label(keyrow, "RSA 私钥", 13, S_TEXT).pack(side="left")
        button(keyrow, "导入文件", self.import_key, "link", 12, 23).pack(side="right")
        button(keyrow, "粘贴", self.paste, "link", 12, 23).pack(side="right")
        self.key_entry = entry(form, self.private, True)
        self.key_entry.pack(fill="x")
        self.key_entry.input.bind("<<Paste>>", self.paste)
        controls = packrow(form, 8)
        controls.columnconfigure((0, 1), weight=1, uniform="auth")
        self.save_btn = button(controls, "加密保存授权", self.save_auth, "nav", 13, 31)
        self.save_btn.grid(row=0, column=0, sticky="ew", padx=(0, px(4)))
        self.forget_btn = button(controls, "忘记授权", self.forget_auth, "nav", 13, 31)
        self.forget_btn.grid(row=0, column=1, sticky="ew", padx=(px(4), 0))
        self.auth_note = label(
            form, "默认不保存。仅建议在个人电脑上保存。", 12, S_TEXT, wraplength=px(250), justify="left"
        )
        self.auth_note.pack(fill="x", pady=(px(6), 0))
        for w in form.winfo_children():
            self.bind_combo(w)

    def bind_combo(self, w):
        if isinstance(w, ttk.Combobox):
            w.bind("<MouseWheel>", lambda e: "break")
        for c in w.winfo_children():
            self.bind_combo(c)

    def pair(self, form, left, right):
        parent = packrow(form, 11)
        parent.columnconfigure((0, 1), weight=1, uniform="input")
        result = []
        for j, text in enumerate((left, right)):
            col = box(parent)
            col.grid(row=0, column=j, sticky="new", padx=(px(5) if j else 0, 0 if j else px(5)))
            if text:
                label(col, text, 13, S_TEXT).pack(fill="x", pady=(0, px(5)))
            result.append(col)
        return result

    def set_mode(self, mode, preview=True):
        if self.running:
            return
        self.mode = mode
        for w in self.mode_area.winfo_children() + self.dynamic.winfo_children():
            w.destroy()
        self.mode_area.columnconfigure((0, 1), weight=1, uniform="mode")
        for i, (m, text) in enumerate([("pink", "十粉上红"), ("gold", "五红刀套")]):
            button(
                self.mode_area, text, lambda v=m: self.set_mode(v), "cta" if mode == m else "nav", 14, 39
            ).grid(row=0, column=i, sticky="ew", padx=(px(3) if i else 0, 0 if i else px(3)))
        pink = mode == "pink"
        label(self.dynamic, "最多混池数" if pink else "手套磨损上限", 13, S_TEXT).pack(
            fill="x", pady=(0, px(5))
        )
        if pink:
            combo(self.dynamic, self.mix, (1, 2, 3)).pack(fill="x")
            self.bind_combo(self.dynamic)
        else:
            entry(self.dynamic, self.limit).pack(fill="x")
        self.update_pools()
        if self.data and self.data["mode"] != mode:
            self.data = None
            self.rows = []
            self.display(dict(mode=mode, source="synthetic demo", plan=[], alternatives=[], stats={}))
            if preview:
                self.start(True)
            else:
                self.badge.config(text="等待配炉")
                self.set_status("参数已更新，请开始配炉或运行离线演示。")
                self.hint.config(text="当前模式已变更，等待新结果。")

    def update_pools(self):
        names = self.pools[self.mode]
        self.schedule_save()
        self.pool_text.config(
            text="  ·  ".join(names[:5]) + (f"  等 {len(names)} 池" if len(names) > 5 else "")
        )

    def restore_auth(self):
        try:
            saved = self.store.load()
            if saved is None:
                return
            partner, secret = saved
            api.credentials(partner, secret)
        except (VaultError, api.UserError):
            self.auth_note.config(text="无法读取本机授权，请重新填写并保存。", fg="#ffce9e")
            return
        self.partner.set(partner)
        self.private.set(secret)
        self.has_saved = True
        self.auth_note.config(text="已从当前 Windows 账户载入授权。", fg=ACCENT)

    def auth_edited(self, *_):
        note = (
            "本次修改未保存，重启后仍用原授权。"
            if self.has_saved
            else "尚未保存。仅建议在个人电脑上保存。"
        )
        self.auth_note.config(text=note, fg=S_TEXT)

    def save_auth(self):
        if self.running:
            return
        try:
            partner = self.partner.get().strip()
            secret = clean_key(self.private.get())
            api.credentials(partner, secret)
            self.store.save(partner, secret)
        except api.UserError as exc:
            self.auth_note.config(text="未保存。" + str(exc), fg="#ffce9e")
            return
        except VaultError:
            self.auth_note.config(text="加密保存失败，请检查本机账户和目录权限。", fg="#ffce9e")
            return
        self.has_saved = True
        self.auth_note.config(text="已加密保存，下次打开将自动填入。", fg=ACCENT)

    def forget_auth(self):
        if self.running:
            return
        try:
            self.store.forget()
        except VaultError:
            self.auth_note.config(text="删除失败，请检查本机目录权限后重试。", fg="#ffce9e")
            return
        self.has_saved = False
        self.clear()
        self.auth_note.config(text="已清空输入并移除本机保存的授权。", fg=S_TEXT)

    def clear(self):
        self.partner.set("")
        self.private.set("")

    def paste(self, event=None):
        if self.running:
            return "break"
        self.private.set("")
        try:
            self.private.set(clean_key(self.root.clipboard_get()))
            self.key_entry.input.icursor("end")
        except tk.TclError:
            self.set_status("剪贴板中没有可用文本。")
        except api.UserError as exc:
            self.set_status(str(exc))
        return "break"

    def import_key(self):
        name = filedialog.askopenfilename(
            parent=self.root,
            title="选择 ECO RSA 私钥",
            filetypes=[("RSA 私钥", "*.pem *.key *.txt"), ("所有文件", "*.*")],
        )
        if not name:
            return
        try:
            self.private.set("")
            with open(name, "rb") as f:
                raw = f.read(32769)
            if len(raw) > 32768:
                raise ValueError()
            self.private.set(clean_key(raw.decode("utf-8-sig")))
            self.set_status("已读入私钥。点击一键自动配炉开始查询。")
        except (OSError, ValueError, api.UserError):
            self.set_status("请导入未加密的 PEM 或 Base64 私钥。")

    def content(self):
        panel = self.center = box(self.root)
        panel.pack(side="left", fill="both", expand=True, padx=px(24), pady=px(18))
        head = packrow(panel, 0, 14)
        self.heading = label(head, "配炉工作台", 21, INK, True)
        self.heading.pack(side="left")
        self.badge = label(head, "准备中", 12, GOLD, True, "#fff0cc")
        self.badge.config(anchor="center")
        self.badge.pack(side="left", padx=px(12), ipadx=px(10), ipady=px(4))
        self.chat_btn = button(head, "配炉助手", lambda: self.chat.toggle(), "active", 13, 35)
        self.chat_btn.pack(side="right")
        button(head, "关于", self.about, "plain", 12).pack(side="right")
        self.export = button(head, "导出报告", self.save, "dark", 13, 35)
        self.export.pack(side="right", padx=px(4))
        self.export["state"] = "disabled"
        self.summary = box(panel, PAPER)
        self.summary.pack(fill="x")
        self.info = label(panel, "", 12, MUTED)
        self.info.pack(fill="x", pady=(px(12), px(7)))
        picker = box(panel, PAPER)
        picker.pack(fill="x")
        self.choices = ttk.Treeview(
            picker,
            columns=("plan", "count", "cost", "delta", "rate", "loss"),
            show="headings",
            selectmode="browse",
            height=5,
        )
        self.set_plan_columns()
        self.choices.tag_configure("other", foreground=MUTED)
        self.attach(self.choices, picker)
        self.choices.bind("<<TreeviewSelect>>", self.choose)
        tools = packrow(panel, 14, 7)
        self.tabs = box(tools)
        self.tabs.pack(side="left")
        self.copy_btn = button(tools, "复制选中行", self.copy_row, "white")
        self.copy_btn.pack(side="right")
        self.copy_float = button(tools, "复制磨损", lambda: self.copy_row(True), "white")
        self.copy_float.pack(side="right", padx=px(5))
        bottom = packrow(panel)
        bottom.pack_configure(side="bottom", pady=(px(10), 0))
        self.hint = label(bottom, "", 12, MUTED)
        self.hint.pack(fill="x")
        self.detailbox = box(panel, PAPER)
        self.detailbox.pack(fill="both", expand=True)
        self.detail = ttk.Treeview(
            self.detailbox,
            columns=("name", "pool", "wear", "unit", "extra"),
            show="headings",
            selectmode="browse",
            height=2,
        )
        self.detail.tag_configure("even", background="#f8fafc")
        self.detail.bind("<Control-c>", lambda e: self.copy_row())
        self.detail.bind("<Double-1>", lambda e: self.copy_row())
        self.attach(self.detail, self.detailbox)
        self.stats(None)
        self.switch("inputs")

    def set_plan_columns(self):
        self.columns(
            self.choices,
            list(
                zip(
                    ("方案", "配比", "成本", "期望差额", "收益率", "亏损概率"),
                    (66, 186, 76, 79, 66, 76) if self.compact else (78, 240, 98, 94, 82, 90),
                )
            ),
        )
        if self.data:
            for j, row in enumerate(self.rows):
                self.choices.set(str(j), "count", self.plan_title(row))

    def plan_title(self, row):
        text = title_counts(row)
        return text.replace("  +  ", "+") if self.compact else text

    def columns(self, tree, options):
        for i, (col, (title, width)) in enumerate(zip(tree["columns"], options)):
            anchor = "w" if i <= 1 else "e"
            tree.heading(col, text=title, anchor=anchor)
            tree.column(
                col,
                anchor=anchor,
                width=px(width),
                minwidth=px(
                    width
                    if (tree is self.choices and i == 1) or (tree is not self.choices and i in (0, 2))
                    else min(width, 72)
                ),
                stretch=i == 1 if tree is self.choices else i == 0,
            )

    def attach(self, tree, parent):
        scroll = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
        horizontal = ttk.Scrollbar(parent, orient="horizontal", command=tree.xview)

        def show(first, last):
            horizontal.set(first, last)
            if float(first) <= 0 and float(last) >= 1:
                horizontal.grid_remove()
            else:
                horizontal.grid(row=1, column=0, sticky="ew")

        tree.config(yscrollcommand=scroll.set, xscrollcommand=show)
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)
        tree.grid(in_=parent, row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")

    def stats(self, row):
        for w in self.summary.winfo_children():
            w.destroy()
        for j, (key, name) in enumerate(
            [
                ("cost", "单炉成本"),
                ("net_ev", "净期望"),
                ("expected_profit", "期望差额"),
                ("roi_pct", "收益率"),
                ("loss_pct", "亏损概率"),
            ]
        ):
            self.summary.columnconfigure(j, weight=1, uniform="stat")
            cell = box(self.summary)
            cell.grid(row=0, column=j, sticky="ew", padx=px(6 if self.compact else 12), pady=px(14))
            label(cell, name, 13, MUTED).pack(fill="x")
            text = "—"
            color = INK
            if row:
                value = Decimal(row[key])
                text = f"{value}%" if j >= 3 else money(value)
                if j in (2, 3):
                    color = GREEN if value >= 0 else RED
                    text = ("+" if value > 0 else "") + text
                if j == 4:
                    color = GOLD
            label(cell, text, (16 if self.compact else 20) if len(text) < 11 else 13, color, True).pack(
                fill="x", pady=(px(5), 0)
            )

    def display(self, report):
        self.data = report
        self.result_settings = self.snapshot()
        self.selected = 0
        demo = report["source"] == "synthetic demo"
        self.heading.config(
            text=("十粉上红" if report["mode"] == "pink" else "五红刀套") + "  /  配炉结果"
        )
        self.badge.config(
            text="离线演示 · 虚构行情" if demo else "ECO 挂价 · " + datetime.now().strftime("%H:%M"),
            fg=GOLD if demo else GREEN,
            bg="#fff0cc" if demo else "#d7f6ec",
        )
        self.result_badge = {k: self.badge[k] for k in ("text", "fg", "bg")}
        self.rows = report["plan"] + report["alternatives"]
        self.export["state"] = "normal" if self.rows else "disabled"
        self.choices.delete(*self.choices.get_children())
        self.choices.configure(height=min(5, max(2, len(self.rows))))
        n = len(report["plan"])
        for j, row in enumerate(self.rows):
            main = j < n
            text = ("主计划 " + str(j + 1)) if main else ("备选 " + str(j - n + 1))
            self.choices.insert(
                "",
                "end",
                iid=str(j),
                values=(
                    text,
                    self.plan_title(row),
                    money(row["cost"]),
                    money(row["expected_profit"]),
                    row["roi_pct"] + "%",
                    row["loss_pct"] + "%",
                ),
                tags=() if main else ("other",),
            )
        stats = report["stats"]
        self.info.config(
            text=f"主计划 {n} 炉   /   备选 {len(self.rows)-n} 组      ·      完整估值 {stats.get('priced',0)} 组     缺价 {stats.get('unpriced',0)} 组     复核剔除 {report.get('removed',0)} 件"
        )
        self.hint.config(
            text="同一主计划不重料，备选可能共用材料。估值按挂价和概率计算，实际收益会有波动。"
        )
        if self.rows:
            self.choices.selection_set("0")
            self.choices.see("0")
            self.stats(self.rows[0])
            self.switch("inputs")
        else:
            self.stats(None)
            self.switch("inputs")
            self.hint.config(text="没有符合条件的完整方案。请检查预算、所选池及缺价情况。")
        if demo:
            self.set_status("演示使用固定示例池和虚构报价。填好授权后即可查询真实行情。")
        else:
            skipped = report.get("skipped", 0)
            self.set_status(
                f"已复核 {n} 炉，跳过 {skipped} 项不完整查询。"
                if n
                else "当前条件下无完整主计划，可调整选池或预算。"
            )

    def choose(self, event=None):
        sel = self.choices.selection()
        if not sel:
            return
        self.selected = int(sel[0])
        self.stats(self.rows[self.selected])
        self.hint.config(
            text=title_counts(self.rows[self.selected])
            + "    ·    "
            + (
                "备选可能与计划重料"
                if self.selected >= len(self.data["plan"])
                else "挂价估值，实际收益会有波动。"
            )
        )
        self.switch(self.tab)

    def switch(self, tab):
        self.tab = tab
        self.detail.delete(*self.detail.get_children())
        for w in self.tabs.winfo_children():
            w.destroy()
        row = self.rows[self.selected] if self.rows else {"inputs": [], "outcomes": []}
        for code, text in (("inputs", "材料清单"), ("outcomes", "产物概率")):
            button(
                self.tabs,
                f"{text}  {len(row[code])}",
                lambda v=code: self.switch(v),
                "dark" if tab == code else "white",
                13,
                34,
            ).pack(side="left", padx=(0, px(5)))
        inp = tab == "inputs"
        self.columns(
            self.detail,
            [
                (("原料" if inp else "可能产物"), 225),
                ("来源", 100),
                ("实际磨损" if inp else "预测磨损", 176 if inp else 125),
                ("单价" if inp else "在售价", 93),
                ("资产编号" if inp else "概率", 140 if inp else 102),
            ],
        )
        self.values = []
        for i, o in enumerate(row[tab]):
            data = (
                o["zh"],
                o["pool"],
                str(o["wear"]) if o["wear"] is not None else "原版",
                money(o["price"]),
                o["id"] if inp else f"{float(Fraction(o['p'])):.4%}",
            )
            self.values.append(data)
            self.detail.insert("", "end", iid=str(i), values=data, tags=("even",) if i % 2 else ())
        self.detail.yview_moveto(0)
        self.detail.xview_moveto(0)
        if self.values:
            self.detail.selection_set("0")

    def copy_row(self, wear=False):
        sel = self.detail.selection()
        if not sel:
            return
        values = self.values[int(sel[0])]
        self.root.clipboard_clear()
        self.root.clipboard_append(values[2] if wear else "\t".join(values))
        self.hint.config(text="已复制磨损值。" if wear else "已复制整行，可以粘贴到表格中。")

    def save(self):
        if not self.data:
            return
        path = filedialog.asksaveasfilename(
            parent=self.root,
            initialfile=f"ECO-{self.data['mode']}-{datetime.now():%Y%m%d-%H%M%S}",
            title="保存本地配炉报告",
            defaultextension=".html",
            filetypes=[("HTML 网页", "*.html"), ("JSON 数据", "*.json")],
        )
        if not path:
            return
        try:
            dest = Path(path)
            if dest.suffix.lower() not in (".html", ".json"):
                raise ValueError()
            text = (
                api.page(self.data)
                if dest.suffix.lower() == ".html"
                else json.dumps(self.data, ensure_ascii=False, default=str, indent=2)
            )
            dest.write_text(text, encoding="utf8")
            self.hint.config(text="报告已保存到 " + dest.name)
        except (ValueError, OSError):
            messagebox.showerror("导出失败", "请使用可写的 .html 或 .json 文件路径。", parent=self.root)

    def about(self):
        text = (
            "ECO 炼金佬  v"
            + api.VERSION
            + "\n\n独立开源桌面工具 · MIT\n只读请求 ECO 开放平台，私钥只用于本机签名。\n\n按材料占比与池内等权估算。较大搜索会剪枝，结果不保证全局最优。卖出费率默认为假设值，不含提现或分成。\n\n数据来源  ByMykel / CSGO-API\n项目  github.com/XMLL-collab/ECO-lianjinlao"
        )
        notices = Path(getattr(sys, "_MEIPASS", "")) / "NOTICES.txt"
        if getattr(sys, "frozen", False) and notices.is_file():
            if messagebox.askyesno("关于", text + "\n\n查看软件许可说明？", parent=self.root):
                os.startfile(str(notices))
        else:
            messagebox.showinfo("关于", text, parent=self.root)

    def set_status(self, text):
        self.status.config(text=text)

    def lock_form(self, busy):
        def lock(widget):
            if isinstance(widget, (ttk.Combobox, tk.Button, tk.Entry)):
                widget.config(
                    state=(
                        "disabled"
                        if busy
                        else ("readonly" if isinstance(widget, ttk.Combobox) else "normal")
                    )
                )
            for w in widget.winfo_children():
                lock(w)

        lock(self.form)

    def start(self, offline):
        if self.running:
            if not offline:
                self.cancel.set()
                self.start_btn.config(state="disabled", text="正在取消…")
                self.set_status("正在等待当前请求结束。")
            return
        try:
            config = api.settings(
                self.budget.get(),
                self.count.get(),
                self.fee.get(),
                self.sort.get(),
                self.mix.get(),
                self.limit.get() if self.mode == "gold" else "0.14999",
            )
            if not offline and not (self.partner.get().strip() and self.private.get().strip()):
                (self.id_entry if not self.partner.get().strip() else self.key_entry).input.focus_set()
                self.scroller.yview_moveto(1)
                raise api.UserError("请先填写 Partner ID 和 RSA 私钥。")
        except api.UserError as exc:
            self.set_status(str(exc))
            return
        self.flush_settings()
        self.chat.ai.dismiss()
        if not offline:
            self.chat.pending = True
        self.running = True
        self.cancel.clear()
        self.started = time.monotonic()
        self.busy = "正在计算演示" if offline else "正在连接 ECO"
        self.set_status(self.busy)
        self.start_btn.configure(text="取消本次配炉")
        self.offline_btn.configure(state="disabled")
        self.lock_form(True)
        self.progress.configure(value=0)
        self.progress.pack(fill="x", before=self.status, pady=(px(8), 0))
        old = "演示数据" if self.data and self.data["source"] == "synthetic demo" else "上次挂价"
        self.badge.configure(
            text=f"正在计算 · {old}" if self.data else "正在计算", bg="#fff0cc", fg=GOLD
        )
        threading.Thread(
            target=api.launch_job,
            args=(
                self.queue,
                self.cancel,
                self.mode,
                list(self.pools[self.mode]),
                config,
                "" if offline else self.partner.get(),
                "" if offline else self.private.get(),
                offline,
            ),
            daemon=True,
        ).start()
        return True

    def poll(self):
        try:
            while True:
                item = self.queue.get_nowait()
                if item[0] == "progress":
                    self.busy = item[1]
                    if item[2] is not None:
                        self.progress.configure(value=item[2])
                    continue
                self.running = False
                self.start_btn.configure(state="normal", text="一键自动配炉")
                self.offline_btn.configure(state="normal")
                self.lock_form(False)
                self.progress.pack_forget()
                if item[0] == "result" and not self.cancel.is_set():
                    self.display(item[1])
                else:
                    self.set_status(item[1] if item[0] == "error" else "已取消本次配炉。")
                    self.badge.config(
                        text=(
                            "上次结果 · "
                            + ("虚构演示" if self.data["source"] == "synthetic demo" else "历史挂价")
                            if self.data
                            else "无结果"
                        ),
                        fg=GOLD,
                        bg="#fff0cc",
                    )
                self.chat.complete(item[0] == "result" and not self.cancel.is_set())
        except queue.Empty:
            pass
        if self.running and not self.cancel.is_set():
            t = int(time.monotonic() - self.started)
            self.set_status(f"{self.busy}    {t//60:02d}:{t%60:02d}")
        self.poll_timer = self.root.after(120, self.poll)

    def close(self):
        self.cancel.set()
        self.flush_settings()
        self.clear()
        self.root.after_cancel(self.poll_timer)
        self.root.after_cancel(self.preview_timer)
        self.root.destroy()


def create(store=None):
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except OSError:
            pass
    root = tk.Tk()
    root.withdraw()
    dpi = root.winfo_fpixels("1i") / 96
    ui.SCALE = max(0.81, min(dpi, root.winfo_screenwidth() / 1050, root.winfo_screenheight() / 790))
    return App(root, store)


def self_test():
    """Exercise the packaged window, both catalogs, TLS stack and local RSA loading offline."""
    import requests
    import ssl
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    ssl.create_default_context(cafile=requests.certs.where())
    test_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = test_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    from tempfile import TemporaryDirectory

    secret = clean_key(pem.decode("ascii"))
    api.credentials("demo", secret)
    with TemporaryDirectory() as tmp:
        store = CredentialStore(Path(tmp) / "self-test.dpapi")
        store.save("demo", secret)
        app = create(store)
        try:
            if app.partner.get() != "demo" or app.private.get() != secret:
                return 6
            app.forget_auth()
            if store.load() is not None or app.private.get() or app.partner.get():
                return 7
            app.chat.submit("五红刀套，选鲍伊，费率1%，预算1800，磨损0.13")
            restored = Preferences(store.path.with_name("preferences.json")).saved
            if (
                restored["limit"] != "0.13"
                or restored["pools"]["gold"][-1:] != ["鲍伊"]
                or restored["budget"] != "1800"
            ):
                return 8
            app.chat.submit("恢复默认参数")
            if app.mode != "pink":
                return 9
            import model_api

            config = model_api.configure("https://example.invalid/v1", "sample-test-only", "local-smoke")
            app.chat.ai.store.save(config)
            if app.chat.ai.store.load() != config:
                return 10
            app.chat.ai.store.forget()
            _, op, proposed = model_api.decode(
                '{"reply":"试算","action":"live","changes":{"budget":1666}}', app.snapshot()
            )
            if op != "live" or proposed["budget"] != "1666":
                return 11
            return test_modes(app)
        finally:
            app.close()


def test_modes(app):
    root = app.root
    for mode in ("pink", "gold"):
        app.chat.submit(("十粉上红" if mode == "pink" else "五红刀套") + "，离线演示")
        start = time.monotonic()
        while True:
            root.update()
            if app.data and app.data["mode"] == mode and not app.running:
                break
            if time.monotonic() - start > 15:
                return 2
            time.sleep(0.03)
        if not app.rows or not app.detail.get_children() or not app.choices.get_children():
            return 3
        app.chat.submit("哪组最稳")
        app.chat.submit("产物概率")
        if app.tab != "outcomes" or not app.values or "ECO-lianjinlao" not in api.page(app.data):
            return 4
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        try:
            result = self_test()
        except Exception:
            result = 5
        sys.exit(result)
    app = create()
    app.root.deiconify()
    app.root.mainloop()
