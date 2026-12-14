# -*- coding: utf-8 -*-
# 职责：mail 模块的独立图形界面——**配置编辑器 + 流水账查看器**，一个窗口两页。
#   配置页改 mail.json（凭据只走系统凭据管理器，界面不回显密码）；
#   流水账页看 `mail log` 的内容（按天/级别过滤），并给"预览日报""测试连接"两个按钮。
# 对外入口：run_gui(path=None)、save_config(path, data)、mask_secret(text)。
# 依赖：tkinter、标准库；tools.mail.mail_core（配置与校验）、mail_log（流水账）、
#   ui.theme / ui.widgets（统一主题与控件）。
# 约束：保存前必须过 validate()、先备份原文件；密码永不写盘、永不显示。
import json
import os
import shutil
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk
from typing import Any

from pm_workbench.tools.mail import mail_core, mail_log
from pm_workbench.ui import theme, widgets

# 配置页上直接编辑的键（其余保持原值不动）
TEXT_KEYS = ("host", "port", "user", "smtp_host", "smtp_port", "tls",
             "subject_prefix", "mailbox", "folder", "processed_folder")
BOOL_KEYS = ("weekdays_only", "allow_plaintext", "allow_env_password")


# 打码：界面只显示前 2 位 + 星号，不把口令/地址整串摊在屏幕上
def mask_secret(text: str) -> str:
    s = str(text or "")
    return "" if not s else s[:2] + "*" * max(0, len(s) - 2)


