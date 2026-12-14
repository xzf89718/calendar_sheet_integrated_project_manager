# -*- coding: utf-8 -*-
# 职责：多库追加器 GUI——选目标库 + 一串源库，整库追加并按源库逐库回滚。
# 对外入口：AppendApp、run_gui()。
# 依赖：pm_workbench.core.db / db_migrate、append_core、ui.theme / ui.widgets。
# 约束：只做界面；追加语义与备份在 append_core.py。

import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import tkinter as tk
from typing import Any
from tkinter import filedialog, messagebox, ttk

from pm_workbench.core.db import Database
import pm_workbench.core.db_migrate as db_migrate
import pm_workbench.tools.db_append.append_core as core
from pm_workbench.ui import theme, widgets


# 多库追加的图形界面主窗口：选目标库 + 一串源库，整库追加并按源库逐库回滚。
# 构造：AppendApp()——无参数，库路径全在界面里选。
# 成员分组：文件选择、预览、执行与结果列表。
# 用法：python -m pm_workbench.tools.db_append gui 启动；逻辑全在 append_core.py。
class AppendApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        theme.apply(self, "db_append", skin=True)
        self.title("多库追加器 v1.0.0")
        theme.apply_window(self, "db_append", 1020, 740)
        self._build()

    def _build(self) -> None:
        P = theme.PALETTE
        pad = theme.px(self, 12)
        top = tk.Frame(self, bg=P["BG"])
        top.pack(fill="x", padx=pad, pady=(pad, theme.px(self, 6)))
        widgets.label(top, "目标库（合并进这里）：", kind="muted").pack(
            side="left")
        self.path_t = tk.StringVar()
        widgets.entry(top, self.path_t).pack(
            side="left", fill="x", expand=True, padx=theme.px(self, 6))
        widgets.button(top, "浏览",
                       lambda: self._pick(self.path_t)).pack(side="left")

        mid = widgets.card(self)
        mid.pack(fill="both", expand=True, padx=pad,
                 pady=theme.px(self, 4))
        widgets.label(mid, "源库（依次全部追加；可多个）",
                      kind="subtitle").pack(anchor="w",
                                            padx=theme.px(self, 10),
                                            pady=(theme.px(self, 8),
                                                  theme.px(self, 2)))
        body = tk.Frame(mid, bg=P["SURFACE"])
        body.pack(fill="both", expand=True, padx=theme.px(self, 8),
                  pady=(0, theme.px(self, 8)))
        self.src_list = tk.Listbox(
            body, font=theme.font_spec(self), bg=P["SURFACE"], fg=P["TEXT"],
            relief="flat", bd=0, highlightthickness=1,
            highlightbackground=P["BORDER"],
            selectbackground=P["SELECTION"],
            selectforeground=P["SELECTION_FG"])
        self.src_list.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(body, orient="vertical",
                           command=self.src_list.yview)
        self.src_list.configure(yscrollcommand=sb.set)
        sb.pack(side="left", fill="y")
        btns = tk.Frame(body, bg=P["SURFACE"])
        btns.pack(side="left", fill="y", padx=theme.px(self, 10))
        widgets.button(btns, "添加源库", self._add_src).pack(
            fill="x", pady=theme.px(self, 4))
        widgets.button(btns, "移除选中", self._remove_src).pack(
            fill="x", pady=theme.px(self, 4))
        widgets.button(btns, "预览", self._preview).pack(
            fill="x", pady=theme.px(self, 4))
        widgets.button(btns, "全部追加 ➡ 目标库", self._append,
                       kind="primary").pack(
            fill="x", pady=(theme.px(self, 16), theme.px(self, 4)))

        log_card = widgets.card(self)
        log_card.pack(fill="both", expand=True, padx=pad,
                      pady=(theme.px(self, 4), pad))
        self.log = tk.Text(log_card, height=10, state="disabled",
                           wrap="word", bg=P["SURFACE"], fg=P["TEXT"],
                           relief="flat", bd=0, highlightthickness=0,
                           padx=theme.px(self, 8), pady=theme.px(self, 6),
                           font=theme.font_spec(self))
        self.log.pack(fill="both", expand=True)

    # ---------- 工具 ----------
    def _say(self, s: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", s + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _pick(self, var: tk.StringVar) -> None:
        p = filedialog.askopenfilename(
            parent=self,
            filetypes=[("SQLite 数据库", "*.db"), ("所有", "*.*")])
        if p:
            var.set(p)

    def _add_src(self) -> None:
        ps = filedialog.askopenfilenames(
            parent=self,
            filetypes=[("SQLite 数据库", "*.db"), ("所有", "*.*")])
        for p in ps:
            if p and p not in self.src_list.get(0, "end"):
                self.src_list.insert("end", p)

    def _remove_src(self) -> None:
        for i in reversed(self.src_list.curselection()):
            self.src_list.delete(i)

    def _open_dbs(self) -> Any:
        pt = self.path_t.get().strip()
        srcs = list(self.src_list.get(0, "end"))
        if not pt:
            messagebox.showwarning("提示", "请先选择目标库", parent=self)
            return None
        if not srcs:
            messagebox.showwarning("提示", "请至少添加一个源库", parent=self)
            return None
        try:
            t = Database(pt)
            dbs = []
            for p in srcs:
                if os.path.abspath(p) == os.path.abspath(pt):
                    messagebox.showwarning(
                        "提示", f"源库与目标库是同一个文件：\n{p}", parent=self)
                    return None
                d = Database(p)
                ok, msg = core.check_compatible(d, t)
                if not ok:
                    messagebox.showerror("配置不一致", f"{p}\n{msg}",
                                         parent=self)
                    return None
                dbs.append(d)
            return t, dbs
        except db_migrate.NeedMigration as e:
            messagebox.showerror("这个库需要先升级", db_migrate.hint(e),
                                 parent=self)
            return None
        except Exception as e:
            messagebox.showerror("打开失败", str(e), parent=self)
            return None

    def _preview(self) -> None:
        opened = self._open_dbs()
        if not opened:
            return
        t, dbs = opened
        self._say("—— 预览 ——")
        for d, p in zip(dbs, self.src_list.get(0, "end")):
            rows = core.list_projects(d)
            ns = sum(r["snap_count"] for r in rows)
            self._say(f"  {os.path.basename(p)}：{len(rows)} 个项目，"
                      f"共 {ns} 条快照将追加")
        self._say(f"目标库现有 {len(core.list_projects(t))} 个项目"
                  f"（不会被修改/删除）")
        for d in dbs:
            d.close()
        t.close()

    def _append(self) -> None:
        opened = self._open_dbs()
        if not opened:
            return
        t, dbs = opened
        n_src = len(dbs)
        if not messagebox.askyesno(
                "确认追加",
                f"将把 {n_src} 个源库的全部项目（含历史快照）\n"
                f"依次追加到目标库。\n\n"
                f"目标库已有数据不会被修改或删除；\n"
                f"重复执行会产生重复项目（追加语义）。继续？",
                parent=self):
            for d in dbs:
                d.close()
            t.close()
            return
        self._say("—— 开始追加 ——")
        try:
            np_, ns, details = core.append_sources(t, dbs)
        except Exception as e:
            messagebox.showerror("合并失败", str(e), parent=self)
            self._say(f"中断：{e}")
            return
        for name, p, s in details:
            self._say(f"  {name}：+{p} 项目 / +{s} 快照")
        self._say(f"✅ 合计追加 {np_} 个项目、{ns} 条快照。"
                  f"目标库现共 {len(core.list_projects(t))} 个项目。")
        for d in dbs:
            d.close()
        t.close()


def run_gui() -> int:
    theme.bootstrap()
    AppendApp().mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(run_gui())
