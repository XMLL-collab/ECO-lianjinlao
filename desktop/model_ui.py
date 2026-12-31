"""Model connection dialog and background chat requests. Tk stays on its main thread."""

import queue
import threading
import tkinter as tk

from design import box, button, label, font, px, BASE, PAPER, INK, MUTED, LINE, GREEN, RED, NAVY
from vault import VaultError
import commands
import model_api as model
import service as api


def background(root, task, done):
    """Never let a worker access Tk, including when a request outlives its window."""
    result = queue.Queue()

    def work():
        try:
            result.put((task(), None))
        except api.UserError as exc:
            result.put((None, str(exc)))
        except Exception:
            result.put((None, "模型请求未完成，请检查兼容性或切回本地指令。"))

    def check():
        try:
            value, error = result.get_nowait()
        except queue.Empty:
            root.after(100, check)
        else:
            done(value, error)

    threading.Thread(target=work, daemon=True).start()
    root.after(100, check)


class Settings(tk.Toplevel):
    def __init__(self, assistant):
        super().__init__(assistant.chat.app.root)
        self.assistant = assistant
        self.title("模型设置")
        self.transient(self.master)
        self.configure(bg=PAPER)
        self.resizable(False, False)
        self.grab_set()
        self.test_id = 0
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        outer = box(self)
        outer.pack(fill="both", expand=True, padx=px(23), pady=px(17))
        label(outer, "连接你的大模型", 20, INK, True).pack(fill="x")
        label(outer, "兼容 OpenAI Chat Completions · 对话可能产生服务商费用", 12, MUTED).pack(
            fill="x", pady=(px(4), px(8))
        )
        config = assistant.config
        self.url = tk.StringVar(self, value=config.url if config else "")
        self.name = tk.StringVar(self, value=config.model if config else "")
        self.key = tk.StringVar(self, value=config.key if config else "")
        self.enabled = tk.BooleanVar(self, value=config.enabled if config else True)
        self.using_saved = bool(config and config.key)
        for title, var, detail in [
            ("API 地址", self.url, "可填 https://example.com/v1 或完整的 /chat/completions 地址"),
            ("模型名称", self.name, "按服务商提供的模型 ID 填写，含大小写和版本号"),
            ("API 密钥", self.key, "只填模型密钥，不要填 ECO 授权。本机免鉴权服务可留空"),
        ]:
            label(outer, title, 13, INK, True).pack(fill="x", pady=(px(8), px(4)))
            entry = tk.Entry(
                outer,
                textvariable=var,
                font=font(14),
                bg=BASE,
                fg=INK,
                relief="flat",
                bd=0,
                width=43,
                exportselection=False,
                show="●" if var is self.key else "",
            )
            entry.pack(fill="x", ipady=px(7))
            if var is self.key:
                self.key_entry = entry
                entry.bind("<<Copy>>", lambda e: "break")
                entry.bind("<<Cut>>", lambda e: "break")
            label(outer, detail, 12, MUTED).pack(fill="x", pady=(px(4), 0))
        tk.Checkbutton(
            outer,
            text="启用大模型对话",
            variable=self.enabled,
            font=font(14, True),
            bg=PAPER,
            fg=INK,
            activebackground=PAPER,
            anchor="w",
            bd=0,
            highlightthickness=0,
        ).pack(fill="x", pady=(px(12), px(5)))
        info = box(outer, BASE)
        info.pack(fill="x")
        label(
            info,
            "发送时会把近期对话、配炉条件、方案摘要和所选材料与产物信息发给该服务。请只用信任的地址。关闭开关并保存可切回本地指令。",
            12,
            NAVY,
            wraplength=px(430),
            justify="left",
        ).pack(fill="x", padx=px(10), pady=px(8))
        self.status = label(
            outer, "配置使用当前 Windows 账户加密保存。", 12, GREEN, wraplength=px(465), justify="left"
        )
        self.status.pack(fill="x", pady=px(9))
        row = box(outer)
        row.pack(fill="x")
        self.remove = button(row, "忘记配置", self.forget, "white", 13, 34)
        self.remove.pack(side="left")
        self.save_btn = button(row, "加密保存", self.save, "dark", 13, 34)
        self.save_btn.pack(side="right")
        self.test_btn = button(row, "测试连接", self.test, "active", 13, 34)
        self.test_btn.pack(side="right", padx=px(7))
        button(row, "取消", self.destroy, "plain", 13, 34).pack(side="right")
        self.url.trace_add("write", self.changed_url)
        self.bind("<Escape>", lambda e: self.destroy())
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        x = self.master.winfo_rootx() + (self.master.winfo_width() - w) // 2
        y = self.master.winfo_rooty() + (self.master.winfo_height() - h) // 2
        self.geometry(f"+{max(0,x)}+{max(0,y)}")

    def changed_url(self, *_):
        if self.using_saved and self.key.get():
            self.key.set("")
            self.using_saved = False
            self.status.config(text="地址已修改，请重新填入对应服务的密钥。", fg=RED)

    def read(self):
        key = self.key.get().strip()
        app = self.assistant.chat.app
        if key and (
            key in (app.partner.get().strip(), app.private.get().strip()) or "PRIVATE KEY" in key
        ):
            raise api.UserError("请使用模型服务的密钥，不能使用 ECO 授权。")
        return model.configure(self.url.get(), key, self.name.get(), self.enabled.get())

    def test(self):
        try:
            config = self.read()
        except api.UserError as exc:
            self.status.config(text=str(exc), fg=RED)
            return
        self.test_id += 1
        num = self.test_id
        self.test_btn.config(state="disabled")
        self.status.config(text="正在测试，只发送一条简短问候…", fg=MUTED)

        def done(value, error):
            if not self.winfo_exists() or self.test_id != num:
                return
            self.test_btn.config(state="normal")
            try:
                if self.read() != config:
                    raise api.UserError("")
            except api.UserError:
                self.status.config(text="配置已更改，请重新测试。", fg=MUTED)
                return
            self.status.config(
                text=error or "连接成功。点击「加密保存」应用设置。", fg=RED if error else GREEN
            )

        background(
            self.master,
            lambda: model.request(config, [{"role": "user", "content": "请只回复 OK"}]),
            done,
        )

    def save(self):
        try:
            config = self.read()
            self.assistant.store.save(config)
        except api.UserError as exc:
            self.status.config(text=str(exc), fg=RED)
            return
        except VaultError:
            self.status.config(text="加密保存失败。请检查当前账户目录权限。", fg=RED)
            return
        self.assistant.use(config)
        self.destroy()

    def forget(self):
        try:
            self.assistant.store.forget()
        except VaultError:
            self.status.config(text="删除失败，请检查当前账户目录权限。", fg=RED)
            return
        self.assistant.use(None)
        self.destroy()


