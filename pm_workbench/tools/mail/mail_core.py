# -*- coding: utf-8 -*-
# 职责：每日待跟进摘要的邮件推送。配置是**独立的一份 `mail.json`**（与 fields.json
#   同目录，已 gitignore），不进版本库、也不塞进 fields.json——凭据单独一处好管。
# 对外入口：CONFIG_NAME、TEMPLATE、PRESETS、config_path()、preset()、validate()、
#   load_config()、write_config()、build_digest()、build_test_message()、send()、
#   send_due_digest()、check_connection()。
# 依赖：标准库 json/smtplib/ssl/email；core.config（BASE_DIR）、core.notifier、
#   core.errors。
# 约束：发信一律走 SMTP；`protocol`（imap/pop3/smtp，默认 imap）只决定预设端口与
#   "用邮箱第三方授权码"这套口径。密码就存在 mail.json 里——该文件已 gitignore，
#   POSIX 下写盘时顺带 chmod 600。配置先过 validate()（一次报全所有问题），
#   发送/连接失败一律抛 UserError（带"怎么办"）。
import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate
from datetime import date
from typing import Any

from pm_workbench.core.config import CFG
from pm_workbench.core.errors import UserError
from pm_workbench.core import notifier
from pm_workbench.tools.mail import mail_log


CONFIG_NAME = "mail.json"

# 日报正文的五个区块（v6.21.0）：只出计数，不给项目标题/客户名/id
DIGEST_SECTIONS = ("due", "health", "stats", "funnel", "trend")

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
              "发信一律走 SMTP，smtp_host/smtp_port 不填就按 protocol 预设推。"
              "tls=none 只允许对本机服务器；公网上明文会把授权码交出去，"
              "确实需要就把 allow_plaintext 显式设成 true。"),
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
    "weekdays_only": True,
    "allow_plaintext": False,
    # 每日报告邮件的内容区块（v6.21.0）：只出计数，不含任何项目信息。
    # sections 里删掉哪项，正文就少哪一段；max_lines_per_section 控展示行数。
    "digest": {
        "sections": ["due", "health", "stats", "funnel", "trend"],
        "max_lines_per_section": 8,
        "trend_months": 3,
    },
}


def config_path(base: "str | None" = None) -> str:
    import os
    from pm_workbench.core.config import BASE_DIR
    return os.path.join(base or BASE_DIR, CONFIG_NAME)


# 协议预设：给了 protocol 就拿它的端口/TLS，未知协议按 imap 兜底
def preset(protocol: str) -> dict:
    return PRESETS.get(str(protocol or "imap").lower(), PRESETS["imap"])


# 明文发信护栏（v6.19.4）：`tls = none` 时授权码会以明文（base64）走网络。
# 只允许对本机 / 回环地址；要连公网明文，必须显式把 allow_plaintext 写成 true
# （落盘、可审计，也是"我知道自己在干什么"的凭据）。
LOOPBACK_HOSTS = ("localhost", "127.0.0.1", "::1")


def _is_loopback(host: str) -> bool:
    h = str(host or "").strip().lower().strip("[]")
    return h in LOOPBACK_HOSTS or h.startswith("127.") or h.endswith(".localhost")


def plaintext_problem(c: dict) -> "str | None":
    if str(c.get("tls") or "").lower() != "none":
        return None
    if _is_loopback(str(c.get("smtp_host") or c.get("host") or "")):
        return None
    if c.get("allow_plaintext"):
        return None
    return ("tls = none 会把授权码明文发到公网（发信服务器 "
            f"{c.get('smtp_host') or c.get('host') or '(没填)'} 不是本机）。"
            "改 tls=ssl（465）或 starttls（587）；确实在内网自建服务器上要明文，"
            "就显式打开 allow_plaintext（mail config --allow-plaintext）")


def _ensure_transport_safe(c: dict) -> None:
    problem = plaintext_problem(c)
    if problem:
        raise UserError("拒绝用明文发信", problem)


