# -*- coding: utf-8 -*-
# 职责：周报清洗器 GUI——预览原始周报 Excel，按日期匹配规则清洗后导出。
# 对外入口：CleanApp。
# 依赖：openpyxl、config.CFG、clean_core、ui.theme / ui.widgets。
# 约束：只做界面；匹配规则全在 clean_core.py。

import os
import sys
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from openpyxl import Workbook, load_workbook
from pm_workbench.core.config import CFG
import pm_workbench.tools.weekreport_clean.clean_core as core
from pm_workbench.ui import theme, widgets


# 周报清洗的图形界面主窗口：选原始周报 xlsx → 预览命中行 → 导出去污结果。
# 构造：CleanApp()——无参数，文件在界面里选。
# 成员分组：文件选择、预览表格、导出。
# 用法：python -m pm_workbench.tools.weekreport_clean gui 启动；匹配逻辑全在 clean_core.py。
class CleanApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        theme.apply(self, "weekreport_clean", skin=True)
        self.title("周报清洗器 v1.0.0")
        theme.apply_window(self, "weekreport_clean", 1340, 840)
        self.headers: list[str] = []
        self.rows: list[list] = []
        self.kept: list[list] = []
        self.note_idx: int | None = None
        self._build()

    def _build(self) -> None:
        P = theme.PALETTE
        pad = theme.px(self, 12)
        top = tk.Frame(self, bg=P["BG"])
        top.pack(fill="x", padx=pad, pady=(pad, theme.px(self, 6)))
        widgets.label(top, "输入文件：", kind="muted").pack(side="left")
        self.path_var = tk.StringVar()
        widgets.entry(top, self.path_var).pack(
            side="left", fill="x", expand=True, padx=theme.px(self, 6))
        widgets.button(top, "浏览", self._pick).pack(side="left")
        widgets.button(top, "加载", self._load, kind="soft").pack(
            side="left", padx=theme.px(self, 6))

        up = widgets.card(self)
        up.pack(fill="both", expand=True, padx=pad, pady=theme.px(self, 4))
        widgets.label(up, "原始内容", kind="subtitle").pack(
            anchor="w", padx=theme.px(self, 10),
            pady=(theme.px(self, 8), theme.px(self, 2)))
        self.tree_up = self._make_tree(up)

        mid = tk.Frame(self, bg=P["BG"])
        mid.pack(fill="x", padx=pad, pady=theme.px(self, 4))
        widgets.button(mid, "清洗预览 →", self._clean,
                       kind="primary").pack(side="left", padx=theme.px(self, 4))
        self.stat = widgets.label(mid, "先选择并加载周报文件", kind="muted")
        self.stat.pack(side="left", padx=theme.px(self, 10))
        widgets.button(mid, "导出清洗结果", self._export).pack(
            side="right", padx=theme.px(self, 4))

        low = widgets.card(self)
        low.pack(fill="both", expand=True, padx=pad,
                 pady=(theme.px(self, 4), pad))
        widgets.label(low, "清洗结果", kind="subtitle").pack(
            anchor="w", padx=theme.px(self, 10),
            pady=(theme.px(self, 8), theme.px(self, 2)))
        self.tree_low = self._make_tree(low)

    def _make_tree(self, parent: tk.Misc) -> ttk.Treeview:
        P = theme.PALETTE
        wrap = tk.Frame(parent, bg=P["SURFACE"])
        wrap.pack(fill="both", expand=True, padx=theme.px(self, 8),
                  pady=(0, theme.px(self, 8)))
        tree = ttk.Treeview(wrap, show="headings", height=10)
        widgets.configure_tree(tree)
        ysb = ttk.Scrollbar(wrap, orient="vertical", command=tree.yview)
        xsb = ttk.Scrollbar(wrap, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=ysb.set, xscrollcommand=xsb.set)
        tree.pack(side="left", fill="both", expand=True)
        ysb.pack(side="left", fill="y")
        xsb.pack(side="bottom", fill="x")
        return tree

    # ---------- 动作 ----------
    def _pick(self) -> None:
        p = filedialog.askopenfilename(
            parent=self,
            filetypes=[("Excel", "*.xlsx"), ("所有", "*.*")])
        if p:
            self.path_var.set(p)

    def _load(self) -> None:
        p = self.path_var.get().strip()
        if not p or not os.path.exists(p):
            messagebox.showwarning("提示", "请先选择存在的文件", parent=self)
            return
        try:
            wb = load_workbook(p, read_only=True)
            ws = wb[wb.sheetnames[0]]
            self.headers, self.rows = core.load_rows(ws)
            wb.close()
        except Exception as e:
            messagebox.showerror("读取失败", str(e), parent=self)
            return
        # 跟进记录列：优先周报模板标签，其次包含"跟进"（与 CLI 同源）
        prefer = core.weekly_note_label(CFG.templates)
        self.note_idx = core.find_note_idx(self.headers, prefer or "")
        self._fill(self.tree_up, self.rows)
        self.tree_low.delete(*self.tree_low.get_children())
        self.stat.config(
            text=f"共 {len(self.rows)} 行 ｜ 跟进记录列: "
                 f"{self.headers[self.note_idx] if self.note_idx is not None else '未找到'}"
                 f" ｜ 点「清洗预览」")

    def _fill(self, tree: ttk.Treeview, rows: list) -> None:
        tree.configure(columns=list(range(len(self.headers))),
                       displaycolumns=list(range(len(self.headers))))
        for i, h in enumerate(self.headers):
            tree.heading(i, text=h)
            tree.column(i, width=180, anchor="w", stretch=False)
        tree.delete(*tree.get_children())
        for idx, r in enumerate(rows):
            tags = ("stripe",) if idx % 2 else ()
            tree.insert("", "end", tags=tags,
                        values=["" if v is None else str(v) for v in r])

    def _clean(self) -> None:
        if not self.rows:
            messagebox.showinfo("提示", "请先加载文件", parent=self)
            return
        if self.note_idx is None:
            messagebox.showwarning(
                "提示", "找不到「跟进记录」列（表头需含'跟进'或匹配"
                       "周报模板标签）", parent=self)
            return
        self.kept, dropped = core.clean_rows(self.headers, self.rows,
                                             self.note_idx)
        self._fill(self.tree_low, self.kept)
        self.stat.config(
            text=f"保留 {len(self.kept)} 行 / 丢弃 {dropped} 行 ｜ "
                 f"规则: 第一列日期出现在跟进记录中才保留")

    def _export(self) -> None:
        if not self.kept:
            messagebox.showinfo("提示", "请先清洗预览（结果为空不能导出）",
                                parent=self)
            return
        p = filedialog.asksaveasfilename(
            parent=self, defaultextension=".xlsx",
            initialfile="周报_清洗后.xlsx",
            filetypes=[("Excel", "*.xlsx")])
        if not p:
            return
        try:
            wb = Workbook()
            ws = wb.active
            ws.title = "清洗结果"
            ws.append(self.headers)
            for r in self.kept:
                ws.append(list(r))
            wb.save(p)
        except Exception as e:
            messagebox.showerror("导出失败", str(e), parent=self)
            return
        messagebox.showinfo("完成", f"已导出：\n{p}", parent=self)


if __name__ == "__main__":
    theme.bootstrap()
    CleanApp().mainloop()
