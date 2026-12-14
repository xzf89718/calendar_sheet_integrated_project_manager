# -*- coding: utf-8 -*-
# 职责：库复制器 GUI——A/B 双库对照视图，A 库选项目复制进 B 库（带全部历史）。
# 对外入口：CopierApp、SidePanel、FilterPopup、RangePopup、run_gui()。
# 依赖：pm_workbench.core.db / config / db_migrate、copy_core、ui.theme / ui.widgets。
# 约束：只做界面；复制语义（只新增不覆盖）全在 copy_core.py。

import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import tkinter as tk
from functools import partial
from typing import Any, Callable
from tkinter import ttk, filedialog, messagebox

from pm_workbench.core.db import Database
from pm_workbench.core.config import CFG
import pm_workbench.core.db_migrate as db_migrate
import pm_workbench.tools.db_copy.copy_core as core
from pm_workbench.ui import theme, widgets


def _build_cols() -> list[tuple[str, str, int]]:
    cols: list[tuple[str, str, int]] = [("id", "ID", 60),
                                        ("title", "项目", 260)]
    for name, head in CFG.display_cols:
        if name in ("id", "title"):
            continue
        cols.append((str(name), str(head), 110))
        if len(cols) >= 5:          # 列太多挤不下，取前几个显示列
            break
    cols += [("snaps", "快照数", 70), ("last_at", "最近更新", 150)]
    return cols


COLS = _build_cols()


def rowdict(r: Any) -> dict:
    # COLS 里有两个虚拟列（snaps / last_at）：前者库里叫 snap_count，
    # 直接按键名取会 IndexError，所以虚拟列单独填。
    d: dict = {}
    for c, _h, _w in COLS:
        if c == "snaps":
            d[c] = r["snap_count"]
        else:
            d[c] = "" if r[c] is None else str(r[c])
    d["id"] = r["id"]
    return d


# 列筛选勾选清单（Excel 式）。on_apply(list 或 空 list)。
class FilterPopup(tk.Toplevel):
    def __init__(self, master: tk.Misc, col_name: str,
                 values: list[str],
                 selected: set[str],
                 on_apply: "Callable[[list[str]], None]") -> None:
        super().__init__(master)
        self.on_apply = on_apply
        self.title(f"筛选 - {col_name}")
        P = theme.PALETTE
        pad = theme.px(self, 12)
        frm = tk.Frame(self, padx=pad, pady=pad, bg=P["BG"])
        frm.pack(fill="both", expand=True)
        self.vars = {}
        for v in values:
            var = tk.BooleanVar(value=(selected is None or v in selected))
            self.vars[v] = var
            tk.Checkbutton(frm, text=v or "(空)", variable=var,
                           anchor="w", bg=P["BG"], fg=P["TEXT"],
                           activebackground=P["BG"],
                           activeforeground=P["TEXT"],
                           selectcolor=P["SURFACE"],
                           highlightthickness=0, bd=0,
                           font=theme.font_spec(self)).pack(fill="x")
        ops = tk.Frame(frm, bg=P["BG"])
        ops.pack(fill="x", pady=theme.px(self, 4))
        widgets.button(ops, "全选", lambda: self._all(True),
                       kind="ghost").pack(side="left")
        widgets.button(ops, "全不选", lambda: self._all(False),
                       kind="ghost").pack(side="left", padx=theme.px(self, 4))
        btns = tk.Frame(frm, bg=P["BG"])
        btns.pack(fill="x", pady=(theme.px(self, 6), 0))
        widgets.button(btns, "确定", self._ok, kind="primary").pack(
            side="right", padx=theme.px(self, 4))
        widgets.button(btns, "取消", self.destroy).pack(side="right")
        self.grab_set()

    def _all(self, b: bool) -> None:
        for v in self.vars.values():
            v.set(b)

    def _ok(self) -> None:
        checked = {v for v, var in self.vars.items() if var.get()}
        self.on_apply(sorted(checked) if checked else [])   # 空集=全不显示
        self.destroy()


