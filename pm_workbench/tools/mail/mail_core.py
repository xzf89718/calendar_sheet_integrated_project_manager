# -*- coding: utf-8 -*-
# 职责：每日待跟进摘要的邮件推送。配置是**独立的一份 `mail.json`**（与 fields.json
#   同目录，已 gitignore），不进版本库、也不塞进 fields.json——凭据单独一处好管。
# 对外入口：CONFIG_NAME、config_path()、load_config()、write_config()、
#   preset()、build_digest()、send()、send_due_digest()。
# 依赖：标准库 json/smtplib/ssl/email；core.config（BASE_DIR）、core.notifier、
#   core.errors。
# 约束：发信一律走 SMTP；`protocol`（imap/pop3/smtp，默认 imap）只决定预设端口与
#   "用邮箱第三方授权码"这套口径。密码就存在 mail.json 里——该文件已 gitignore，
#   POSIX 下写盘时顺带 chmod 600。发送失败抛 UserError（带"怎么办"）。
import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate
from typing import Any

from pm_workbench.core.config import CFG
from pm_workbench.core.errors import UserError
from pm_workbench.core import notifier


CONFIG_NAME = "mail.json"

# 常见邮箱的预设：协议 → (收信端口, 发信端口)。smtp 没有收信，只给发信。
PRESETS = {
    "imap": {"port": 993, "smtp_port": 465, "tls": "ssl"},
    "pop3": {"port": 995, "smtp_port": 465, "tls": "ssl"},
    "smtp": {"port": 465, "smtp_port": 465, "tls": "ssl"},
}

TEMPLATE = {
    "_说明": ("pm_workbench 邮件推送配置。这个文件放凭据，已 gitignore，别提交。"
              "password 填邮箱的**第三方授权码**（QQ/163 在网页端『设置-账户』里生成），"
              "不是登录密码。protocol 支持 imap / pop3 / smtp，默认 imap；"
              "发信一律走 SMTP，smtp_host/smtp_port 不填就按 protocol 预设推。"),
    "protocol": "imap",
    "host": "imap.qq.com",
    "port": 993,
    "user": "me@qq.com",
    "password": "",
    "smtp_host": "smtp.qq.com",
    "smtp_port": 465,
    "tls": "ssl",
    "to": ["me@qq.com"],
    "from": "",
    "subject_prefix": "[项目跟进]",
}


def config_path(base: "str | None" = None) -> str:
    import os
    from pm_workbench.core.config import BASE_DIR
    return os.path.join(base or BASE_DIR, CONFIG_NAME)


# 协议预设：给了 protocol 就拿它的端口/TLS，未知协议按 imap 兜底
def preset(protocol: str) -> dict:
    return PRESETS.get(str(protocol or "imap").lower(), PRESETS["imap"])


