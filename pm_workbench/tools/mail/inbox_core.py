# -*- coding: utf-8 -*-
# 职责：IMAP 收信——只读 remote.folder 里的未读邮件，取回"判定与解析要用的头 + 纯文本正文"，
#   处理完把邮件挪进 remote.processed_folder（挪不了就标记已读）。
# 对外入口：connect()、fetch_unread()、mark_done()、close()。
# 依赖：标准库 imaplib / email；core.config（BASE_DIR）、core.errors（UserError）。
# 约束：**只走 TLS**（IMAP4_SSL，或 STARTTLS 升级后再认证），拒绝明文登录；
#   证书用 create_default_context() 校验；不下载附件、不解析 HTML；异常翻成 UserError。
import imaplib
import ssl
from email import message_from_bytes
from email.header import decode_header, make_header
from email.message import Message
from typing import Any

from pm_workbench.core.errors import UserError

# 只把这些头取回来：够做身份判定与回信，不碰正文之外的任何东西
FETCH_HEADERS = ("Message-ID", "From", "To", "Cc", "Subject",
                 "Auto-Submitted", "Precedence", "List-Id", "Resent-From",
                 "Authentication-Results", "Date")


# 连上并选中收信夹；IMAP 只允许 TLS
def connect(conf: dict, factory: "Any | None" = None) -> Any:
    c = conf.get("remote") or {}
    host = str(conf.get("host") or "").strip()
    port = int(conf.get("port") or 993)
    user = str(conf.get("user") or "")
    password = str(conf.get("password") or "")
    if not host or not user or not password:
        raise UserError("收信配置不全", "mail.json 里要有 host / user / 授权码（keyring）")
    tls = str(conf.get("tls") or "ssl").lower()
    if tls == "none":
        raise UserError(
            "IMAP 不允许明文连接",
            "收信一律 TLS：把 tls 改回 ssl（993）或 starttls（143）。"
            "明文登录等于把授权码交出去")
    try:
        if tls == "starttls":
            conn = (factory or imaplib.IMAP4)(host, port)
            conn.starttls(ssl_context=ssl.create_default_context())
        else:
            conn = (factory or imaplib.IMAP4_SSL)(
                host, port, ssl_context=ssl.create_default_context())
        conn.login(user, password)
    except (imaplib.IMAP4.error, OSError) as e:
        raise UserError(
            f"连不上收信服务器：{type(e).__name__}",
            f"检查 {host}:{port} 是否可达、tls 设置是否为 ssl/starttls、"
            "授权码是否已过期（重新生成后 mail config --ask-password）") from e
    folder = str(c.get("folder") or "INBOX")
    try:
        conn.select(folder, readonly=False)
    except (imaplib.IMAP4.error, OSError) as e:
        raise UserError(f"选不了邮件夹 {folder}", "确认 remote.folder 写对了") from e
    return conn


# 解 header 的编码（=?utf-8?B?...?= 这种）
def _header(msg: Message, name: str) -> str:
    raw = msg.get(name)
    if not raw:
        return ""
    try:
        return str(make_header(decode_header(raw)))
    except (UnicodeDecodeError, LookupError):
        return str(raw)


# 正文只取 text/plain；没有就空串（HTML 不解析）
def _body_text(msg: Message) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain" \
                    and "attachment" not in str(part.get("Content-Disposition") or ""):
                payload = part.get_payload(decode=True)
                if not isinstance(payload, bytes):
                    payload = b""
                charset = part.get_content_charset() or "utf-8"
                try:
                    return payload.decode(charset, "replace")
                except LookupError:
                    return payload.decode("utf-8", "replace")
        return ""
    payload = msg.get_payload(decode=True)
    if not isinstance(payload, bytes):
        payload = b""
    charset = msg.get_content_charset() or "utf-8"
    try:
        return payload.decode(charset, "replace")
    except LookupError:
        return payload.decode("utf-8", "replace")


