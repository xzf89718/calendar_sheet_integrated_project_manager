# -*- coding: utf-8 -*-
# 职责：新建项目 / 添加跟进的表单（SnapshotEditor），按 fields.json 的字段定义
#   渲染输入控件并收集值。
# 对外入口：SnapshotEditor。
# 依赖：config.CFG（字段定义与默认值）、db 的校验函数（写库前统一校验）。
# 约束：只负责收集与校验提示，写库动作由调用方执行；滚轮绑定有历史 BUG
#   （_text_wheel / _no_wheel / _combo_no_wheel 三件套），改前先看注释。

import re
import tkinter as tk
from functools import partial
from datetime import date as _date
from tkinter import ttk, messagebox

from pm_workbench.core.db import Database, SNAPSHOT_FIELDS, normalize_date as _norm_date
from pm_workbench.core.db import (validate_field_input, validate_snapshot_fields,
                check_date_bounds)
from pm_workbench.core.config import CFG
from pm_workbench.ui import theme, widgets
from typing import Any, Callable

# 全部由 fields.json 配置驱动
LABELS = CFG.labels
TEXT_FIELDS = CFG.multiline
COMBO_FIELDS = dict(CFG.choice_fields)
COMBO_FIELDS[CFG.status_field] = CFG.status_options
DATE_FIELDS = tuple(CFG.date_fields)
INT_FIELDS = set(CFG.int_fields)
FLOAT_FIELDS = set(CFG.float_fields)


# 三个校验函数（validate_field_input / validate_snapshot_fields /
# check_date_bounds）v3.3.0 起下沉到 db.py：CLI（workbench_ui）
# 与 GUI 共用同一份实现，此处仅从 db 导入（见文件头）。


def _text_wheel(e: tk.Event, txt: tk.Text) -> str:
    txt.yview_scroll(int(-e.delta / 120), "units")
    return "break"


# 外层表单画布的滚轮：绑在 Toplevel 上，子控件事件冒泡上来时用它滚表单。
# 用 partial 而不是 lambda，mypy 推不出带默认参数 lambda 的类型。
def _canvas_wheel(e: tk.Event, canvas: tk.Canvas) -> None:
    canvas.yview_scroll(int(-e.delta / 120), "units")


def _no_wheel(e: tk.Event) -> str:
    return "break"


def _combo_no_wheel(w: tk.Widget) -> None:
    w.bind("<MouseWheel>", _no_wheel)
    # 弹出窗（ttk 内部 .!popdown 之类）首次点开才创建，届时补绑
    def _guard_popdown(_e: tk.Event | None = None) -> None:
        # post 发生在我们这条绑定之后，推迟到 idle 再取弹出窗
        def _bind() -> None:
            try:
                pop = w.tk.call("ttk::combobox::PopdownWindow", w)
                # 弹出窗是 Tcl 侧建的，Python 侧没注册，走纯 Tcl 绑定
                w.tk.call("bind", pop + ".f.l", "<MouseWheel>", "break")
            except tk.TclError:
                pass
        w.after_idle(_bind)
    w.bind("<ButtonPress-1>", _guard_popdown, add="+")
    w.bind("<Key-space>", _guard_popdown, add="+")


