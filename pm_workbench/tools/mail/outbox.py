# -*- coding: utf-8 -*-
# 职责：回执队列（v6.27.1）——写库成功、但"回信"发不出去时，把该回什么留在本机，
#   下一轮先补发。没有它的话 SMTP 失败一次就等于"库改了、邮件已读、用户什么都没收到"。
# 对外入口：enqueue()、pending()、count()、flush()。
# 依赖：mail_core.send（发信）、mail_log（流水账）、core.diag（日志目录）。
# 约束：只落本机 logs/mail-outbox.jsonl（.gitignore，含项目 id 前 8 位，**不进流水账**）；
#   同一条回执按 (收件人 + 主题 + 原信 Message-ID) 去重；重试 5 次或超过 48 小时
#   就丢弃并记一条 ERROR（不能无限重试把队列撑大）；写盘用临时文件 + os.replace。
import hashlib
import json
import os
from datetime import datetime, timedelta

import pm_workbench.core.diag as diag
from pm_workbench.tools.mail import mail_log

OUTBOX_NAME = "mail-outbox.jsonl"
MAX_ATTEMPTS = 5
MAX_AGE_HOURS = 48


def _path() -> "str | None":
    folder = diag.log_dir()
    return os.path.join(folder, OUTBOX_NAME) if folder else None


def _read() -> list:
    path = _path()
    if not path or not os.path.exists(path):
        return []
    items: list = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                if isinstance(item, dict) and item.get("to"):
                    items.append(item)
    except OSError:
        return []
    return items


def _write(items: list) -> None:
    path = _path()
    if not path:
        return
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            for item in items:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")
        os.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass


def _id(entry: dict) -> str:
    seed = "|".join([str(entry.get("to") or ""),
                     str(entry.get("subject") or ""),
                     str(entry.get("in_reply_to") or "")])
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]


# 攒一条回执：同一条（同收件人 + 同主题 + 同原信）只留最新的一份
def enqueue(conf: dict, msg: dict, subject: str, body: str) -> bool:
    from pm_workbench.tools.mail import mail_core

    from pm_workbench.tools.mail import command_core

    sender = str(msg.get("from") or "")
    if not sender:
        return False
    tag = str((conf.get("remote") or {}).get("subject_tag") or "").strip()
    mid = str(msg.get("message_id") or "").strip()
    # 与 reply() 用同一套标题/引用链：补发出去也要挂在原会话下面
    head = command_core.reply_subject(tag, subject, bool(mid))
    entry = {
        "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "to": sender,
        "subject": head,
        "body": body,
        "in_reply_to": mid,
        "references": command_core.references_chain(msg),
        "attempts": 0,
        "last_error": "",
    }
    entry["id"] = _id(entry)
    items = [x for x in _read() if x.get("id") != entry["id"]]
    items.append(entry)
    _write(items)
    mail_log.record("reply_queued", to_count=1)
    return True


def pending() -> list:
    return _read()


def count() -> int:
    return len(_read())


# 过期或试够次数：丢弃并记账（不清掉就永远卡在队列里）
def _expired(item: dict, now: datetime) -> bool:
    if int(item.get("attempts") or 0) >= MAX_ATTEMPTS:
        return True
    try:
        born = datetime.strptime(str(item.get("ts")), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return False
    return now - born > timedelta(hours=MAX_AGE_HOURS)


# 补发：返回 (这次发出去几条, 还剩下几条)
def flush(conf: dict, limit: int = 20) -> tuple:
    from pm_workbench.tools.mail import inbox_core, mail_core

    items = _read()
    if not items:
        return (0, 0)
    if not str(conf.get("password") or ""):
        # 授权码都没取到：这不是"试了一次失败"，别把重试次数烧光
        return (0, len(items))
    now = datetime.now()
    sent = 0
    left: list = []
    for index, item in enumerate(items):
        if index >= max(1, int(limit)):
            left.append(item)
            continue
        if _expired(item, now):
            mail_log.record("reply_drop", level="ERROR",
                            attempts=int(item.get("attempts") or 0),
                            reason=str(item.get("last_error") or "expired")[:40])
            continue
        try:
            out = mail_core.compose(
                str(item.get("subject") or ""),
                str(item.get("body") or ""), conf,
                to=[str(item.get("to") or "")],
                in_reply_to=item.get("in_reply_to") or None,
                references=(item.get("references")
                            or item.get("in_reply_to") or None))
            mail_core.deliver(out, conf)
            folder = str((conf.get("remote") or {}).get("processed_folder") or "")
            inbox_core.append_copy(conf, folder, out.as_bytes())
        except Exception as e:
            item["attempts"] = int(item.get("attempts") or 0) + 1
            item["last_error"] = type(e).__name__
            if _expired(item, now):          # 这一轮正好试到上限：当场丢
                mail_log.record("reply_drop", level="ERROR",
                                attempts=item["attempts"],
                                reason=type(e).__name__)
                continue
            left.append(item)
            mail_log.record("reply_retry", level="WARN",
                            attempts=item["attempts"],
                            reason=type(e).__name__)
        else:
            sent += 1
            mail_log.record("reply_retry_ok")
    _write(left)
    return (sent, len(left))
