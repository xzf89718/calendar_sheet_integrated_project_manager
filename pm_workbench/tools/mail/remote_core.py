# -*- coding: utf-8 -*-
# 职责：邮件远程操作的编排层——身份校验、执行两个命令（模板 / 跟进）、生成回信。
# 对外入口：admit()、handle()、run_once()。
# 依赖：command_core（解析）、inbox_core（收信）、mail_core（发信）、mail_log（流水账）、
#   core.config（CFG）、core.db（Database）。
# 约束：白名单外**连回信都不发**；口令错/字段错回信说明；先落 Message-ID 再回信，
#   回信失败不会导致重复执行；`dry-run` 下不写库；日志不记正文。
import hmac
import os
from typing import Any

from pm_workbench.core import diag
from pm_workbench.core.errors import UserError
from pm_workbench.tools.mail import command_core, inbox_core, mail_core, mail_log

SEEN_FILE = "mail-remote-seen.txt"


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


def remember(msg_id: str) -> None:
    path = seen_path()
    if not path or not msg_id:
        return
    try:
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(mail_log.hash_id(msg_id) + "\n")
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
    sender = str(msg.get("from") or "").lower()
    allowed = [str(x).lower() for x in (c.get("allowed_senders") or [])]
    if not allowed or sender not in allowed:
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


# 口令校验：配置里的 token 与邮件里的 `口令=` 比对（常量时间）
def check_token(msg: dict, parsed: dict, conf: dict) -> bool:
    want = str((conf.get("remote") or {}).get("token") or "")
    if not want:
        return False
    got = str(parsed.get("token") or "")
    return bool(got) and hmac.compare_digest(got, want)


# 回信：挂在原邮件下（Re: + In-Reply-To）
def reply(conf: dict, msg: dict, subject: str, body: str) -> str:
    sender = str(msg.get("from") or "")
    msg_id = str(msg.get("message_id") or "")
    tag = str((conf.get("remote") or {}).get("subject_tag") or "").strip()
    head = f"{tag} {subject}" if tag else subject
    return mail_core.send(head, body, conf, to=[sender] if sender else None,
                          in_reply_to=msg_id or None,
                          references=msg_id or None)


# 处理一封邮件：返回 (动作, 说明)，用于终端输出与日志
def handle(db: Any, conf: dict, msg: dict, dry_run: bool) -> tuple:
    ok, reason = admit(msg, conf)
    if not ok:
        mail_log.record("remote_reject", reason=reason,
                        message_id=mail_log.hash_id(msg.get("message_id")),
                        sender=msg.get("from"))
        return ("ignored", reason)
    tag = str((conf.get("remote") or {}).get("subject_tag") or "").strip()
    parsed = command_core.parse(msg.get("body") or "",
                                subject=str(msg.get("subject") or ""), tag=tag)
    if not check_token(msg, parsed, conf):
        mail_log.record("remote_reject", reason="bad_token",
                        message_id=mail_log.hash_id(msg.get("message_id")))
        reply(conf, msg, "口令不对", "口令不对，指令没有执行。\n"
              "请按模板最后一行 `口令=…` 的格式再发一次。")
        remember(str(msg.get("message_id") or ""))
        return ("rejected", "bad_token")
    if parsed["errors"]:
        reply(conf, msg, "指令没看懂", "\n".join(parsed["errors"]))
        remember(str(msg.get("message_id") or ""))
        mail_log.record("remote_err", reason="parse",
                        message_id=mail_log.hash_id(msg.get("message_id")))
        return ("rejected", "parse")
    verb = parsed["verb"]
    commands = (conf.get("remote") or {}).get("commands") or {}
    if not commands.get(verb, False):
        reply(conf, msg, f"命令未启用：{verb}",
              "这条命令现在是关的（mail.json 的 remote.commands）。"
              "目前只开了 template 和 new。")
        remember(str(msg.get("message_id") or ""))
        mail_log.record("remote_reject", reason="disabled:" + verb)
        return ("rejected", "disabled")

    if verb == "template":
        body = command_core.render_template()
        reply(conf, msg, "跟进模板", body)
        remember(str(msg.get("message_id") or ""))
        mail_log.record("remote_ok", command="template")
        return ("replied", "template")

    if verb == "new":
        if dry_run or str((conf.get("remote") or {}).get("mode")) != "apply":
            reply(conf, msg, "新建（演练）",
                  "dry-run：这次不会写库。",
                  )
            remember(str(msg.get("message_id") or ""))
            mail_log.record("remote_ok", command="new", mode="dry-run")
            return ("replied", "new_dry_run")
        try:
            pid, extra = _apply_new(db, parsed)
        except UserError as e:
            reply(conf, msg, "新建没写成",
                  e.message + " / " + (e.hint or ""))
            mail_log.record("remote_err", command="new", reason=e.message)
            return ("rejected", "new_error")
        reply(conf, msg, "已新建项目",
              "项目：" + pid[:8]
              + " / 状态：" + (extra.get("status") or "（未填）")
              + " / 下次跟进：" + (extra.get("next") or "（未填）"))
        remember(str(msg.get("message_id") or ""))
        mail_log.record("remote_ok", command="new", project=pid[:8])
        return ("written", "new")

    if verb == "follow":
        if dry_run or str((conf.get("remote") or {}).get("mode")) != "apply":
            reply(conf, msg, "跟进（演练）",
                  "dry-run：这次不会写库。\n"
                  f"项目选择器：{parsed['key'] or '(空)'}\n"
                  f"正文长度：{len(parsed['body'])} 字")
            remember(str(msg.get("message_id") or ""))
            mail_log.record("remote_ok", command="follow", mode="dry-run")
            return ("replied", "follow_dry_run")
        try:
            pid, sid, extra = _apply_followup(db, parsed)
        except UserError as e:
            reply(conf, msg, "跟进没写成", e.message + "\n" + (e.hint or ""))
            mail_log.record("remote_err", command="follow",
                            reason=e.message)
            return ("rejected", "follow_error")
        # 回信只给三项（用户定）：快照 id / 状态 / 下次跟进
        reply(conf, msg, "已记录跟进",
              f"快照：{sid[:8]}\n"
              f"状态：{extra.get('status') or '（未填）'}\n"
              f"下次跟进：{extra.get('next') or '（未填）'}")
        remember(str(msg.get("message_id") or ""))
        mail_log.record("remote_ok", command="follow", project=pid[:8],
                        snapshot=sid[:8])
        return ("written", "follow")
    return ("ignored", "unknown_verb")