# 读配置并校验。missing 里点名的键缺了就报"怎么补"
# 一口气把所有配置问题都查出来（不是遇到第一个就抛）——用户改一轮就够
def validate(data: dict) -> list:
    out: list = []
    known = set(TEMPLATE) - {"_说明"}
    unknown = [k for k in data if k not in known and not k.startswith("_")]
    if unknown:
        out.append(f"这几个键不认识（拼错了？）：{'、'.join(unknown)}"
                   f"（认识的是：{'、'.join(sorted(known))}）")
    protocol = str(data.get("protocol") or "imap").lower()
    if protocol not in PRESETS:
        out.append(f"protocol 只能是 {'/'.join(PRESETS)}，现在是 {protocol!r}")
    tls = str(data.get("tls") or preset(protocol)["tls"]).lower()
    if tls not in ("ssl", "starttls", "none"):
        out.append(f"tls 只能是 ssl / starttls / none，现在是 {tls!r}")
    else:
        # 明文发信只准对本机；公网 + 没显式放开 = 配置错误（不是警告）
        _pt = plaintext_problem({
            "tls": tls,
            "smtp_host": data.get("smtp_host") or data.get("host"),
            "allow_plaintext": data.get("allow_plaintext", False),
        })
        if _pt:
            out.append(_pt)
    for key, default in (("port", preset(protocol)["port"]),
                         ("smtp_port", preset(protocol)["smtp_port"])):
        raw = data.get(key)
        if raw in (None, ""):
            continue
        try:
            num = int(raw)
        except (TypeError, ValueError):
            out.append(f"{key} 要写数字，现在是 {raw!r}")
            continue
        if not 1 <= num <= 65535:
            out.append(f"{key} 超出 1~65535，现在是 {num}")
        elif key == "smtp_port" and num == 587 and tls == "ssl":
            out.append("smtp_port 587 一般配 tls=starttls（现在是 ssl），"
                       "465 才配 ssl")
        elif key == "smtp_port" and num == 465 and tls == "starttls":
            out.append("smtp_port 465 一般配 tls=ssl（现在是 starttls）")
    host = str(data.get("host") or "").strip()
    if host:
        if "://" in host or " " in host or "@" in host:
            out.append(f"host 只写域名，别带协议/空格/@：现在是 {host!r}")
        if host.lower().startswith("smtp.") and protocol != "smtp":
            out.append(f"protocol={protocol} 却给了收信 host={host}；"
                       "收信一般是 imap./pop.，发信才用 smtp.（发信写 smtp_host）")
    user = str(data.get("user") or "").strip()
    if user and "@" not in user:
        out.append(f"user 应该是完整邮箱地址，现在是 {user!r}")
    to = data.get("to")
    items = [to] if isinstance(to, str) else list(to or [])
    if isinstance(to, str):
        items = [x.strip() for x in to.replace(";", ",").split(",") if x.strip()]
    if not items:
        out.append("to 至少要有一个收件人")
    for addr in items:
        text = str(addr).strip()
        if "@" not in text or " " in text:
            out.append(f"收件人不像邮箱：{text!r}")
    sender = str(data.get("from") or "").strip()
    if sender and "@" not in sender:
        out.append(f"from 应该是邮箱地址，现在是 {sender!r}")
    if data.get("password") == "":
        out.append("password 是空的——填邮箱的第三方授权码（不是登录密码）")
    dg = data.get("digest")
    if dg is not None and not isinstance(dg, dict):
        out.append("digest 要写成一个对象（见 mail init 的模板）")
        return out
    dg = dg or {}
    secs = dg.get("sections")
    if secs is not None:
        if not isinstance(secs, list) or not secs:
            out.append('digest.sections 要写数组，例如 ["due", "health", "stats"]')
        else:
            unknown = [x for x in secs if x not in DIGEST_SECTIONS]
            if unknown:
                out.append(f"digest.sections 里有不认识的区块："
                           f"{'、'.join(map(str, unknown))}"
                           f"（认识的是 {'、'.join(DIGEST_SECTIONS)}）")
    months = dg.get("trend_months")
    if months is not None and not (isinstance(months, int) and 2 <= months <= 24):
        out.append(f"digest.trend_months 要写 2~24 的整数，现在是 {months!r}")
    return out


