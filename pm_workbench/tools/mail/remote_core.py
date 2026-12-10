# -*- coding: utf-8 -*-
# 职责：邮件远程操作的编排层——身份校验、执行两个命令（模板 / 跟进）、生成回信。
# 对外入口：admit()、handle()、run_once()。
# 依赖：command_core（解析）、inbox_core（收信）、mail_core（发信）、mail_log（流水账）、
#   core.config（CFG）、core.db（Database）。
# 约束：白名单外**连回信都不发**；口令错/字段错回信说明；先落 Message-ID 再回信，
#   回信失败不会导致重复执行；`dry-run` 下不写库；日志不记正文。
import hmac
import os
from datetime import datetime, timedelta
from email.utils import parseaddr
from typing import Any

from pm_workbench.core import diag
from pm_workbench.core.errors import UserError
from pm_workbench.tools.mail import (command_core, inbox_core, mail_core,
                                     mail_log, outbox)

SEEN_FILE = "mail-remote-seen.txt"


# ---------- 并发锁（A5）：同一时刻只允许一轮处理 ----------
LOCK_NAME = "mail-remote.lock"
LOCK_STALE_MINUTES = 10


def _lock_path() -> "str | None":
    folder = diag.log_dir()
    return os.path.join(folder, LOCK_NAME) if folder else None


# 拿到锁返回路径；拿不到返回 None。超过 10 分钟的锁视为残留
def acquire_lock() -> "str | None":
    path = _lock_path()
    if not path:
        return None
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            age = (datetime.now().timestamp() - os.path.getmtime(path)) / 60
        except OSError:
            age = 0
        if age < LOCK_STALE_MINUTES:
            return None
        try:
            os.remove(path)                     # 残留锁：清掉再抢一次
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except OSError:
            return None
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
    except OSError:
        pass
    return path


def release_lock(path: "str | None") -> None:
    if not path:
        return
    try:
        os.remove(path)
    except OSError:
        pass


# ---------- 常驻槽位（A7）：同一个邮箱只允许一个 watch ----------
# 两个 watch 同时跑不会出错，但会互相抢锁：每轮一半被对方"busy"挡掉，
# 两边都不报错、看起来都没动静——比报错更难查。所以第二个直接拒绝启动。
WATCH_NAME = "mail-watch.pid"


def _watch_path() -> "str | None":
    folder = diag.log_dir()
    return os.path.join(folder, WATCH_NAME) if folder else None


# 抢常驻槽位：返回 (是否抢到, 占位者的 pid 文本)。超过 stale_minutes 没心跳
# 视为上次异常退出留下的残骸，直接接管。
def acquire_watch_slot(stale_minutes: int = 90) -> tuple:
    path = _watch_path()
    if not path:
        return (True, "")
    for _attempt in (0, 1):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            pid = ""
            try:
                with open(path, encoding="utf-8") as f:
                    pid = f.read().strip()
            except OSError:
                pass
            try:
                age = (datetime.now().timestamp()
                       - os.path.getmtime(path)) / 60
            except OSError:
                age = 0
            if age < stale_minutes:
                return (False, pid or "?")
            try:
                os.remove(path)                 # 残骸：清掉再抢一次
            except OSError:
                return (False, pid or "?")
            continue
        try:
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
        except OSError:
            pass
        return (True, "")
    return (False, "?")


# 每轮心跳一次：让"另一个 watch 是不是还活着"能靠 mtime 判断
def touch_watch_slot() -> None:
    path = _watch_path()
    if not path:
        return
    try:
        os.utime(path, None)
    except OSError:
        pass


def release_watch_slot() -> None:
    path = _watch_path()
    if not path:
        return
    try:
        os.remove(path)
    except OSError:
        pass


# 去重键（A6）：没有 Message-ID 时用「主题+正文+日期」的哈希兜底
def dedupe_key(msg: dict) -> str:
    mid = str(msg.get("message_id") or "").strip()
    if mid:
        return mail_log.hash_id(mid)
    seed = "|".join([
        str(msg.get("subject") or ""),
        str(msg.get("body") or "")[:512],
        str(msg.get("date") or ""),
        str(msg.get("from") or "").lower(),
    ])
    return mail_log.hash_id(seed) or ""


# 已处理过的 Message-ID（短哈希），用于幂等
def seen_path() -> "str | None":
    folder = diag.log_dir()
    return os.path.join(folder, SEEN_FILE) if folder else None


