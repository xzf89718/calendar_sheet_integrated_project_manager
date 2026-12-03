# -*- coding: utf-8 -*-
# Windows 通知推送（当天事项）。
#
# 可选依赖（Windows）：
# uv sync                 # 装 pyproject.toml 里的 windows-toasts
# # （Win10/11 原生通知，Python>=3.9）
# win10toast 是备选后端，需自行安装，不在 pyproject.toml 里。
# 未安装时 notify() 静默返回 False，不影响其他功能。

import platform

from config import CFG

KIND_LABEL = CFG.cal_labels           # 日历类别显示名，fields.json 可配
_backends = None


def _load_backends():
    global _backends
    if _backends is not None:
        return
    _backends = []
    if platform.system() != "Windows":
        return
    try:
        import windows_toasts          # noqa: F401
        _backends.append("windows_toasts")
    except ImportError:
        pass
    try:
        import win10toast               # noqa: F401
        _backends.append("win10toast")
    except ImportError:
        pass


def available():
    _load_backends()
    return list(_backends)


def notify(title, lines):
    _load_backends()
    if "windows_toasts" in _backends:
        try:
            from windows_toasts import Toast, WindowsToaster
            toaster = WindowsToaster(CFG.product_name)
            toaster.show_toast(Toast([title] + list(lines)))
            return True
        except Exception:               # noqa: BLE001
            pass
    if "win10toast" in _backends:
        try:
            from win10toast import ToastNotifier
            ToastNotifier().show_toast(
                title, "\n".join(lines), duration=10, threaded=True)
            return True
        except Exception:               # noqa: BLE001
            pass
    return False


def build_today_message(entries):
    by = {}
    for e in entries:
        by.setdefault(e["kind"], []).append(e["text"])
    counts = "、".join(f"{len(v)}个{KIND_LABEL.get(k, k)}"
                      for k, v in by.items())
    lines = []
    for kind, items in by.items():
        for t in items[:3]:
            lines.append(t)             # text 本身已含 [开始]/[跟进] 标签
        rest = len(items) - 3
        if rest > 0:
            lines.append(f"  …另有 {rest} 条，打开软件查看")
    return f"今日项目事项：{counts}", lines[:6]
