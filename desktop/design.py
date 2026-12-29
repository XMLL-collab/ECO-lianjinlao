"""Small Tk controls shared by the desktop views."""

import tkinter as tk
from tkinter import ttk

INK = "#17273c"
MUTED = "#63748b"
BASE = "#f1f4f8"
PAPER = "#ffffff"
LINE = "#dce4ec"
SIDE = "#12263a"
PANEL = "#20394f"
S_TEXT = "#b3c6d7"
ACCENT = "#5fe3bd"
GREEN = "#087959"
RED = "#b74446"
NAVY = "#103447"
PURPLE = "#6358c4"
GOLD = "#925904"
FONT = "Microsoft YaHei UI"
SCALE = 1


def px(n):
    return max(1, round(n * SCALE)) if n else 0


def font(size=14, bold=False, mono=False):
    return ("Consolas" if mono else FONT, -px(size), "bold" if bold else "normal")


def box(parent, bg=None, **kwargs):
    return tk.Frame(parent, bg=bg or parent["bg"], bd=0, highlightthickness=0, **kwargs)


def label(parent, text="", size=14, fg=INK, bold=False, bg=None, **kw):
    return tk.Label(
        parent,
        text=text,
        fg=fg,
        bg=bg or parent["bg"],
        font=font(size, bold),
        bd=0,
        padx=0,
        pady=0,
        anchor="w",
        **kw
    )


def button(parent, text, command, kind="plain", size=13, height=32):
    palettes = {
        "plain": (BASE, INK, "#e1e9f1"),
        "nav": (PANEL, "#f0f7ff", "#2c4862"),
        "link": (SIDE, ACCENT, PANEL),
        "cta": (ACCENT, SIDE, "#8aefd2"),
        "white": (PAPER, MUTED, BASE),
        "dark": (NAVY, PAPER, "#20536a"),
        "active": ("#dcf7ee", GREEN, "#caefe3"),
        "stop": ("#ffcebd", "#752626", "#ffe6dc"),
    }
    normal, fg, hover = palettes[kind]
    w = tk.Button(
        parent,
        text=text,
        font=font(size, kind in ("cta", "active", "dark", "stop")),
        bg=normal,
        fg=fg,
        activebackground=hover,
        activeforeground=fg,
        disabledforeground="#7891a5",
        cursor="hand2",
        relief="flat",
        bd=0,
        highlightthickness=0,
        padx=px(11),
        pady=px(max(1, (height - size - 9) // 2)),
        command=command,
        takefocus=True,
    )
    w.bind("<Enter>", lambda e: w.configure(bg=hover) if w["state"] == "normal" else None)
    w.bind("<Leave>", lambda e: w.configure(bg=normal))
    w.bind("<Return>", lambda e: w.invoke())
    w.bind("<FocusIn>", lambda e: w.config(bg=hover))
    w.bind("<FocusOut>", lambda e: w.config(bg=normal))
    return w


def entry(parent, var, secret=False):
    holder = box(parent, PANEL, height=px(36))
    holder.pack_propagate(False)
    inp = tk.Entry(
        holder,
        textvariable=var,
        show="●" if secret else "",
        font=font(14),
        fg=PAPER,
        bg=PANEL,
        insertbackground=ACCENT,
        selectbackground="#146f73",
        relief="flat",
        bd=0,
        highlightthickness=0,
        width=1,
        exportselection=False,
    )
    inp.pack(fill="both", expand=True, padx=px(10), pady=px(5))
    if secret:
        inp.bind("<<Copy>>", lambda e: "break")
        inp.bind("<<Cut>>", lambda e: "break")
    holder.input = inp
    return holder


def combo(parent, var, values):
    return ttk.Combobox(
        parent,
        textvariable=var,
        values=tuple(values),
        style="Picker.TCombobox",
        width=1,
        font=font(13),
        state="readonly",
        height=10,
    )


def styles(root):
    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure(
        "Picker.TCombobox",
        padding=px(6),
        foreground=PAPER,
        fieldbackground=PANEL,
        background=PANEL,
        arrowcolor=S_TEXT,
        bordercolor=PANEL,
        lightcolor=PANEL,
        darkcolor=PANEL,
        arrowsize=px(13),
    )
    s.map(
        "Picker.TCombobox",
        fieldbackground=[("readonly", PANEL)],
        selectbackground=[("readonly", PANEL)],
        selectforeground=[("readonly", PAPER)],
        foreground=[("readonly", PAPER)],
        background=[("active", "#2b4c67")],
        bordercolor=[("focus", ACCENT)],
    )
    root.option_add("*TCombobox*Listbox.font", font(13))
    root.option_add("*TCombobox*Listbox.background", PAPER)
    root.option_add("*TCombobox*Listbox.foreground", INK)
    s.configure(
        "Treeview",
        font=font(13),
        rowheight=px(32),
        foreground=INK,
        background=PAPER,
        fieldbackground=PAPER,
        borderwidth=0,
        relief="flat",
    )
    s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    s.configure(
        "Treeview.Heading",
        font=font(12, True),
        foreground=MUTED,
        background="#edf2f7",
        bordercolor="#edf2f7",
        lightcolor="#edf2f7",
        darkcolor="#edf2f7",
        padding=px(6),
        relief="flat",
    )
    s.map("Treeview", background=[("selected", "#d2f5e9")], foreground=[("selected", GREEN)])
    s.configure(
        "Vertical.TScrollbar",
        arrowsize=px(12),
        borderwidth=0,
        background="#ccd8e3",
        troughcolor=BASE,
        arrowcolor=MUTED,
    )
    s.configure("Horizontal.TScrollbar", arrowsize=px(12), background="#ccd8e3", troughcolor=BASE)
    s.configure(
        "Search.Horizontal.TProgressbar",
        background=ACCENT,
        troughcolor=PANEL,
        borderwidth=0,
        lightcolor=ACCENT,
        darkcolor=ACCENT,
        bordercolor=PANEL,
    )


def logo(parent):
    size = px(42)
    c = tk.Canvas(parent, width=size, height=size, highlightthickness=0, bg=SIDE)

    def pts(coords):
        return [px(v) for v in coords]

    c.create_polygon(
        pts([14, 5, 28, 5, 28, 9, 26, 9, 26, 16, 38, 34, 36, 38, 6, 38, 4, 34, 16, 16, 16, 9, 14, 9]),
        fill=ACCENT,
    )
    c.create_polygon(pts([19, 9, 23, 9, 23, 17, 29, 26, 23, 27, 16, 24, 13, 26, 19, 17]), fill=SIDE)
    for x, y, r in [(19, 31, 2), (26, 33, 1.4), (34, 11, 2)]:
        c.create_oval(pts([x - r, y - r, x + r, y + r]), width=0, fill=SIDE if x < 30 else ACCENT)
    return c
