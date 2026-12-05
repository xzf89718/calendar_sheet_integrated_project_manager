# -*- coding: utf-8 -*-
# 职责：每日待跟进摘要的邮件推送——从 fields.json 的 `notify.email` 读 SMTP 配置，
#   正文复用"待跟进三档"（逾期 / 今天 / 本周）的数据。
# 对外入口：load_config()、build_digest()、send()、send_due_digest()。
# 依赖：标准库 smtplib/ssl/email；core.config、core.notifier、core.errors。
# 约束：**密码只从环境变量取**（配置里写变量名，不写密码），配置文件外泄也不漏；
#   发送失败抛 UserError（带"怎么办"），由调用方决定是终端打印还是写日志。
import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate
from typing import Any

from pm_workbench.core.config import CFG
from pm_workbench.core.errors import UserError
from pm_workbench.core import notifier


# 从 CFG 取 email 段并校验；cfg 可传一个假配置对象（测试用）
def load_config(cfg: Any = None) -> dict:
    conf = cfg if cfg is not None else CFG
    ui = getattr(conf, "notify", None) or {}
    sec = (ui.get("email") or {}) if isinstance(ui, dict) else {}
    if sec and sec.get("enabled") is False:
        raise UserError(
            "邮件推送没开（notify.email.enabled = false）",
            "把 enabled 改成 true，并填好 host / port / user / password_env / to")
    if not sec:
        raise UserError(
            "还没有配置邮件推送",
            "在 fields.json 里加一段 notify.email（host / port / user / "
            "password_env / to），或者直接用 workbench_ui mail --dry-run 先看正文")
    missing = [k for k in ("host", "user", "password_env", "to")
               if not sec.get(k)]
    if missing:
        raise UserError(
            f"邮件配置缺这几项：{'、'.join(missing)}",
            "按 FIELDS-CONFIG.md 的 notify.email 一节补齐；密码写环境变量名，"
            "别把密码写进 fields.json")
    to = sec["to"]
    if isinstance(to, str):
        to = [x.strip() for x in to.replace(";", ",").split(",") if x.strip()]
    if not to:
        raise UserError("收件人为空", "在 notify.email.to 里写一个或多个邮箱")
    return {
        "host": str(sec["host"]),
        "port": int(sec.get("port") or 465),
        "user": str(sec["user"]),
        "password_env": str(sec["password_env"]),
        "to": list(to),
        "sender": str(sec.get("from") or sec["user"]),
        "tls": str(sec.get("tls") or "ssl").lower(),
        "prefix": str(sec.get("subject_prefix") or "[项目跟进]"),
    }


# 正文：待跟进三档 + 一句"从哪儿改"。db 传 None 时只出说明（--dry-run 无库也能看）
def build_digest(db: Any) -> tuple:
    if db is None:
        return ("（没有打开数据库）", "没有可用的库，先确认 fields.json 与 .db 在同一目录。")
    due = db.due_projects()
    if not due.get("field"):
        return ("待跟进字段没配置",
                "fields.json 里没有 role=next_followup 的日期字段，邮件没有内容可发。")
    title, lines = notifier.build_due_message(due)
    body = [f"待跟进（{title}）", ""]
    body += [f"- {line}" for line in lines]
    body += ["", f"数据日期：{due.get('today')}；本周截止 {due.get('week_end')}"]
    for item in (due.get("overdue") or [])[:10]:
        body.append(f"  逾期：{item['title']}（{item['days_overdue']} 天）")
    for item in (due.get("today_items") or [])[:10]:
        body.append(f"  今天：{item['title']}")
    body += ["", "—— 由 pm_workbench 自动发送，回复不进系统。"]
    return (f"{title}", "\n".join(body))


# 真正发信：SMTP + TLS；失败一律翻成 UserError（附怎么排查）
def send(subject: str, body: str, conf: "dict | None" = None) -> str:
    c = conf or load_config()
    password = os.environ.get(c["password_env"])
    if not password:
        raise UserError(
            f"环境变量 {c['password_env']} 里没有密码",
            f"先设好：Windows 用 setx {c['password_env']} \"授权码\"，"
            "macOS/Linux 用 export；QQ/163 要用「授权码」而不是登录密码")
    msg = EmailMessage()
    msg["Subject"] = f"{c['prefix']} {subject}" if c["prefix"] else subject
    msg["From"] = c["sender"]
    msg["To"] = ", ".join(c["to"])
    msg["Date"] = formatdate(localtime=True)
    msg.set_content(body)
    server: Any
    try:
        if c["tls"] == "ssl":
            server = smtplib.SMTP_SSL(c["host"], c["port"],
                                      context=ssl.create_default_context(),
                                      timeout=20)
        else:
            server = smtplib.SMTP(c["host"], c["port"], timeout=20)
        with server:
            if c["tls"] == "starttls":
                server.starttls(context=ssl.create_default_context())
            server.login(c["user"], password)
            server.send_message(msg)
    except smtplib.SMTPAuthenticationError as e:
        raise UserError(
            "邮箱认证没通过",
            f"多半是授权码不对或已过期：重新生成后更新环境变量 "
            f"{c['password_env']}", detail=str(e)) from e
    except (smtplib.SMTPException, OSError) as e:
        raise UserError(
            f"发信失败：{type(e).__name__}",
            f"检查 {c['host']}:{c['port']} 是否可达、tls 设置是否为 "
            f"ssl/starttls/none 之一、网络是否需要代理", detail=str(e)) from e
    return f"{c['host']}:{c['port']} → {len(c['to'])} 人"


# 一步到位：组装 + 发送；返回 (subject, 发送摘要)
def send_due_digest(db: Any, conf: "dict | None" = None) -> tuple:
    subject, body = build_digest(db)
    return subject, send(subject, body, conf)
