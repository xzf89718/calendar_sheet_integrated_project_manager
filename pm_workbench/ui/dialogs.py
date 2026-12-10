# -*- coding: utf-8 -*-
# 职责：GUI 统一的错误弹窗——"问题 / 怎么办 / 复制详情"三件套。
#   tkinter 的 messagebox 只能贴一段文字，客户报障时还是得截图；这里给一个
#   "复制详情"按钮，把完整信息（含日志路径）一次拷走发给作者。
# 对外入口：error()、info()、confirm_destructive()。
# 依赖：tkinter；不 import 业务模块（谁调用谁传文案）。
# 约束：本模块只负责"怎么显示"，不判断"该不该报错"；文案一律由调用方给。
import tkinter as tk
from tkinter import ttk
from typing import Any


def _wrap(parent: Any, text: str, width: int = 520) -> "tk.Label":
    return tk.Label(parent, text=text, justify="left", anchor="w",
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
    body = tk.Frame(win, padx=14, pady=12)
    body.pack(fill="both", expand=True)
    tk.Label(body, text="问题：", anchor="w", fg="#b00020").pack(fill="x")
    _wrap(body, message).pack(fill="x", pady=(2, 8))
    if hint:
        tk.Label(body, text="怎么办：", anchor="w",
                 fg="#1565c0").pack(fill="x")
        _wrap(body, hint).pack(fill="x", pady=(2, 8))

    full = f"{title}\n问题：{message}\n"
    if hint:
        full += f"怎么办：{hint}\n"
    if detail:
        full += f"\n--- 详情 ---\n{detail}"
    bar = tk.Frame(body)
    bar.pack(fill="x", pady=(6, 0))

    def copy() -> None:
        win.clipboard_clear()
        win.clipboard_append(full)
        copied.config(text="已复制")

    copied = tk.Label(bar, text="", fg="#2e7d32")
    tk.Button(bar, text="复制详情", command=copy).pack(side="left")
    copied.pack(side="left", padx=8)
    tk.Button(bar, text="关闭", command=win.destroy).pack(side="right")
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
    tk.Label(win, text=message, justify="left", anchor="w",
             wraplength=460, padx=14, pady=12).pack(fill="both",
                                                    expand=True)
    ttk.Button(win, text="知道了", command=win.destroy).pack(pady=(0, 10))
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
    result = {"ok": False}
    tk.Label(win, text=message, justify="left", anchor="w",
             wraplength=460, padx=14, pady=12).pack(fill="both",
                                                    expand=True)
    bar = tk.Frame(win)
    bar.pack(fill="x", padx=14, pady=(0, 12))

    def ok() -> None:
        result["ok"] = True
        win.destroy()

    tk.Button(bar, text=confirm_text, bg="#c62828", fg="white",
              command=ok).pack(side="right")
    cancel = tk.Button(bar, text="取消", command=win.destroy)
    cancel.pack(side="right", padx=8)
    cancel.focus_set()
    win.bind("<Escape>", lambda e: win.destroy())
    try:
        win.grab_set()
    except tk.TclError:
        pass
    win.wait_window()
    return result["ok"]