# 新建：直接用邮件里的字段建项目（首条快照由 Database.create_project 负责）
def _apply_new(db: Any, parsed: dict) -> tuple:
    from pm_workbench.core.config import CFG

    fields = dict(parsed.get("fields") or {})
    note_field = getattr(CFG, "note_field", "")
    text = str(parsed.get("body") or "").strip()
    if text and note_field:
        fields[note_field] = text
    if not fields:
        raise UserError("这封邮件没内容",
                        "至少写一个字段，例如 `客户=甲方`；也可以在正文里写一句")
    pid = db.create_project(changed_by="邮件远程", **fields)
    row = dict(db.get_current(pid) or {})
    status_field = getattr(CFG, "status_field", "") or "status"
    next_field = str((getattr(CFG, "timeline", {}) or {}).get("next") or "")
    return pid, {"status": str(row.get(status_field) or ""),
                 "next": str(row.get(next_field) or "") if next_field else ""}


# 真正写库：定位项目 + 追加一条快照（正文落到"跟进记录"列）
def _apply_followup(db: Any, parsed: dict) -> tuple:
    from pm_workbench.core.config import CFG

    key = str(parsed.get("key") or "").strip()
    if not key:
        raise UserError("没写项目", "第一行写成 `follow <8 位 id 或标题关键词>`")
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
                            "、".join(x[:8] for x in hits[:5]))
        if not hits:
            raise UserError(f"没找到项目「{key}」", "确认标题，或改用 8 位 id")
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
    if text and note_field:
        changed[note_field] = text
    if not changed:
        raise UserError("这封邮件没内容", "正文写一句跟进内容，或按模板逐字段写")
    fields = {**base, **changed}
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
    own_db = db is None
    if own_db:
        from pm_workbench.core.config import BASE_DIR
        from pm_workbench.core.db import Database
        db = Database(os.path.join(BASE_DIR, conf_db_name()))
    seen = seen_ids()
    done: list = []
    remaining = 0
    try:
        conn = inbox_core.connect(conf, factory)
        try:
            # 一个连接走完：取未读（按 UID 升序 = 收信时间正序）→ 逐封处理 → 数剩余
            tag = str((conf.get("remote") or {}).get("subject_tag") or "").strip()
            mails = inbox_core.fetch_unread(conf, limit, factory, conn=conn,
                                            subject=tag)
            for msg in mails:
                hid = mail_log.hash_id(msg.get("message_id"))
                if hid and hid in seen:
                    continue
                action, reason = handle(db, conf, msg, dry_run)
                if action != "ignored":
                    inbox_core.mark_done(conf, str(msg.get("uid")), conn)
                done.append((action, reason))
            remaining = inbox_core.count_unseen(conn)
        finally:
            inbox_core.close(conn)
    finally:
        if own_db and db is not None:
            db.close()
    mail_log.record("remote_round", processed=len(done),
                    remaining=remaining, dry_run=bool(dry_run))
    return {"skipped": False, "processed": len(done),
            "actions": done, "dry_run": dry_run, "remaining": remaining}


# 常驻：每 interval 分钟跑一轮；rounds 给测试用（None = 一直跑）
def watch(conf: dict, interval: int = 30, limit: int = 20,
          dry_run: bool = True, rounds: "int | None" = None,
          sleep: Any = None, factory: "Any | None" = None,
          on_round: Any = None) -> None:
    import time as _time
    wait = max(1, int(interval)) * 60
    sleeper = sleep or _time.sleep
    count = 0
    while rounds is None or count < rounds:
        result = run_once(conf, limit=limit, dry_run=dry_run, factory=factory)
        count += 1
        if on_round:
            on_round(result)
        if rounds is not None and count >= rounds:
            break
        sleeper(wait)


def conf_db_name() -> str:
    from pm_workbench.core.config import CFG
    return CFG.db_name