# 读配置并校验：一次报全所有问题；没问题再规范化成内部字典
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
    problems = validate(data)
    if problems:
        raise UserError(
            f"邮件配置有 {len(problems)} 处要改",
            "；".join(problems) + f"。改完用 mail check 复核（{CONFIG_NAME}）")
    protocol = str(data.get("protocol") or "imap").lower()
    ps = preset(protocol)
    to = data["to"]
    if isinstance(to, str):
        to = [x.strip() for x in to.replace(";", ",").split(",") if x.strip()]
    smtp_host = str(data.get("smtp_host") or "").strip()
    if not smtp_host:
        smtp_host = re.sub(r"^(imap|pop|pop3)\.",
                           "smtp.", str(data["host"]), flags=re.I)
    return {
        "protocol": protocol,
        "host": str(data["host"]).strip(),
        "port": int(data.get("port") or ps["port"]),
        "user": str(data["user"]).strip(),
        "password": str(data["password"]),
        "smtp_host": smtp_host,
        "smtp_port": int(data.get("smtp_port") or ps["smtp_port"]),
        "tls": str(data.get("tls") or ps["tls"]).lower(),
        "to": [str(x).strip() for x in to],
        "sender": str(data.get("from") or data["user"]).strip(),
        "prefix": str(data.get("subject_prefix") or "[项目跟进]"),
        "weekdays_only": bool(data.get("weekdays_only", True)),
        "allow_plaintext": bool(data.get("allow_plaintext", False)),
        "digest": {
            "sections": [x for x in ((data.get("digest") or {}).get("sections")
                                     or DIGEST_SECTIONS) if x in DIGEST_SECTIONS],
            "max_lines_per_section": int(
                (data.get("digest") or {}).get("max_lines_per_section") or 8),
            "trend_months": int(
                (data.get("digest") or {}).get("trend_months") or 3),
        },
    }


# 只读 digest 段（不校验凭据）：预览时配置还没填全也能按区块渲染
def load_digest_conf(path: "str | None" = None) -> dict:
    import json
    target = path or config_path()
    try:
        with open(target, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("digest"), dict):
        return {}
    return {"digest": data["digest"]}


# 今天是工作日吗（周一到周五）；配置 weekdays_only=false 时永远算工作日
def is_weekday(day: "date | None" = None, conf: "dict | None" = None) -> bool:
    from datetime import date as _date
    c = conf
    if c is None:
        c = load_config()
    if not c.get("weekdays_only", True):
        return True
    return (day or _date.today()).weekday() < 5


# 只连不发：验证网络、TLS 与授权码，用来在装计划任务前排障
def check_connection(conf: "dict | None" = None) -> str:
    import smtplib
    import ssl

    c = conf or load_config()
    _ensure_transport_safe(c)
    try:
        if c["tls"] == "ssl":
            server: Any = smtplib.SMTP_SSL(c["smtp_host"], c["smtp_port"],
                                           context=ssl.create_default_context(),
                                           timeout=15)
        else:
            server = smtplib.SMTP(c["smtp_host"], c["smtp_port"], timeout=15)
        with server:
            if c["tls"] == "starttls":
                server.starttls(context=ssl.create_default_context())
            server.login(c["user"], c["password"])
    except smtplib.SMTPAuthenticationError as e:
        raise UserError("授权码不对（连接通了，登录被拒）",
                        "QQ/163 要在网页端重新生成授权码，再 mail config "
                        "--password 更新", detail=str(e)) from e
    except (smtplib.SMTPException, OSError) as e:
        raise UserError(f"连不上 {c['smtp_host']}:{c['smtp_port']}",
                        "检查端口与 tls 是否匹配（465=ssl / 587=starttls）、"
                        "公司网络是否拦了 SMTP", detail=str(e)) from e
    return f"{c['smtp_host']}:{c['smtp_port']} 连接与登录都正常"


