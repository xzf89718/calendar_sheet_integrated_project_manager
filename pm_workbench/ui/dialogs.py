# -*- coding: utf-8 -*-
# 职责：GUI 统一的错误弹窗——"问题 / 怎么办 / 复制详情"三件套。
#   tkinter 的 messagebox 只能贴一段文字，客户报障时还是得截图；这里给一个
#   "复制详情"按钮，把完整信息（含日志路径）一次拷走发给作者。
# 对外入口：error()、info()、confirm_destructive()。
# 依赖：tkinter；不 import 业务模块（谁调用谁传文案）。
# 约束：本模块只负责"怎么显示"，不判断"该不该报错"；文案一律由调用方给。
import tkinter as tk
from typing import Any

from pm_workbench.ui import theme, widgets


def _wrap(parent: Any, text: str, width: int = 520) -> "tk.Label":
    return widgets.label(parent, text, justify="left", anchor="w",
                         wraplength=width)


# 同一个错误 5 分钟内只弹一次（v6.29.0）：滚动/重绘类 bug 会在一个循环里
# 反复抛，弹窗刷屏反而让人没法操作。日志照写，弹窗节流。
THROTTLE_SECONDS = 300
_LAST_SHOWN: dict = {}


def should_show(title: str, message: str,
                now: "float | None" = None) -> bool:
    import time
    stamp = time.time() if now is None else now
    key = (title, message)
    last = _LAST_SHOWN.get(key, 0.0)
    if stamp - last < THROTTLE_SECONDS:
        return False
    _LAST_SHOWN[key] = stamp
    return True


# 弹"问题 + 怎么办"的窗口；detail（traceback 之类）可一键复制
def error(parent: Any, title: str, message: str, hint: str = "",
          detail: str = "") -> None:
    if not should_show(title, message):
        return                       # 同一个错误短时间内不重复弹（日志已经有了）
    win = tk.Toplevel(parent)
    win.title(title)
    win.transient(parent)
    P = theme.PALETTE
    win.configure(bg=P["BG"])
    pad = theme.px(win, 16)
    body = tk.Frame(win, padx=pad, pady=pad, bg=P["BG"])
    body.pack(fill="both", expand=True)
    widgets.label(body, "问题：", kind="danger",
                  font=theme.font_spec(win, bold=True)).pack(fill="x")
    _wrap(body, message).pack(fill="x", pady=(theme.px(win, 2),
                                              theme.px(win, 10)))
    if hint:
        widgets.label(body, "怎么办：", kind="accent",
                      font=theme.font_spec(win, bold=True)).pack(fill="x")
        _wrap(body, hint).pack(fill="x", pady=(theme.px(win, 2),
                                               theme.px(win, 10)))

    full = f"{title}\n问题：{message}\n"
    if hint:
        full += f"怎么办：{hint}\n"
    if detail:
        full += f"\n--- 详情 ---\n{detail}"
    bar = tk.Frame(body, bg=P["BG"])
    bar.pack(fill="x", pady=(theme.px(win, 6), 0))

    def copy() -> None:
        win.clipboard_clear()
        win.clipboard_append(full)
        copied.config(text="已复制")

    copied = widgets.label(bar, "", kind="success")
    widgets.button(bar, "复制详情", copy).pack(side="left")
    copied.pack(side="left", padx=theme.px(win, 8))
    widgets.button(bar, "关闭", win.destroy,
                   kind="primary").pack(side="right")
    win.update_idletasks()
    win.geometry(f"+{parent.winfo_rootx() + 60}"
                 f"+{parent.winfo_rooty() + 80}")
    try:
        win.grab_set()
    except tk.TclError:
        pass


def info(parent: Any, title: str, message: str) -> None:
    win = tk.Toplevel(parent)
    win.title(title)
    win.transient(parent)
    P = theme.PALETTE
    win.configure(bg=P["BG"])
    pad = theme.px(win, 16)
    widgets.label(win, message, justify="left", anchor="w",
                  wraplength=460, padx=pad, pady=pad).pack(
        fill="both", expand=True)
    widgets.button(win, "知道了", win.destroy,
                   kind="primary").pack(pady=(0, theme.px(win, 10)))
    try:
        win.grab_set()
    except tk.TclError:
        pass


# 破坏性操作的确认框：默认按钮是"取消"，红字写清不可恢复
def confirm_destructive(parent: Any, title: str, message: str,
                        confirm_text: str = "确认执行") -> bool:
    win = tk.Toplevel(parent)
    win.title(title)
    win.transient(parent)
    P = theme.PALETTE
    win.configure(bg=P["BG"])
    pad = theme.px(win, 16)
    result = {"ok": False}
    widgets.label(win, message, justify="left", anchor="w",
                  wraplength=460, padx=pad, pady=pad).pack(
        fill="both", expand=True)
    bar = tk.Frame(win, bg=P["BG"])
    bar.pack(fill="x", padx=pad, pady=(0, theme.px(win, 12)))

    def ok() -> None:
        result["ok"] = True
        win.destroy()

    widgets.button(bar, confirm_text, ok, kind="danger").pack(side="right")
    cancel = widgets.button(bar, "取消", win.destroy)
    cancel.pack(side="right", padx=theme.px(win, 8))
    cancel.focus_set()
    win.bind("<Escape>", lambda e: win.destroy())
    try:
        win.grab_set()
    except tk.TclError:
        pass
    win.wait_window()
    return result["ok"]