# 读配置并校验。missing 里点名的键缺了就报"怎么补"
def load_config(path: "str | None" = None) -> dict:
    import json
    import os

    from pm_workbench.core.errors import UserError

    target = path or config_path()
    if not os.path.exists(target):
        raise UserError(
            "还没有邮件配置文件",
            f"先跑 mail init 生成 {CONFIG_NAME} 模板并填好凭据"
            "（或直接 mail config --user ... --password ... --to ...）")
    try:
        with open(target, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise UserError(f"邮件配置读不了：{e}",
                        f"打开 {os.path.basename(target)} 改回合法 JSON，"
                        "或删掉重跑 mail init") from e
    if not isinstance(data, dict):
        raise UserError("邮件配置的顶层必须是对象",
                        "照 mail init 生成的模板重写")
    protocol = str(data.get("protocol") or "imap").lower()
    ps = preset(protocol)
    missing = [k for k in ("host", "user", "password", "to")
               if not data.get(k)]
    if missing:
        raise UserError(
            f"邮件配置里这几项是空的：{'、'.join(missing)}",
            f"编辑 {CONFIG_NAME} 补上；password 填第三方授权码，不是登录密码")
    to = data["to"]
    if isinstance(to, str):
        to = [x.strip() for x in to.replace(";", ",").split(",") if x.strip()]
    if not to:
        raise UserError("收件人为空", f"在 {CONFIG_NAME} 的 to 里写一个或多个邮箱")
    smtp_host = str(data.get("smtp_host") or "").strip()
    if not smtp_host:
        host = str(data["host"])
        smtp_host = re.sub(r"^(imap|pop|pop3)\.", "smtp.", host, flags=re.I)
    return {
        "protocol": protocol,
        "host": str(data["host"]),
        "port": int(data.get("port") or ps["port"]),
        "user": str(data["user"]),
        "password": str(data["password"]),
        "smtp_host": smtp_host,
        "smtp_port": int(data.get("smtp_port") or ps["smtp_port"]),
        "tls": str(data.get("tls") or ps["tls"]).lower(),
        "to": list(to),
        "sender": str(data.get("from") or data["user"]),
        "prefix": str(data.get("subject_prefix") or "[项目跟进]"),
    }


# 写/改配置文件：init 用模板，config 用给定键覆盖已有内容
def write_config(updates: "dict | None" = None, path: "str | None" = None,
                 force: bool = False) -> str:
    import json
    import os

    from pm_workbench.core.errors import UserError

    target = path or config_path()
    data = dict(TEMPLATE)
    if os.path.exists(target):
        if not force and not updates:
            raise UserError(
                f"{os.path.basename(target)} 已经存在",
                "要改就用 mail config --键 值，"
                "要重建加 --force（会覆盖凭据）")
        try:
            with open(target, encoding="utf-8") as f:
                data.update(json.load(f))
        except (OSError, ValueError):
            pass
    data.update({k: v for k, v in (updates or {}).items() if v not in (None, "")})
    # 只改 protocol 时把端口让给预设，否则会留着模板里 993 这类固定值
    if updates and "protocol" in updates:
        data.pop("port", None) if "port" not in updates else None
        data.pop("smtp_port", None) if "smtp_port" not in updates else None
    try:
        with open(target, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        if os.name != "nt":
            os.chmod(target, 0o600)       # 有凭据，别让同组用户读到
    except OSError as e:
        raise UserError(f"配置文件写不进去：{e}",
                        "检查目录是否可写，或换一个目录") from e
    return target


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


# 测试邮件正文：只报配置摘要（**不含密码**），用来确认 SMTP 通不通
def build_test_message(conf: "dict | None" = None) -> tuple:
    c = conf or load_config()
    subject = "测试邮件（配置核对）"
    lines = [
        "这是一封测试邮件：能收到就说明 workbench_ui 之外的 mail 模块配置可用。",
        "",
        f"协议：{c['protocol']}（收信 {c['host']}:{c['port']}，tls={c['tls']}）",
        f"发信：{c['smtp_host']}:{c['smtp_port']}",
        f"账号：{c['user']}",
        f"收件人：{', '.join(c['to'])}",
        f"标题前缀：{c['prefix']}",
        "",
        "密码不在正文里，也不在任何日志里。",
        "正式内容是待跟进摘要：mail dry-run 可以先看，mail send 真发。",
    ]
    return subject, chr(10).join(lines)


# 真正发信：SMTP + TLS；失败一律翻成 UserError（附怎么排查）
def send(subject: str, body: str, conf: "dict | None" = None) -> str:
    c = conf or load_config()
    password = c["password"]
    if not password:
        raise UserError(
            "邮件配置里的 password 是空的",
            f"编辑 {CONFIG_NAME} 填邮箱的第三方授权码（QQ/163 在网页端生成），"
            "不是登录密码")
    msg = EmailMessage()
    msg["Subject"] = f"{c['prefix']} {subject}" if c["prefix"] else subject
    msg["From"] = c["sender"]
    msg["To"] = ", ".join(c["to"])
    msg["Date"] = formatdate(localtime=True)
    msg.set_content(body)
    server: Any
    try:
        if c["tls"] == "ssl":
            server = smtplib.SMTP_SSL(c["smtp_host"], c["smtp_port"],
                                      context=ssl.create_default_context(),
                                      timeout=20)
        else:
            server = smtplib.SMTP(c["smtp_host"], c["smtp_port"], timeout=20)
        with server:
            if c["tls"] == "starttls":
                server.starttls(context=ssl.create_default_context())
            server.login(c["user"], password)
            server.send_message(msg)
    except smtplib.SMTPAuthenticationError as e:
        raise UserError(
            "邮箱认证没通过",
            f"多半是授权码不对或已过期：重新生成后更新环境变量 "
            "重新生成授权码后更新 mail.json 的 password", detail=str(e)) from e
    except (smtplib.SMTPException, OSError) as e:
        raise UserError(
            f"发信失败：{type(e).__name__}",
            f"检查 {c['smtp_host']}:{c['smtp_port']} 是否可达、tls 设置是否为 "
            f"ssl/starttls/none 之一、网络是否需要代理", detail=str(e)) from e
    return f"{c['smtp_host']}:{c['smtp_port']} → {len(c['to'])} 人"


# 一步到位：组装 + 发送；返回 (subject, 发送摘要)
def send_due_digest(db: Any, conf: "dict | None" = None) -> tuple:
    subject, body = build_digest(db)
    return subject, send(subject, body, conf)
