# -*- coding: utf-8 -*-
# 职责：通用月历控件，只负责画"日期格子 + 文本条目"和点击回调，不认识任何业务。
# 对外入口：CalendarWidget（吃 get_entries / on_entry_click 回调）、JumpDialog
#   （跳转到指定年月的小弹窗）。
# 依赖：仅 tkinter / calendar / datetime。
# 约束：不 import config / db——业务语义由调用方（main.py）注入。

import calendar
import tkinter as tk
from functools import partial
from datetime import date
from typing import Callable

from pm_workbench.ui import theme, widgets

KIND_COLORS = {          # kind -> 颜色，调用方可覆盖
    "default": "#333333",
    "start":   "#2e7d32",
    "followup": "#1565c0",
    "close":   "#c62828",
    "append":  "#6a1b9a",     # 周报模式的追加记录（紫）
}

WEEK = ["一", "二", "三", "四", "五", "六", "日"]


# 通用月历控件：按月份画 7 列日期格，每格塞若干条"文本 + 类别色"的条目。
# 构造：CalendarWidget(master, get_entries, on_entry_click, ...)——条目由
#   get_entries(year, month) 供给，点击回调把 payload 交回调用方。
# 对外方法：set_month / refresh 一类，全部围绕"换月重画"。
# 用法：main.py 的日历视图与周报模式各挂一个实例，业务语义全在回调里。
class CalendarWidget(tk.Frame):
    def __init__(self, master: tk.Misc, get_entries: "Callable[[int, int], list]",
                 on_entry_click: "Callable[[object], None] | None" = None,
                 on_day_click: "Callable[[str], None] | None" = None,
                 colors: dict | None = None,
                 max_per_day: int = 1,
                 autorefresh: bool = True) -> None:
        super().__init__(master)
        self.get_entries = get_entries
        self.on_entry_click = on_entry_click
        self.on_day_click = on_day_click
        self.colors = dict(KIND_COLORS, **(colors or {}))
        self.max_per_day = max_per_day
        # v6.6.0：构造期是否立即拉一次数据（默认 True；主窗口传 False，
        # 由随后的 reload 统一刷新，避免 30k 项目时启动扫两遍全表）
        self._autorefresh = autorefresh
        today = date.today()
        self.year, self.month = today.year, today.month
        self._build()

    # ---------- 界面 ----------
    def _build(self) -> None:
        for w in self.winfo_children():
            w.destroy()
        P = theme.PALETTE
        self.configure(bg=P["BG"])
        # 头部： < 2026年10月 >
        head = tk.Frame(self, bg=P["BG"])
        head.pack(fill="x", pady=(0, theme.px(self, 6)))
        widgets.button(head, "<", lambda: self._shift(-1),
                       kind="ghost").pack(side="left")
        self.lbl = widgets.label(
            head, "", font=theme.font_spec(self, size=17, bold=True),
            anchor="center")
        self.lbl.pack(side="left", expand=True)
        widgets.button(head, ">", lambda: self._shift(1),
                       kind="ghost").pack(side="right")
        widgets.button(head, "今天", self._today).pack(
            side="right", padx=theme.px(self, 4))
        widgets.button(head, "跳转", self._jump).pack(
            side="right", padx=theme.px(self, 2))
        grid = tk.Frame(self, bg=P["BG"])
        grid.pack(fill="both", expand=True)
        self._grid = grid
        for i, wd in enumerate(WEEK):
            tk.Label(grid, text=wd, bg=P["HEADER_BG"], fg=P["MUTED"],
                     font=theme.font_spec(self, bold=True), pady=theme.px(self, 4)
                     ).grid(row=0, column=i, sticky="nsew", padx=1, pady=1)
        for i in range(7):
            grid.columnconfigure(i, weight=1, uniform="c")
        self._cells = []
        for r in range(6):
            # 行权重在 refresh() 里按实际周数重设：隐藏的第 6 行不能占高度
            grid.rowconfigure(r + 1, weight=0)
            for c in range(7):
                cell = tk.Frame(grid, bd=0, bg=P["SURFACE"],
                                highlightthickness=1,
                                highlightbackground=P["BORDER"],
                                highlightcolor=P["BORDER"])
                cell.grid(row=r + 1, column=c, sticky="nsew", padx=1, pady=1)
                self._cells.append(cell)
        if self._autorefresh:
            self.refresh()

    def _shift(self, delta: int) -> None:
        m = self.month + delta
        y = self.year + (m - 1) // 12
        self.month = (m - 1) % 12 + 1
        self.year = y
        self.refresh()

    def _today(self) -> None:
        t = date.today()
        self.year, self.month = t.year, t.month
        self.refresh()

    def _entry(self, e: dict) -> None:
        if self.on_entry_click:
            self.on_entry_click(e)

    def _day(self, ds: str, _e: object = None) -> None:
        if self.on_day_click:
            self.on_day_click(ds)

    def _jump(self) -> None:
        JumpDialog(self, self.year, self.month, on_ok=self._jump_to)

    def _jump_to(self, year: int, month: int, day: int | None = None) -> None:
        self.year, self.month = year, month
        self.refresh()
        if day:                       # 填了日 -> 直接弹出当天明细
            self._day(f"{year:04d}-{month:02d}-{day:02d}")

    # ---------- 数据 ----------
    def refresh(self) -> None:
        self.lbl.config(text=f"{self.year}年{self.month}月")
        cal = calendar.Calendar(firstweekday=0)   # 周一开头
        days = [d for week in cal.monthdatescalendar(self.year, self.month)
                for d in week]
        entries: dict[str, list] = {}
        for e in self.get_entries(self.year, self.month):
            entries.setdefault(e["date"], []).append(e)
        today = date.today().isoformat()
        # 只显示本月实际周数（5或6行），多余的格子隐藏，压缩总高
        nweeks = len(cal.monthdatescalendar(self.year, self.month))
        for r in range(6):
            # 只有实际显示的行参与 uniform 分组；隐藏行权重归零，否则会留出
            # 一整行空白把工具栏推下去（2026-12-15 实测 Dec 2026 5 周）
            if r < nweeks:
                self._grid.rowconfigure(r + 1, weight=1, uniform="r")
            else:
                self._grid.rowconfigure(r + 1, weight=0, uniform="")
        for idx, cell in enumerate(self._cells):
            if idx < nweeks * 7:
                cell.grid()
            else:
                cell.grid_remove()
        P = theme.PALETTE
        for cell, d in zip(self._cells, days):
            for w in cell.winfo_children():
                w.destroy()
            in_month = (d.month == self.month)
            # 格子底色比纯白柔和一点（整月大面积白底看久了累），字体统一加粗
            cell.config(bg=P["SURFACE_ALT"] if in_month else P["HEADER_BG"])
            ds = d.isoformat()
            num = tk.Label(cell, text=str(d.day), anchor="w",
                           bg=cell["bg"],
                           font=theme.font_spec(self, size=11, bold=True),
                           pady=0,
                           fg=P["TEXT"] if in_month else P["MUTED"])
            if ds == today:
                num.config(fg=P["ACCENT"])
            # 点日期数字 = 查看当天所有条目
            num.bind("<Button-1>", partial(self._day, ds))
            num.pack(fill="x", padx=theme.px(self, 2))
            # 每格最多"日期 + max_per_day 个条目 + 1 条更多链接"（v3.4.2：
            # max_per_day 分视图取值，聚合 1 条紧凑样式、纯日历可到 5 条），
            # 看当天全部：点"还有N条"链接或日期数字。
            # "还有N条"先 pack(side="bottom") 钉在格子底部：纯日历视图窗口高度
            # 不够时条目会被裁掉，但更多链接必须始终可见（v6.33.2）。
            day_items = entries.get(ds, [])
            if day_items:
                more = len(day_items) - min(len(day_items), self.max_per_day)
                if more > 0:
                    tk.Button(cell, text=f"还有{more}条 ▸",
                              anchor="w", relief="flat", bd=0,
                              highlightthickness=0, cursor="hand2",
                              pady=0, font=theme.font_spec(self, size=10,
                                                           bold=True),
                              fg=P["ACCENT_SOFT_FG"], bg=P["ACCENT_SOFT"],
                              activebackground=P["SELECTION"],
                              activeforeground=P["ACCENT_SOFT_FG"],
                              command=partial(self._day, ds)
                              ).pack(side="bottom", fill="x",
                                     padx=theme.px(self, 2))
                for e in day_items[:self.max_per_day]:
                    color = self.colors.get(e.get("kind", "default"),
                                            self.colors["default"])
                    tk.Button(cell, text=e["text"][:22], anchor="w",
                              bg=color, fg="white",
                              activebackground=color, activeforeground="white",
                              relief="flat", bd=0, highlightthickness=0,
                              cursor="hand2", padx=theme.px(self, 3), pady=0,
                              font=theme.font_spec(self, size=10, bold=True),
                              command=partial(self._entry, e)
                              ).pack(fill="x", padx=theme.px(self, 2),
                                     pady=1)
            if self.on_day_click:
                # bind 会把 event 作为额外实参传进来，统一经 _day 消化掉
                cell.bind("<Button-1>", partial(self._day, ds))