# 写/改配置文件：init 用模板，config 用给定键覆盖已有内容
def write_config(updates: "dict | None" = None, path: "str | None" = None,
                 force: bool = False) -> str:
    import json
    import os

    from pm_workbench.core.errors import UserError

    target = path or config_path()
    updates = dict(updates or {})
    if "sender" in updates:              # 调用方可能用内部名，落盘统一成 from
        updates["from"] = updates.pop("sender")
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


# ---------- 日报正文（v6.21.0）：只出计数，零项目信息 ----------
# 每个区块返回若干行纯文本；谁都不许把项目标题/客户名/id 塞进来。

def _digest_conf(conf: "dict | None") -> dict:
    raw = (conf or {}).get("digest") or {}
    secs = [x for x in (raw.get("sections") or DIGEST_SECTIONS)
            if x in DIGEST_SECTIONS]
    return {"sections": secs,
            "max_lines": max(1, int(raw.get("max_lines_per_section") or 8)),
            "months": max(2, min(24, int(raw.get("trend_months") or 3)))}


# 待跟进：四档计数（逾期/今天/本周/未排期）
def _sec_due(due: dict) -> list:
    title, _lines = notifier.build_due_message(due)
    return [f"  {title} / 未排期 {int(due.get('unscheduled') or 0)}"]


# 健康度：分档计数 + 停滞计数（不算具体项目）
def _sec_health(db: Any) -> list:
    from datetime import date as _date, timedelta as _td
    from pm_workbench.tools.db_analysis import algo_health

    rows = db.conn.execute(
        """SELECT p.title AS title,
                  (SELECT MAX(s.snapshot_at) FROM snapshots s
                    WHERE s.project_id = p.id) AS last_at
           FROM projects p WHERE p.status = 'open'""").fetchall()
    data = algo_health.compute(rows)
    lines = [f"  {label}：{n} 个" for label, n in data["buckets"]]
    cutoff = (_date.today() - _td(days=int(data["stale_days"]))).isoformat()
    stale = db.conn.execute(
        """SELECT COUNT(*) FROM projects p
           WHERE p.status='open' AND date(COALESCE(
             (SELECT MAX(s.snapshot_at) FROM snapshots s
               WHERE s.project_id = p.id), '')) <= ?""", (cutoff,)).fetchone()[0]
    lines.append(f"  停滞 ≥{data['stale_days']} 天：{int(stale)} 个")
    return lines


# 周期：本周 vs 上周的新增/跟进/关闭（只给计数与增减）
def _sec_stats(db: Any) -> list:
    from pm_workbench.tools.db_analysis import algo_stats

    data = algo_stats.compute(db)

    def fmt(now: int, before: int) -> str:
        diff = int(now) - int(before)
        tail = "持平" if diff == 0 else (f"+{diff}" if diff > 0 else f"{diff}")
        return f"{int(now)}（{tail}）"

    return ["  新增 " + fmt(data["this"]["new"], data["last"]["new"])
            + "  跟进 " + fmt(data["this"]["snaps"], data["last"]["snaps"])
            + "  关闭 " + fmt(data["this"]["closed"], data["last"]["closed"])]


# 漏斗：各阶段数量与转化率（阶段名是配置里的类型，不是项目信息）
def _sec_funnel(db: Any, max_lines: int) -> list:
    from pm_workbench.core.config import CFG
    from pm_workbench.tools.db_analysis import algo_funnel

    statuses = [str(x) for x in (getattr(CFG, "status_options", None) or [])]
    if not statuses:
        return ["  （fields.json 里没有 status 类型的可选项）"]
    rows = db.conn.execute(
        """SELECT s.project_id, s.status, s.snapshot_at
           FROM snapshots s JOIN projects p ON p.id = s.project_id
           WHERE p.status = 'open'
           ORDER BY s.project_id, s.snapshot_at""").fetchall()
    entries = algo_funnel.entry_times(rows)
    if not entries:
        return ["  （还没有可统计的项目）"]
    data = algo_funnel.stages(statuses, entries)[:max_lines]
    return [f"  {s['status']}：{s['count']} 个（{s['rate']:.0f}%，"
            f"平均 {s['avg_days']:.1f} 天）" for s in data]


