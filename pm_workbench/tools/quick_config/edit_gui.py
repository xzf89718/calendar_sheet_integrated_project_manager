# -*- coding: utf-8 -*-
# 职责：配置编辑器的图形界面（方案 B：只改值的安全子集）。
#   四个页签——基本信息 / 字段 / 日历类别 / 开关；结构项（字段 name、type、
#   status 字段、日历绑定）一律灰掉并给一句"为什么不能改"。
# 对外入口：EditorApp、run_editor()。
# 依赖：tkinter、quick_config.edit_core（模型与写回）、lint_core（校验）、
#   gui_fonts（字体与窗口尺寸，可缺省）。
# 约束：保存前三重保险——① 改完先跑校验，不合法不写；② 弹 diff 让人看改了
#   什么；③ 写前自动备份。写失败/校验失败都不会动原文件。

import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any

from pm_workbench.tools.quick_config import edit_core, init_core, lint_core


# 弹窗：新增一个字段（name / label / type / choices）
class NewFieldDialog(tk.Toplevel):
    def __init__(self, master: "EditorApp") -> None:
        super().__init__(master)
        self.title("新增字段")
        self.transient(master)
        self.result: "dict | None" = None
        self.name_var = tk.StringVar()
        self.label_var = tk.StringVar()
        self.type_var = tk.StringVar(value="text")
        self.choices_var = tk.StringVar()
        frm = tk.Frame(self, padx=10, pady=10)
        frm.pack(fill="both", expand=True)
        rows = (("name（英文标识，建列用）", self.name_var),
                ("label（界面显示名）", self.label_var),
                ("type", self.type_var),
                ("choices（choice 类型用，逗号分隔）", self.choices_var))
        for i, (text, var) in enumerate(rows):
            tk.Label(frm, text=text).grid(row=i, column=0, sticky="w", pady=3)
            if text == "type":
                ttk.Combobox(frm, textvariable=var, state="readonly",
                             values=edit_core.NEW_FIELD_TYPES,
                             width=20).grid(row=i, column=1, sticky="w")
            else:
                tk.Entry(frm, textvariable=var, width=32).grid(
                    row=i, column=1, sticky="we")
        btns = tk.Frame(frm)
        btns.grid(row=len(rows), column=0, columnspan=2, pady=(10, 0))
        tk.Button(btns, text="确定", width=8, command=self._ok).pack(side="left")
        tk.Button(btns, text="取消", width=8, command=self.destroy).pack(
            side="left", padx=6)
        self.grab_set()

    def _ok(self) -> None:
        self.result = {"name": self.name_var.get().strip(),
                       "label": self.label_var.get().strip(),
                       "type": self.type_var.get(),
                       "choices": self.choices_var.get()}
        self.destroy()