# 日期区间筛选（工具内表格用）：从 ~ 到，留空=不限。
class RangePopup(tk.Toplevel):
    def __init__(self, master: tk.Misc, col_name: str, current: str,
                 on_apply: "Callable[[object], None]") -> None:
        super().__init__(master)
        self.on_apply = on_apply
        self.title(f"筛选 - {col_name}")
        P = theme.PALETTE
        pad = theme.px(self, 14)
        frm = tk.Frame(self, padx=pad, pady=theme.px(self, 12), bg=P["BG"])
        frm.pack(fill="both", expand=True)
        widgets.label(frm, f"{col_name}：日期区间（留空=不限）",
                      kind="muted").pack(anchor="w")
        row = tk.Frame(frm, bg=P["BG"])
        row.pack(fill="x", pady=theme.px(self, 6))
        cur = current or ("", "")
        self.v1 = tk.StringVar(value=cur[0] or "")
        self.v2 = tk.StringVar(value=cur[1] or "")
        widgets.entry(row, self.v1, width=12).pack(
            side="left", padx=theme.px(self, 2))
        widgets.label(row, "~", kind="muted").pack(side="left")
        widgets.entry(row, self.v2, width=12).pack(
            side="left", padx=theme.px(self, 2))
        btns = tk.Frame(frm, bg=P["BG"])
        btns.pack(fill="x", pady=(theme.px(self, 8), 0))
        widgets.button(btns, "清除筛选", self._clear, kind="ghost").pack(
            side="left")
        widgets.button(btns, "确定", self._ok, kind="primary").pack(
            side="right", padx=theme.px(self, 4))
        widgets.button(btns, "取消", self.destroy).pack(side="right")
        self.grab_set()

    def _clear(self) -> None:
        self.on_apply("")
        self.destroy()

    def _ok(self) -> None:
        from pm_workbench.core.db import normalize_date
        a, b = self.v1.get().strip(), self.v2.get().strip()
        na = normalize_date(a) if a else ""
        nb = normalize_date(b) if b else ""
        self.on_apply((na, nb) if (na or nb) else None)
        self.destroy()


