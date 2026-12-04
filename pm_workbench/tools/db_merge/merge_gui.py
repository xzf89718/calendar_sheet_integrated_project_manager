# -*- coding: utf-8 -*-
# 职责：跨库合并的图形界面（v5.12.0 三方合并）——选 target/source -> 生成计划 ->
#   逐条裁决（删除冲突同意/跳过，字段冲突取 target/取 source/手填）-> 执行。
# 对外入口：run_gui()。
# 依赖：db（Database）、db_merge.merge_core、gui_fonts。
# 约束：红字规则必须始终可见；未勾"我已理解"不许执行；冲突没裁决完不许执行；
#   执行前有二次确认。

import os
from tkinter import filedialog, messagebox, simpledialog, ttk
import tkinter as tk
from typing import Any

import pm_workbench.core.db as _db
import pm_workbench.core.db_migrate as db_migrate
import pm_workbench.ui.gui_fonts as gui_fonts
from pm_workbench.tools.db_merge import merge_core as core


class MergeApp(tk.Tk):
    # 合并窗口：左选库、中计划表、底部规则与执行按钮
    def __init__(self, default_target: str | None = None) -> None:
        super().__init__()
        gui_fonts.apply(self, "db_merge")
        self.title("跨库合并（三方合并）")
        gui_fonts.apply_window(self, "db_merge", 1240, 760)
        self.plan: dict | None = None
        self.plan_path: str | None = None
        self.target_var = tk.StringVar(value=default_target or "")
        self.source_var = tk.StringVar()
        self.ack_var = tk.BooleanVar(value=False)
        self._build()

    def _build(self) -> None:
        top = tk.Frame(self, padx=8, pady=6)
        top.pack(fill="x")
        tk.Label(top, text="target（主库）：").pack(side="left")
        tk.Entry(top, textvariable=self.target_var, width=52).pack(
            side="left", fill="x", expand=True)
        tk.Button(top, text="选择…", command=self._pick_target).pack(
            side="left", padx=4)
        row2 = tk.Frame(self, padx=8)
        row2.pack(fill="x", pady=(0, 6))
        tk.Label(row2, text="source（被合并进来）：").pack(side="left")
        tk.Entry(row2, textvariable=self.source_var, width=52).pack(
            side="left", fill="x", expand=True)
        tk.Button(row2, text="选择…", command=self._pick_source).pack(
            side="left", padx=4)

        bar = tk.Frame(self, padx=8)
        bar.pack(fill="x")
        tk.Button(bar, text="生成合并计划", bg="#1565c0", fg="white",
                  command=self._make_plan).pack(side="left")
        tk.Button(bar, text="同意选中", command=self._approve_selected).pack(
            side="left", padx=(10, 2))
        tk.Button(bar, text="跳过选中", command=self._skip_selected).pack(
            side="left")
        tk.Button(bar, text="取 target", command=self._take_target).pack(
            side="left", padx=(10, 2))
        tk.Button(bar, text="取 source", command=self._take_source).pack(
            side="left")
        tk.Button(bar, text="手填…", command=self._set_value).pack(
            side="left", padx=(2, 10))
        tk.Button(bar, text="同意全部删除冲突",
                  command=self._approve_all_other).pack(side="left")

        # 先把底部两块钉到窗口下方，再让表格区 expand 吃掉剩余空间。
        # 反过来的话（先 pack 表格 expand=True）红字规则和"执行合并"会被挤出
        # 可见区——v5.12.0 实测就是这个现象：用户看不到合并按钮。
        warn = tk.Label(
            self, justify="left", anchor="w", fg="#b71c1c", bg="#fdecea",
            padx=8, pady=6, wraplength=1180,
            text=("合并规则：先按快照的父子关系判断——一边落后就快进；两边都改过就生成"
                  "合并快照（两个父：target 原 HEAD + source 原 HEAD），"
                  "随后两个库同步成一致。\n"
                  "历史不会丢：source 独有的进展作为合并快照的第二父保留下来。"
                  "删除一律算冲突，必须逐条裁决；"
                  "执行前自动备份两个库（.backup_日期_时间.db）。"))
        warn.pack(side="bottom", fill="x", padx=8, pady=(0, 6))

        bottom = tk.Frame(self, padx=8, pady=8)
        bottom.pack(side="bottom", fill="x")
        tk.Checkbutton(
            bottom, variable=self.ack_var,
            text="我已理解：执行会生成合并快照，并把两个库同步成一致"
        ).pack(side="left")
        self.apply_btn = tk.Button(
            bottom, text="执行合并", bg="#b71c1c", fg="white",
            command=self._apply)
        self.apply_btn.pack(side="right")
        self.status = tk.Label(bottom, text="尚未生成计划", anchor="w")
        self.status.pack(side="left", padx=12)

        mid = tk.Frame(self, padx=8, pady=6)
        mid.pack(fill="both", expand=True)
        cols = ("id", "type", "project", "detail", "state")
        self.tree = ttk.Treeview(mid, columns=cols, show="headings",
                                 selectmode="extended", height=16)
        for c, h, w in (("id", "动作", 60), ("type", "类型", 170),
                        ("project", "项目", 200), ("detail", "说明", 520),
                        ("state", "裁决", 150)):
            self.tree.heading(c, text=h)
            self.tree.column(c, width=w, anchor="w")
        ysb = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=ysb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        ysb.pack(side="right", fill="y")
        self.tree.tag_configure("conflict", foreground="#b71c1c")
        self.tree.tag_configure("auto", foreground="#555555")

    def _pick_target(self) -> None:
        path = filedialog.askopenfilename(
            title="选择 target 库（主库）",
            filetypes=[("SQLite 库", "*.db"), ("全部", "*.*")])
        if path:
            self.target_var.set(path)

    def _pick_source(self) -> None:
        path = filedialog.askopenfilename(
            title="选择 source 库（被合并进来）",
            filetypes=[("SQLite 库", "*.db"), ("全部", "*.*")])
        if path:
            self.source_var.set(path)

    # 生成计划用只读打开（库文件一个字节都不动）；执行合并才读写
    def _open(self, path: str, readonly: bool = False) -> Any:
        if not os.path.exists(path):
            raise core.MergeError(f"库文件不存在：{path}")
        return _db.Database(path, readonly=readonly)

    def _make_plan(self) -> None:
        t_path = self.target_var.get().strip()
        s_path = self.source_var.get().strip()
        if not t_path or not s_path:
            messagebox.showwarning("缺少库文件", "请先选择 target 与 source 库")
            return
        if os.path.abspath(t_path) == os.path.abspath(s_path):
            messagebox.showwarning("同一个文件", "target 与 source 不能是同一个库")
            return
        try:
            # 先按当前 fields.json 校对两边的列（必须在开库之前：开库会补列）
            problems = core.check_pair(t_path, s_path)
            if problems:
                messagebox.showerror(
                    "两个库的结构对不上", "不能合并：\n  - "
                    + "\n  - ".join(problems), parent=self)
                return
            t_db = self._open(t_path, readonly=True)
            s_db = self._open(s_path, readonly=True)
            try:
                self.plan = core.build_plan_3way(
                    t_db, s_db, target_path=t_path, source_path=s_path)
            finally:
                t_db.close()
                s_db.close()
        except db_migrate.NeedMigration as e:
            messagebox.showerror("这个库需要先升级", db_migrate.hint(e),
                                 parent=self)
            return
        except (core.MergeError, db_migrate.MigrationError) as e:
            messagebox.showerror("生成计划失败", str(e), parent=self)
            return
        self.plan_path, md_path = core.write_plan(
            self.plan, core.plan_path_for(t_path))
        self.ack_var.set(False)
        self._fill_tree()
        left = core.unresolved_actions(self.plan)
        self.status.config(
            text=f"计划已生成：{os.path.basename(self.plan_path)}"
                 f"（说明：{os.path.basename(md_path)}）；"
                 f"待裁决 {len(left)} 条")

    def _fill_tree(self) -> None:
        self.tree.delete(*self.tree.get_children())
        if not self.plan:
            return
        for a in self.plan["actions"]:
            self.tree.insert(
                "", "end", iid=a["id"],
                values=(a["id"], core.ACTION_LABELS.get(a["type"], a["type"]),
                        a["project"]["title"],
                        core._describe_v2(a), self._state_text(a)),
                tags=("auto" if a["auto"] else "conflict",))

    @staticmethod
    def _state_text(a: dict) -> str:
        if a["auto"]:
            return "自动执行"
        if a["type"] == "field_conflict":
            res = a.get("resolution")
            if res is None:
                return "未裁决"
            if res == "target":
                return "取 target"
            if res == "source":
                return "取 source"
            return f"手填 {res}"
        if a.get("approve") is None:
            return "未裁决"
        return "同意" if a["approve"] else "跳过"

    def _save(self) -> None:
        if self.plan and self.plan_path:
            core.save_plan(self.plan, self.plan_path)
        self._fill_tree()
        left = core.unresolved_actions(self.plan or {"actions": []})
        self.status.config(text=f"待裁决 {len(left)} 条")

    def _selected(self) -> list:
        return list(self.tree.selection())

    def _set_approve(self, ids: Any, value: bool) -> None:
        if not self.plan:
            return
        by_id = {a["id"]: a for a in self.plan["actions"]}
        for aid in ids:
            a = by_id.get(aid)
            if a is None or a["auto"] or a["type"] == "field_conflict":
                continue
            a["approve"] = value
        self._save()

    def _approve_selected(self) -> None:
        self._set_approve(self._selected(), True)

    def _skip_selected(self) -> None:
        self._set_approve(self._selected(), False)

    def _approve_all_other(self) -> None:
        if not self.plan:
            return
        try:
            core.approve_plan_3way(self.plan, all_ok=True)
        except core.MergeError as e:
            messagebox.showerror("裁决失败", str(e), parent=self)
            return
        self._save()

    def _resolve_fields(self, ids: list, resolution: Any) -> None:
        if not self.plan:
            return
        by_id = {a["id"]: a for a in self.plan["actions"]}
        picked = [i for i in ids
                  if i in by_id and by_id[i]["type"] == "field_conflict"]
        if not picked:
            messagebox.showinfo(
                "没有字段冲突",
                "请选中「字段冲突」类型的行（表格里类型列写着 field_conflict）")
            return
        for aid in picked:
            by_id[aid]["resolution"] = resolution
        self._save()

    def _take_target(self) -> None:
        self._resolve_fields(self._selected(), "target")

    def _take_source(self) -> None:
        self._resolve_fields(self._selected(), "source")

    def _set_value(self) -> None:
        if not self.plan:
            return
        ids = self._selected()
        by_id = {a["id"]: a for a in self.plan["actions"]}
        picked = [i for i in ids
                  if i in by_id and by_id[i]["type"] == "field_conflict"]
        if len(picked) != 1:
            messagebox.showinfo("请只选一行",
                                "手填值一次只能处理一个字段冲突")
            return
        field = by_id[picked[0]]["detail"]["field"]
        raw = simpledialog.askstring(
            "手工填值", f"字段 {field} 的新值：", parent=self)
        if raw is None:
            return
        value = raw.strip()
        if value == "":
            messagebox.showwarning("值不能为空", "手填值不能为空", parent=self)
            return
        try:
            core.approve_plan_3way(self.plan, sets=[f"{picked[0]}={value}"])
        except core.MergeError as e:
            messagebox.showerror("取值不合法", str(e), parent=self)
            return
        self._save()

    def _apply(self) -> None:
        if not self.plan or not self.plan_path:
            messagebox.showwarning("没有计划", "请先生成合并计划")
            return
        if not self.ack_var.get():
            messagebox.showwarning(
                "请先确认",
                "请勾选「我已理解：执行会生成合并快照，并把两个库同步成一致」")
            return
        left = core.unresolved_actions(self.plan)
        if left:
            messagebox.showwarning(
                "还有冲突未裁决", f"这些动作还没裁决：{'、'.join(left)}")
            return
        if not messagebox.askyesno(
                "确认执行",
                f"将按计划合并，并把 source 同步成 target：\n"
                f"{self.plan['source']['path']}\n\n并先备份两个库。继续？"):
            return
        t_db = s_db = None
        try:
            t_db = self._open(self.plan["target"]["path"])
            s_db = self._open(self.plan["source"]["path"])
            result = core.apply_plan_3way(self.plan, t_db, s_db)
        except db_migrate.NeedMigration as e:
            messagebox.showerror("这个库需要先升级", db_migrate.hint(e),
                                 parent=self)
            return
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
    app = MergeApp(default_target)
    app.mainloop()
    return 0
