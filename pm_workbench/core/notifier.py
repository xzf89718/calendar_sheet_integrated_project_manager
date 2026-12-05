# -*- coding: utf-8 -*-
# 职责：当天事项的 Windows 通知推送，探测 windows-toasts / win10toast 两个后端。
# 对外入口：available()、notify()、build_today_message()。
# 依赖：可选第三方 windows-toasts（Python>=3.9 且 Windows 才装）。
# 约束：非 Windows 或后端缺失时静默返回 False，不影响任何其它功能；
#   workbench_ui notify 按设计只打印终端、不弹系统通知。

import platform

from pm_workbench.core.config import CFG

KIND_LABEL = CFG.cal_labels           # 日历类别显示名，fields.json 可配
_backends: list[str] | None = None


def _load_backends() -> None:
    global _backends
    if _backends is not None:
        return
    _backends = []
    if platform.system() != "Windows":
        return
    try:
        import windows_toasts
        _backends.append("windows_toasts")
    except ImportError:
        pass
    try:
        import win10toast
        _backends.append("win10toast")
    except ImportError:
        pass


def available() -> list:
    _load_backends()
    return list(_backends or [])


def notify(title: str, lines: list[str]) -> bool:
    _load_backends()
    backends = _backends or []
    if "windows_toasts" in backends:
        try:
            from windows_toasts import Toast, WindowsToaster
            toaster = WindowsToaster(CFG.product_name)
            payload: list[str | None] = [title, *lines]
            toaster.show_toast(Toast(payload))
            return True
        except Exception:
            pass
    if "win10toast" in backends:
        try:
            from win10toast import ToastNotifier
            ToastNotifier().show_toast(
                title, "\n".join(lines), duration=10, threaded=True)
            return True
        except Exception:
            pass
    return False


# 待跟进摘要（v6.4.0）：逾期 / 今天 / 本周三档，最多列 3 条明细。
# 空数据也返回一句人话（通知不能什么都不显示）。
def build_due_message(due: dict) -> tuple[str, list[str]]:
    n_over = len(due.get("overdue") or [])
    n_today = len(due.get("today_items") or [])
    n_week = len(due.get("week_items") or [])
    title = f"逾期 {n_over} / 今天 {n_today} / 本周 {n_week}"
    lines: list[str] = []
    for item in (due.get("overdue") or [])[:2]:
        lines.append(f"{item['title']}（逾期 {item['days_overdue']} 天）")
    for item in (due.get("today_items") or [])[:2]:
        lines.append(f"{item['title']}（今天）")
    if n_week:
        lines.append(f"本周还有 {n_week} 个待跟进")
    if not lines:
        lines.append("今天没有待跟进，逾期也是 0")
    return title, lines


def build_today_message(entries: list[dict]) -> tuple[str, list[str]]:
    by: dict[str, list[str]] = {}
    for e in entries:
        by.setdefault(e["kind"], []).append(e["text"])
    counts = "、".join(f"{len(v)}个{KIND_LABEL.get(k, k)}"
                      for k, v in by.items())
    lines: list[str] = []
    for kind, items in by.items():
        for t in items[:3]:
            lines.append(t)             # text 本身已含 [开始]/[跟进] 标签
        rest = len(items) - 3
        if rest > 0:
            lines.append(f"  …另有 {rest} 条，打开软件查看")
    return f"今日项目事项：{counts}", lines[:6]
