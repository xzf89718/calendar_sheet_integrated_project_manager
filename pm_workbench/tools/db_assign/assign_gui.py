# -*- coding: utf-8 -*-
# 职责：全库批量赋值 GUI——上表现状预览（只读）+ 下表赋值后预览/结果（只读）。
# 对外入口：AssignApp、run_gui()。
# 依赖：pm_workbench.core.db / config / db_migrate、assign_core、ui.theme / ui.widgets。
# 约束：先预览再执行；执行前二次确认；写入逻辑全在 assign_core.py。

import os
import sys
import tkinter as tk
from typing import Any
from tkinter import ttk, filedialog, messagebox

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from pm_workbench.core.db import Database
from pm_workbench.core.config import CFG
import pm_workbench.core.db_migrate as db_migrate
import pm_workbench.tools.db_assign.assign_core as core
from pm_workbench.ui import theme, widgets


# 全库赋值命令行的图形版本：左选目标列，右填新值，先预览再执行。
# 构造：AssignApp()——无参数，库路径在界面里选。
# 成员分组：列选择、值输入、预览表、执行按钮。
# 用法：python -m pm_workbench.tools.db_assign gui 启动；写入逻辑全在 assign_core.py。
class AssignApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        theme.apply(self, "db_assign", skin=True)
        self.title("批量赋值器 v1.2.0")
        theme.apply_window(self, "db_assign", 900, 780)
        self.db: "Database | None" = None
        self.rows: list = []          # [(pid, 项目名, 当前值)]
        self._build()

    def _build(self) -> None:
        P = theme.PALETTE
        pad = theme.px(self, 12)
        top = tk.Frame(self, bg=P["BG"])
        top.pack(fill="x", padx=pad, pady=(pad, theme.px(self, 4)))
        widgets.label(top, "数据库：", kind="muted").pack(side="left")
        self.path_var = tk.StringVar()
        widgets.entry(top, self.path_var).pack(
            side="left", fill="x", expand=True, padx=theme.px(self, 6))
        widgets.button(top, "浏览", self._pick).pack(side="left")
        widgets.button(top, "加载", self._load, kind="soft").pack(
            side="left", padx=theme.px(self, 6))
        self.db_stat = widgets.label(self, "选择数据库后点「加载」",
                                     kind="muted", anchor="w")
        self.db_stat.pack(fill="x", padx=pad + theme.px(self, 2))

        mid = tk.Frame(self, bg=P["BG"])
        mid.pack(fill="x", padx=pad, pady=theme.px(self, 4))
        widgets.label(mid, "赋值列：", kind="muted").pack(side="left")
        self.col_var = tk.StringVar()
        self.col_box = ttk.Combobox(mid, textvariable=self.col_var,
                                    state="readonly", width=20)
        self.col_box.pack(side="left", padx=theme.px(self, 6))
        self.col_box.bind("<<ComboboxSelected>>",
                          lambda e: self._fill_current())
        widgets.label(mid, "新值：", kind="muted").pack(
            side="left", padx=(theme.px(self, 10) + theme.px(self, 2), 0))
        self.val_var = tk.StringVar()
        widgets.entry(mid, self.val_var, width=22).pack(
            side="left", padx=theme.px(self, 6))
        widgets.button(mid, "预览结果", self._preview).pack(
            side="left", padx=theme.px(self, 6))
        widgets.button(mid, "执行赋值", self._apply,
                       kind="primary").pack(side="left", padx=theme.px(self, 4))

        up = widgets.card(self)
        up.pack(fill="both", expand=True, padx=pad, pady=theme.px(self, 4))
        widgets.label(up, "现状预览（只读）", kind="subtitle").pack(
            anchor="w", padx=theme.px(self, 10),
            pady=(theme.px(self, 8), theme.px(self, 2)))
        self.tree_up = self._mk_tree(up)

        low = widgets.card(self)
        low.pack(fill="both", expand=True, padx=pad, pady=theme.px(self, 4))
        widgets.label(low, "赋值后预览（只读，执行后变为结果）",
                      kind="subtitle").pack(
            anchor="w", padx=theme.px(self, 10),
            pady=(theme.px(self, 8), theme.px(self, 2)))
        self.tree_low = self._mk_tree(low)

        lrow = tk.Frame(self, bg=P["BG"])
        lrow.pack(fill="x", padx=pad)
        self.limit_lbl = widgets.label(lrow, "", kind="muted", anchor="w")
        self.limit_lbl.pack(side="left")
        self.next_btn = widgets.button(lrow, "下一页 ▼", self._load_more)
        self.next_btn.config(state="disabled")
        self.next_btn.pack(side="right")
        self.prev_btn = widgets.button(lrow, "▲ 上一页", self._load_prev)
        self.prev_btn.config(state="disabled")
        self.prev_btn.pack(side="right", padx=theme.px(self, 4))
        self.offset = 0

        widgets.label(self, "作用域 = 库内全部项目 ｜ 预览不写库，执行才写"
                            "（每项目一条新快照，历史可对比）",
                      kind="muted").pack(side="bottom", pady=theme.px(self, 4))

    def _mk_tree(self, parent: tk.Misc) -> ttk.Treeview:
        P = theme.PALETTE
        wrap = tk.Frame(parent, bg=P["SURFACE"])
        wrap.pack(fill="both", expand=True, padx=theme.px(self, 8),
                  pady=(0, theme.px(self, 8)))
        tree = ttk.Treeview(wrap, show="headings", height=8,
                            selectmode="none")   # 不可选中=不可误操作
        widgets.configure_tree(tree)
        tree.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        return tree

    # ---------- 数据 ----------
    def _pick(self) -> None:
        p = filedialog.askopenfilename(
            parent=self,
            filetypes=[("SQLite 数据库", "*.db"), ("所有", "*.*")])
        if p:
            self.path_var.set(p)

    def _field(self) -> Any:
        label = self.col_var.get()
        cols = [c for c, _h in CFG.display_cols if c != "id"]
        return next((c for c in cols
                     if CFG.labels.get(c, c) == label), None)

    def _load(self) -> None:
        p = self.path_var.get().strip()
        if not p or not os.path.exists(p):
            messagebox.showwarning("提示", "请选择存在的数据库", parent=self)
            return
        try:
            self.db = Database(p)
        except db_migrate.NeedMigration as e:
            messagebox.showerror("这个库需要先升级", db_migrate.hint(e),
                                 parent=self)
            return
        except Exception as e:
            messagebox.showerror("打开失败", str(e), parent=self)
            return
        self.rows = []
        self.offset = 0
        for pid in core.all_project_ids(self.db):
            cur = self.db.get_current(pid)
            proj = self.db.get_project(pid)
            name = proj["title"]
            self.rows.append((pid, name, cur))
        cols = [c for c, _h in CFG.display_cols if c != "id"]
        self.col_box.configure(values=[CFG.labels.get(c, c) for c in cols])
        if cols:
            self.col_box.current(0)
        self.db_stat.config(
            text=f"{os.path.basename(p)} ｜ 共 {len(self.rows)} 个项目 ｜ "
                 f"赋值将作用于全部")
        self._fill_current()
        self._clear(self.tree_low)

    def _fill_current(self) -> None:
        field = self._field()
        if not self.rows:
            return
        label = self.col_var.get() or "列"
        self._setup(self.tree_up, ("项目", f"当前{label}"))
        for _pid, name, cur in self._shown():
            v = cur[field] if (cur is not None and field in cur.keys()) \
                else None
            self.tree_up.insert("", "end",
                                values=(name, "" if v is None else v))
        shown_n = len(self._shown())
        start = self.offset + (1 if shown_n else 0)
        end = self.offset + shown_n
        if len(self.rows) > shown_n or self.offset > 0:
            self.limit_lbl.config(
                text=f"第 {start} ~ {end} 条 / 共 {len(self.rows)} 条")
        else:
            self.limit_lbl.config(text=f"共 {len(self.rows)} 条")
        self.prev_btn.config(state="normal" if self.offset > 0
                             else "disabled")
        self.next_btn.config(state="normal" if end < len(self.rows)
                             else "disabled")

    def _shown(self) -> list:
        from pm_workbench.core.config import CFG
        return self.rows[self.offset: self.offset + CFG.render_limit]

    def _load_more(self) -> None:
        from pm_workbench.core.config import CFG
        self.offset += CFG.render_limit
        self._fill_current()
        if str(self.tree_low.cget("columns")) != "()":
            self._preview()

    def _load_prev(self) -> None:
        from pm_workbench.core.config import CFG
        self.offset = max(0, self.offset - CFG.render_limit)
        self._fill_current()
        if str(self.tree_low.cget("columns")) != "()":
            self._preview()

    def _preview(self) -> None:
        field = self._field()
        if not self.rows or field is None:
            return
        value = self.val_var.get().strip()
        label = self.col_var.get()
        self._setup(self.tree_low, ("项目", f"新{label}"))
        for _pid, name, _cur in self._shown():
            self.tree_low.insert("", "end",
                                 values=(name, value or "(清空)"))

    def _apply(self) -> None:
        if self.db is None:
            messagebox.showwarning("提示", "请先加载数据库", parent=self)
            return
        field = self._field()
        if field is None:
            messagebox.showwarning("提示", "请选择赋值列", parent=self)
            return
        value = self.val_var.get().strip()
        n = len(self.rows)
        if not messagebox.askyesno(
                "确认赋值（全库）",
                f"将对库内全部 {n} 个项目赋值：\n\n"
                f"    {self.col_var.get()} = {value or '(清空)'}\n\n"
                f"每个项目生成一条新快照（不覆盖旧数据）。\n"
                f"此操作不可一键撤销（历史里可查可对比）。继续？",
                parent=self):
            return
        ok, fails = core.assign_value(
            self.db, [pid for pid, _n, _c in self.rows], field, value)
        self._load()
        self._preview()
        msg = f"已赋值 {ok} / {n} 个项目"
        if fails:
            msg += f"，失败 {len(fails)}：{fails[:3]}"
        self.db_stat.config(text=self.db_stat.cget("text")
                            + f" ｜ {msg} ✓")
        messagebox.showinfo("完成", msg, parent=self)

    @staticmethod
    def _setup(tree: ttk.Treeview, heads: Any) -> None:
        tree.delete(*tree.get_children())      # 先清旧行，防换列后残留
        tree.configure(columns=list(range(len(heads))))
        for i, h in enumerate(heads):
            tree.heading(i, text=h)
            tree.column(i, width=330 if i == 0 else 200,
                        anchor="w", stretch=False)

    @staticmethod
    def _clear(tree: ttk.Treeview) -> None:
        tree.delete(*tree.get_children())


def run_gui() -> int:
    theme.bootstrap()
    AssignApp().mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(run_gui())
