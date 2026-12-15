# -*- coding: utf-8 -*-
# 职责：现代主题下的小控件构造器——按钮 / 标签 / 卡片 / 分节标题，统一配色、
#   留白与悬停反馈。
# 对外入口：button()、label()、card()、section_title()、configure_tree()。
# 依赖：theme.PALETTE / theme.px / theme.font_spec。
# 约束：返回的仍是 tk.Button / tk.Label（测试按 winfo_class 断言），不换成 ttk；
#   只在 theme.apply(skin=True) 的主程序里使用（工具包等后续批次再接）。

import tkinter as tk
from typing import Any

from pm_workbench.ui import theme


def _bg_of(parent: Any, fallback: str = "") -> str:
    try:
        val = parent.cget("background")
        if val:
            return str(val)
    except Exception:               # ttk 容器没有 background 选项：退回默认底色
        pass
    return fallback or theme.PALETTE["BG"]


def _bind_hover(w: Any, normal: str, hover: str) -> None:
    def on_enter(_e: tk.Event) -> None:
        try:
            if str(w.cget("state")) != "disabled":
                w.configure(bg=hover)
        except tk.TclError:         # 控件已销毁：悬停回调可以吞
            pass

    def on_leave(_e: tk.Event) -> None:
        try:
            w.configure(bg=normal)
        except tk.TclError:         # 控件已销毁：悬停回调可以吞
            pass

    w.bind("<Enter>", on_enter, add="+")
    w.bind("<Leave>", on_leave, add="+")


def button(parent: Any, text: str, command: Any = None,
           kind: str = "secondary", **kw: Any) -> tk.Button:
    P = theme.PALETTE
    if kind == "primary":
        bg, fg, hover = P["ACCENT"], P["ACCENT_FG"], P["ACCENT_HOVER"]
    elif kind == "danger":
        bg, fg, hover = P["DANGER"], P["ACCENT_FG"], P["DANGER_HOVER"]
    elif kind == "soft":
        bg, fg, hover = P["ACCENT_SOFT"], P["ACCENT_SOFT_FG"], P["SELECTION"]
    elif kind == "ghost":
        bg, fg, hover = _bg_of(parent), P["MUTED"], P["HOVER"]
    else:
        bg, fg, hover = P["BUTTON_BG"], P["TEXT"], P["BUTTON_HOVER"]
    opts: dict[str, Any] = {
        "text": text, "command": command,
        "bg": bg, "fg": fg,
        "activebackground": hover, "activeforeground": fg,
        "disabledforeground": P["DISABLED_FG"],
        "relief": "flat", "bd": 0, "highlightthickness": 0,
        "cursor": "hand2",
        "padx": theme.px(parent, 12), "pady": theme.px(parent, 5),
    }
    opts.update(kw)
    w = tk.Button(parent, **opts)
    _bind_hover(w, bg, hover)
    return w


def label(parent: Any, text: str = "", kind: str = "body",
          **kw: Any) -> tk.Label:
    P = theme.PALETTE
    family, size, weight = theme.font_spec(parent)
    fg = P["TEXT"]
    font: Any = (family, size, weight)
    if kind == "muted":
        fg = P["MUTED"]
    elif kind == "faint":
        fg = P["FAINT"]
    elif kind == "accent":
        fg = P["ACCENT_TEXT"]
    elif kind == "danger":
        fg = P["DANGER_TEXT"]
    elif kind == "success":
        fg = P["SUCCESS"]
    elif kind == "title":
        font = (family, size + 4, "bold")
    elif kind == "subtitle":
        font = (family, size + 1, "bold")
    opts: dict[str, Any] = {
        "text": text,
        "bg": _bg_of(parent),
        "fg": fg,
        "font": font,
    }
    opts.update(kw)
    return tk.Label(parent, **opts)


def entry(parent: Any, textvariable: Any = None, width: int = 30,
          readonly: bool = False, **kw: Any) -> tk.Entry:
    P = theme.PALETTE
    opts: dict[str, Any] = {
        "textvariable": textvariable,
        "width": width,
        "bg": P["FIELD_BG"],
        "fg": P["TEXT"],
        "insertbackground": P["TEXT"],
        "relief": "flat",
        "bd": 0,
        "highlightthickness": 1,
        "highlightbackground": P["BORDER"],
        "highlightcolor": P["ACCENT"],
        "font": theme.font_spec(parent),
    }
    if readonly:
        opts.update(state="readonly", readonlybackground=P["SURFACE_ALT"])
    opts.update(kw)
    return tk.Entry(parent, **opts)


def card(parent: Any, **kw: Any) -> tk.Frame:
    P = theme.PALETTE
    opts: dict[str, Any] = {
        "bg": P["SURFACE"],
        "highlightthickness": 1,
        "highlightbackground": P["BORDER"],
        "highlightcolor": P["BORDER"],
        "bd": 0,
    }
    opts.update(kw)
    return tk.Frame(parent, **opts)


def section_title(parent: Any, text: str, **kw: Any) -> tk.Label:
    return label(parent, text, kind="subtitle", **kw)


def configure_tree(tree: Any) -> None:
    P = theme.PALETTE
    try:
        tree.tag_configure("stripe", background=P["STRIPE"])
    except tk.TclError:             # 控件已销毁：跳过斑马纹设置
        pass