# 保存配置：先校验、再备份、最后写盘；返回 (是否成功, 说明)
def save_config(path: str, data: dict) -> tuple:
    problems = mail_core.validate(data)
    if problems:
        return (False, "配置还有问题：\n· " + "\n· ".join(problems))
    hint = ""
    try:
        if os.path.exists(path):
            # 备份挪到 logs/backups：配置文件目录里留 .bak，容易被一起拷走/同步
            try:
                import pm_workbench.core.diag as diag
                folder = diag.log_dir()
            except Exception:
                folder = None
            bak_dir = (os.path.join(folder, "backups") if folder
                       else os.path.dirname(os.path.abspath(path)))
            os.makedirs(bak_dir, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            shutil.copy2(path, os.path.join(
                bak_dir, f"{os.path.basename(path)}.{stamp}.bak"))
            old_text = open(path, encoding="utf-8").read()
            if '"password"' in old_text and '"password": ""' not in old_text:
                hint = ("\n提醒：旧文件里可能有明文授权码，备份在 "
                        f"{bak_dir}；确认后跑 mail config --purge-backups 清理")
        mail_core.write_json_atomic(path, data)
    except Exception as e:
        return (False, f"写不进去：{e}")
    return (True, f"已保存：{path}{hint}")


# 读原始配置（不校验，界面要能打开半成品配置）；坏 JSON 返回 None
def load_raw(path: str) -> "dict | None":
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


class MailWindow(tk.Tk):
    def __init__(self, path: str) -> None:
        super().__init__()
        try:
            theme.apply(self, "mail", skin=True)
            theme.apply_window(self, "mail", 980, 760)
        except Exception:
            self.geometry("920x680")
        self.cfg_path = path
        self.title("邮件设置与流水账 - mail")
        self.data: dict = load_raw(path) or {}
        self.vars: dict = {}
        self.section_vars: dict = {}
        self._cfg_canvas: tk.Canvas | None = None
        self._build()
        try:
            self.lift()
            self.focus_force()
        except tk.TclError:
            pass

    # ---------- 界面：两个页签 ----------
    def _build(self) -> None:
        P = theme.PALETTE
        self.configure(bg=P["BG"])
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=theme.px(self, 12),
                pady=theme.px(self, 12))
        self.cfg_tab = tk.Frame(nb, bg=P["BG"])
        self.log_tab = tk.Frame(nb, bg=P["BG"])
        nb.add(self.cfg_tab, text="配置")
        nb.add(self.log_tab, text="流水账")
        self._build_config()
        self._build_log()

    # ---------- 配置页 ----------
    def _build_config(self) -> None:
        P = theme.PALETTE
        pad = theme.px(self, 16)
        row_pad = theme.px(self, 3)
        # 配置项较多，高 DPI / 小屏时放进可滚动容器
        canvas = tk.Canvas(self.cfg_tab, bg=P["BG"], highlightthickness=0)
        vsb = tk.Scrollbar(self.cfg_tab, orient="vertical",
                           command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        frm = tk.Frame(canvas, bg=P["BG"], padx=pad, pady=pad)
        win = canvas.create_window((0, 0), window=frm, anchor="nw")
        frm.bind("<Configure>", lambda e: canvas.configure(
            scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(
            win, width=e.width))
        self._cfg_canvas = canvas
        self.bind("<MouseWheel>", self._cfg_wheel)

        def section(title: str, r: int) -> int:
            widgets.label(frm, title, kind="subtitle").grid(
                row=r, column=0, columnspan=2, sticky="w",
                pady=(theme.px(self, 12), theme.px(self, 4)))
            return r + 1

        def entry(label: str, key: str, value: str, r: int,
                  readonly: bool = False) -> int:
            widgets.label(frm, label, kind="muted").grid(
                row=r, column=0, sticky="e", padx=(0, theme.px(self, 10)),
                pady=row_pad)
            var = tk.StringVar(value=value)
            self.vars[key] = var
            ent = tk.Entry(frm, textvariable=var, width=44,
                           bg=P["SURFACE"], fg=P["TEXT"],
                           insertbackground=P["TEXT"], relief="flat", bd=0,
                           highlightthickness=1,
                           highlightbackground=P["BORDER"],
                           highlightcolor=P["ACCENT"],
                           font=theme.font_spec(self))
            if readonly:
                ent.config(state="readonly", readonlybackground=P["SURFACE_ALT"])
            ent.grid(row=r, column=1, sticky="w", pady=row_pad)
            return r + 1

        row = 0
        row = section("收信/发信", row)
        for key, label in (("host", "收信服务器"), ("port", "收信端口"),
                           ("user", "邮箱账号"), ("smtp_host", "发信服务器"),
                           ("smtp_port", "发信端口"), ("tls", "加密方式"),
                           ("subject_prefix", "主题前缀")):
            row = entry(label, key, str(self.data.get(key, "")), row)

        for key, label in (("weekdays_only", "只在工作日发"),
                           ("allow_plaintext", "允许明文 SMTP（仅内网）"),
                           ("allow_env_password", "允许环境变量提供密码")):
            bvar: Any = tk.BooleanVar(value=bool(self.data.get(key, False)))
            self.vars[key] = bvar
            tk.Checkbutton(frm, text=label, variable=bvar, bg=P["BG"],
                           fg=P["TEXT"], activebackground=P["BG"],
                           activeforeground=P["TEXT"],
                           selectcolor=P["SURFACE"],
                           highlightthickness=0, bd=0,
                           font=theme.font_spec(self)).grid(
                row=row, column=1, sticky="w", pady=theme.px(self, 2))
            row += 1

        row = section("凭据", row)
        src = str(self.data.get("password_source") or "auto")
        widgets.label(frm, f"来源：{src}（密码不显示、不写盘）",
                      kind="muted").grid(row=row, column=1, sticky="w")
        row += 1
        btns = tk.Frame(frm, bg=P["BG"])
        btns.grid(row=row, column=1, sticky="w", pady=theme.px(self, 6))
        widgets.button(btns, "设置授权码…", self._ask_password,
                       kind="soft").pack(side="left")
        widgets.button(btns, "明文迁移到凭据管理器",
                       self._migrate).pack(side="left",
                                            padx=theme.px(self, 8))
        row += 1

        row = section("远程收信", row)
        for key, label in (("mailbox", "本邮箱地址"), ("folder", "收信文件夹"),
                           ("processed_folder", "处理完移到"),
                           ("mode", "模式 dry-run/apply"),
                           ("token", "口令（打码显示）")):
            shown = self.data.get("remote", {}).get(key, "")
            if key == "token":
                shown = mask_secret(shown)
            row = entry(label, "remote_" + key, str(shown), row,
                        readonly=(key == "token"))
        rvar: Any = tk.BooleanVar(
            value=bool(self.data.get("remote", {}).get("enabled", False)))
        self.vars["remote_enabled"] = rvar
        tk.Checkbutton(frm, text="启用远程收信", variable=rvar, bg=P["BG"],
                       fg=P["TEXT"], activebackground=P["BG"],
                       activeforeground=P["TEXT"], selectcolor=P["SURFACE"],
                       highlightthickness=0, bd=0,
                       font=theme.font_spec(self)).grid(
            row=row, column=1, sticky="w", pady=theme.px(self, 2))
        row += 1

        row = self._build_digest(frm, row)
        act = tk.Frame(frm, bg=P["BG"])
        act.grid(row=row, column=0, columnspan=2, sticky="w",
                 pady=(theme.px(self, 14), 0))
        widgets.button(act, "保存配置", self._save, kind="primary").pack(
            side="left")
        widgets.button(act, "预览日报", self._preview).pack(
            side="left", padx=theme.px(self, 8))
        widgets.button(act, "测试连接", self._check).pack(side="left")
        self.hint = widgets.label(frm, "", kind="accent",
                                  wraplength=theme.px(self, 640),
                                  justify="left")
        self.hint.grid(row=row + 1, column=0, columnspan=2, sticky="w",
                       pady=theme.px(self, 8))

    def _cfg_wheel(self, e: tk.Event) -> None:
        canvas = self._cfg_canvas
        if canvas is None:
            return
        w = self.winfo_containing(e.x_root, e.y_root)
        if w is None:
            return
        tab = str(self.cfg_tab)
        path = str(w)
        if path != tab and not path.startswith(tab + "."):
            return
        canvas.yview_scroll(int(-e.delta / 120), "units")

    def _build_digest(self, frm: tk.Widget, row: int) -> int:
        P = theme.PALETTE
        widgets.label(frm, "日报区块", kind="subtitle").grid(
            row=row, column=0, columnspan=2, sticky="w",
            pady=(theme.px(self, 12), theme.px(self, 4)))
        row += 1
        chosen = (self.data.get("digest") or {}).get("sections") or list(
            mail_core.DIGEST_SECTIONS)
        self.section_vars = {}
        box = tk.Frame(frm, bg=P["BG"])
        box.grid(row=row, column=1, sticky="w")
        for i, sec in enumerate(mail_core.DIGEST_SECTIONS):
            var = tk.BooleanVar(value=sec in chosen)
            self.section_vars[sec] = var
            tk.Checkbutton(box, text=sec, variable=var, bg=P["BG"],
                           fg=P["TEXT"], activebackground=P["BG"],
                           activeforeground=P["TEXT"],
                           selectcolor=P["SURFACE"],
                           highlightthickness=0, bd=0,
                           font=theme.font_spec(self)).grid(
                row=0, column=i, sticky="w", padx=(0, theme.px(self, 10)))
        return row + 1

    # ---------- 流水账页 ----------
    def _build_log(self) -> None:
        P = theme.PALETTE
        top = tk.Frame(self.log_tab, bg=P["BG"])
        top.pack(fill="x", pady=(0, theme.px(self, 8)))
        widgets.label(top, "最近", kind="muted").pack(side="left")
        self.days_var = tk.StringVar(value="3")
        tk.Spinbox(top, from_=1, to=90, width=4,
                   textvariable=self.days_var, bg=P["SURFACE"],
                   fg=P["TEXT"], relief="flat", bd=0, highlightthickness=1,
                   highlightbackground=P["BORDER"],
                   highlightcolor=P["ACCENT"],
                   buttonbackground=P["SURFACE"],
                   font=theme.font_spec(self)).pack(
            side="left", padx=(theme.px(self, 4), theme.px(self, 12)))
        widgets.label(top, "天  级别", kind="muted").pack(
            side="left", padx=(0, theme.px(self, 4)))
        self.level_var = tk.StringVar(value="全部")
        ttk.Combobox(top, textvariable=self.level_var, width=8,
                     values=("全部", "INFO", "WARN", "ERROR")).pack(
            side="left")
        widgets.button(top, "刷新", self._refresh_log).pack(
            side="left", padx=theme.px(self, 10))
        self.stat_lbl = widgets.label(top, "", kind="muted")
        self.stat_lbl.pack(side="left", padx=theme.px(self, 6))
        card = widgets.card(self.log_tab)
        card.pack(fill="both", expand=True, pady=theme.px(self, 6))
        self.log_text = tk.Text(
            card, wrap="none", height=24, bg=P["SURFACE"], fg=P["TEXT"],
            relief="flat", bd=0, highlightthickness=0,
            padx=theme.px(self, 8), pady=theme.px(self, 6),
            font=theme.font_spec(self))
        sb = ttk.Scrollbar(card, orient="vertical",
                           command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.log_text.pack(side="left", fill="both", expand=True)
        self._refresh_log()

    def _refresh_log(self) -> None:
        try:
            days = max(1, int(self.days_var.get()))
        except ValueError:
            days = 3
        level = self.level_var.get()
        rows = mail_log.read(days, None, None if level == "全部" else level)
        data = mail_log.stats(days)
        self.stat_lbl.config(
            text=f"共 {data['total']} 条，异常 {data['fail']} 条")
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        for it in rows:
            extra = " ".join(f"{k}={v}" for k, v in it.items()
                             if k not in ("ts", "level", "event"))
            self.log_text.insert(
                "end", f"{it.get('ts','')}  {it.get('level',''):<5} "
                       f"{it.get('event','')}  {extra}\n")
        self.log_text.configure(state="disabled")

    # ---------- 动作 ----------
    def _ask_password(self) -> None:
        from tkinter import simpledialog
        user = str(self.vars["user"].get()).strip()
        if not user:
            messagebox.showwarning("先填账号", "先把邮箱账号填上，再把授权码存进凭据管理器。")
            return
        secret = simpledialog.askstring("授权码", f"{user} 的第三方授权码：",
                                        show="*", parent=self)
        if not secret:
            return
        if not mail_core.store_password(user, secret):
            messagebox.showerror("存不进去", "系统凭据管理器不可用（keyring 后端缺失）。")
            return
        self.data["password"] = ""
        self.data["password_source"] = "keyring"
        # 立即落盘：否则用户不点保存直接关窗口，明文还留在 mail.json 里（A2）
        ok, msg = save_config(self.cfg_path, self.data)
        if ok:
            self.hint.config(text="授权码已存进系统凭据管理器；mail.json 里的明文"
                                  "已立刻清空。")
        else:
            self.hint.config(text="授权码已存进凭据管理器，但配置文件没写成功：" + msg)
            messagebox.showwarning("配置没落盘", msg)

    def _migrate(self) -> None:
        user, msg = mail_core.migrate_to_keyring(self.cfg_path)
        self.hint.config(text=msg)
        if user:
            self.data = load_raw(self.cfg_path) or self.data

    def _save(self) -> None:
        for key in TEXT_KEYS:
            if key in self.vars:
                value: Any = self.vars[key].get()
                self.data[key] = int(value) if key in ("port", "smtp_port") \
                    and str(value).isdigit() else value
        for key in BOOL_KEYS:
            if key in self.vars:
                self.data[key] = bool(self.vars[key].get())
        remote = dict(self.data.get("remote") or {})
        remote["enabled"] = bool(self.vars["remote_enabled"].get())
        for key in ("mailbox", "folder", "processed_folder", "mode"):
            remote[key] = str(self.vars["remote_" + key].get())
        self.data["remote"] = remote
        digest = dict(self.data.get("digest") or {})
        digest["sections"] = [s for s, v in self.section_vars.items() if v.get()]
        self.data["digest"] = digest
        ok, msg = save_config(self.cfg_path, self.data)
        self.hint.config(text=msg)
        if not ok:
            messagebox.showwarning("没有保存", msg)

    def _preview(self) -> None:
        from pm_workbench.core.config import BASE_DIR, CFG
        from pm_workbench.core.db import Database
        try:
            db = Database(os.path.join(BASE_DIR, CFG.db_name), readonly=True)
        except Exception as e:          # 库还没建 / 版本不对：都给一句人话
            messagebox.showwarning("打不开库", f"{e}")
            return
        try:
            subject, body = mail_core.build_digest(
                db, {"digest": {"sections": [s for s, v in self.section_vars.items()
                                             if v.get()],
                                "trend_months": 3}})
        finally:
            db.close()
        P = theme.PALETTE
        win = tk.Toplevel(self)
        win.title("日报预览")
        win.configure(bg=P["BG"])
        pad = theme.px(win, 12)
        frm = tk.Frame(win, bg=P["BG"], padx=pad, pady=pad)
        frm.pack(fill="both", expand=True)
        widgets.label(frm, "日报预览", kind="subtitle").pack(
            anchor="w", pady=(0, theme.px(win, 6)))
        text = tk.Text(frm, wrap="word", width=78, height=26,
                       bg=P["SURFACE"], fg=P["TEXT"], relief="flat", bd=0,
                       highlightthickness=1,
                       highlightbackground=P["BORDER"],
                       padx=theme.px(win, 8), pady=theme.px(win, 6),
                       font=theme.font_spec(win))
        text.pack(fill="both", expand=True)
        text.insert("1.0", f"标题：{subject}\n\n{body}")
        text.configure(state="disabled")
        widgets.button(frm, "关闭", win.destroy, kind="primary").pack(
            pady=(theme.px(win, 10), 0))

    def _check(self) -> None:
        try:
            conf = mail_core.load_config(self.cfg_path)
        except Exception as e:
            messagebox.showwarning("配置还不能用", str(e))
            return
        try:
            info = mail_core.check_connection(conf)
        except Exception as e:
            messagebox.showerror("连不上", str(e))
            return
        messagebox.showinfo("连接正常", info)


def run_gui(path: "str | None" = None) -> int:
    target = path or mail_core.config_path()
    if not os.path.exists(target):
        print(f"还没有 {os.path.basename(target)}：先跑 mail init 生成模板",
              flush=True)
        return 1
    print(f"正在打开邮件设置：{target}", flush=True)
    theme.bootstrap()                 # 高 DPI：必须在第一个 Tk 窗口之前
    app = MailWindow(target)
    app.mainloop()
    return 0