# 单侧库的项目表：搜索框 + 可排序/可筛选的 Treeview。
class SidePanel(tk.LabelFrame):
    def __init__(self, master: tk.Misc, title: str) -> None:
        P = theme.PALETTE
        super().__init__(master, text=title, padx=theme.px(master, 8),
                         pady=theme.px(master, 8), bg=P["SURFACE"],
                         fg=P["TEXT"], font=theme.font_spec(master, bold=True),
                         relief="flat", bd=0, highlightthickness=1,
                         highlightbackground=P["BORDER"])
        self.rows_all: list = []
        self.filters: dict[str, Any] = {c: None for c, _h, _w in COLS}
        self.sort_col: str | None = None
        self.sort_rev = False
        srow = tk.Frame(self, bg=P["SURFACE"])
        srow.pack(fill="x", pady=(0, theme.px(self, 6)))
        widgets.label(srow, "搜索:", kind="muted").pack(side="left")
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *a: self._search_changed())
        widgets.entry(srow, self.search_var).pack(
            side="left", fill="x", expand=True, padx=theme.px(self, 4))
        cols = [c for c, _h, _w in COLS]
        self.tree = ttk.Treeview(self, columns=cols, show="headings",
                                 selectmode="extended", height=18)
        widgets.configure_tree(self.tree)
        # 高 DPI 逻辑屏变窄时按比例收列宽，保证左右两栏都能完整放下
        screen_l = self.winfo_screenwidth() / max(theme.dpi_factor(self), 0.1)
        base_sum = sum(w for _c, _h, w in COLS)
        room = screen_l - 300
        scale = min(1.0, max(0.5, room / (base_sum * 2))) if room > 0 else 1.0
        for c, h, w in COLS:
            self.tree.heading(c, text=h, command=partial(self.sort, c))
            self.tree.column(
                c, width=theme.px(self, max(40, int(w * scale))),
                minwidth=theme.px(self, 40), anchor="w",
                stretch=(c == "title"))
        self.tree.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.bind("<Button-3>", self._header_menu)
        self.offset = 0
        self.limit_lbl = None
        lrow = tk.Frame(self, bg=P["SURFACE"])
        lrow.pack(fill="x", pady=(theme.px(self, 6), 0))
        self.limit_lbl = widgets.label(lrow, "", kind="muted", anchor="w")
        self.limit_lbl.pack(side="left")
        self.next_btn = widgets.button(lrow, "下一页 ▼", self.load_more)
        self.next_btn.config(state="disabled")
        self.next_btn.pack(side="right")
        self.prev_btn = widgets.button(lrow, "▲ 上一页", self.load_prev)
        self.prev_btn.config(state="disabled")
        self.prev_btn.pack(side="right", padx=theme.px(self, 4))
        self._refresh_headings()

    def _search_changed(self) -> None:
        self.offset = 0
        self.refill()

    def load(self, db: Database) -> None:
        self.rows_all = [rowdict(r) for r in core.list_projects(db)]
        self.sort_col = None
        self.filters = {c: None for c, _h, _w in COLS}
        self.offset = 0
        self.refill()

    def visible_rows(self) -> list:
        rows = list(self.rows_all)
        kw = self.search_var.get().strip().casefold()
        if kw:
            rows = [r for r in rows
                    if any(kw in str(v).casefold() for v in r.values())]
        for c, sel in self.filters.items():
            if sel is None:
                continue
            sel = self.filters[c]
            if isinstance(sel, tuple):        # 日期区间
                d1, d2 = sel
                def in_range(r: dict, c: str = c,
                             d1: str | None = d1,
                             d2: str | None = d2) -> bool:
                    v = str(r[c])[:10]
                    return bool(v) and (not d1 or v >= d1) \
                        and (not d2 or v <= d2)
                rows = [r for r in rows if in_range(r)]
            else:
                rows = [r for r in rows if str(r[c]) in sel]
        if self.sort_col:
            col = self.sort_col
            rows.sort(key=lambda r: (0, float(r[col]))
                      if str(r[col]).replace(".", "", 1).isdigit()
                      else (1, str(r[col]).casefold()),
                      reverse=self.sort_rev)
        return rows

    def refill(self) -> None:
        from pm_workbench.core.config import CFG
        self.tree.delete(*self.tree.get_children())
        rows = self.visible_rows()          # 筛选+排序全量
        shown = rows[self.offset: self.offset + CFG.render_limit]
        for i, r in enumerate(shown):
            tags = ("stripe",) if i % 2 else ()
            self.tree.insert("", "end", iid=str(r["id"]), tags=tags,
                             values=[r[c] for c, _h, _w in COLS])
        # 翻页提示 + 上/下一页（与主程序共用 ui.render_limit）
        if self.limit_lbl is not None:
            start = self.offset + (1 if shown else 0)
            end = self.offset + len(shown)
            if len(rows) > len(shown) or self.offset > 0:
                self.limit_lbl.config(
                    text=f"第 {start} ~ {end} 条 / 共 {len(rows)} 条")
            else:
                self.limit_lbl.config(text=f"共 {len(rows)} 条")
            self.prev_btn.config(
                state="normal" if self.offset > 0 else "disabled")
            self.next_btn.config(
                state="normal" if end < len(rows) else "disabled")

    def load_more(self) -> None:
        from pm_workbench.core.config import CFG
        self.offset += CFG.render_limit
        self.refill()

    def load_prev(self) -> None:
        from pm_workbench.core.config import CFG
        self.offset = max(0, self.offset - CFG.render_limit)
        self.refill()

    def sort(self, col: str) -> None:
        if self.sort_col == col:
            self.sort_rev = not self.sort_rev
        else:
            self.sort_col, self.sort_rev = col, False
        self.offset = 0
        self._refresh_headings()
        self.refill()

    def _refresh_headings(self) -> None:
        for c, h, _w in COLS:
            mark = ""
            if c == self.sort_col:
                mark = " ▼" if self.sort_rev else " ▲"
            if self.filters.get(c) is not None:
                mark += " 🔽"
            self.tree.heading(c, text=h + mark,
                              command=partial(self.sort, c))

    def _header_menu(self, ev: tk.Event) -> None:
        if self.tree.identify_region(ev.x, ev.y) != "heading":
            return
        col = self.tree.identify_column(ev.x)
        col = COLS[int(col.lstrip("#")) - 1][0]
        # 日期类列用区间筛选（与主程序一致）
        if col in ("last_at",):
            def apply_range(rng: object) -> None:
                self.filters[col] = rng
                self._refresh_headings()
                self.refill()
            RangePopup(self, str(dict((c, h) for c, h, _w in COLS)[col]),
                       str(self.filters[col] or ""), apply_range)
            return
        values = sorted({str(r[col]) for r in self.rows_all})

        def apply(sel: object) -> None:
            self.filters[col] = sel
            self.offset = 0
            self._refresh_headings()
            self.refill()

        cur_sel = self.filters[col]
        FilterPopup(self, str(dict((c, h) for c, h, _w in COLS)[col]), values,
                    set(cur_sel) if isinstance(cur_sel, (set, list, tuple))
                    else set(), apply)

    def clear_filters(self) -> None:
        self.filters = {c: None for c, _h, _w in COLS}
        self.search_var.set("")
        self.offset = 0
        self._refresh_headings()
        self.refill()

    def selected_ids(self) -> list[int]:
        return [int(i) for i in self.tree.selection()]


