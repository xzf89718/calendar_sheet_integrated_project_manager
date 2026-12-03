# -*- coding: utf-8 -*-
# 职责：跨库合并的图形界面——选 target/source -> 生成计划 -> 逐条勾选审批 -> 执行。
# 对外入口：run_gui()。
# 依赖：db（Database）、db_merge.merge_core、gui_fonts。
# 约束：红字规则必须始终可见；未勾选"我已理解"不许执行；执行前有二次确认。

import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any

import db as _db
import db_migrate
import gui_fonts
from db_merge import merge_core as core


class MergeApp(tk.Tk):
    # 合并窗口：左选库、下计划表、底部规则与执行按钮
    def __init__(self, default_target: str | None = None) -> None:
        super().__init__()
        gui_fonts.apply(self, "db_merge")
        self.title("跨库合并 v5.4.0")
        gui_fonts.apply_window(self, "db_merge", 1180, 720)
        self.plan: dict | None = None
        self.plan_path: str | None = None
        self.target_var = tk.StringVar(value=default_target or "")
        self.source_var = tk.StringVar()
        self.ack_var = tk.BooleanVar(value=False)
        self._build()

    def _build(self) -> None:
        top = tk.Frame(self, padx=8, pady=6)
        top.pack(fill="x")
        tk.Label(top, text="target（权威）：").pack(side="left")
        tk.Entry(top, textvariable=self.target_var, width=52).pack(
            side="left", fill="x", expand=True)
        tk.Button(top, text="选择…", command=self._pick_target).pack(
            side="left", padx=4)
        row2 = tk.Frame(self, padx=8)
        row2.pack(fill="x", pady=(0, 6))
        tk.Label(row2, text="source（将被覆盖）：").pack(side="left")
        tk.Entry(row2, textvariable=self.source_var, width=52).pack(
            side="left", fill="x", expand=True)
        tk.Button(row2, text="选择…", command=self._pick_source).pack(
            side="left", padx=4)

        bar = tk.Frame(self, padx=8)
        bar.pack(fill="x")
        tk.Button(bar, text="生成合并计划", bg="#1565c0", fg="white",
                  command=self._make_plan).pack(side="left")
        tk.Button(bar, text="全部同意", command=self._approve_all).pack(
            side="left", padx=6)
        tk.Button(bar, text="全部跳过", command=self._skip_all).pack(
            side="left")
        tk.Button(bar, text="同意选中", command=self._approve_selected).pack(
            side="left", padx=6)
        tk.Button(bar, text="跳过选中", command=self._skip_selected).pack(
            side="left")

        mid = tk.Frame(self, padx=8, pady=6)
        mid.pack(fill="both", expand=True)
        cols = ("id", "type", "project", "detail", "approve")
        self.tree = ttk.Treeview(mid, columns=cols, show="headings",
                                 selectmode="extended", height=16)
        for c, h, w in (("id", "动作", 60), ("type", "类型", 150),
                        ("project", "项目", 220), ("detail", "说明", 460),
                        ("approve", "审批", 80)):
            self.tree.heading(c, text=h)
            self.tree.column(c, width=w, anchor="w")
        ysb = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=ysb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        ysb.pack(side="right", fill="y")

        warn = tk.Label(
            self, justify="left", anchor="w", fg="#b71c1c", bg="#fdecea",
            padx=8, pady=6, wraplength=1120,
            text=("合并规则：target 为权威方——source 的最新快照若更新，会先写入 "
                  "target 一条；随后 target 的整段历史覆盖 source。"
                  "source 独有的历史会被丢弃，source 里的删除也会被撤销。\n"
                  "forking 可以合并，但会丢失历史，谨慎使用。"
                  "执行前会自动备份两边（.backup_日期_时间.db）。"))
        warn.pack(fill="x", padx=8)

        bottom = tk.Frame(self, padx=8, pady=8)
        bottom.pack(fill="x")
        tk.Checkbutton(
            bottom, variable=self.ack_var,
            text="我已理解：执行会覆盖 source 并丢弃其独有历史"
        ).pack(side="left")
        tk.Button(bottom, text="执行合并（覆盖 source）", bg="#b71c1c",
                  fg="white", command=self._apply).pack(side="right")
        self.status = tk.Label(bottom, text="尚未生成计划", anchor="w")
        self.status.pack(side="left", padx=12)

    def _pick_target(self) -> None:
        path = filedialog.askopenfilename(
            title="选择 target 库（权威方）",
            filetypes=[("SQLite 库", "*.db"), ("全部", "*.*")])
        if path:
            self.target_var.set(path)

    def _pick_source(self) -> None:
        path = filedialog.askopenfilename(
            title="选择 source 库（将被覆盖）",
            filetypes=[("SQLite 库", "*.db"), ("全部", "*.*")])
        if path:
            self.source_var.set(path)

    def _open(self, path: str) -> Any:
        if not os.path.exists(path):
            raise core.MergeError(f"库文件不存在：{path}")
        return _db.Database(path)

    def _make_plan(self) -> None:
        t_path, s_path = self.target_var.get().strip(), self.source_var.get().strip()
        if not t_path or not s_path:
            messagebox.showwarning("缺少库文件", "请先选择 target 与 source 库")
            return
        if os.path.abspath(t_path) == os.path.abspath(s_path):
            messagebox.showwarning("同一个文件", "target 与 source 不能是同一个库")
            return
        try:
            t_db, s_db = self._open(t_path), self._open(s_path)
            try:
                self.plan = core.build_plan(t_db, s_db, target_path=t_path,
                                            source_path=s_path)
            finally:
                t_db.close()
                s_db.close()
        except (core.MergeError, db_migrate.MigrationError) as e:
            messagebox.showerror("生成计划失败", str(e), parent=self)
            return
        out = core.plan_path_for(t_path)
        self.plan_path, md_path = core.write_plan(self.plan, out)
        self._fill_tree()
        self.status.config(
            text=f"计划已生成：{os.path.basename(self.plan_path)}"
                 f"（说明文件：{os.path.basename(md_path)}）")
        self.ack_var.set(False)

    def _fill_tree(self) -> None:
        self.tree.delete(*self.tree.get_children())
        if not self.plan:
            return
        for a in self.plan["actions"]:
            d = a["detail"]
            if a["type"] == "import_project":
                desc = f"并入 {d['snapshots']} 条快照（{d['range']}）"
            elif a["type"] == "append_latest_snapshot":
                desc = f"追加 source 最新快照（{d['snapshot_at']}）"
            elif a["type"] == "overwrite_source_history":
                desc = f"覆盖 source：丢弃 {d['will_drop']} 条（{d['drop_range']}）"
            elif a["type"] == "import_to_source":
                desc = f"补入 source：{d['snapshots']} 条快照"
            elif a["type"] == "deletion_conflict":
                desc = d["detail"]
            else:
                desc = str(d)
            self.tree.insert("", "end", iid=a["id"],
                             values=(a["id"], a["type"],
                                     a["project"]["title"], desc,
                                     self._mark(a["approve"])))

    @staticmethod
    def _mark(approve: Any) -> str:
        if approve is None:
            return "未审"
        return "同意" if approve else "跳过"

    def _set_approve(self, ids: Any, value: bool) -> None:
        if not self.plan:
            return
        for a in self.plan["actions"]:
            if a["id"] in ids:
                a["approve"] = value
        if self.plan_path:
            core.save_plan(self.plan, self.plan_path)
        self._fill_tree()

    def _all_ids(self) -> list:
        return [a["id"] for a in (self.plan or {}).get("actions", [])]

    def _approve_all(self) -> None:
        self._set_approve(self._all_ids(), True)

    def _skip_all(self) -> None:
        self._set_approve(self._all_ids(), False)

    def _approve_selected(self) -> None:
        self._set_approve(set(self.tree.selection()), True)

    def _skip_selected(self) -> None:
        self._set_approve(set(self.tree.selection()), False)

    def _apply(self) -> None:
        if not self.plan or not self.plan_path:
            messagebox.showwarning("没有计划", "请先生成合并计划")
            return
        if not self.ack_var.get():
            messagebox.showwarning(
                "请先确认", "请勾选「我已理解：执行会覆盖 source 并丢弃其独有历史」")
            return
        pending = [a["id"] for a in self.plan["actions"]
                   if a["approve"] is None]
        if pending:
            messagebox.showwarning(
                "还有未审动作", f"这些动作还没审批：{'、'.join(pending)}")
            return
        if not messagebox.askyesno(
                "确认执行",
                f"将按计划覆盖 source：\n{self.plan['source']['path']}\n\n"
                f"并先备份两边。继续？"):
            return
        t_db = s_db = None
        try:
            t_db = self._open(self.plan["target"]["path"])
            s_db = self._open(self.plan["source"]["path"])
            result = core.apply_plan(self.plan, t_db, s_db)
        except (core.MergeError, db_migrate.MigrationError) as e:
            messagebox.showerror("合并失败", str(e), parent=self)
            return
        finally:
            for conn in (t_db, s_db):
                if conn is not None:
                    conn.close()
        messagebox.showinfo(
            "合并完成",
            f"执行 {len(result['done'])} 项、跳过 {len(result['skipped'])} 项\n\n"
            f"target 备份：{result['backup_target']}\n"
            f"source 备份：{result['backup_source']}", parent=self)
        self.status.config(text="合并完成")


def run_gui(default_target: str | None = None) -> int:
    """启动合并界面。

    :param default_target: 默认 target 库路径（可空）。
    :type default_target: str 或 None
    :return: 退出码。
    :rtype: int
    """
    app = MergeApp(default_target)
    app.mainloop()
    return 0