# 取未读：返回 [{uid, ...头字段, body}]。limit 限制本次最多取几封。
def fetch_unread(conf: dict, limit: int = 20,
                 factory: "Any | None" = None,
                 conn: "Any | None" = None,
                 subject: str = "") -> list:
    own = conn is None
    conn = conn or connect(conf, factory)
    out: list = []
    try:
        conn.select(str((conf.get("remote") or {}).get("folder") or "INBOX"),
                    readonly=False)
        # 主题过滤下推到服务器：专用邮箱里还有一堆厂家来信，
        # 不筛的话每轮都要把它们的正文拉一遍，还会占满 limit
        typ, data = ("NO", [b""])
        if subject:
            typ, data = conn.uid("SEARCH", None,
                                 f'(UNSEEN SUBJECT "{subject}")')
        if typ != "OK":
            typ, data = conn.uid("SEARCH", None, "UNSEEN")
        if typ != "OK" or not data or not data[0]:
            return []
        uids = data[0].split()[:max(1, int(limit))]
        for uid in uids:
            typ, raw = conn.uid("FETCH", uid,
                                "(BODY.PEEK[])")
            if typ != "OK" or not raw:
                continue
            chunk = b""
            for item in raw:
                if isinstance(item, tuple) and len(item) >= 2:
                    chunk = item[1]
                    break
            if not chunk:
                continue
            msg = message_from_bytes(chunk)
            if subject:
                from pm_workbench.tools.mail import command_core
                if not command_core.matches_tag(_header(msg, "Subject"), subject):
                    continue          # 服务器不支持 SUBJECT 检索时的兜底
            row = {"uid": uid.decode() if isinstance(uid, bytes) else str(uid),
                   "body": _body_text(msg)}
            for name in FETCH_HEADERS:
                row[name.lower().replace("-", "_")] = _header(msg, name)
            out.append(row)
    finally:
        if own:
            close(conn)
    return out


# 按主题前缀取最近 N 天的邮件（收回自己发出的报表用）；只取正文与日期
def fetch_reports(conf: dict, subject_prefix: str, since_days: int = 30,
                  limit: int = 200, conn: "Any | None" = None,
                  factory: "Any | None" = None) -> list:
    from datetime import date, timedelta
    own = conn is None
    conn = conn or connect(conf, factory)
    out: list = []
    try:
        conn.select(str((conf.get("remote") or {}).get("folder") or "INBOX"),
                    readonly=True)
        since = (date.today() - timedelta(days=max(1, int(since_days)))
                 ).strftime("%d-%b-%Y")
        criteria = f'(SINCE {since} SUBJECT "{subject_prefix}")'
        typ, data = conn.uid("SEARCH", None, criteria)
        if typ != "OK" or not data or not data[0]:
            return []
        for uid in data[0].split()[-max(1, int(limit)):]:
            typ, raw = conn.uid("FETCH", uid, "(BODY.PEEK[])")
            if typ != "OK" or not raw:
                continue
            chunk = b""
            for item in raw:
                if isinstance(item, tuple) and len(item) >= 2:
                    chunk = item[1]
                    break
            if not chunk:
                continue
            msg = message_from_bytes(chunk)
            out.append({"uid": uid.decode() if isinstance(uid, bytes) else str(uid),
                        "date": _header(msg, "Date"),
                        "subject": _header(msg, "Subject"),
                        "message_id": _header(msg, "Message-ID"),
                        "body": _body_text(msg)})
    finally:
        if own:
            close(conn)
    return out


# 还剩多少封未读（用于回信里的"还有 M 封待处理"）
def count_unseen(conn: "Any | None") -> int:
    if conn is None:
        return 0
    try:
        typ, data = conn.uid("SEARCH", None, "UNSEEN")
    except (imaplib.IMAP4.error, OSError):
        return 0
    if typ != "OK" or not data or not data[0]:
        return 0
    return len(data[0].split())


# 处理完：优先挪进 processed_folder，挪不了就标记已读
def mark_done(conf: dict, uid: str, conn: "Any | None" = None) -> str:
    c = conf.get("remote") or {}
    target = str(c.get("processed_folder") or "")
    if conn is None:
        return "skipped"
    try:
        if target:
            try:
                conn.create(target)
            except (imaplib.IMAP4.error, OSError):
                pass                        # 已存在就忽略
            conn.uid("COPY", uid, target)
            conn.uid("STORE", uid, "+FLAGS", "(\\Deleted)")
            conn.expunge()
            return "moved"
        conn.uid("STORE", uid, "+FLAGS", "(\\Seen)")
        return "seen"
    except (imaplib.IMAP4.error, OSError):
        return "failed"


# 安静地关连接（批量处理完调用）
def close(conn: "Any | None") -> None:
    if conn is None:
        return
    try:
        conn.close()
    except (imaplib.IMAP4.error, OSError):
        pass
    try:
        conn.logout()
    except (imaplib.IMAP4.error, OSError):
        pass