# project_id 为 None 表示新建项目（项目名自动生成：厂家-客户-产品）。
#
# 整个表单放在可滚动容器里，右侧滚动条，长文本框给足高度。
class SnapshotEditor(tk.Toplevel):
    def __init__(self, master: tk.Misc, db: Database,
                 project_id: str | None = None,
                 on_saved: "Callable[[str], None] | None" = None) -> None:
        super().__init__(master)
        self.db = db
        self.project_id = project_id
        self.on_saved = on_saved
        self.title("新建项目" if project_id is None else "编辑/添加跟进")
        P = theme.PALETTE
        self.configure(bg=P["BG"])
        eui = CFG.editor_ui
        # 默认尺寸不能超出屏幕（高 DPI 下逻辑屏变小）：否则底部固定按钮会被
        # 推到屏幕外，用户看不到保存/取消（v6.33.4）
        w, h = theme.clamp_size(
            self, theme.px(self, eui.get("width", 840)),
            theme.px(self, eui.get("height", 940)), margin_y=120)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}"
                      f"+{max(0, (sh - h) // 2)}")
        self.vars: dict[str, tk.StringVar] = {}
        self.texts: dict[str, tk.Text] = {}
        self._build()
        self.grab_set()

    def _build(self) -> None:
        P = theme.PALETTE
        pad = theme.px(self, 16)
        # 底部操作条固定（不随表单滚动）：先 pack 到底部，再建可滚动表单
        bar = tk.Frame(self, bg=P["BG"])
        bar.pack(side="bottom", fill="x", padx=pad,
                 pady=(theme.px(self, 6), theme.px(self, 12)))
        btns = tk.Frame(bar, bg=P["BG"])
        btns.pack()
        widgets.button(btns, "保存", self._save, kind="primary",
                       padx=theme.px(self, 22)).pack(
            side="left", padx=theme.px(self, 5))
        widgets.button(btns, "取消", self.destroy).pack(side="left")
        # 可滚动外框：Canvas + 右侧滚动条
        canvas = tk.Canvas(self, highlightthickness=0, bg=P["BG"])
        vsb = tk.Scrollbar(self, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        frm = tk.Frame(canvas, padx=pad, pady=pad, bg=P["BG"])
        win = canvas.create_window((0, 0), window=frm, anchor="nw")
        frm.bind("<Configure>", lambda e: canvas.configure(
            scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(
            win, width=e.width))
        # 滚轮滚这份表单：绑在 Toplevel 上，子控件的事件会冒泡上来。
        # 不能用 bind_all——那是全局绑定，窗口一关仍然挂在解释器上，
        # 之后在主界面滚一下就拿已销毁的 canvas 回调一次
        # （TclError: invalid command name ".!snapshoteditor.!canvas"）。
        self.bind("<MouseWheel>", partial(_canvas_wheel, canvas=canvas))

        self.frm = frm
        r = 0
        row_pad = theme.px(self, 4)
        entry_opts: dict[str, Any] = {
            "bg": P["FIELD_BG"], "fg": P["TEXT"],
            "insertbackground": P["TEXT"], "relief": "flat", "bd": 0,
            "highlightthickness": 1,
            "highlightbackground": P["BORDER"],
            "highlightcolor": P["ACCENT"],
        }
        # 预填当前值（编辑跟随时）
        cur = (self.db.get_current(self.project_id)
               if self.project_id else None)
        for f in SNAPSHOT_FIELDS:
            tk.Label(frm, text=LABELS[f], bg=P["BG"], fg=P["TEXT"],
                     font=theme.font_spec(self)).grid(
                row=r, column=0, sticky="nw", padx=(0, theme.px(self, 10)),
                pady=row_pad)
            if cur is None or cur[f] is None:
                # 新建预填优先级：字段 default > choice 建议值第一个 > 空
                if f in CFG.field_defaults:
                    val = str(CFG.field_defaults[f])
                elif f in COMBO_FIELDS:
                    val = (COMBO_FIELDS.get(f) or [""])[0]
                else:
                    val = ""
            else:
                val = str(cur[f])
            if f in TEXT_FIELDS:
                w: tk.Widget = tk.Frame(frm, bg=P["FIELD_BG"],
                                        highlightthickness=1,
                                        highlightbackground=P["BORDER"],
                                        highlightcolor=P["ACCENT"],
                                        bd=0)   # Text + 专属滚动条
                txt = tk.Text(w, width=50, height=TEXT_FIELDS[f],
                              wrap="word", bg=P["FIELD_BG"], fg=P["TEXT"],
                              insertbackground=P["TEXT"], relief="flat",
                              bd=0, highlightthickness=0,
                              padx=theme.px(self, 6),
                              pady=theme.px(self, 4),
                              font=theme.font_spec(self))
                sb = tk.Scrollbar(w, orient="vertical",
                                  command=txt.yview)
                txt.configure(yscrollcommand=sb.set)
                txt.pack(side="left", fill="both", expand=True)
                sb.pack(side="right", fill="y")
                # 滚轮只滚框内（v3.11.0）：框与专属滚动条都吞事件
                txt.bind("<MouseWheel>",
                         lambda e, t=txt: _text_wheel(e, t))  # type: ignore[misc]
                sb.bind("<MouseWheel>",
                        lambda e, t=txt: _text_wheel(e, t))  # type: ignore[misc]
                if val:
                    txt.insert("1.0", val)
                self.texts[f] = txt
                w.grid(row=r, column=1, sticky="nsew", pady=row_pad)
                r += 1
                continue
            elif f in COMBO_FIELDS:
                v = tk.StringVar(value=val)
                self.vars[f] = v
                # 里程碑/状态下拉给建议值，但允许输入任意字符串
                w = ttk.Combobox(frm, textvariable=v,
                                 values=COMBO_FIELDS[f],
                                 width=49)
                _combo_no_wheel(w)     # 滚轮禁改条目（v3.11.0）
            else:
                v = tk.StringVar(value=val)
                self.vars[f] = v
                w = tk.Entry(frm, textvariable=v, width=52, **entry_opts)
            w.grid(row=r, column=1, sticky="we", pady=row_pad)
            r += 1
        tk.Label(frm, text="改动说明(可空,自动对比生成)", bg=P["BG"],
                 fg=P["MUTED"], font=theme.font_spec(self)).grid(
            row=r, column=0, sticky="nw", padx=(0, theme.px(self, 10)),
            pady=row_pad)
        self.summary_var = tk.StringVar()
        tk.Entry(frm, textvariable=self.summary_var, width=52,
                 **entry_opts).grid(
            row=r, column=1, sticky="we", pady=row_pad)
        r += 1

    def _field(self, f: str) -> str:
        if f in self.texts:
            return self.texts[f].get("1.0", "end").strip()
        return self.vars[f].get().strip()

    def _save(self) -> None:
        # ① 字段类型校验（日期/整数/实数逐字段报错，字符串不拦）
        fields, errors = validate_snapshot_fields(
            {f: self._field(f) for f in SNAPSHOT_FIELDS})
        if errors:
            more = "\n……" if len(errors) > 8 else ""
            messagebox.showwarning(
                "请修正以下输入", "\n".join(errors[:8]) + more, parent=self)
            return
        # ② 日期范围检查器（date_check 配置驱动，不通过则阻止保存）
        errors = check_date_bounds(fields)
        if errors:
            messagebox.showwarning(
                "日期不在有效范围内",
                "\n".join(errors)
                + "\n\n（检查器可在 fields.json 的 date_check 段关闭）",
                parent=self)
            return
        if self.project_id is None:
            pid = self.db.create_project(**fields)
        else:
            pid = self.project_id
            self.db.add_snapshot(pid, change_summary=
                                 self.summary_var.get().strip(), **fields)
        if self.on_saved:
            self.on_saved(pid)
        self.destroy()