# 趋势：近 N 个月的新增/跟进/关闭（只给计数）
def _sec_trend(db: Any, months: int) -> list:
    from pm_workbench.tools.db_analysis import algo_trend

    data = algo_trend.compute(db, months)
    return [f"  {r['ym']}  新增 {r['new']}  跟进 {r['snaps']}  "
            f"关闭 {r['closed']}" for r in data["rows"]]


# 正文：五个区块按配置拼；db 传 None 时只出说明（preview 无库也能看）
def build_digest(db: Any, conf: "dict | None" = None) -> tuple:
    if db is None:
        return ("（没有打开数据库）",
                "没有可用的库，先确认 fields.json 与 .db 在同一目录。")
    due = db.due_projects()
    if not due.get("field"):
        return ("待跟进字段没配置",
                "fields.json 里没有 role=next_followup 的日期字段，"
                "邮件没有内容可发。")
    title, _lines = notifier.build_due_message(due)
    cfg = _digest_conf(conf)
    heads = {"due": "待跟进", "health": "跟进健康度（距上次跟进天数）",
             "stats": "本周 vs 上周", "funnel": "阶段漏斗",
             "trend": f"近 {cfg['months']} 个月趋势"}
    body: list = []
    for sec in cfg["sections"]:
        if sec == "due":
            lines = _sec_due(due)
        elif sec == "health":
            lines = _sec_health(db)
        elif sec == "stats":
            lines = _sec_stats(db)
        elif sec == "funnel":
            lines = _sec_funnel(db, cfg["max_lines"])
        else:
            lines = _sec_trend(db, cfg["months"])
        body.append(heads[sec])
        body.extend(lines)
        body.append("")
    body.append(f"数据日期：{due.get('today')}；本周截止 {due.get('week_end')}")
    body.append("—— 由 pm_workbench 自动发送；回复不进系统"
                "（要改数据请用 模板 / 跟进 两个命令）。")
    return (title, chr(10).join(body))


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
        "正式内容是待跟进摘要：mail preview 可以先看，mail send 真发。",
    ]
    return subject, chr(10).join(lines)


# 真正发信：SMTP + TLS；失败一律翻成 UserError（附怎么排查）
# 每封记一笔结构化日志：动作/结果/收件人数/耗时——正文与主题不入日志。
def send(subject: str, body: str, conf: "dict | None" = None) -> str:
    import time as _time
    started = _time.perf_counter()
    c = conf or load_config()
    _ensure_transport_safe(c)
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
        mail_log.record("send", level="ERROR", reason="auth",
                        host=c["smtp_host"], port=c["smtp_port"],
                        elapsed_ms=int((_time.perf_counter() - started) * 1000))
        raise UserError(
            "邮箱认证没通过",
            f"多半是授权码不对或已过期：重新生成后更新环境变量 "
            "重新生成授权码后更新 mail.json 的 password", detail=str(e)) from e
    except (smtplib.SMTPException, OSError) as e:
        mail_log.record("send", level="ERROR", reason=type(e).__name__,
                        host=c["smtp_host"], port=c["smtp_port"],
                        elapsed_ms=int((_time.perf_counter() - started) * 1000))
        raise UserError(
            f"发信失败：{type(e).__name__}",
            f"检查 {c['smtp_host']}:{c['smtp_port']} 是否可达、tls 设置是否为 "
            f"ssl/starttls/none 之一、网络是否需要代理", detail=str(e)) from e
    mail_log.record("send", host=c["smtp_host"], port=c["smtp_port"],
                    tls=c["tls"], to_count=len(c["to"]),
                    elapsed_ms=int((_time.perf_counter() - started) * 1000))
    return f"{c['smtp_host']}:{c['smtp_port']} → {len(c['to'])} 人"


# 一步到位：组装 + 发送；返回 (subject, 发送摘要)
def send_due_digest(db: Any, conf: "dict | None" = None) -> tuple:
    c = conf or load_config()
    subject, body = build_digest(db, c)
    return subject, send(subject, body, c)