class Assistant:
    def __init__(self, chat):
        self.chat = chat
        self.history = []
        self.serial = 0
        self.busy = False
        self.config = None
        self.problem = False
        self.proposal = None
        try:
            self.store = model.ModelStore(chat.app.store.path.with_name(model.ModelStore.filename))
            self.config = self.store.load()
        except VaultError:
            self.problem = True

    @property
    def enabled(self):
        return bool(self.config and self.config.enabled)

    def settings(self):
        if not hasattr(self, "store"):
            self.chat.say("无法定位当前账户的本地目录，暂时只能使用本地指令。")
            return
        Settings(self)

    def use(self, config):
        self.config = config
        self.problem = False
        self.chat.clear()
        self.chat.say(
            "大模型已启用。发送消息时将连接你设置的服务。"
            if self.enabled
            else ("已停用大模型，配置仍加密保留。" if config else "已删除模型配置，当前使用本地指令。")
        )

    def reset(self):
        self.serial += 1
        self.busy = False
        self.history.clear()
        self.dismiss()
        self.chat.send_btn.config(text="发送  ↑", command=self.chat.submit)
        self.chat.badge.config(text="大模型" if self.enabled else "本地指令")
        self.chat.provider.config(
            text=(
                "已启用  ·  " + self.config.model[:25]
                if self.enabled
                else "配置无法读取，请重新设置" if self.problem else "可接入自己的 API，支持自由对话"
            ),
            fg=GREEN if self.enabled else RED if self.problem else MUTED,
        )

    def dismiss(self):
        if self.proposal:
            self.proposal[0].destroy()
            self.proposal = None

    def stop(self, notice=True):
        if self.busy:
            self.serial += 1
            self.busy = False
            self.chat.send_btn.config(text="发送  ↑", command=self.chat.submit)
            self.chat.provider.config(text="已启用  ·  " + self.config.model[:25], fg=GREEN)
            if notice:
                self.chat.say("已停止等待。已发出的请求仍可能计费。")

    def ask(self, text):
        chat = self.chat
        app = chat.app
        if app.running or self.busy:
            chat.say("请等当前任务完成，或先停止当前任务。")
            return
        context = model.context(app)
        if self.proposal:
            row, base, proposed = self.proposal
            if base == app.snapshot():
                context["上一条待确认建议"] = model.safe_settings(proposed)
        self.dismiss()
        self.serial += 1
        serial = self.serial
        config = self.config
        state = app.snapshot()
        previous = app.data
        selected = app.selected
        payload = model.messages(self.history, text, context)
        self.busy = True
        chat.send_btn.config(text="停止等待", command=self.stop)
        chat.provider.config(text="正在思考…", fg=GREEN)

        def done(value, error):
            if serial != self.serial:
                return
            self.stop(False)
            if error:
                chat.say(error + " 可在「模型设置」中测试连接。")
                return
            if (
                app.running
                or state != app.snapshot()
                or previous is not app.data
                or selected != app.selected
            ):
                chat.say("等待期间参数或方案已变化，已忽略旧回复。请重新发送。")
                return
            try:
                reply, action, values = model.decode(value, state)
                if not model.safe_message(reply, config, app.partner.get(), app.private.get()):
                    raise api.UserError("模型回复可能包含敏感内容，已隐藏。")
                chat.say(reply)
                self.history.extend(
                    [{"role": "user", "content": text}, {"role": "assistant", "content": reply[:1400]}]
                )
                self.history = self.history[-12:]
                if action == "answer":
                    return
                if action == "live":
                    self.propose(state, values)
                elif action in ("demo", "edit"):
                    chat.execute(action, values)
                else:
                    chat.show_result(action)
            except api.UserError as exc:
                chat.say(str(exc))

        background(app.root, lambda: model.request(config, payload), done)

    def propose(self, state, values):
        chat = self.chat
        chat.say("建议的实时配炉条件\n" + commands.summary(values))
        row = box(chat.frames[-1])
        row.pack(side="bottom", fill="x", pady=(px(6), 0))
        self.proposal = (row, state, values)
        button(row, "按此配炉", lambda: self.confirm(True), "dark", 13, 32).pack(side="left")
        button(row, "只改参数", lambda: self.confirm(False), "active", 13, 32).pack(
            side="left", padx=px(6)
        )
        button(row, "取消", self.dismiss, "plain", 12, 32).pack(side="right")
        chat.canvas.update_idletasks()
        chat.canvas.yview_moveto(1)

    def confirm(self, live):
        if not self.proposal:
            return
        row, state, values = self.proposal
        self.dismiss()
        if self.chat.app.running or state != self.chat.app.snapshot():
            self.chat.say("条件已变化，请重新确认配炉要求。")
            return
        self.chat.execute("live" if live else "edit", values)
