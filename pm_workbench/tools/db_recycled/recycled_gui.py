# -*- coding: utf-8 -*-
# 职责：回收站（子模块）GUI——浏览 / 恢复 / 红色永久删除。
# 对外入口：run_gui(db, db_path)。
# 依赖：pm_workbench.core.db、recycled_core、ui.theme / ui.widgets。
# 约束：永久删除必须有二次确认；本模块只做界面，核心逻辑在 recycled_core.py。
# 运行：python -m pm_workbench.tools.db_recycled gui <xxx.db>

import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import tkinter as tk
from tkinter import ttk, messagebox

import pm_workbench.core.db as _db
from pm_workbench.core.db import Database
import pm_workbench.tools.db_recycled.recycled_core as core
from pm_workbench.ui import theme, widgets


def run_gui(db: Database, db_path: str = "") -> int:
    theme.bootstrap()
    root = tk.Tk()
    P = theme.PALETTE
    theme.apply(root, "db_recycled", skin=True)
    root.title(f"回收站 - {db_path}")
    theme.apply_window(root, "db_recycled", 960, 600, 800, 500)
    pad = theme.px(root, 12)

    card = widgets.card(root)
    card.pack(fill="both", expand=True, padx=pad, pady=(pad, theme.px(root, 8)))
    cols = ("id", "title", "at", "cnt")
    tree = ttk.Treeview(card, columns=cols, show="headings",
                        selectmode="browse")
    widgets.configure_tree(tree)
    tree.heading("id", text="ID")
    tree.heading("title", text="项目名")
    tree.heading("at", text="回收时间")
    tree.heading("cnt", text="快照数")
    tree.column("id", width=theme.px(root, 80), anchor="e")
    tree.column("title", width=theme.px(root, 300))
    tree.column("at", width=theme.px(root, 190))
    tree.column("cnt", width=theme.px(root, 80), anchor="e")
    sb = ttk.Scrollbar(card, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y")
    tree.pack(side="left", fill="both", expand=True)

    btns = tk.Frame(root, bg=P["BG"])
    btns.pack(fill="x", padx=pad, pady=(0, pad))

    def refresh() -> None:
        tree.delete(*tree.get_children())
        for i, (pid, title, at, cnt) in enumerate(core.list_recycled(db)):
            tags = ("stripe",) if i % 2 else ()
            tree.insert("", "end", iid=str(pid), tags=tags,
                        values=(pid, title, at, cnt))

    def selected_id() -> str | None:
        sel = tree.selection()
        return sel[0] if sel else None

    def do_view() -> None:
        pid = selected_id()
        if pid is None:
            return
        snaps = core.snapshots_of(db, pid)
        win = tk.Toplevel(root)
        win.title(f"回收项目历史 - {pid}")
        win.configure(bg=P["BG"])
        win.geometry(f"{theme.px(win, 720)}x{theme.px(win, 460)}")
        wpad = theme.px(win, 12)
        wrap = tk.Frame(win, bg=P["BG"], padx=wpad, pady=wpad)
        wrap.pack(fill="both", expand=True)
        left = widgets.card(wrap)
        left.pack(side="left", fill="y")
        lb = tk.Listbox(left, width=30, bg=P["SURFACE"], fg=P["TEXT"],
                        relief="flat", bd=0, highlightthickness=0,
                        selectbackground=P["SELECTION"],
                        selectforeground=P["SELECTION_FG"],
                        font=theme.font_spec(win))
        lb.pack(side="left", fill="y", padx=theme.px(win, 6),
                pady=theme.px(win, 6))
        right = widgets.card(wrap)
        right.pack(side="left", fill="both", expand=True,
                   padx=(theme.px(win, 8), 0))
        txt = tk.Text(right, wrap="word", bg=P["SURFACE"], fg=P["TEXT"],
                      relief="flat", bd=0, highlightthickness=0,
                      padx=theme.px(win, 8), pady=theme.px(win, 6),
                      font=theme.font_spec(win))
        txt.pack(side="left", fill="both", expand=True)

        def show(_e: tk.Event | None = None) -> None:
            s = snaps[lb.curselection()[0]]
            txt.delete("1.0", "end")
            txt.insert("end", f"时间: {s['snapshot_at']}\n"
                              f"记录人: {s['changed_by'] or '-'}\n"
                              f"说明: {s['change_summary'] or '-'}\n\n")
            for f in _db.SNAPSHOT_FIELDS:
                v = s[f]
                if v not in (None, ""):
                    txt.insert("end", f"{f}: {v}\n")
        for s in snaps:
            lb.insert("end", f"{s['snapshot_at']}  {s['change_summary'] or ''}")
        lb.bind("<<ListboxSelect>>", show)
        if snaps:
            lb.selection_set(0)
            show()

    def do_restore() -> None:
        pid = selected_id()
        if pid is None:
            return
        nid, changed = core.restore_project(db, pid)
        messagebox.showinfo(
            "已恢复", f"项目已恢复（id={nid}）"
                      + ("\n原 id 被占用，已分配新 id。" if changed else ""),
            parent=root)
        refresh()

    def do_purge() -> None:
        pid = selected_id()
        if pid is None:
            return
        title = tree.item(str(pid), "values")[1]
        ok = messagebox.askyesno(
            "永久删除", f"确定要永久删除「{title}」吗？\n\n"
                       f"该项目及其全部快照历史将被物理销毁，"
                       f"此操作不可恢复。", icon="warning", parent=root)
        if not ok:
            return
        core.purge_project(db, pid)
        refresh()

    def do_empty() -> None:
        n = len(core.list_recycled(db))
        if n == 0:
            return
        ok = messagebox.askyesno(
            "清空回收站", f"确定要永久删除回收站里的全部 {n} 个项目吗？\n\n"
                         f"物理销毁，不可恢复。", icon="warning", parent=root)
        if not ok:
            return
        core.empty_recycle(db)
        refresh()

    widgets.button(btns, "查看历史", do_view).pack(side="left", padx=4)
    widgets.button(btns, "恢复", do_restore, kind="primary").pack(
        side="left", padx=4)
    # 永久删除 = 红色按钮 + 二次确认弹窗（危险操作的标准形态）
    widgets.button(btns, "永久删除", do_purge, kind="danger").pack(
        side="left", padx=4)
    widgets.button(btns, "清空回收站", do_empty, kind="danger").pack(
        side="left", padx=4)
    widgets.button(btns, "刷新", refresh, kind="ghost").pack(
        side="right", padx=4)

    refresh()
    root.mainloop()
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: python db_recycled/recycled_gui.py <xxx.db>")
        sys.exit(1)
    import pm_workbench.core.db_migrate as db_migrate
    try:
        _db_obj = Database(sys.argv[1])
    except db_migrate.NeedMigration as e:
        messagebox.showerror("这个库需要先升级", db_migrate.hint(e))
        sys.exit(1)
    try:
        sys.exit(run_gui(_db_obj, sys.argv[1]))
    finally:
        _db_obj.close()
