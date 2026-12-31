"""Docked recipe conversation. Optional model service, no transcript persistence."""

import tkinter as tk
from tkinter import ttk
from fractions import Fraction

import commands
import model_api as model
from model_ui import Assistant
import service as api
from design import box, button, label, px, font, BASE, INK, PAPER, GREEN, MUTED, LINE

HELP = (
    "可以分几次说，我会沿用当前参数。\n\n"
    "十粉上红，蛇噬、反冲，预算 1500，费率 1%，2 炉\n\n"
    "五红刀套，选猎杀和鲍伊，磨损上限 0.12，风险最低\n\n"
    "发送「开始配炉」查询 ECO，或发送「离线演示」试算。还可以问「哪组最稳」「备选 2」「产物概率」。"
)
MINT = "#ddf8ef"


class Chat:
    def __init__(self, app):
        self.app = app
        self.visible = False
        self.pending = False
        self.frames = []
        self.ai = Assistant(self)
        self.panel = box(app.root, PAPER, width=px(321))
        self.panel.pack_propagate(False)
        head = box(self.panel)
        head.pack(fill="x", padx=px(16), pady=(px(19), px(12)))
        label(head, "配炉助手", 18, INK, True).pack(side="left")
        self.badge = label(head, "本地指令", 11, GREEN, True, MINT)
        self.badge.pack(side="left", padx=px(7), ipadx=px(5), ipady=px(3))
        button(head, "收起", self.toggle, "white", 12, 27).pack(side="right")
        button(head, "模型设置", self.ai.settings, "active", 12, 27).pack(side="right")
        self.provider = label(self.panel, "", 12, MUTED)
        self.provider.pack(fill="x", padx=px(16), pady=(0, px(10)))
        box(self.panel, LINE, height=px(1)).pack(fill="x")
        self.note = label(self.panel, "", 12, GREEN, False, PAPER)
        self.note.pack(side="bottom", fill="x", padx=px(16), pady=(px(7), px(14)))
        composer = box(self.panel, BASE)
        composer.pack(side="bottom", fill="x", padx=px(14))
        self.input = tk.Text(
            composer,
            height=3,
            font=font(14),
            bg=BASE,
            fg=INK,
            bd=0,
            padx=px(11),
            pady=px(10),
            width=1,
            wrap="char",
            highlightthickness=0,
            insertbackground=GREEN,
            undo=False,
        )
        self.input.pack(fill="x")
        self.placeholder = label(self.input, "输入配炉要求，或问问当前方案…", 13, MUTED)
        self.placeholder.place(x=px(10), y=px(10))
        self.placeholder.bind("<Button-1>", lambda e: self.input.focus_set())
        self.input.bind("<FocusIn>", lambda e: self.placeholder.place_forget())
        self.input.bind(
            "<FocusOut>",
            lambda e: (
                self.placeholder.place(x=px(10), y=px(10))
                if not self.input.get("1.0", "end-1c")
                else None
            ),
        )
        self.input.bind("<Return>", self.enter)
        self.input.bind("<KP_Enter>", self.enter)
        self.input.bind("<<Paste>>", self.paste)
        actions = box(composer)
        actions.pack(fill="x", padx=px(8), pady=(0, px(8)))
        label(actions, "Enter 发送  ·  Shift 换行", 11, MUTED).pack(side="left")
        self.send_btn = button(actions, "发送  ↑", self.submit, "dark", 13, 31)
        self.send_btn.pack(side="right")
        quick = box(self.panel)
        quick.pack(side="bottom", fill="x", padx=px(14), pady=px(11))
        quick.columnconfigure((0, 1, 2), weight=1, uniform="quick")
        for n, cmd in enumerate(
            ("当前参数", "哪组最稳", "材料清单", "离线演示", "开始配炉", "取消配炉")
        ):
            button(
                quick, cmd, lambda s=cmd: self.submit(s), "active" if n == 4 else "plain", 12, 29
            ).grid(row=n // 3, column=n % 3, padx=px(2), pady=px(2), sticky="ew")
        links = box(self.panel)
        links.pack(side="bottom", fill="x", padx=px(7))
        button(links, "指令示例", lambda: self.submit("帮助"), "white", 12, 26).pack(side="left")
        button(links, "清空对话", self.clear, "white", 12, 26).pack(side="right")
        body = box(self.panel)
        body.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(body, bg=PAPER, highlightthickness=0, bd=0)
        bar = ttk.Scrollbar(body, orient="vertical", command=self.canvas.yview)
        self.canvas.pack(side="left", fill="both", expand=True)

        def scroll(a, b):
            bar.set(a, b)
            if float(a) <= 0 and float(b) >= 1:
                bar.pack_forget()
            elif not bar.winfo_manager():
                bar.pack(side="right", fill="y")

        self.canvas.config(yscrollcommand=scroll)
        self.thread = box(self.canvas, PAPER)
        anchor = self.canvas.create_window(0, 0, anchor="nw", window=self.thread)

        def resize(event):
            self.canvas.itemconfig(anchor, width=event.width)
            self.canvas.yview_moveto(1)

        self.canvas.bind("<Configure>", resize)
        self.thread.bind(
            "<Configure>", lambda e: self.canvas.config(scrollregion=self.canvas.bbox("all"))
        )

        def wheel(e):
            if str(e.widget).startswith(str(self.canvas)) and self.canvas.yview() != (0.0, 1.0):
                self.canvas.yview_scroll(-int(e.delta / 120), "units")

        app.root.bind("<MouseWheel>", wheel, add="+")
        self.clear()

    def toggle(self):
        self.set_visible(not self.visible)
        if self.visible:
            self.input.focus_set()

    def set_visible(self, visible):
        self.visible = visible
        self.app.chat_btn.config(text="收起助手" if visible else "配炉助手")
        if visible:
            self.panel.pack(side="right", fill="y", before=self.app.center)
            self.layout()
            self.canvas.yview_moveto(1)
        else:
            self.panel.place_forget()
            self.panel.pack_forget()
        self.app.layout()

    def layout(self):
        if not self.visible:
            return
        narrow = self.app.root.winfo_width() < px(1230)
        if narrow and self.panel.winfo_manager() != "place":
            self.panel.pack_forget()
            self.panel.place(relx=1, y=0, anchor="ne", width=px(321), relheight=1)
            self.panel.lift()
        elif not narrow and self.panel.winfo_manager() != "pack":
            self.panel.place_forget()
            self.panel.pack(side="right", fill="y", before=self.app.center)

    def clear(self):
        self.ai.reset()
        self.input.delete("1.0", "end")
        for frame in self.frames:
            frame.destroy()
        self.frames.clear()
        if self.ai.enabled:
            self.say(
                "可以自由描述目标，我会结合当前方案分析。点击「按此配炉」才会执行模型建议的实时查询。"
            )
            self.say("例如，预算不变，把收益率和亏损概率一起考虑，你更推荐哪组？")
        else:
            self.say("想配什么炉？告诉我预算、费率和选池。打开「模型设置」可接入自己的大模型。")
            self.say("试试这样说\n十粉上红，选蛇噬和反冲，预算 1500，费率 1%，配 2 炉")
        self.say("当前参数\n" + commands.summary(self.app.snapshot()))

    def say(self, text, user=False):
        frame = box(self.thread)
        frame.pack(fill="x", padx=px(14), pady=(px(12), px(1)))
        side = "right" if user else "left"
        label(frame, "我" if user else "配炉助手", 11, MUTED, True).pack(
            anchor="e" if user else "w", pady=(0, px(4))
        )
        bubble = box(frame, MINT if user else "#f1f5f9")
        bubble.pack(anchor="e" if user else "w")
        label(bubble, text, 13, INK, wraplength=px(239), justify="left").pack(padx=px(11), pady=px(10))
        self.frames.append(frame)
        if len(self.frames) > 60:
            self.frames.pop(0).destroy()
        self.canvas.update_idletasks()
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self.canvas.yview_moveto(1)

    def enter(self, event):
        if event.state & 1:
            return None
        self.submit()
        return "break"

    def paste(self, event):
        try:
            if not self.is_safe(self.app.root.clipboard_get()):
                self.say("这里仅输入配炉指令。请在左侧授权区导入私钥。")
                return "break"
        except tk.TclError:
            return "break"

    def is_safe(self, text):
        return model.safe_message(text, self.ai.config, self.app.partner.get(), self.app.private.get())

    def submit(self, message=None):
        typed = message is None
        if message is None:
            message = self.input.get("1.0", "end-1c").strip()
            self.input.delete("1.0", "end")
        if not message:
            return
        if not self.is_safe(message):
            return self.say("请勿在对话中输入授权或密钥，请使用对应的设置区。")
        if len(message) > (2000 if self.ai.enabled else 180):
            return self.say("消息太长，请分段发送。")
        if self.ai.busy:
            if message in ("停止", "取消", "取消配炉"):
                return self.ai.stop()
            if message == "清空对话":
                return self.clear()
            if typed:
                self.input.insert("1.0", message)
            return self.say("正在等待模型，请稍候或点「停止等待」。")
        self.say(message, True)
        app = self.app
        try:
            if (
                typed
                and self.ai.enabled
                and message
                not in (
                    "帮助",
                    "清空对话",
                    "取消配炉",
                    "取消",
                    "停止",
                    "当前参数",
                    "恢复默认参数",
                    "开始配炉",
                    "离线演示",
                )
            ):
                return self.ai.ask(message)
            op, values = commands.parse(message, app.snapshot())
            if op == "help":
                return self.say(HELP)
            if op == "clear":
                return self.clear()
            if op == "settings":
                return self.say(commands.summary(values))
            if op == "cancel":
                self.ai.dismiss()
                if app.running:
                    app.start(False)
                    return self.say("已请求取消，当前请求结束后停止。")
                return self.say("当前没有运行中的任务。")
            if app.running:
                return self.say("正在配炉，请稍候。发送「取消配炉」可以停止。")
            if op in ("edit", "reset", "live", "demo"):
                if op == "live" and self.ai.proposal:
                    return self.ai.confirm(True)
                return self.execute(op, values)
            self.show_result(op)
        except api.UserError as exc:
            self.say(str(exc))

    def execute(self, op, values):
        self.ai.dismiss()
        app = self.app
        app.apply_settings(values)
        if op in ("edit", "reset"):
            return self.say(
                ("已恢复默认参数" if op == "reset" else "已更新参数")
                + "\n"
                + commands.summary(values)
                + "\n发送「开始配炉」查实时行情。"
            )
        if app.start(op == "demo"):
            self.pending = True
            self.say(
                "正在用固定示例池和虚构报价试算。"
                if op == "demo"
                else "已开始查询 ECO 挂价。\n" + commands.summary(values)
            )
        else:
            self.say(app.status["text"])

    def show_result(self, op):
        app = self.app
        idx, title = commands.pick(op, app.rows, len(app.data["plan"]) if app.data else 0, app.selected)
        app.choices.selection_set(str(idx))
        app.choices.see(str(idx))
        app.choose()
        row = app.rows[idx]
        demo = app.data["source"] == "synthetic demo"
        source = "离线示例" if demo else "ECO 挂价"
        if app.result_settings != app.snapshot():
            source += "（改参前）"
        if op in ("inputs", "outcomes"):
            app.switch(op)
            items = row[op]
            if op == "inputs":
                text = "\n".join(f"{i['zh']}  ¥{i['price']}" for i in items)
            else:
                items = sorted(items, key=lambda i: Fraction(i["p"]), reverse=True)
                text = "\n".join(f"{i['zh']}  {float(Fraction(i['p'])):.2%}" for i in items[:5])
                if len(items) > 5:
                    text += f"\n共 {len(items)} 项，完整概率见中间表格。"
            return self.say(f"{source} · {title}\n" + text)
        prefix = {
            "safest": "当前列表中，这组亏损概率最低。",
            "best": "当前列表中，这组收益率最高。",
            "cheapest": "当前列表中，这组成本最低。",
        }.get(op)
        self.say((prefix + "\n" if prefix else "") + commands.explain(row, title, source))

    def complete(self, ok):
        if not self.pending:
            return
        self.pending = False
        if not ok or not self.app.rows:
            self.say(
                self.app.status["text"]
                if not ok
                else "未找到完整方案，可提高预算、调整查询范围或放宽手套磨损上限。"
            )
        else:
            self.show_result("result")
