# -*- coding: utf-8 -*-
# 职责：项目详情窗（ProjectReader）——当前状态 + 跟进时间线 + 任意两版快照的
#   逐字段红色高亮对比。
# 对外入口：ProjectReader、DiffWindow、ConfirmDialog。
# 依赖：db（只读查询）、config.CFG（列与标签）。
# 约束：只读，绝不写库；时间线只显示改动摘要，全文在对比窗里。

import tkinter as tk
from functools import partial
from tkinter import ttk, messagebox

import sqlite3

from pm_workbench.core.db import Database, SNAPSHOT_FIELDS
from pm_workbench.core.config import CFG
from pm_workbench.ui.editor import SnapshotEditor, LABELS, _canvas_wheel
from pm_workbench.ui import theme, widgets
from typing import Callable

DIFF_IGNORE = {"id", "project_id", "snapshot_at", "changed_by",
               "change_summary"}  # 跟进记录纳入统一对比


# 项目详情窗：上"当前状态"、中"跟进时间线"、下"两版对比"。
# 构造：ProjectReader(master, db, project_id, on_changed=None)——db 是
# Database 实例，on_changed 在窗内改过数据后回调主窗口刷新。
# 成员分组：时间线渲染、对比窗打开（DiffWindow）、删除确认（ConfirmDialog）。
# 用法：main.py 双击项目行时打开；只读，改数据走按钮回调出去的编辑器。
class ProjectReader(tk.Toplevel):
    def __init__(self, master: tk.Tk | tk.Toplevel, db: Database,
                 project_id: str,
                 on_changed: "Callable[[], None] | None" = None) -> None:
        super().__init__(master)
        self.db = db
        self.project_id = project_id
        self.on_changed = on_changed
        p = db.get_project(project_id)
        self.title(f"项目详情 - {p['title']}")
        self.transient(master)
        self._build()
        self._load()
        self.grab_set()

    def _build(self) -> None:
        P = theme.PALETTE
        self.configure(bg=P["BG"])
        w, h = theme.clamp_size(self, theme.px(self, 1300),
                                theme.px(self, 760), margin_y=120)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}"
                      f"+{max(0, (sh - h) // 2)}")
        root = tk.Frame(self, padx=theme.px(self, 10),
                        pady=theme.px(self, 10), bg=P["BG"])
        root.pack(fill="both", expand=True)
        # 查看历史版本时的横幅（默认隐藏）：停靠在整个内容区最上方、
        # 独占一行。不放左侧面板里——pack_forget 后再 pack 会排到
        # 滚动画布之后，被 expand 画布挤得占位半页（v2.7.3 修复）。
        # 每次显示都用 before= 钉回最顶，与左右分栏互不挤压。
        self.banner = tk.Frame(root, bg=P["WARN_BG"],
                               highlightthickness=1,
                               highlightbackground=P["WARN_FG"], bd=0)
        self.banner_lbl = tk.Label(self.banner, bg=P["WARN_BG"],
                                   fg=P["WARN_FG"])
        self.banner_lbl.pack(side="left", padx=theme.px(self, 8),
                             pady=theme.px(self, 4))
        widgets.button(self.banner, "回到最新", self._show_latest).pack(
            side="right", padx=theme.px(self, 6), pady=theme.px(self, 3))
        self.viewing_hist = False
        # 左：当前状态（可滚动：文本再多也能滚到底部按钮）
        left_wrap = widgets.card(root)
        self.left_wrap = left_wrap
        left_wrap.pack(side="left", fill="both", expand=True)
        widgets.label(left_wrap, "当前状态", kind="subtitle").pack(
            anchor="w", padx=theme.px(self, 10),
            pady=(theme.px(self, 8), theme.px(self, 2)))
        # 操作按钮固定在面板底部（不随当前状态内容滚动）
        btn_bar = tk.Frame(left_wrap, bg=P["SURFACE"])
        btn_bar.pack(side="bottom", fill="x", padx=theme.px(self, 8),
                     pady=(theme.px(self, 4), theme.px(self, 8)))
        widgets.button(btn_bar, "编辑/添加跟进", self._edit,
                       kind="primary").pack(side="left",
                                            padx=theme.px(self, 4))
        widgets.button(btn_bar, "删除项目", self._delete,
                       kind="danger").pack(side="left", padx=theme.px(self, 4))
        canvas = tk.Canvas(left_wrap, highlightthickness=0,
                           bg=P["SURFACE"])
        vsb = tk.Scrollbar(left_wrap, orient="vertical",
                           command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        left = tk.Frame(canvas, bg=P["SURFACE"])
        win = canvas.create_window((0, 0), window=left, anchor="nw")
        left.bind("<Configure>", lambda e: canvas.configure(
            scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: self._reflow(canvas, win, e))
        # 同上：绑在这个 Toplevel 上，别用 bind_all——窗口销毁后全局绑定
        # 还指着已销毁的 canvas，主界面滚一下就报一次 TclError。
        self.bind("<MouseWheel>", partial(_canvas_wheel, canvas=canvas))
        left.columnconfigure(1, weight=1)     # 值列吃掉全部富余宽度
        # 可滚动区：只有字段标签；按钮固定在面板底部，任何文本长度都可达
        self.cur_labels = {}     # 普通字段 -> Label
        self.cur_texts = {}      # 限高字段(max_lines) -> Text+滚动条
        row_pad = theme.px(self, 3)
        for i, f in enumerate(SNAPSHOT_FIELDS):
            widgets.label(left, LABELS[f], kind="muted", anchor="nw").grid(
                row=i, column=0, sticky="nw", padx=theme.px(self, 8),
                pady=row_pad)
            if f in CFG.max_lines:
                # 限高显示：固定行数 + 竖向滚动条。
                # width=4 是最小值，靠 column 权重拉伸到可视宽度——
                # 不设 width 时 Text 默认索要 80 字符宽，超出画布被裁，
                # 滚动条也会被顶出可视区（右截断/看不到条的真凶）
                box = tk.Frame(left, bg=P["FIELD_BG"],
                               highlightthickness=1,
                               highlightbackground=P["BORDER"], bd=0)
                box.columnconfigure(0, weight=1)
                txt = tk.Text(box, height=CFG.max_lines[f], width=4,
                              wrap="word", state="disabled", relief="flat",
                              bd=0, highlightthickness=0, bg=P["FIELD_BG"],
                              fg=P["TEXT"], padx=theme.px(self, 6),
                              pady=theme.px(self, 4),
                              font=theme.font_spec(self))
                sb = tk.Scrollbar(box, orient="vertical", command=txt.yview)
                txt.configure(yscrollcommand=sb.set)
                txt.grid(row=0, column=0, sticky="nsew")
                sb.grid(row=0, column=1, sticky="ns")
                box.grid(row=i, column=1, sticky="we",
                         padx=theme.px(self, 8), pady=row_pad)
                self.cur_texts[f] = txt
            else:
                lbl = widgets.label(left, "", wraplength=theme.px(self, 360),
                                    justify="left")
                lbl.grid(row=i, column=1, sticky="w",
                         padx=theme.px(self, 8), pady=row_pad)
                self.cur_labels[f] = lbl
        # 右：快照时间线（固定自然宽度，富余宽度让给当前状态）
        right = widgets.card(root)
        right.pack(side="left", fill="y", padx=(theme.px(self, 10), 0))
        widgets.label(right, "跟进历史（选择两条可对比）",
                      kind="subtitle").pack(anchor="w",
                                            padx=theme.px(self, 10),
                                            pady=(theme.px(self, 8), 2))
        self.listbox = tk.Listbox(right, width=44, selectmode="extended",
                                  exportselection=False,
                                  bg=P["FIELD_BG"], fg=P["TEXT"],
                                  relief="flat", bd=0, highlightthickness=1,
                                  highlightbackground=P["BORDER"],
                                  selectbackground=P["SELECTION"],
                                  selectforeground=P["SELECTION_FG"],
                                  font=theme.font_spec(self))
        self.listbox.pack(fill="both", expand=True, padx=theme.px(self, 8))
        btns = tk.Frame(right, bg=P["SURFACE"])
        btns.pack(pady=theme.px(self, 6))
        widgets.button(btns, "查看选中版本",
                       self._view_selected).pack(side="left",
                                                 padx=theme.px(self, 4))
        widgets.button(btns, "对比选中两条",
                       self._diff).pack(side="left", padx=theme.px(self, 4))
        # 最新跟进记录（不逐条展示历史笔记）
        widgets.label(right, "最新跟进记录", kind="muted",
                      anchor="w").pack(fill="x", padx=theme.px(self, 10))
        self.note_lbl = tk.Label(right, text="", justify="left",
                                 anchor="nw", wraplength=theme.px(self, 380),
                                 bg=P["SURFACE_ALT"], fg=P["TEXT"],
                                 relief="flat", bd=0, padx=theme.px(self, 8),
                                 pady=theme.px(self, 6))
        self.note_lbl.pack(fill="x", pady=(theme.px(self, 2), 0),
                           padx=theme.px(self, 8))
        self.snap_rows: list = []

    def _reflow(self, canvas: tk.Canvas, win: int,
                e: tk.Event) -> None:
        canvas.itemconfigure(win, width=e.width)
        wrap = max(120, e.width - 150)
        for lbl in self.cur_labels.values():
            lbl.config(wraplength=wrap)

    def _load(self) -> None:
        self._show_snapshot(self.db.get_current(self.project_id))
        self.viewing_hist = False
        self.banner.pack_forget()

    def _show_latest(self) -> None:
        self._load()
        self.listbox.selection_clear(0, "end")

    def _view_selected(self) -> None:
        sel = self.listbox.curselection()
        if len(sel) != 1:
            messagebox.showinfo("提示", "请先在历史列表里选中一条记录",
                                parent=self)
            return
        snap = self.snap_rows[sel[0]]
        latest = self.snap_rows[-1]
        if snap["id"] == latest["id"]:
            self._show_latest()
            return
        self._show_snapshot(snap)
        self.viewing_hist = True
        idx = sel[0] + 1
        self.banner_lbl.config(
            text=f"⏳ 正在查看历史版本（{idx}/{len(self.snap_rows)}）"
                 f"  {snap['snapshot_at']}  —  编辑按钮基于最新状态")
        # before= 钉在内容区最上方（与 left_wrap 同父，排它前面）
        self.banner.pack(fill="x", pady=(0, 6), before=self.left_wrap)

    def _show_snapshot(self, cur: "sqlite3.Row | dict | None") -> None:
        for f, lbl in self.cur_labels.items():
            lbl.config(text="" if cur is None or cur[f] is None
                       else str(cur[f]))
        for f, txt in self.cur_texts.items():
            txt.configure(state="normal")
            txt.delete("1.0", "end")
            if cur is not None and cur[f] is not None:
                txt.insert("1.0", str(cur[f]))
            txt.configure(state="disabled")
        self.listbox.delete(0, "end")
        self.snap_rows = self.db.get_snapshots(self.project_id)
        # 合并快照（两个父）在时间线上单独标出来，否则用户会以为是自己记的
        merged = self.db.merge_snapshot_ids(self.project_id)
        for s in self.snap_rows:
            mark = "【合并】" if s["id"] in merged else ""
            self.listbox.insert(
                "end", f"{mark}{s['snapshot_at']}  {s['change_summary']}")
        # 只展示最新一次跟进记录；超长截断防止把窗口撑爆，
        # 完整内容在"编辑/添加跟进"和两版对比里可见
        latest_note = self.snap_rows[-1]["followup_note"] \
            if self.snap_rows else None
        if latest_note and len(latest_note) > 400:
            latest_note = latest_note[:400] + " …（截断，点编辑看全文）"
        self.note_lbl.config(text=latest_note or "（无）")

    def _edit(self) -> None:
        SnapshotEditor(self, self.db, self.project_id,
                       on_saved=lambda pid: self._reload())

    def _delete(self) -> None:
        p = self.db.get_project(self.project_id)
        if CFG.recycle_bin_enabled:
            # 回收站开启（v3.1.0）：删除 = 移入回收站，可恢复；
            # 彻底删除只在 db_recycled 里，带红色二次确认
            ok = ConfirmDialog(self, "删除项目",
                               f"确定要删除项目「{p['title']}」吗？\n\n"
                               f"项目及其全部跟进历史将移入回收站，"
                               f"可在 db_recycled/（命令行 python -m pm_workbench.tools.db_recycled 或 GUI）中"
                               f"恢复或彻底删除。").result
        else:
            ok = ConfirmDialog(self, "删除项目",
                               f"确定要删除项目「{p['title']}」吗？\n\n"
                               f"该项目的全部跟进历史和快照将一并删除，"
                               f"此操作不可恢复。").result
        if not ok:
            return
        self.db.delete_project(self.project_id)
        if self.on_changed:
            self.on_changed()
        self.destroy()

    def _reload(self) -> None:
        self._load()
        if self.on_changed:
            self.on_changed()

    def _diff(self) -> None:
        sel = self.listbox.curselection()
        if len(sel) != 2:
            messagebox.showinfo("提示", "请选中两条记录", parent=self)
            return
        a, b = self.snap_rows[sel[0]], self.snap_rows[sel[1]]
        DiffWindow(self, a, b)


# 屏幕居中的确认弹窗。result 为 True/False。
class ConfirmDialog(tk.Toplevel):
    def __init__(self, master: tk.Tk | tk.Toplevel, title: str,
                 message: str) -> None:
        super().__init__(master)
        self.title(title)
        self.result = False
        self.transient(master)
        P = theme.PALETTE
        self.configure(bg=P["BG"])
        frm = tk.Frame(self, padx=theme.px(self, 20),
                       pady=theme.px(self, 18), bg=P["BG"])
        frm.pack(fill="both", expand=True)
        widgets.label(frm, message, justify="left").pack(anchor="w")
        btns = tk.Frame(frm, bg=P["BG"])
        btns.pack(fill="x", pady=(theme.px(self, 16), 0))
        widgets.button(btns, "确定", self._yes, kind="danger",
                       width=8).pack(side="right", padx=theme.px(self, 4))
        widgets.button(btns, "取消", self._no, width=8).pack(side="right")
        self.bind("<Escape>", lambda e: self._no())
        self.grab_set()
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        x = (self.winfo_screenwidth() - w) // 2
        y = (self.winfo_screenheight() - h) // 2
        self.geometry(f"+{x}+{y}")
        self.lift()
        self.wait_window()          # 模态等待，返回时 result 已定

    def _yes(self) -> None:
        self.result = True
        self.destroy()

    def _no(self) -> None:
        self.result = False
        self.destroy()


def _one_line(s: object) -> str:
    return "" if s is None else str(s).replace("\n", " ↵ ")


# 两版快照逐字段对比（含跟进记录），不同标红，长行可横滚。
class DiffWindow(tk.Toplevel):
    def __init__(self, master: tk.Tk | tk.Toplevel, snap_a: dict,
                 snap_b: dict) -> None:
        super().__init__(master)
        self.title(f"对比  #{snap_a['id']} ↔ #{snap_b['id']}")
        P = theme.PALETTE
        self.configure(bg=P["BG"])
        cols = ("field", "a", "b")
        area = widgets.card(self)
        area.pack(fill="both", expand=True, padx=theme.px(self, 10),
                  pady=theme.px(self, 10))
        tree = ttk.Treeview(area, columns=cols, show="headings", height=18)
        widgets.configure_tree(tree)
        tree.heading("field", text="字段")
        tree.heading("a", text=f"A {snap_a['snapshot_at']}")
        tree.heading("b", text=f"B {snap_b['snapshot_at']}")
        tree.column("field", width=theme.px(self, 110), stretch=False)
        tree.column("a", width=theme.px(self, 300))
        tree.column("b", width=theme.px(self, 300))
        ysb = ttk.Scrollbar(area, orient="vertical", command=tree.yview)
        xsb = ttk.Scrollbar(self, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=ysb.set, xscrollcommand=xsb.set)
        tree.pack(side="left", fill="both", expand=True)
        ysb.pack(side="left", fill="y")
        xsb.pack(fill="x", padx=theme.px(self, 10))
        tree.tag_configure("diff", foreground=P["DANGER"])
        for f in SNAPSHOT_FIELDS:
            if f in DIFF_IGNORE:
                continue
            va = _one_line(snap_a[f])
            vb = _one_line(snap_b[f])
            tag = ("diff",) if va != vb else ()
            tree.insert("", "end", values=(LABELS[f], va, vb), tags=tag)