def seen_ids() -> set:
    path = seen_path()
    if not path or not os.path.exists(path):
        return set()
    try:
        with open(path, encoding="utf-8") as f:
            return {ln.strip() for ln in f if ln.strip()}
    except OSError:
        return set()


# 已处理清单别无限长（M4）：超过上限就只留最近一半
def prune_seen(keep: int = 5000) -> int:
    path = seen_path()
    if not path or not os.path.exists(path):
        return 0
    try:
        with open(path, encoding="utf-8") as f:
            lines = [ln.strip() for ln in f if ln.strip()]
    except OSError:
        return 0
    if len(lines) <= keep:
        return 0
    keep_lines = lines[-(keep // 2):]
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(chr(10).join(keep_lines) + chr(10))
    except OSError:
        return 0
    return len(lines) - len(keep_lines)


# 记住"这封处理过了"。调用方传进来的已经是 dedupe_key()（哈希后的值），
# 这里**不能再哈希一次**（v6.28.7 修）：以前写成 hash(hash(id))，而查的时候比的是
# hash(id)，去重其实一直没生效——只因为处理完就归档、下一轮 SEARCH 看不到它。
# 重投同一封（或归档失败留在 INBOX）时就会重复执行。
def remember(msg_id: str) -> None:
    path = seen_path()
    key = str(msg_id or "").strip()
    if not path or not key:
        return
    try:
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(key + "\n")
    except OSError:
        pass


# 身份校验：返回 (是否通过, 拒绝原因)。白名单外返回 "ignore"（不回信）。
def admit(msg: dict, conf: dict) -> tuple:
    c = conf.get("remote") or {}
    if not c.get("enabled"):
        return (False, "disabled")
    # 专用邮箱里还有大量厂家来信：主题没标记的**直接忽略、不回信**
    tag = str(c.get("subject_tag") or "").strip()
    if tag and not command_core.matches_tag(str(msg.get("subject") or ""), tag):
        return (False, "no_tag")
    sender = str(msg.get("from") or "")
    # 取出地址部分：`张三 <boss@example.com>` 要能对上白名单
    sender_addr = (parseaddr(sender)[1] or sender).strip().lower()
    allowed = [str(x).strip().lower() for x in (c.get("allowed_senders") or [])]
    if not allowed or sender_addr not in allowed:
        return (False, "not_allowed")
    if msg.get("auto_submitted") or str(msg.get("precedence") or "").lower() in (
            "bulk", "auto_reply"):
        return (False, "auto")
    if msg.get("list_id"):
        return (False, "list")
    if msg.get("resent_from"):
        return (False, "forwarded")
    body = str(msg.get("body") or "")
    for marker in ("---------- Forwarded message", "------------------ 原始邮件",
                   "转发邮件"):
        if marker in body:
            return (False, "forwarded")
    auth = str(msg.get("authentication_results") or "").lower()
    # DMARC 才是把 From 域名与 SPF/DKIM 对齐的那一层，必须一起挡
    for tag in ("spf=fail", "dkim=fail", "dmarc=fail"):
        if tag in auth:
            return (False, "auth_" + tag.split("=")[0])
    box = str(c.get("mailbox") or "").lower()
    recipients = (str(msg.get("to") or "") + "," +
                  str(msg.get("cc") or "")).lower()
    if box and box not in recipients:
        return (False, "wrong_recipient")
    return (True, "")


# 口令校验：配置里的 token 与主题里那段口令比对（常量时间）
def check_token(msg: dict, parsed: dict, conf: dict) -> bool:
    want = str((conf.get("remote") or {}).get("token") or "")
    if not want:
        return False
    got = str(parsed.get("token") or "")
    return bool(got) and hmac.compare_digest(got, want)


# 回信：挂在原邮件下（Re: + In-Reply-To）
# 回信挂在原邮件下面（v6.28.2）：In-Reply-To / References 都指向原信，
# References 还要接着原信自己的引用链往下排，别把整条会话截断。
def reply(conf: dict, msg: dict, subject: str, body: str) -> str:
    sender = str(msg.get("from") or "")
    msg_id = str(msg.get("message_id") or "").strip()
    tag = str((conf.get("remote") or {}).get("subject_tag") or "").strip()
    head = command_core.reply_subject(tag, subject, bool(msg_id))
    out = mail_core.compose(head, body, conf,
                            to=[sender] if sender else None,
                            in_reply_to=msg_id or None,
                            references=command_core.references_chain(msg)
                            or None)
    info = mail_core.deliver(out, conf)
    # 发出去的信也归档一份（v6.28.7）：processed_folder 里"问"和"答"要成对
    folder = str((conf.get("remote") or {}).get("processed_folder") or "")
    state = inbox_core.append_copy(conf, folder, out.as_bytes())
    if state == "failed":
        mail_log.record("archive_reply", level="WARN", reason="imap")
    elif state == "appended":
        mail_log.record("archive_reply", folder=folder)
    return info


# FOLLOW 允许远程写的字段（B1）：默认「跟进记录 + 下一个跟进日期」
def follow_allowed_fields(conf: dict) -> list:
    raw = [str(x) for x in ((conf.get("remote") or {}).get("follow_fields") or [])]
    if raw:
        return raw
    from pm_workbench.core.config import CFG
    out = []
    note = getattr(CFG, "note_field", "") or ""
    if note:
        out.append(note)
    nxt = str((getattr(CFG, "timeline", {}) or {}).get("next") or "")
    if nxt:
        out.append(nxt)
    return out


# 邮件太旧就不执行（C-B1）：只看 Date 头，粗粒度防线（可伪造，默认可关）
def too_old(msg: dict, conf: dict) -> bool:
    hours = int((conf.get("remote") or {}).get("max_age_hours") or 0)
    if hours <= 0:
        return False
    from datetime import timezone
    from email.utils import parsedate_to_datetime
    try:
        sent = parsedate_to_datetime(str(msg.get("date") or ""))
    except (TypeError, ValueError):
        return False
    if sent.tzinfo is None:
        sent = sent.replace(tzinfo=timezone.utc)
    age = (datetime.now(timezone.utc) - sent).total_seconds() / 3600
    return age > hours


# 操作 id（B2）：回执里带这个，方便在 logs/mail-*.log 里定位同一封
def op_id(msg: dict) -> str:
    return dedupe_key(msg)[:8]


# 处理一封邮件：返回 (动作, 说明)，用于终端输出与日志
# 回信失败不许中断整轮：记一笔、**把这条回执存进本地队列**（v6.27.1），
# 下一轮先补发。没有队列的话 SMTP 失败一次 = 库改了、邮件已读、用户什么都没收到。
def _safe_reply(conf: dict, msg: dict, subject: str, body: str) -> bool:
    try:
        reply(conf, msg, subject, body)
    except Exception as e:                 # SMTP/网络问题：只记日志
        mail_log.record("reply_failed", reason=type(e).__name__)
        try:
            outbox.enqueue(conf, msg, subject, body)
        except Exception:
            pass
        return False
    # 成功回信也留一笔（v6.28.6）：以前只有失败与补发有记录，流水账里只看得到
    # "收到了什么请求"，看不到"回没回"。只记 Message-ID 哈希，不记主题/正文
    # （主题里带口令）。
    mail_log.record("reply_ok",
                    message_id=mail_log.hash_id(str(msg.get("message_id") or "")))
    return True


# 写库预算（M1）：按流水账数最近 1 小时 / 24 小时真正写了几次
def write_budget(conf: dict) -> tuple:
    c = conf.get("remote") or {}
    per_hour = int(c.get("max_writes_per_hour") or 20)
    per_day = int(c.get("max_writes_per_day") or 50)
    rows = mail_log.read(1, event="remote_ok")
    writes = [r for r in rows if r.get("command") in ("new", "follow")
              and str(r.get("mode") or "") != "dry-run"]
    if len(writes) >= per_day:
        return (False, f"今天已经写了 {len(writes)} 次（上限 {per_day}）")
    hour_ago = (datetime.now() - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M")
    recent = [r for r in writes if str(r.get("ts") or "") >= hour_ago]
    if len(recent) >= per_hour:
        return (False, f"这一小时已经写了 {len(recent)} 次（上限 {per_hour}）")
    return (True, "")


# 错口令回信节流（L2）：同一发件人 1 小时只回一次
def bad_token_throttled(conf: dict, sender: str) -> bool:
    limit = int((conf.get("remote") or {}).get("bad_token_replies_per_hour") or 1)
    hid = mail_log.hash_id(str(sender or "").lower())
    rows = mail_log.read(1, event="remote_reject", level=None)
    hour_ago = (datetime.now() - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M")
    hits = [r for r in rows
            if r.get("reason") == "bad_token" and str(r.get("ts") or "") >= hour_ago
            and r.get("sender_hash") == hid]
    return len(hits) >= limit


def handle(db: Any, conf: dict, msg: dict, dry_run: bool) -> tuple:
    ok, reason = admit(msg, conf)
    if not ok:
        mail_log.record("remote_reject", reason=reason,
                        message_id=mail_log.hash_id(msg.get("message_id")),
                        sender=msg.get("from"))
        return ("ignored", reason)
    if too_old(msg, conf):
        remember(dedupe_key(msg))
        mail_log.record("remote_reject", reason="stale",
                        message_id=mail_log.hash_id(msg.get("message_id")))
        _safe_reply(conf, msg, "邮件太旧，没有执行",
                    "这封邮件超过允许的时间（remote.max_age_hours），"
                    "请重新发一封新的。")
        return ("rejected", "stale")
    tag = str((conf.get("remote") or {}).get("subject_tag") or "").strip()
    parsed = command_core.parse(msg.get("body") or "",
                                subject=str(msg.get("subject") or ""), tag=tag)
    if not check_token(msg, parsed, conf):
        throttled = bad_token_throttled(conf, str(msg.get("from") or ""))
        mail_log.record("remote_reject", reason="bad_token",
                        message_id=mail_log.hash_id(msg.get("message_id")),
                        sender_hash=mail_log.hash_id(
                            str(msg.get("from") or "").lower()))
        remember(dedupe_key(msg))
        if not throttled:      # L2：同一发件人每小时最多回一次
            _safe_reply(conf, msg, "口令不对",
                        "口令不对，指令没有执行。\n"
                        f"主题格式：{tag} 动作 口令 标识")
        return ("rejected", "bad_token")
    if parsed["errors"]:
        remember(dedupe_key(msg))
        mail_log.record("remote_err", reason="parse",
                        message_id=mail_log.hash_id(msg.get("message_id")))
        _safe_reply(conf, msg, "指令没看懂", "\n".join(parsed["errors"]))
        return ("rejected", "parse")
    verb = parsed["verb"]
    commands = (conf.get("remote") or {}).get("commands") or {}
    if verb not in mail_core.IMPLEMENTED_COMMANDS:
        remember(dedupe_key(msg))
        mail_log.record("remote_reject", reason="not_implemented:" + verb)
        _safe_reply(conf, msg, f"命令未开放：{verb}",
                    "现在只开放 TEMPLATE（要模板）与 NEW（新建项目）；"
                    f"{verb} 在代码里还在，但暂不开放，也不会执行。")
        return ("rejected", "not_implemented")
    if not commands.get(verb, False):
        remember(dedupe_key(msg))
        mail_log.record("remote_reject", reason="disabled:" + verb)
        _safe_reply(conf, msg, f"命令未启用：{verb}",
                    "这条命令现在是关的（mail.json 的 remote.commands）。"
                    "目前只开了 template 和 new。")
        return ("rejected", "disabled")

    # 指令合法：**先落 Message-ID 再动手**（H1）——回信失败也不会重复执行
    remember(dedupe_key(msg))

    if verb == "template":
        body = command_core.render_template(
            str((conf.get("remote") or {}).get("subject_tag") or ""))
        _safe_reply(conf, msg, "跟进模板", body)
        mail_log.record("remote_ok", command="template")
        return ("replied", "template")

    if verb == "new":
        if dry_run:
            _safe_reply(conf, msg, "新建（演练）", "dry-run：这次不会写库。")
            mail_log.record("remote_ok", command="new", mode="dry-run")
            return ("replied", "new_dry_run")
        ok_budget, why = write_budget(conf)          # M1：每小时/每天上限
        if not ok_budget:
            _safe_reply(conf, msg, "暂时不写了", why + "；稍后再发，或调 mail.json 的上限。")
            mail_log.record("remote_reject", reason="rate_limited",
                            command="new")
            return ("rejected", "rate_limited")
        try:
            pid, extra = _apply_new(db, parsed)
        except UserError as e:
            mail_log.record("remote_err", command="new", reason=e.message)
            _safe_reply(conf, msg, "新建没写成",
                        e.message + " / " + (e.hint or ""))
            return ("rejected", "new_error")
        mail_log.record("remote_ok", command="new", project=pid[:8])
        _safe_reply(conf, msg, "已新建项目",
                    "项目：" + pid[:8]
                    + " / 状态：" + (extra.get("status") or "（未填）")
                    + " / 下次跟进：" + (extra.get("next") or "（未填）")
                    + " / 操作：" + op_id(msg))
        return ("written", "new")

    if verb == "follow":
        if dry_run:
            _safe_reply(conf, msg, "跟进（演练）",
                        "dry-run：这次不会写库。 "
                        f"选择器：{parsed['key'] or '(空)'} / "
                        f"正文 {len(parsed['body'])} 字")
            mail_log.record("remote_ok", command="follow", mode="dry-run")
            return ("replied", "follow_dry_run")
        ok_budget, why = write_budget(conf)          # M1
        if not ok_budget:
            _safe_reply(conf, msg, "暂时不写了", why + "；稍后再发。")
            mail_log.record("remote_reject", reason="rate_limited",
                            command="follow")
            return ("rejected", "rate_limited")
        try:
            pid, sid, extra = _apply_followup(
                db, parsed, follow_allowed_fields(conf))
        except UserError as e:
            mail_log.record("remote_err", command="follow", reason=e.message)
            _safe_reply(conf, msg, "跟进没写成",
                        e.message + " / " + (e.hint or ""))
            return ("rejected", "follow_error")
        mail_log.record("remote_ok", command="follow", project=pid[:8],
                        snapshot=sid[:8])
        # 回信只给三项（用户定）：快照 id / 状态 / 下次跟进
        _safe_reply(conf, msg, "已记录跟进",
                    "快照：" + sid[:8]
                    + " / 状态：" + (extra.get("status") or "（未填）")
                    + " / 下次跟进：" + (extra.get("next") or "（未填）")
                    + " / 操作：" + op_id(msg))
        return ("written", "follow")
    return ("ignored", "unknown_verb")


# 新建：直接用邮件里的字段建项目（首条快照由 Database.create_project 负责）
# 字段值校验（v6.28.3）：和 GUI 编辑器用同一套（`db.validate_snapshot_fields` +
# `db.check_date_bounds`）——类型不对、选项不在列表里、日期不存在、超出日期范围，
# 一律**不写库**，把问题一次性回信给用户，让他改好重发。
# 以前 NEW 直接 create_project，SQLite 动态类型会把 "abc" 塞进金额列。
def _validate_or_raise(fields: dict) -> dict:
    from pm_workbench.core.db import check_date_bounds, validate_snapshot_fields

    cleaned, errors = validate_snapshot_fields(fields)
    errors += check_date_bounds(cleaned)
    if errors:
        detail = "；".join(f"{i}) {e}" for i, e in enumerate(errors, 1))
        raise UserError(
            f"这封邮件有 {len(errors)} 处要改（没有写进库）",
            detail + "。改好后重新发一封即可", code="MAIL-FIELD")
    return cleaned


def _apply_new(db: Any, parsed: dict) -> tuple:
    from pm_workbench.core.config import CFG

    fields = dict(parsed.get("fields") or {})
    note_field = getattr(CFG, "note_field", "")
    text = str(parsed.get("body") or "").strip()
    # 只有"用户没写 跟进记录= 这一行"时才拿正文兜底（v6.28.9）。
    # 以前无条件覆盖：显式写 `跟进记录=`（空）也会被正文填上——而正文里
    # 往往带着邮件签名，于是"跟进记录"变成了一串签名。
    if text and note_field and note_field not in fields:
        fields[note_field] = text
    if not fields:
        raise UserError("这封邮件没内容",
                        "至少写一个字段，例如 `客户=甲方`；也可以在正文里写一句", code="MAIL-EMPTY")
    # 必填字段（v6.23.3）：来自 fields.json 的 required=true，一个都没写时
    # 回落到日历 start 类别绑定的日期字段。空串/缺失都算没填。
    missing = [n for n in (getattr(CFG, "required_fields", None) or [])
               if not str(fields.get(n) or "").strip()]
    if missing:
        names = "、".join(str(CFG.labels.get(n) or n) for n in missing)
        raise UserError(
            f"这封邮件缺必填字段：{names}",
            f"远程新建至少要写：{names}；每行一个「键=值」，键用中文列名。"
            "发一封 TEMPLATE 可取回完整模板", code="MAIL-REQUIRED")
    fields = _validate_or_raise(fields)
    pid = db.create_project(changed_by="邮件远程", **fields)
    row = dict(db.get_current(pid) or {})
    status_field = getattr(CFG, "status_field", "") or "status"
    next_field = str((getattr(CFG, "timeline", {}) or {}).get("next") or "")
    return pid, {"status": str(row.get(status_field) or ""),
                 "next": str(row.get(next_field) or "") if next_field else ""}


# 真正写库：定位项目 + 追加一条快照（正文落到"跟进记录"列）
def _apply_followup(db: Any, parsed: dict,
                    allowed: "list | None" = None) -> tuple:
    from pm_workbench.core.config import CFG

    wanted = dict(parsed.get("fields") or {})
    if allowed is not None:
        bad = [k for k in wanted if k not in allowed]
        if bad:
            names = "、".join(bad)
            raise UserError(
                f"这封邮件想改的字段不允许远程写：{names}",
                "FOLLOW 只允许写：" + "、".join(allowed)
                + "；客户/金额/阶段这类主数据请回工作台改", code="MAIL-FIELD")
    key = str(parsed.get("key") or "").strip()
    if not key:
        raise UserError("没写项目", "第一行写成 `follow <8 位 id 或标题关键词>`", code="MAIL-NOTARGET")
    pid = ""
    if len(key) >= 8:
        try:
            pid = db.resolve_project_id(key)
        except Exception:
            pid = ""
    if not pid:
        found = db.find_project_by_title(key)
        pid = found["id"] if found else ""
    if not pid:
        from pm_workbench.core.search_fts import deep_search
        hits = deep_search(db, [key])["ids"]
        if len(hits) > 1:
            raise UserError(f"「{key}」匹配到 {len(hits)} 个项目",
                            "把 8 位 id 写进指令再发一次：" +
                            "、".join(x[:8] for x in hits[:5]), code="MAIL-NOTARGET")
        if not hits:
            raise UserError(f"没找到项目「{key}」", "确认标题，或改用 8 位 id", code="MAIL-NOTARGET")
        pid = hits[0]
    # 先继承当前快照的全部字段，再用邮件里给的覆盖：
    # 远程只写一句话时，其余列不能变成 NULL（那等于把客户名/金额抹了）
    from pm_workbench.core import db as db_mod
    row = db.get_current(pid)
    base = {f: (dict(row).get(f) if row is not None else None)
            for f in db_mod.SNAPSHOT_FIELDS}
    changed = dict(parsed.get("fields") or {})
    note_field = getattr(CFG, "note_field", "")
    text = str(parsed.get("body") or "").strip()
    if text and note_field not in changed:
        if not note_field:
            raise UserError("认不出「跟进记录」是哪一列",
                            "在 fields.json 里把跟进正文那列命名为约定名，"
                            "或跑 quick_config upgrade --note-field <字段名>", code="MAIL-FIELD")
        if allowed is not None and note_field not in allowed:
            raise UserError(
                f"正文写的「{note_field}」不在允许远程写的字段里",
                "FOLLOW 只允许写：" + "、".join(allowed), code="MAIL-FIELD")
        changed[note_field] = text
    if not changed:
        raise UserError("这封邮件没内容", "正文写一句跟进内容，或按模板逐字段写", code="MAIL-EMPTY")
    fields = _validate_or_raise({**base, **changed})
    sid = db.add_snapshot(pid, changed_by="邮件远程", **fields)
    row = db.get_current(pid)
    cur = dict(row) if row is not None else {}      # sqlite3.Row 没有 .get
    status_field = getattr(CFG, "status_field", "") or "status"
    next_field = str((getattr(CFG, "timeline", {}) or {}).get("next") or "")
    return pid, sid, {"status": str(cur.get(status_field) or ""),
                      "next": str(cur.get(next_field) or "") if next_field else ""}


# 处理一轮：取未读 → 逐封处理；返回摘要
def run_once(conf: dict, limit: int = 20, dry_run: bool = True,
             factory: "Any | None" = None, db: "Any | None" = None) -> dict:
    c = conf.get("remote") or {}
    if not c.get("enabled"):
        return {"skipped": True, "reason": "remote.enabled=false"}
    # 先抢锁再开库：已经有一轮在跑时，连数据库都不碰
    lock = acquire_lock()
    if lock is None:
        return {"skipped": True, "reason": "busy",
                "processed": 0, "remaining": 0, "actions": []}
    own_db = db is None
    if own_db:
        from pm_workbench.core.config import BASE_DIR
        from pm_workbench.core.db import Database
        db = Database(os.path.join(BASE_DIR, conf_db_name()))
    prune_seen()
    seen = seen_ids()
    done: list = []
    remaining = 0
    try:
        conn = inbox_core.connect(conf, factory)
        try:
            # 上一轮没发出去的回执，先补发（补不上就留着，下一轮再来）。
            # 放在连上之后：补发成功也要 APPEND 一份进 processed_folder（v6.28.7）
            try:
                sent_backlog, left_backlog = outbox.flush(conf)
                if sent_backlog or left_backlog:
                    mail_log.record("reply_flush", sent=sent_backlog,
                                    pending=left_backlog)
            except Exception:               # 队列坏了不能拖累收信
                pass
            # 一个连接走完：取未读（按 UID 升序 = 收信时间正序）→ 逐封处理 → 数剩余
            tag = str((conf.get("remote") or {}).get("subject_tag") or "").strip()
            mails = inbox_core.fetch_unread(conf, limit, factory, conn=conn,
                                            subject=tag)
            for msg in mails:
                hid = dedupe_key(msg)
                if hid and hid in seen:
                    # 处理过但上次归档没成功（COPY/STORE 抛错）时这封会一直留在
                    # 未读里，靠去重跳过就永远清不掉。这里补一次归档。
                    inbox_core.mark_done(conf, str(msg.get("uid")), conn)
                    continue
                action, reason = handle(db, conf, msg, dry_run)
                if hid:
                    # 同一轮里再来一封同 Message-ID（重投/多副本）时要当场认出，
                    # 不能等下一轮——seen 是本轮开始时读的快照（v6.28.7）
                    seen.add(hid)
                if action != "ignored":
                    inbox_core.mark_done(conf, str(msg.get("uid")), conn)
                done.append((action, reason))
            remaining = inbox_core.count_unseen(conn, tag)
        finally:
            inbox_core.close(conn)
    except UserError as e:
        # 连不上 / 选不了夹 / 配置不全：**必须留痕**（v6.25.2）。以前这类错误
        # 只往终端抛，`mail log` 里一条都没有——用户排障时等于瞎。
        mail_log.record("remote_err", level="ERROR", stage="connect",
                        reason=e.message)
        raise
    except Exception as e:
        mail_log.record("remote_err", level="ERROR", stage="round",
                        reason=type(e).__name__, error=str(e)[:200])
        raise
    finally:
        if own_db and db is not None:
            db.close()
        release_lock(lock)
    mail_log.record("remote_round", processed=len(done),
                    remaining=remaining, dry_run=bool(dry_run))
    return {"skipped": False, "processed": len(done),
            "actions": done, "dry_run": dry_run, "remaining": remaining}


# 常驻：每 interval 分钟跑一轮；rounds 给测试用（None = 一直跑）
def watch(conf: dict, interval: int = 30, limit: int = 20,
          dry_run: bool = True, rounds: "int | None" = None,
          sleep: Any = None, factory: "Any | None" = None,
          on_round: Any = None, heartbeat: Any = None) -> None:
    import time as _time
    wait = max(1, int(interval)) * 60
    sleeper = sleep or _time.sleep
    count = 0
    while rounds is None or count < rounds:
        if heartbeat:
            heartbeat()          # 常驻槽位心跳：另一个 watch 靠它判断还活着
        # 一轮失败不许把常驻打死（v6.25.2）：网络抖动、服务器偶发 BAD、
        # 邮箱被别的客户端占着，都可能抛一次；记一笔，下一轮照常再试。
        # 失败原因交给 on_round 打印，用户能看到"这轮为什么没动"。
        try:
            result = run_once(conf, limit=limit, dry_run=dry_run,
                              factory=factory)
        except Exception as e:               # 捕获面故意放最大：常驻不能死
            result = {"skipped": True, "reason": "error",
                      "error": f"{type(e).__name__}: {e}",
                      "processed": 0, "remaining": 0, "actions": []}
            mail_log.record("remote_round", level="ERROR",
                            reason=type(e).__name__)
        count += 1
        if on_round:
            on_round(result)
        if rounds is not None and count >= rounds:
            break
        sleeper(wait)


def conf_db_name() -> str:
    from pm_workbench.core.config import CFG
    return CFG.db_name
