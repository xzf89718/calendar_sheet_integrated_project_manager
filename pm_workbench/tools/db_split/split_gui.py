# -*- coding: utf-8 -*-
# 职责：按键列把主库分拆成多份的图形界面（SplitApp）。
# 对外入口：SplitApp、run_gui()。
# 依赖：pm_workbench.core.db / config / db_migrate、split_core、ui.theme / ui.widgets。
# 约束：只做界面与确认；拆分逻辑全在 split_core.py，目标已存在拒绝执行由核心保证。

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
import pm_workbench.tools.db_split.split_core as core
from pm_workbench.ui import theme, widgets


# 按列取值分库的图形界面主窗口：选源库与拆分列，预览各目标库名后执行。
# 构造：SplitApp()——无参数，库路径与列在界面里选。
# 成员分组：源库选择、拆分列与文件名配方、预览、执行。
# 用法：python -m pm_workbench.tools.db_split gui 启动；拆分逻辑全在 split_core.py。
class SplitApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        theme.apply(self, "db_split", skin=True)
        self.title("按键分拆器 v1.0.0")
        theme.apply_window(self, "db_split", 780, 560)
        self.db: "Database | None" = None
        self._build()

    def _build(self) -> None:
        P = theme.PALETTE
        pad = theme.px(self, 12)
        frm = tk.Frame(self, bg=P["BG"], padx=pad, pady=pad)
        frm.pack(fill="both", expand=True)
        row_pad = theme.px(self, 5)

        def row() -> tk.Frame:
            r = tk.Frame(frm, bg=P["BG"])
            r.pack(fill="x", pady=row_pad)
            return r

        r0 = row()
        widgets.label(r0, "源库：", kind="muted", width=8,
                      anchor="e").pack(side="left")
        self.src_var = tk.StringVar()
        widgets.entry(r0, self.src_var).pack(
            side="left", fill="x", expand=True,
            padx=theme.px(self, 6))
        widgets.button(r0, "浏览", self._pick_src).pack(side="left")
        widgets.button(r0, "加载", self._load, kind="soft").pack(
            side="left", padx=theme.px(self, 6))

        r1 = row()
        widgets.label(r1, "键列：", kind="muted", width=8,
                      anchor="e").pack(side="left")
        self.key_var = tk.StringVar()
        self.key_box = ttk.Combobox(r1, textvariable=self.key_var,
                                    state="readonly", width=20)
        self.key_box.pack(side="left", padx=theme.px(self, 6))
        widgets.button(r1, "预览", self._preview).pack(
            side="left", padx=theme.px(self, 6))

        r2 = row()
        widgets.label(r2, "输出目录：", kind="muted", width=8,
                      anchor="e").pack(side="left")
        self.dir_var = tk.StringVar()
        widgets.entry(r2, self.dir_var).pack(
            side="left", fill="x", expand=True,
            padx=theme.px(self, 6))
        widgets.button(r2, "浏览", self._pick_dir).pack(side="left")

        box = widgets.card(frm)
        box.pack(fill="both", expand=True, pady=theme.px(self, 6))
        self.preview_box = tk.Listbox(
            box, font=theme.font_spec(self), bg=P["SURFACE"], fg=P["TEXT"],
            relief="flat", bd=0, highlightthickness=0,
            selectbackground=P["SELECTION"],
            selectforeground=P["SELECTION_FG"])
        sb = ttk.Scrollbar(box, orient="vertical",
                           command=self.preview_box.yview)
        self.preview_box.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.preview_box.pack(side="left", fill="both", expand=True,
                              padx=theme.px(self, 6),
                              pady=theme.px(self, 4))

        r3 = row()
        widgets.button(r3, "执行分拆", self._run, kind="primary",
                       padx=theme.px(self, 18)).pack(
            side="left", padx=theme.px(self, 4))
        self.stat = widgets.label(
            r3, "全量分拆（含归档）｜空值→未分配.db｜目标已存在则拒绝",
            kind="muted")
        self.stat.pack(side="left", padx=theme.px(self, 8))

    def _pick_src(self) -> None:
        p = filedialog.askopenfilename(
            parent=self,
            filetypes=[("SQLite 数据库", "*.db"), ("所有", "*.*")])
        if p:
            self.src_var.set(p)

    def _pick_dir(self) -> None:
        d = filedialog.askdirectory(parent=self)
        if d:
            self.dir_var.set(d)

    def _load(self) -> None:
        p = self.src_var.get().strip()
        if not p or not os.path.exists(p):
            messagebox.showwarning("提示", "请选择源库", parent=self)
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
        keys = [c for c, _h in CFG.display_cols if c != "id"]
        self.key_box.configure(values=[CFG.labels.get(c, c) for c in keys])
        if keys:
            self.key_box.current(0)
        self.stat.config(text="源库已加载，选键列后点「预览」")

    def _key_field(self) -> Any:
        label = self.key_var.get()
        return next((c for c, _h in CFG.display_cols
                     if c != "id" and CFG.labels.get(c, c) == label), None)

    def _preview(self) -> None:
        if self.db is None or self._key_field() is None:
            return
        from datetime import datetime
        counts = core.preview(self.db, self._key_field())
        label = self.key_var.get()
        sample_t = datetime(2000, 1, 1, 0, 0, 0)
        self.preview_box.delete(0, "end")
        for k, n in counts.items():
            fname = core.build_filename(k, label, when=sample_t)
            self.preview_box.insert("end", f"{fname}：{n} 个项目")
        self.stat.config(text=f"将生成 {len(counts)} 个文件（时间以执行时为准）")

    def _run(self) -> None:
        if self.db is None:
            return
        field = self._key_field()
        dest = self.dir_var.get().strip()
        if field is None or not dest:
            messagebox.showwarning("提示", "请选择键列和输出目录",
                                   parent=self)
            return
        try:
            counts = core.preview(self.db, field)
        except Exception as e:
            messagebox.showerror("错误", str(e), parent=self)
            return
        if not messagebox.askyesno(
                "确认分拆",
                f"将把源库全部 {sum(counts.values())} 个项目按「"
                f"{self.key_var.get()}」拆为 {len(counts)} 个文件：\n"
                + "\n".join(f"  {(k or '未分配')}：{n} 个"
                            for k, n in counts.items())
                + "\n\n文件名 = 列名_键值_时间（JSON 的 split 段可改）。"
                  "\n目标已存在则中止。继续？",
                parent=self):
            return
        try:
            result = core.split_by_key(self.db, dest, field)
        except FileExistsError as e:
            messagebox.showerror("已存在，中止", str(e), parent=self)
            return
        except Exception as e:
            messagebox.showerror("分拆失败", str(e), parent=self)
            return
        msg = "\n".join(f"{f}：{p} 项目 / {s} 快照" for f, (p, s)
                        in result.items())
        self.stat.config(text=f"完成：{len(result)} 个文件 ✓")
        messagebox.showinfo("完成", msg, parent=self)


def run_gui() -> int:
    theme.bootstrap()
    SplitApp().mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(run_gui())
