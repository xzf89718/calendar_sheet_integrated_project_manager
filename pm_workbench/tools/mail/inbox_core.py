# -*- coding: utf-8 -*-
# 职责：IMAP 收信——只读 remote.folder 里带主题标记的未读邮件，取回"判定与解析要用的
#   头 + 纯文本正文"，处理完把邮件挪进 remote.processed_folder（挪不了就标记已读）。
# 对外入口：connect()、fetch_unread()、fetch_reports()、count_unseen()、mark_done()、
#   close()、safe_imap_name()。
# 依赖：标准库 imaplib / email；core.errors（UserError）。
# 约束：**只走 TLS**（IMAP4_SSL，或 STARTTLS 升级后再认证），拒绝明文登录；
#   证书用 create_default_context() 校验；只取 HEADER+TEXT（**不下附件**），
#   单封超过 remote.max_mail_kb 就跳过；异常翻成 UserError。
import imaplib
import ssl
from email import message_from_bytes
from email.header import decode_header, make_header
from email.message import Message
from typing import Any

from pm_workbench.core.errors import UserError

# 异常基类先抓下来：imap 对象被替换（测试/代理）时 except 也要能用
_IMAP_ERRORS = (imaplib.IMAP4.error, OSError)

# 拼进 IMAP 命令的名字不许带引号 / 反斜 / 换行（M2）
_FORBIDDEN_IN_IMAP = ('"', "\\", "\r", "\n")

# 只把这些头取回来：够做身份判定与回信，不碰正文之外的任何东西
FETCH_HEADERS = ("Message-ID", "From", "To", "Cc", "Subject",
                 "Auto-Submitted", "Precedence", "List-Id", "Resent-From",
                 "Authentication-Results", "References", "Date")


# 配置里的名字要拼进 IMAP 命令：挡住引号、反斜与控制字符（M2）
def safe_imap_name(value: str, what: str) -> str:
    text = str(value or "")
    if len(text) > 100 or any(ch in text for ch in _FORBIDDEN_IN_IMAP):
        raise UserError(f"{what} 不能有引号/反斜/换行，也不能超过 100 字：{text!r}", code="MAIL-CONFIG")
    return text


# 检索条件里的值同样要挡（主题标记）
def _safe_criteria_value(value: str) -> str:
    return str(value or "").replace('"', "").replace("\\", "").replace("\r", "") \
        .replace("\n", "")


# 连上并选中收信夹；IMAP 只允许 TLS
def connect(conf: dict, factory: "Any | None" = None) -> Any:
    c = conf.get("remote") or {}
    host = str(conf.get("host") or "").strip()
    port = int(conf.get("port") or 993)
    user = str(conf.get("user") or "")
    password = str(conf.get("password") or "")
    if not host or not user or not password:
        raise UserError("收信配置不全", "mail.json 里要有 host / user / 授权码（keyring）", code="MAIL-CONFIG")
    tls = str(conf.get("tls") or "ssl").lower()
    if tls == "none":
        raise UserError(
            "IMAP 不允许明文连接",
            "收信一律 TLS：把 tls 改回 ssl（993）或 starttls（143）。"
            "明文登录等于把授权码交出去", code="MAIL-PLAINTEXT")
    try:
        if tls == "starttls":
            conn = (factory or imaplib.IMAP4)(host, port)
            conn.starttls(ssl_context=ssl.create_default_context())
        else:
            conn = (factory or imaplib.IMAP4_SSL)(
                host, port, ssl_context=ssl.create_default_context())
        conn.login(user, password)
    except _IMAP_ERRORS as e:
        raise UserError(
            f"连不上收信服务器：{type(e).__name__}",
            f"检查 {host}:{port} 是否可达、tls 设置是否为 ssl/starttls、"
            "授权码是否已过期（重新生成后 mail config --ask-password）", code="MAIL-CONN") from e
    folder = safe_imap_name(c.get("folder") or "INBOX", "remote.folder")
    try:
        conn.select(folder, readonly=False)
    except _IMAP_ERRORS as e:
        raise UserError(f"选不了邮件夹 {folder}", "确认 remote.folder 写对了", code="MAIL-FOLDER") from e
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