# 配置编辑主窗口：四个页签 + 底部状态与保存按钮
class EditorApp(tk.Tk):
    def __init__(self, path: str) -> None:
        super().__init__()
        try:
            import pm_workbench.ui.gui_fonts as gui_fonts
            gui_fonts.apply(self, "quick_config")
            gui_fonts.apply_window(self, "quick_config", 980, 720)
        except Exception:                     # 字体配置缺省时用系统默认
            self.geometry("980x720")
        self.title(f"配置编辑器 - {os.path.basename(path)}")
        self.cfg_path = path
        self.model: dict = {}
        self.top_vars: dict = {}
        self.switch_vars: dict = {}
        self.field_vars: list = []
        self.cal_vars: list = []
        self.new_fields: list = []
        self.failed = False
        self._build()
        try:
            self.lift()
            self.attributes("-topmost", True)     # 抢到前台，免得被终端挡住
            self.after(600, lambda: self.attributes("-topmost", False))
            self.focus_force()
        except tk.TclError:                       # 某些窗口管理器不认，忽略
            pass
        self._load()

    # ---------- 界面骨架 ----------
    def _build(self) -> None:
        bar = tk.Frame(self, padx=8, pady=6)
        bar.pack(fill="x")
        tk.Label(bar, text=f"配置文件：{self.cfg_path}", anchor="w").pack(
            side="left")
        tk.Button(bar, text="生成模板…", command=self._make_template).pack(
            side="right", padx=(6, 0))
        # v6.15.0：给老配置补全缺的段落（只加不改）。改完仍是走"保存"那一套
        # （先校验、再弹 diff），所以这里只改内存里的数据并刷新界面。
        tk.Button(bar, text="补全配置…", command=self._upgrade).pack(
            side="right", padx=(6, 0))
        tk.Button(bar, text="重新载入", command=self._load).pack(side="right")
        # 底部条先 pack 到下方，再让 Notebook 填剩余空间——顺序反过来会把
        # "保存"按钮挤出可见区（跨库合并 GUI 就栽在这，见 test_merge_gui_layout）
        bottom = tk.Frame(self, padx=8, pady=8)
        bottom.pack(side="bottom", fill="x")
        self.status = tk.Label(bottom, text="", anchor="w")
        self.status.pack(side="left")
        self.save_btn = tk.Button(bottom, text="保存", bg="#1565c0", fg="white",
                                  command=self._save)
        self.save_btn.pack(side="right")

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=8)
        self.tab_top = tk.Frame(self.nb, padx=10, pady=10)
        self.tab_fields = tk.Frame(self.nb)
        self.tab_cal = tk.Frame(self.nb)
        self.tab_switch = tk.Frame(self.nb, padx=10, pady=10)
        self.nb.add(self.tab_top, text="基本信息")
        self.nb.add(self.tab_fields, text="字段")
        self.nb.add(self.tab_cal, text="日历类别")
        self.nb.add(self.tab_switch, text="开关与界面")

    # ---------- 读配置并铺控件 ----------
    def _load(self) -> None:
        try:
            text = open(self.cfg_path, encoding="utf-8").read()
            self.model = edit_core.build_model(text, self.cfg_path)
        except (OSError, ValueError) as e:
            # 这里**不能**用模态弹窗：此时 mainloop 还没跑起来，弹框会挡在
            # 终端后面，用户看到的就是"命令卡死了"。打印到 stderr，由
            # run_editor 决定退出码。
            print(f"读不了配置：{e}", file=sys.stderr)
            self.failed = True
            return
        self.new_fields = []
        self._fill_top()
        self._fill_fields()
        self._fill_cal()
        self._fill_switch()
        self.status.config(text="已载入；改完点保存，会先校验再让你确认")

    def _clear(self, frame: tk.Frame) -> None:
        for child in frame.winfo_children():
            child.destroy()

    def _fill_top(self) -> None:
        self._clear(self.tab_top)
        self.top_vars = {}
        for i, item in enumerate(self.model["top"]):
            tk.Label(self.tab_top, text=item["path"]).grid(
                row=i, column=0, sticky="w", pady=4)
            var = tk.StringVar(value=item["value"])
            tk.Entry(self.tab_top, textvariable=var, width=48).grid(
                row=i, column=1, sticky="we", padx=6)
            self.top_vars[item["path"]] = var
        tk.Label(self.tab_top,
                 text="改数据库文件名不会移动已有数据；换名字等于换一个新库。",
                 fg="#666666").grid(row=len(self.model["top"]), column=0,
                                    columnspan=2, sticky="w", pady=(10, 0))
        self.tab_top.columnconfigure(1, weight=1)

    def _fill_fields(self) -> None:
        self._clear(self.tab_fields)
        self.field_vars = []
        head = tk.Frame(self.tab_fields, padx=6, pady=4)
        head.pack(fill="x")
        for text, width in (("name（只读）", 16), ("type（只读）", 9),
                            ("label（可改）", 20), ("choices（choice 用）", 26),
                            ("多行行数（0=单行）", 16)):
            tk.Label(head, text=text, width=width, anchor="w").pack(side="left")
        tk.Button(head, text="新增字段…",
                  command=self._add_field).pack(side="right")

        canvas = tk.Canvas(self.tab_fields, highlightthickness=0)
        vsb = ttk.Scrollbar(self.tab_fields, orient="vertical",
                            command=canvas.yview)
        inner = tk.Frame(canvas)
        inner.bind("<Configure>", lambda e: canvas.configure(
            scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=vsb.set)
        canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        for item in self.model["fields"]:
            row = tk.Frame(inner, pady=1)
            row.pack(fill="x", anchor="w")
            editable = item["editable"]
            tk.Label(row, text=item["name"], width=18, anchor="w").pack(
                side="left")
            tk.Label(row, text=item["type"], width=10, anchor="w").pack(
                side="left")
            label_var = tk.StringVar(value=item["label"])
            choices_var = tk.StringVar(value=item["choices"])
            lines_var = tk.StringVar(value=str(item["max_lines"] or 0))
            if editable:
                tk.Entry(row, textvariable=label_var, width=20).pack(
                    side="left", padx=2)
                tk.Entry(row, textvariable=choices_var, width=26).pack(
                    side="left", padx=2)
                tk.Spinbox(row, from_=0, to=50, width=6,
                           textvariable=lines_var).pack(side="left", padx=2)
            else:
                tk.Label(row, text=item["label"], width=20, anchor="w").pack(
                    side="left", padx=2)
                tk.Label(row, text="（只读：归档联动依赖它）",
                         width=26, anchor="w", fg="#b71c1c").pack(side="left")
                tk.Label(row, text="—", width=6, anchor="w").pack(side="left")
            self.field_vars.append({"index": item["index"],
                                    "editable": editable,
                                    "label": label_var,
                                    "choices": choices_var,
                                    "lines": lines_var})
        if self.new_fields:
            tk.Label(inner, text="待新增：", fg="#1565c0").pack(anchor="w",
                                                              pady=(8, 0))
            for nf in self.new_fields:
                tk.Label(inner, anchor="w",
                         text=f"  {nf['name']}（{nf['type']}）"
                              f" label={nf['label']}").pack(anchor="w")

    def _fill_cal(self) -> None:
        self._clear(self.tab_cal)
        self.cal_vars = []
        head = tk.Frame(self.tab_cal, padx=6, pady=4)
        head.pack(fill="x")
        for text, width in (("key（只读）", 14), ("绑定字段（只读）", 18),
                            ("显示名（可改）", 20), ("颜色", 12)):
            tk.Label(head, text=text, width=width, anchor="w").pack(side="left")
        for item in self.model["calendar"]:
            row = tk.Frame(self.tab_cal, padx=6, pady=2)
            row.pack(fill="x")
            tk.Label(row, text=item["key"], width=14, anchor="w").pack(
                side="left")
            tk.Label(row, text=item["field"] or "（周报追加）", width=18,
                     anchor="w").pack(side="left")
            label_var = tk.StringVar(value=item["label"])
            color_var = tk.StringVar(value=item["color"])
            show_var = tk.BooleanVar(value=bool(item["show_calendar"]))
            tk.Entry(row, textvariable=label_var, width=20).pack(
                side="left", padx=2)
            tk.Entry(row, textvariable=color_var, width=12).pack(
                side="left", padx=2)
            tk.Checkbutton(row, text="上日历", variable=show_var).pack(
                side="left")
            self.cal_vars.append({"index": item["index"], "label": label_var,
                                  "color": color_var, "show": show_var})

    def _fill_switch(self) -> None:
        self._clear(self.tab_switch)
        self.switch_vars = {}
        for i, item in enumerate(self.model["switches"]):
            path, kind, value = item["path"], item["kind"], item["value"]
            tk.Label(self.tab_switch, text=path, anchor="w").grid(
                row=i, column=0, sticky="w", pady=3)
            if kind == "bool":
                var: Any = tk.BooleanVar(value=bool(value))
                tk.Checkbutton(self.tab_switch, variable=var).grid(
                    row=i, column=1, sticky="w")
            elif kind.startswith("choice:"):
                var = tk.StringVar(value="" if value is None else str(value))
                ttk.Combobox(self.tab_switch, textvariable=var, width=18,
                             state="readonly",
                             values=kind.split(":", 1)[1].split(",")).grid(
                    row=i, column=1, sticky="w")
            elif kind == "int15":
                var = tk.StringVar(value="" if value is None else str(value))
                tk.Spinbox(self.tab_switch, from_=1, to=5, width=6,
                           textvariable=var).grid(row=i, column=1, sticky="w")
            else:
                var = tk.StringVar(value="" if value is None else str(value))
                tk.Entry(self.tab_switch, textvariable=var, width=24).grid(
                    row=i, column=1, sticky="w")
            if item.get("unset"):
                tk.Label(self.tab_switch, fg="#666666",
                         text=f"（配置里没写，默认 {value}）").grid(
                    row=i, column=2, sticky="w", padx=8)
            self.switch_vars[path] = var
        self.tab_switch.columnconfigure(1, weight=1)

    # 生成一份配置模板（template_fields.json），可直接切换过去继续编辑
    def _make_template(self) -> None:
        folder = os.path.dirname(os.path.abspath(self.cfg_path))
        path = filedialog.asksaveasfilename(
            title="把配置模板存到…", parent=self,
            initialdir=folder, initialfile=init_core.TEMPLATE_NAME,
            defaultextension=".json",
            filetypes=[("JSON 配置", "*.json"), ("全部文件", "*.*")])
        if not path:
            return
        force = False
        if os.path.exists(path):
            if not messagebox.askyesno(
                    "文件已存在", f"{path}\n要覆盖它吗？", parent=self):
                return
            force = True
        try:
            out, lines = init_core.write_template(path, force=force)
        except (OSError, ValueError) as e:
            messagebox.showerror("生成模板失败", str(e), parent=self)
            return
        self.status.config(text=f"已生成模板：{os.path.basename(out)}"
                               f"（{lines} 行）")
        if messagebox.askyesno(
                "模板已生成",
                f"{out}\n（{lines} 行）\n\n要现在打开它继续编辑吗？",
                parent=self):
            self.cfg_path = out
            self.title(f"配置编辑器 - {os.path.basename(out)}")
            self._load()

    def _add_field(self) -> None:
        dlg = NewFieldDialog(self)
        self.wait_window(dlg)
        if not dlg.result:
            return
        try:
            # 先按现有 data 试一次，名字重复/类型非法当场报，别等到保存
            probe = {"fields": [dict(f) for f in self.model["data"]["fields"]]}
            edit_core.apply_changes(probe, {"new_fields": [dlg.result]})
        except ValueError as e:
            messagebox.showerror("新增字段失败", str(e), parent=self)
            return
        self.new_fields.append(dlg.result)
        self._fill_fields()

    # ---------- 收集改动 ----------
    def _collect(self) -> dict:
        changes: dict = {"top": {}, "switch": {}, "field": {},
                         "calendar": {}, "new_fields": list(self.new_fields)}
        data = self.model["data"]
        for key, var in self.top_vars.items():
            if str(var.get()) != str(data.get(key, "")):
                changes["top"][key] = var.get()
        for path, var in self.switch_vars.items():
            old = edit_core._get(data, path)
            if old is None:                       # 配置里没写：按默认值比
                old = edit_core.SWITCH_DEFAULTS.get(path)
            new = var.get()
            if isinstance(var, tk.BooleanVar):
                changed = bool(new) != bool(old)
            elif isinstance(old, bool) or isinstance(new, (int, float)):
                changed = str(new) != str(old)
            else:
                changed = str(new) != ("" if old is None else str(old))
            if changed:
                changes["switch"][path] = new
        for row in self.field_vars:
            if not row["editable"]:
                continue
            f = data["fields"][row["index"]]
            patch = {}
            if row["label"].get() != (f.get("label") or ""):
                patch["label"] = row["label"].get()
            old_choices = ",".join(f.get("choices", []) or [])
            if row["choices"].get() != old_choices:
                patch["choices"] = row["choices"].get()
            old_lines = int(f.get("max_lines") or 0)
            try:
                new_lines = int(str(row["lines"].get() or 0))
            except ValueError:
                new_lines = old_lines
            if new_lines != old_lines:
                patch["max_lines"] = new_lines
            if patch:
                changes["field"][row["index"]] = patch
        for row in self.cal_vars:
            item = data["calendar_dates"][row["index"]]
            patch = {}
            if row["label"].get() != (item.get("label") or ""):
                patch["label"] = row["label"].get()
            if row["color"].get() != (item.get("color") or ""):
                patch["color"] = row["color"].get()
            if bool(row["show"].get()) != bool(item.get("show_calendar", True)):
                patch["show_calendar"] = bool(row["show"].get())
            if patch:
                changes["calendar"][row["index"]] = patch
        return changes

    # ---------- 保存：校验 -> diff 确认 -> 备份 -> 写入 ----------
    # 补全缺的段落：先给预览，确认后直接写盘（upgrade_file 自带备份 + lint）
    def _upgrade(self) -> None:
        from pm_workbench.tools.quick_config import upgrade_core
        try:
            with open(self.cfg_path, encoding="utf-8") as f:
                import json
                data = json.load(f)
        except (OSError, ValueError) as e:
            messagebox.showerror("读不了配置", str(e), parent=self)
            return
        _, changes = upgrade_core.plan(data)
        if not changes:
            messagebox.showinfo("不用补", "配置已经完整，没有缺的段落。",
                                parent=self)
            return
        preview = chr(10).join("  " + c for c in changes[:12])
        if not messagebox.askyesno(
                "补全配置",
                "会补上这些段落（已有的值一个都不改）：" + chr(10) * 2 +
                preview + chr(10) * 2 + "确认后立即写盘（自动备份）。",
                parent=self):
            return
        target, lines = upgrade_core.upgrade_file(self.cfg_path)
        self._load()
        self.status.config(text="；".join(lines[-2:])[:160])

    def _save(self) -> None:
        changes = self._collect()
        if not any((changes["top"], changes["switch"], changes["field"],
                    changes["calendar"], changes["new_fields"])):
            self.status.config(text="没有改动")
            return
        data = edit_core.build_model(
            open(self.cfg_path, encoding="utf-8").read(), self.cfg_path)["data"]
        try:
            edit_core.apply_changes(data, changes)
        except ValueError as e:
            messagebox.showerror("改不了", str(e), parent=self)
            return
        text = edit_core.render_text(data)
        result = lint_core.check_text(text, self.cfg_path)
        if not result["ok"]:
            lines = [lint_core.format_issue(i, text.splitlines())
                     for i in result["issues"]]
            messagebox.showerror("配置不合法，没有保存",
                                 "\n".join(lines[:5]), parent=self)
            self.status.config(text="校验没通过，未保存")
            return
        diff = self._diff(self.model["data"], data)
        if not messagebox.askyesno(
                "确认保存",
                "将要修改：\n\n" + "\n".join(diff[:20])
                + ("\n…" if len(diff) > 20 else "")
                + "\n\n会先备份原文件再写入。继续？", parent=self):
            return
        try:
            _, backup = edit_core.save(self.cfg_path, data)
        except (OSError, ValueError) as e:
            messagebox.showerror("保存失败", str(e), parent=self)
            return
        self.status.config(
            text=f"已保存；备份：{os.path.basename(backup)}")
        self._load()

    # 逐项比对新旧值，给"改了什么"的清单
    def _diff(self, old: dict, new: dict) -> list:
        out = []
        for key in edit_core.EDITABLE_FIELDS:
            if old.get(key) != new.get(key):
                out.append(f"· {key}: {old.get(key)!r} → {new.get(key)!r}")
        for path, _kind in edit_core.EDITABLE_SWITCHES:
            if edit_core._get(old, path) != edit_core._get(new, path):
                out.append(f"· {path}: {edit_core._get(old, path)!r} → "
                           f"{edit_core._get(new, path)!r}")
        for i, f in enumerate(new.get("fields", [])):
            old_f = (old.get("fields") or [{}] * (i + 1))[i] if i < len(
                old.get("fields") or []) else {}
            for k in edit_core.FIELD_EDITABLE:
                if old_f.get(k) != f.get(k):
                    out.append(f"· 字段 {f.get('name')}.{k}: "
                               f"{old_f.get(k)!r} → {f.get(k)!r}")
        for i, e in enumerate(new.get("calendar_dates", [])):
            old_e = (old.get("calendar_dates") or [{}] * (i + 1))[i]
            for k in ("label", "color", "show_calendar"):
                if old_e.get(k) != e.get(k):
                    out.append(f"· 日历 {e.get('key')}.{k}: "
                               f"{old_e.get(k)!r} → {e.get(k)!r}")
        for nf in self.new_fields:
            out.append(f"· 新增字段 {nf['name']}（{nf['type']}）")
        return out or ["（没有差异）"]


def run_editor(path: str) -> int:
    print(f"正在打开配置编辑器：{path}", flush=True)
    print("（窗口关闭后命令才返回；改了要保存才会写盘）", flush=True)
    app = EditorApp(path)
    if app.failed:                       # 载入就失败：不进 mainloop，直接退出
        app.destroy()
        return 1
    app.mainloop()
    return 0