# 跳转到指定年月日。
class JumpDialog(tk.Toplevel):
    def __init__(self, master: tk.Misc, year: int,
                 month: int,
                 on_ok: "Callable[[int, int, int | None], None]") -> None:
        super().__init__(master)
        self.title("跳转")
        self.on_ok = on_ok
        P = theme.PALETTE
        frm = tk.Frame(self, padx=theme.px(self, 14),
                       pady=theme.px(self, 12), bg=P["BG"])
        frm.pack(fill="both", expand=True)
        self.y = tk.StringVar(value=str(year))
        self.m = tk.StringVar(value=str(month))
        self.d = tk.StringVar()
        for i, (lab, var, width) in enumerate(
                (("年", self.y, 6), ("月", self.m, 4), ("日(可空)", self.d, 4))):
            widgets.label(frm, lab).grid(
                row=0, column=i * 2, sticky="e", padx=(0, theme.px(self, 4)))
            tk.Entry(frm, textvariable=var, width=width).grid(
                row=0, column=i * 2 + 1, padx=theme.px(self, 2))
        btns = tk.Frame(frm, bg=P["BG"])
        btns.grid(row=1, column=0, columnspan=6,
                  pady=(theme.px(self, 10), 0))
        widgets.button(btns, "确定", self._ok, kind="primary").pack(
            side="left", padx=theme.px(self, 4))
        widgets.button(btns, "取消", self.destroy).pack(side="left")
        self.bind("<Escape>", lambda e: self.destroy())
        self.grab_set()

    def _ok(self) -> None:
        try:
            y = int(self.y.get())
            m = int(self.m.get())
            assert 1 <= m <= 12
            d = int(self.d.get()) if self.d.get().strip() else 0
            assert 0 <= d <= 31
        except (ValueError, AssertionError):
            return
        self.on_ok(y, m, d or None)
        self.destroy()