# UID SEARCH 的兼容层（v6.25.2）：不同服务器对"搜索条件怎么写"容忍度差很多。
# QQ / 163 之类的实现会把 `(UNSEEN SUBJECT "x")` 这种**括号分组**直接判 BAD
# （"invalid command or parameters"），而且 imaplib 对 BAD 是**抛异常**、
# 对 NO 才是返回元组——不吞异常的话整轮收信会直接崩。
# 统一返回 ("OK"|"BAD", data)，调用方按"不认就换一种写法"往下退。
def _search(conn: Any, criteria: str) -> tuple:
    try:
        return conn.uid("SEARCH", None, criteria)
    except _IMAP_ERRORS:
        return ("BAD", [b""])


# 取一封：只要 HEADER + TEXT（不带附件）；超限就跳过。返回 (Message|None, 原因)
def _fetch_one(conn: Any, uid: Any, max_bytes: int) -> tuple:
    try:
        typ, raw = conn.uid("FETCH", uid,
                            "(BODY.PEEK[HEADER] BODY.PEEK[TEXT])")
    except _IMAP_ERRORS:
        # 少数服务器不认这种分段取（或对 UID 语法挑刺）：跳过这封，不连累整轮
        return (None, "fetch_error")
    chunk = b""
    if typ == "OK" and raw:
        parts = [item[1] for item in raw
                 if isinstance(item, tuple) and len(item) >= 2
                 and isinstance(item[1], bytes)]
        chunk = b"\r\n".join(parts)
    if not chunk:
        # 服务器不支持分段取（HEADER+TEXT）时**不再回退整封**——整封会把附件
        # 一起拉进内存，而且是在大小检查之前。安全优先：这封跳过并记日志。
        return (None, "no_partial")
    if len(chunk) > max_bytes:
        return (None, "too_big")
    return (message_from_bytes(chunk), "")


# 取未读：返回 [{uid, ...头字段, body}]。subject 给了就只取主题带标记的。
def fetch_unread(conf: dict, limit: int = 20,
                 factory: "Any | None" = None,
                 conn: "Any | None" = None,
                 subject: str = "") -> list:
    c = conf.get("remote") or {}
    max_bytes = int(c.get("max_mail_kb") or 256) * 1024
    own = conn is None
    conn = conn or connect(conf, factory)
    out: list = []
    try:
        conn.select(safe_imap_name(c.get("folder") or "INBOX", "remote.folder"),
                    readonly=False)
        # 主题过滤下推到服务器：共享邮箱里还有一堆厂家来信，
        # 不筛的话每轮都要把它们的正文拉一遍，还会占满 limit。
        # 写法按兼容性从高到低试（v6.25.2）：不带括号的 SEARCH 键序列最通用，
        # 括号分组会被部分国内服务商判 BAD；都不认就退回只筛 UNSEEN，
        # 再在客户端按主题标记过滤（下面 matches_tag 那步）。
        typ, data = ("BAD", [b""])
        if subject:
            tag = _safe_criteria_value(subject)
            for criteria in (f'UNSEEN SUBJECT "{tag}"',
                             f'(UNSEEN SUBJECT "{tag}")'):
                typ, data = _search(conn, criteria)
                if typ == "OK":
                    break
        if typ != "OK":
            typ, data = _search(conn, "UNSEEN")
        if typ != "OK" or not data or not data[0]:
            return []
        uids = data[0].split()[:max(1, int(limit))]
        for uid in uids:
            msg, why = _fetch_one(conn, uid, max_bytes)
            if msg is None:
                from pm_workbench.tools.mail import mail_log
                mail_log.record("remote_skip", reason=why)
                continue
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
    c = conf.get("remote") or {}
    max_bytes = int(c.get("max_mail_kb") or 256) * 1024
    own = conn is None
    conn = conn or connect(conf, factory)
    # 只认自己发出的（自发自收）；别人发同主题的信不归档（L3）
    me = str(conf.get("sender") or conf.get("user") or "").strip().lower()
    out: list = []
    try:
        conn.select(safe_imap_name(c.get("folder") or "INBOX", "remote.folder"),
                    readonly=True)
        since = (date.today() - timedelta(days=max(1, int(since_days)))
                 ).strftime("%d-%b-%Y")
        # 同样按兼容性退：先不带括号，再退成只按日期筛（主题在客户端再比）
        typ, data = ("BAD", [b""])
        for criteria in (f'SINCE {since} SUBJECT '
                         f'"{_safe_criteria_value(subject_prefix)}"',
                         f'(SINCE {since} SUBJECT '
                         f'"{_safe_criteria_value(subject_prefix)}")',
                         f"SINCE {since}"):
            typ, data = _search(conn, criteria)
            if typ == "OK":
                break
        if typ != "OK" or not data or not data[0]:
            return []
        for uid in data[0].split()[-max(1, int(limit)):]:
            msg, why = _fetch_one(conn, uid, max_bytes)
            if msg is None:
                continue
            if me:
                sender = (str(_header(msg, "From")) or "").lower()
                if me not in sender:
                    continue
            out.append({"uid": uid.decode() if isinstance(uid, bytes) else str(uid),
                        "date": _header(msg, "Date"),
                        "subject": _header(msg, "Subject"),
                        "message_id": _header(msg, "Message-ID"),
                        "body": _body_text(msg)})
    finally:
        if own:
            close(conn)
    return out


