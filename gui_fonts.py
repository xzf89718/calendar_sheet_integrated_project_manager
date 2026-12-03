# -*- coding: utf-8 -*-
# 职责：把 fields.json 的 ui.<程序名>.font / ui.<程序名>.window 应用到各工具包的
#   独立 Tk 界面（字体族、字号、窗口尺寸与位置）。
# 对外入口：apply()、apply_window()。
# 依赖：config.CFG 的 ui 段、tkinter。
# 约束：缺省值必须能让窗口完整显示（不裁切）；同一份配置对 main.py 与各子包
#   共用，改默认值要同时回归 test_gui_layout。

from tkinter import font as _tkfont
from tkinter import ttk as _ttk

from config import CFG

_FONT_NAMES = ("TkDefaultFont", "TkTextFont", "TkHeadingFont",
               "TkMenuFont", "TkFixedFont")


def _pos_int(v, fallback):
    try:
        n = int(v)
        return n if n > 0 else fallback
    except (TypeError, ValueError):
        return fallback


def apply(root, name):
    ui = CFG.ui if isinstance(CFG.ui, dict) else {}
    sec = ui.get(name, {})
    f = sec.get("font", {}) if isinstance(sec, dict) else {}
    size = _pos_int(f.get("default"), 12)
    weight = f.get("weight", "normal")
    if weight not in ("normal", "bold"):
        weight = "normal"
    for fname in _FONT_NAMES:
        try:
            _tkfont.nametofont(fname).configure(size=size, weight=weight)
        except (KeyError, RuntimeError):
            pass                          # 字体未实例化：跳过
    style = _ttk.Style(root)
    style.configure("Treeview",
                    rowheight=_pos_int(f.get("tree_rowheight"), 38))
    style.configure("Treeview.Heading",
                    font=("", _pos_int(f.get("heading_size"), 13), "bold"))


def apply_window(root, name, default_w, default_h,
                 default_min_w=None, default_min_h=None):
    ui = CFG.ui if isinstance(CFG.ui, dict) else {}
    sec = ui.get(name, {})
    w = sec.get("window", {}) if isinstance(sec, dict) else {}
    width = _pos_int(w.get("width"), default_w)
    height = _pos_int(w.get("height"), default_h)
    root.geometry(f"{width}x{height}")
    min_w = w.get("min_width", default_min_w)
    min_h = w.get("min_height", default_min_h)
    if min_w is not None and min_h is not None:
        root.minsize(_pos_int(min_w, 1), _pos_int(min_h, 1))