# 双库单项目复制的图形界面主窗口：A 库选项目 → 复制进 B 库（带全部历史）。
# 构造：CopierApp()——无参数，两个库路径在界面里选。
# 成员分组：库选择、筛选（FilterPopup / RangePopup）、项目列表（SidePanel）、
#   执行与结果提示。
# 用法：python -m pm_workbench.tools.db_copy gui 启动；复制语义全在 copy_core.py。
class CopierApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        theme.apply(self, "db_copy", skin=True)
        self.title("项目库复制器 v1.1.0")
        theme.apply_window(self, "db_copy", 1520, 780)
        self.db_a: "Database | None" = None
        self.db_b: "Database | None" = None
        self._build()

    def _build(self) -> None:
        P = theme.PALETTE
        pad = theme.px(self, 12)
        top = widgets.card(self)
        top.pack(fill="x", padx=pad, pady=(pad, theme.px(self, 6)))
        inner = tk.Frame(top, bg=P["SURFACE"])
        inner.pack(fill="x", padx=theme.px(self, 10),
                   pady=theme.px(self, 8))
        widgets.label(inner, "源库 A：", kind="muted").grid(
            row=0, column=0, sticky="e", pady=theme.px(self, 3))
        self.path_a = tk.StringVar()
        widgets.entry(inner, self.path_a, width=48).grid(
            row=0, column=1, sticky="we", padx=theme.px(self, 6))
        widgets.button(inner, "浏览",
                       lambda: self._pick(self.path_a)).grid(
            row=0, column=2, padx=theme.px(self, 4))
        widgets.label(inner, "目标库 B：", kind="muted").grid(
            row=1, column=0, sticky="e", pady=theme.px(self, 3))
        self.path_b = tk.StringVar()
        widgets.entry(inner, self.path_b, width=48).grid(
            row=1, column=1, sticky="we", padx=theme.px(self, 6))
        widgets.button(inner, "浏览",
                       lambda: self._pick(self.path_b)).grid(
            row=1, column=2, padx=theme.px(self, 4))
        widgets.button(inner, "加载两库", self._load,
                       kind="soft").grid(row=2, column=1, sticky="w",
                                         pady=theme.px(self, 6))
        inner.columnconfigure(1, weight=1)

        mid = tk.Frame(self, bg=P["BG"])
        mid.pack(fill="both", expand=True, padx=pad, pady=theme.px(self, 4))
        self.panel_a = SidePanel(mid, "A 库（源，勾选后点箭头复制）")
        self.panel_a.pack(side="left", fill="both", expand=True)
        arrow = tk.Frame(mid, bg=P["BG"], padx=theme.px(self, 10))
        arrow.pack(side="left", fill="y")
        self.arrow_btn = widgets.button(
            arrow, "➡", self._copy, kind="primary",
            font=theme.font_spec(self, size=24),
            padx=theme.px(self, 14), pady=theme.px(self, 10))
        self.arrow_btn.pack(expand=True)
        self.sel_label = widgets.label(arrow, "已选 0 项", kind="muted",
                                       anchor="center")
        self.sel_label.pack()
        self.panel_a.tree.bind("<<TreeviewSelect>>",
                               lambda e: self._sel_changed())
        self.panel_b = SidePanel(mid, "B 库（目标，只增不改）")
        self.panel_b.pack(side="left", fill="both", expand=True)

        bot = tk.Frame(self, bg=P["BG"])
        bot.pack(fill="x", padx=pad, pady=(theme.px(self, 4), pad))
        widgets.button(bot, "清除A筛选",
                       self.panel_a.clear_filters).pack(
            side="left", padx=theme.px(self, 4))
        widgets.button(bot, "清除B筛选",
                       self.panel_b.clear_filters).pack(
            side="left", padx=theme.px(self, 4))
        widgets.button(bot, "刷新B库显示",
                       self._reload_b).pack(side="left",
                                            padx=theme.px(self, 4))
        self.status = widgets.label(bot, "选择两个数据库后点「加载两库」",
                                    kind="muted")
        self.status.pack(side="left", padx=theme.px(self, 12))

    def _pick(self, var: tk.StringVar) -> None:
        p = filedialog.askopenfilename(
            parent=self,
            filetypes=[("SQLite 数据库", "*.db"), ("所有", "*.*")])
        if p:
            var.set(p)

    def _load(self) -> None:
        pa, pb = self.path_a.get().strip(), self.path_b.get().strip()
        if not pa or not pb:
            messagebox.showwarning("提示", "请先选择源库 A 和目标库 B",
                                   parent=self)
            return
        if os.path.abspath(pa) == os.path.abspath(pb):
            messagebox.showwarning("提示", "源库和目标库是同一个文件",
                                   parent=self)
            return
        try:
            self.db_a = Database(pa)
            self.db_b = Database(pb)
        except db_migrate.NeedMigration as e:
            messagebox.showerror("这个库需要先升级", db_migrate.hint(e),
                                 parent=self)
            return
        except Exception as e:
            messagebox.showerror("打开失败", str(e), parent=self)
            return
        ok, msg = core.check_compatible(self.db_a, self.db_b)
        if not ok:
            messagebox.showerror("配置不一致", msg, parent=self)
            return
        self.panel_a.load(self.db_a)
        self._reload_b()
        self.status.config(
            text=f"A 库 {len(self.panel_a.rows_all)} 项 → B 库 "
                 f"{len(self.panel_b.rows_all)} 项：勾选 A 中项目，"
                 f"点中间箭头追加到 B（只新增）")

    def _reload_b(self) -> None:
        if self.db_b:
            self.panel_b.load(self.db_b)

    def _sel_changed(self) -> None:
        n = len(self.panel_a.tree.selection())
        self.sel_label.config(text=f"已选 {n} 项")

    def _copy(self) -> None:
        pids = self.panel_a.selected_ids()
        if not pids:
            messagebox.showinfo("提示", "请先在 A 库列表里选中项目",
                                parent=self)
            return
        if not messagebox.askyesno(
                "确认复制",
                f"将把 A 库选中的 {len(pids)} 个项目（含全部历史快照）\n"
                f"追加为 B 库的新项目。\n\n"
                f"B 库已有数据不会被修改或删除。继续？",
                parent=self):
            return
        if self.db_a is None or self.db_b is None:
            return
        try:
            np_, ns = core.copy_projects(
                self.db_a, self.db_b, [str(x) for x in pids])
        except Exception as e:
            messagebox.showerror("复制失败（已整体回滚）", str(e),
                                 parent=self)
            return
        self._reload_b()
        self.status.config(text=f"已复制 {np_} 个项目、{ns} 条快照到 B 库 ✓")


def run_gui() -> int:
    theme.bootstrap()
    CopierApp().mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(run_gui())