# 还剩多少封**真正会被处理的**未读（用于"还有 M 封待处理"）：
# 给了 subject 就只数主题带标记的——厂家来信也算"未读"，但它们永远不会被执行，
# 数进去只会让人以为"有活没干"（v6.28.5）。服务器不认 SUBJECT 检索时才退回全部未读。
def count_unseen(conn: "Any | None", subject: str = "") -> int:
    if conn is None:
        return 0
    typ, data = ("BAD", [b""])
    if subject:
        tag = _safe_criteria_value(subject)
        for criteria in (f'UNSEEN SUBJECT "{tag}"',
                         f'(UNSEEN SUBJECT "{tag}")'):
            typ, data = _search(conn, criteria)
            if typ == "OK":
                break
    if typ != "OK":
        typ, data = _search(conn, "UNSEEN")
    if typ != "OK" or not data or not data[0]:
        return 0
    return len(data[0].split())


# 处理完：优先挪进 processed_folder，挪不了就标记已读
def mark_done(conf: dict, uid: str, conn: "Any | None" = None) -> str:
    c = conf.get("remote") or {}
    target = safe_imap_name(c.get("processed_folder") or "",
                            "remote.processed_folder")
    if conn is None:
        return "skipped"
    try:
        if target:
            try:
                conn.create(target)
            except _IMAP_ERRORS:
                pass                        # 已存在就忽略
            # 先标已读再复制（v6.28.8）：COPY 会连旗标一起复制，不先标的话
            # 挪进 processed_folder 的那份仍是**未读**——用户看到的是"处理完了
            # 还挂着未读"。顺序不能反：COPY 之后再标只影响 INBOX 的原件。
            conn.uid("STORE", uid, "+FLAGS", "(\\Seen)")
            conn.uid("COPY", uid, target)
            conn.uid("STORE", uid, "+FLAGS", "(\\Deleted)")
            conn.expunge()
            return "moved"
        conn.uid("STORE", uid, "+FLAGS", "(\\Seen)")
        return "seen"
    except _IMAP_ERRORS:
        return "failed"


# 把**发出去的**回信也放一份进 processed_folder（v6.28.7）：SMTP 发完的信不落在
# 任何邮箱里，不 APPEND 的话 pm_workbench 夹里只有"问"没有"答"，翻历史时对不上。
# 失败只记 WARN——回信已经发出去了，归档失败不能反过来算发送失败。
def append_copy(conf: dict, folder: str, raw: bytes) -> str:
    if not folder:
        return "skipped"
    try:
        name = safe_imap_name(folder, "remote.processed_folder")
        conn = connect(conf)
        try:
            try:
                conn.create(name)
            except _IMAP_ERRORS:
                pass                        # 已存在就忽略
            conn.append(name, "\\Seen", None, raw)
            return "appended"
        finally:
            close(conn)
    except (imaplib.IMAP4.error, OSError, UserError):
        return "failed"


# 安静地关连接（批量处理完调用）
def close(conn: "Any | None") -> None:
    if conn is None:
        return
    try:
        conn.close()
    except _IMAP_ERRORS:
        pass
    try:
        conn.logout()
    except _IMAP_ERRORS:
        pass
