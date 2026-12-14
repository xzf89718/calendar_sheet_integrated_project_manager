# -*- coding: utf-8 -*-
# 职责：把 fields.json 的 ui.<程序名>.font / ui.<程序名>.window 应用到各工具包的
#   独立 Tk 界面（字体族、字号、窗口尺寸与位置）。
# 对外入口：apply()、apply_window()。
# 依赖：theme（真正做字体/样式/窗口尺寸的地方）、config.CFG 的 ui 段。
# 约束：缺省值必须能让窗口完整显示（不裁切）；同一份配置对 main.py 与各子包
#   共用，改默认值要同时回归 test_gui_layout。工具包暂时只吃字体与尺寸
#   （skin=False），整套配色与控件外观在后续批次切换。

import tkinter as tk

from pm_workbench.ui import theme


def apply(root: tk.Misc, name: str) -> None:
    theme.apply(root, name, skin=False)


def apply_window(root: tk.Misc, name: str,
                 default_w: int, default_h: int,
                 default_min_w: int | None = None,
                 default_min_h: int | None = None) -> None:
    theme.apply_window(root, name, default_w, default_h,
                       default_min_w, default_min_h)
