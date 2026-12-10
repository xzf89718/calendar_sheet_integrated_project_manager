# -*- coding: utf-8 -*-
"""邮件远程操作：收信骨架、身份校验、主题三件套、两个命令。

钉住六件事：
① 收信只走 TLS（明文 IMAP 直接拒绝）；
② 主题必须是「标记 + 动作 + 口令」三件套；口令固定 16 位，正文里不再放口令；
③ 三道身份关：白名单（外人不回信）、口令、收件人；转发/自动回复/列表一律丢；
   共享邮箱里没标记的厂家来信**静默忽略**（绝不回信）；
④ `TEMPLATE` 回信的字段清单来自 fields.json；`NEW` 才写库，dry-run 不写；
⑤ 先落 Message-ID 再回信：同一封重放不会重复处理；
⑥ 常驻每轮报「本次 N / 还有 M」。
"""
import imaplib
import json

import pytest

import conftest
import pm_workbench.core.config as config
import pm_workbench.core.db as db_mod
from pm_workbench.core.errors import UserError
from pm_workbench.tools.mail import command_core, inbox_core, mail_core
from pm_workbench.tools.mail import remote_core

TAG = "pm_workbench"
TOKEN = "t" * 16         # v6.24.0 起口令固定 16 位


@pytest.fixture()
def cfg(tmp_path, monkeypatch):
    data = conftest.minimal_config_data()
    p = tmp_path / "fields.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    c = config.Config(path=str(p))
    conftest._patch_cfg(monkeypatch, c)
    return c


@pytest.fixture()
def logs(tmp_path, monkeypatch):
    folder = tmp_path / "logs"
    folder.mkdir()
    monkeypatch.setattr(remote_core.diag, "log_dir", lambda: str(folder))
    return folder


def _conf(**remote):
    data = {"protocol": "imap", "host": "imap.example.com", "port": 993,
            "user": "me@example.com", "password": "码",
            "password_source": "file",
            "smtp_host": "smtp.example.com", "smtp_port": 465, "tls": "ssl",
            "to": ["me@example.com"], "from": "me@example.com",
            "prefix": "[T]",
            "remote": {"enabled": True, "mode": "dry-run",
                       "mailbox": "me@example.com",
                       "allowed_senders": ["boss@example.com"],
                       "token": TOKEN, "subject_tag": TAG,
                       "commands": {"template": True, "new": True,
                                    "follow": False, "list": False},
                       "folder": "INBOX", "processed_folder": "pm_workbench"}}
    data["remote"].update(remote)
    return data


def _apply_conf(**remote):
    return _conf(mode="apply", **remote)


def _msg(**over):
    base = {"uid": "1", "message_id": "<abc@example.com>",
            "from": "boss@example.com", "to": "me@example.com", "cc": "",
            "subject": f"{TAG} TEMPLATE {TOKEN}", "body": "",
            "auto_submitted": "", "precedence": "", "list_id": "",
            "resent_from": "", "authentication_results": ""}
    base.update(over)
    return base


# ---------- 收信：只走 TLS ----------
def test_plain_imap_is_refused():
    conf = _conf()
    conf["tls"] = "none"
    with pytest.raises(UserError) as ei:
        inbox_core.connect(conf)
    assert "不允许明文连接" in ei.value.message


def test_starttls_uses_ssl_context(monkeypatch):
    used = {}

    class FakeConn:
        def starttls(self, ssl_context=None):
            used["tls"] = bool(ssl_context)

        def login(self, user, password):
            used["login"] = True

        def select(self, folder, readonly=False):
            used["folder"] = folder

    conf = _conf()
    conf["tls"] = "starttls"
    conf["port"] = 143
    inbox_core.connect(conf, factory=lambda *a, **k: FakeConn())
    assert used == {"tls": True, "login": True, "folder": "INBOX"}


def test_fetch_uses_subject_criteria(logs):
    """主题过滤下推给 IMAP：厂家来信连正文都不拉。"""
    seen = {}

    class Fake:
        def login(self, *a):
            return ("OK", [b""])

        def select(self, *a, **k):
            return ("OK", [b""])

        def uid(self, cmd, *args):
            if cmd == "SEARCH":
                seen["criteria"] = args[-1]
            return ("OK", [b""])

        def close(self):
            return ("OK", [b""])

        def logout(self):
            return ("BYE", [b""])

    inbox_core.fetch_unread(_conf(), 5, conn=Fake(), subject=TAG)
    assert "SUBJECT" in str(seen["criteria"])
    assert TAG in str(seen["criteria"])


# ---------- 主题四段：标记 / 动作 / 口令 / 标识 ----------
def test_subject_has_tag_verb_token_ident():
    assert command_core.parse_subject(f"{TAG} NEW {TOKEN} 甲方报价单", TAG) == \
        ("new", TOKEN, "甲方报价单", "")
    assert command_core.parse_subject(f"{TAG} NEW {TOKEN}", TAG) == \
        ("new", TOKEN, "", "")


def test_subject_without_token_is_rejected():
    verb, token, _ident, err = command_core.parse_subject(f"{TAG} NEW", TAG)
    assert verb == "" and token == ""
    assert "少了口令" in err


def test_token_must_be_exactly_16():
    err = command_core.parse_subject(f"{TAG} NEW short", TAG)[3]
    assert "16" in err
    assert command_core.parse_subject(f"{TAG} NEW " + "x" * 8, TAG)[3]
    assert command_core.parse_subject(f"{TAG} NEW " + "x" * 15, TAG)[3]
    assert command_core.parse_subject(f"{TAG} NEW " + "x" * 17, TAG)[3]
    assert command_core.parse_subject(
        f"{TAG} NEW " + "x" * command_core.TOKEN_LEN, TAG)[3] == ""


def test_subject_tag_case_insensitive_and_brackets():
    for subject in (f"PM_WORKBENCH new {TOKEN}",
                    f"[{TAG}] new {TOKEN}",
                    f"【{TAG}】new {TOKEN}"):
        assert command_core.parse_subject(subject, TAG)[:2] == ("new", TOKEN)


def test_follow_key_comes_from_body_first_line():
    parsed = command_core.parse("3f9a12cd\n上周已发报价",
                                subject=f"{TAG} FOLLOW {TOKEN}", tag=TAG)
    assert parsed["verb"] == "follow" and parsed["key"] == "3f9a12cd"
    assert parsed["body"] == "上周已发报价"


def test_body_token_no_longer_needed(cfg):
    """正文里写不写口令都行；口令只认主题。"""
    parsed = command_core.parse("客户=甲方", subject=f"{TAG} NEW {TOKEN}",
                                tag=TAG)
    assert parsed["token"] == TOKEN
    assert parsed["fields"].get("customer") == "甲方"


def test_unknown_field_is_reported(cfg):
    parsed = command_core.parse("不存在的列=1", subject=f"{TAG} NEW {TOKEN}",
                                tag=TAG)
    assert any("不认识的字段" in e for e in parsed["errors"])


def test_template_uses_subject_and_lists_fields(cfg):
    text = command_core.render_template()
    assert "pm_workbench NEW <你的口令>" in text
    assert "FOLLOW 与 LIST 暂不开放" in text
    assert "客户" in text                # 中文列名来自 fields.json
    assert "口令=" not in text           # 正文不再要口令


def test_template_lines_all_have_equals(cfg):
    """每个字段一行都要有 `=`；解释/可选值全在开头，不混进字段行。"""
    text = command_core.render_template()
    head, _, field_block = text.partition("—— 下面每行填在等号后面")
    assert field_block, "应该有字段清单"
    keys = [ln for ln in field_block.splitlines()[1:] if ln.strip()]
    assert keys, "模板里应该有字段行"
    assert all("=" in ln for ln in keys), keys


def test_template_shows_fields_json_defaults(cfg):
    """有 default 才填在等号后面；没有就是空的（类型提示挪到开头）。"""
    text = command_core.render_template()
    assert "开始日期=2026-01-01" in text      # conftest 最小配置的 default
    fields = [ln for ln in text.split("—— 下面每行")[1].splitlines()
              if ln.strip()]
    status_line = next(ln for ln in fields if ln.startswith("状态="))
    assert status_line == "状态="             # 没有 default → 留空
    assert "YYYY-MM-DD" not in text.split("—— 下面")[1]   # 字段行里不带占位
    assert "状态：进行中 / 赢单 / 输单" in text            # 选项写在开头


def test_template_uses_configured_tag(cfg):
    """回信里的示例主题要用你自己的 remote.subject_tag，不许写死。"""
    text = command_core.render_template("【跟进】")
    assert text.splitlines()[0].startswith("主题：【跟进】 NEW")
    assert "pm_workbench NEW" not in text


def test_template_marks_required_fields(cfg):
    """必填字段写在开头（不压在字段清单底部）。"""
    text = command_core.render_template()
    assert "必填：开始日期" in text
    assert text.index("必填：") < text.index("—— 下面每行")


# ---------- 身份校验 ----------
def test_sender_not_in_allowlist_is_ignored(cfg, logs):
    ok, reason = remote_core.admit(_msg(**{"from": "stranger@evil.com"}),
                                   _conf())
    assert (ok, reason) == (False, "not_allowed")


def test_vendor_mail_without_tag_is_silently_ignored(cfg, logs, monkeypatch):
    replies = []
    monkeypatch.setattr(remote_core, "reply",
                        lambda *a, **k: replies.append(a))
    action, reason = remote_core.handle(
        None, _conf(), _msg(subject="【某某厂家】12月报价单", body="报价单正文"),
        dry_run=False)
    assert (action, reason) == ("ignored", "no_tag")
    assert replies == []


def test_forwarded_and_auto_mail_dropped(cfg, logs):
    conf = _conf()
    assert remote_core.admit(_msg(resent_from="x@y.z"), conf)[1] == "forwarded"
    body = "---------- Forwarded message ----------\nX"
    assert remote_core.admit(_msg(body=body), conf)[1] == "forwarded"
    assert remote_core.admit(_msg(auto_submitted="auto-replied"), conf)[1] == "auto"
    assert remote_core.admit(_msg(list_id="<list>"), conf)[1] == "list"
    assert remote_core.admit(
        _msg(authentication_results="dkim=fail header.d=evil"), conf
    )[1] == "auth_dkim"
    assert remote_core.admit(
        _msg(authentication_results="dmarc=fail header.from=evil"), conf
    )[1] == "auth_dmarc"


def test_recipient_must_be_our_mailbox(cfg, logs):
    conf = _conf()
    assert remote_core.admit(_msg(to="someone@else.com"), conf)[1] == "wrong_recipient"
    assert remote_core.admit(_msg(to="", cc="me@example.com"), conf)[0] is True


def test_token_mismatch_replies(cfg, logs, monkeypatch):
    sent = []
    monkeypatch.setattr(remote_core, "reply",
                        lambda conf, msg, subj, body, conn=None: sent.append(subj))
    action, reason = remote_core.handle(
        None, _conf(), _msg(subject=f"{TAG} TEMPLATE wrongtoken"), dry_run=True)
    assert (action, reason) == ("rejected", "bad_token")
    assert sent == ["口令不对"]


def test_reply_subject_carries_tag(cfg, logs, monkeypatch):
    sent = {}
    monkeypatch.setattr(remote_core.mail_core, "deliver",
                        lambda m, c=None: sent.setdefault("msg", m) or "ok")
    monkeypatch.setattr(inbox_core, "append_copy",
                        lambda conf, folder, raw: "skipped")
    remote_core.reply(_conf(), _msg(), "跟进模板", "正文")
    # 挂在原会话里，不是新信
    assert sent["msg"]["Subject"] == f"[T] Re: {TAG} 跟进模板"


def test_reply_sets_in_reply_to_and_references(cfg, logs, monkeypatch):
    """回信要指向原信：In-Reply-To = 原 Message-ID，References = 原链 + 原信。"""
    seen = {}
    monkeypatch.setattr(remote_core.mail_core, "deliver",
                        lambda m, c=None: seen.setdefault("msg", m) or "ok")
    monkeypatch.setattr(inbox_core, "append_copy",
                        lambda conf, folder, raw: "skipped")
    msg = _msg(message_id="<abc@x>")
    msg["references"] = "<root@x>"
    remote_core.reply(_conf(), msg, "已新建项目", "正文")
    assert seen["msg"]["In-Reply-To"] == "<abc@x>"
    assert seen["msg"]["References"] == "<root@x> <abc@x>"


def test_reply_without_message_id_is_not_threaded(cfg, logs, monkeypatch):
    """原信没有 Message-ID 时没法串会话：不加 Re:，也不伪造 In-Reply-To。"""
    seen: dict = {}
    monkeypatch.setattr(remote_core.mail_core, "deliver",
                        lambda m, c=None: seen.setdefault("msg", m) or "ok")
    monkeypatch.setattr(inbox_core, "append_copy",
                        lambda conf, folder, raw: "skipped")
    msg = {"from": "boss@example.com", "message_id": "", "subject": "x"}
    remote_core.reply(_conf(), msg, "跟进模板", "正文")
    assert seen["msg"]["Subject"] == f"[T] {TAG} 跟进模板"
    assert seen["msg"]["In-Reply-To"] is None


# ---------- 端到端（假 IMAP） ----------
def _subject_of(mail: dict) -> str:
    raw = mail.get("raw") or b""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    for line in str(raw).splitlines():
        if line.lower().startswith("subject:"):
            return line.split(":", 1)[1].strip()
    return ""


class FakeIMAP:
    def __init__(self, mails):
        self.mails = mails
        self.copied = []
        self.removed = set()
        self.seen: set = set()
        self.events: list = []

    def login(self, user, password):
        return ("OK", [b""])

    def select(self, folder, readonly=False):
        return ("OK", [b"1"])

    def uid(self, cmd, *args):
        if cmd == "SEARCH":
            criteria = str(args[-1])
            # 服务端 SEARCH 的语义：带 SUBJECT 条件时只回主题含标记的（大小写不敏感）
            want_tag = "SUBJECT" in criteria.upper()
            left = []
            for m in self.mails:
                if m["uid"] in self.removed:
                    continue
                if want_tag and TAG.lower() not in _subject_of(m).lower():
                    continue
                left.append(m)
            return ("OK", [b" ".join(m["uid"].encode() for m in left)])
        if cmd == "FETCH":
            uid = args[0].decode() if isinstance(args[0], bytes) else str(args[0])
            for m in self.mails:
                if m["uid"] == uid:
                    return ("OK", [(b"1", m["raw"])])
            return ("OK", [])
        if cmd == "COPY":
            self.copied.append(args[1])
            uid = args[0].decode() if isinstance(args[0], bytes) else str(args[0])
            self.events.append(("COPY", uid))
            return ("OK", [b""])
        if cmd == "STORE":
            uid = args[0].decode() if isinstance(args[0], bytes) else str(args[0])
            flags = " ".join(str(x) for x in args[2:])
            if "\\Seen" in flags and "Deleted" not in flags:
                self.seen.add(uid)
                self.events.append(("SEEN", uid))
            if "Deleted" in flags:
                self.removed.add(uid)
            return ("OK", [b""])
        return ("OK", [b""])

    def create(self, name):
        return ("OK", [b""])

    def expunge(self):
        return ("OK", [b""])

    def close(self):
        return ("OK", [b""])

    def logout(self):
        return ("BYE", [b""])


def _raw(sender, body, subject, to="me@example.com", msg_id="<e2e@x>"):
    return (f"From: {sender}\r\nTo: {to}\r\nSubject: {subject}\r\n"
            f"Message-ID: {msg_id}\r\n"
            f"Content-Type: text/plain; charset=utf-8\r\n\r\n{body}"
            ).encode("utf-8")


def _db(tmp_path, cfg, name="t.db"):
    return db_mod.Database(str(tmp_path / name))


def test_run_once_replies_to_template_and_never_writes(tmp_path, cfg, logs,
                                                       monkeypatch):
    fake = FakeIMAP([{"uid": "7",
                      "raw": _raw("boss@example.com", "正文随便",
                                  f"{TAG} TEMPLATE {TOKEN}")}])
    monkeypatch.setattr(inbox_core, "connect", lambda c, f=None: fake)
    replies = []
    monkeypatch.setattr(remote_core, "reply",
                        lambda conf, msg, subj, body, conn=None: replies.append((subj, body)))
    db = _db(tmp_path, cfg)
    try:
        result = remote_core.run_once(_conf(), limit=5, dry_run=True, db=db)
    finally:
        db.close()
    assert result["processed"] == 1
    assert replies and replies[0][0] == "跟进模板"
    assert "pm_workbench NEW <你的口令>" in replies[0][1]
    assert "pm_workbench" in fake.copied       # 挪进已处理夹


def test_run_once_skips_seen_message(tmp_path, cfg, logs, monkeypatch):
    raw = _raw("boss@example.com", "", f"{TAG} TEMPLATE {TOKEN}")
    fake = FakeIMAP([{"uid": "7", "raw": raw}])
    monkeypatch.setattr(inbox_core, "connect", lambda c, f=None: fake)
    replies = []
    monkeypatch.setattr(remote_core, "reply",
                        lambda conf, msg, subj, body, conn=None: replies.append(subj))
    db = _db(tmp_path, cfg, "t2.db")
    try:
        remote_core.run_once(_conf(), limit=5, dry_run=True, db=db)
        assert len(replies) == 1
        result = remote_core.run_once(_conf(), limit=5, dry_run=True, db=db)
    finally:
        db.close()
    assert result["processed"] == 0
    assert len(replies) == 1


def test_run_once_reports_remaining(tmp_path, cfg, logs, monkeypatch):
    raws = [{"uid": str(i),
             "raw": _raw("boss@example.com", "",
                         f"{TAG} TEMPLATE {TOKEN}", msg_id=f"<m{i}@x>")}
            for i in (1, 2, 3)]
    fake = FakeIMAP(raws)
    monkeypatch.setattr(inbox_core, "connect", lambda c, f=None: fake)
    monkeypatch.setattr(remote_core, "reply", lambda *a, **k: None)
    db = _db(tmp_path, cfg, "r.db")
    try:
        result = remote_core.run_once(_conf(), limit=2, dry_run=True, db=db)
    finally:
        db.close()
    assert result["processed"] == 2
    assert result["remaining"] == 1


def test_watch_runs_rounds_and_stops(tmp_path, cfg, logs, monkeypatch):
    fake = FakeIMAP([{"uid": "1",
                      "raw": _raw("boss@example.com", "",
                                  f"{TAG} TEMPLATE {TOKEN}")}])
    monkeypatch.setattr(inbox_core, "connect", lambda c, f=None: fake)
    monkeypatch.setattr(remote_core, "reply", lambda *a, **k: None)
    slept, rounds = [], []
    remote_core.watch(_conf(), interval=30, limit=5, dry_run=True, rounds=2,
                      sleep=lambda s: slept.append(s),
                      on_round=lambda r: rounds.append(r["processed"]))
    assert len(rounds) == 2
    assert slept == [1800]


# ---------- 两个命令 ----------
def test_follow_is_not_openable(tmp_path, cfg, logs, monkeypatch):
    """FOLLOW 的代码还在，但**不开放**：发到只回"未开放"，不执行。"""
    replies = []
    monkeypatch.setattr(remote_core, "reply",
                        lambda conf, msg, subj, body, conn=None: replies.append(subj))
    action, reason = remote_core.handle(
        None, _conf(), _msg(subject=f"{TAG} FOLLOW {TOKEN}", body="aaaa1111"),
        dry_run=True)
    assert (action, reason) == ("rejected", "not_implemented")
    assert replies == ["命令未开放：follow"]


def test_new_writes_project(tmp_path, cfg, logs, monkeypatch):
    db = _db(tmp_path, cfg, "new.db")
    try:
        replies = []
        monkeypatch.setattr(remote_core, "reply",
                            lambda conf, msg, subj, body, conn=None: replies.append((subj, body)))
        action, reason = remote_core.handle(
            db, _apply_conf(),
            _msg(subject=f"{TAG} NEW {TOKEN}",
                 body="客户=甲方集团\n产品=报价单\n开始日期=2026-03-01"),
            dry_run=False)
        assert (action, reason) == ("written", "new")
        assert replies[0][0] == "已新建项目"
        assert "项目：" in replies[0][1]
        row = db.conn.execute(
            "SELECT title FROM projects ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        assert "甲方集团" in row["title"]
    finally:
        db.close()


def test_new_dry_run_does_not_write(tmp_path, cfg, logs, monkeypatch):
    db = _db(tmp_path, cfg, "newdry.db")
    try:
        before = db.conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        monkeypatch.setattr(remote_core, "reply", lambda *a, **k: None)
        action, reason = remote_core.handle(
            db, _apply_conf(),
            _msg(subject=f"{TAG} NEW {TOKEN}", body="客户=甲方\n开始日期=2026-03-01"),
            dry_run=True)
        after = db.conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        assert (action, reason) == ("replied", "new_dry_run")
        assert before == after
    finally:
        db.close()


def test_new_without_content_is_refused(tmp_path, cfg, logs, monkeypatch):
    db = _db(tmp_path, cfg, "newempty.db")
    try:
        replies = []
        monkeypatch.setattr(remote_core, "reply",
                            lambda conf, msg, subj, body, conn=None: replies.append((subj, body)))
        action, _ = remote_core.handle(
            db, _apply_conf(), _msg(subject=f"{TAG} NEW {TOKEN}", body=""),
            dry_run=False)
        assert action == "rejected"
        assert "没内容" in replies[0][1]
    finally:
        db.close()


# ---------- v6.23.3：NEW 必填字段（配置驱动，不写死字段名） ----------
def _cfg_required(tmp_path, monkeypatch, fields_patch):
    data = conftest.minimal_config_data()
    for f in data["fields"]:
        if f["name"] in fields_patch:
            f.update(fields_patch[f["name"]])
    p = tmp_path / "fields.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    c = config.Config(path=str(p))
    conftest._patch_cfg(monkeypatch, c)
    return c


def test_required_fields_falls_back_to_start_role(tmp_path, monkeypatch):
    c = _cfg_required(tmp_path, monkeypatch, {})
    assert c.required_fields == ["start_date"]


def test_new_missing_required_start_is_refused(tmp_path, cfg, logs,
                                               monkeypatch):
    db = _db(tmp_path, cfg)
    try:
        replies = []
        monkeypatch.setattr(
            remote_core, "reply",
            lambda conf, msg, subj, body, conn=None: replies.append((subj, body)))
        action, reason = remote_core.handle(
            db, _apply_conf(),
            _msg(subject=f"{TAG} NEW {TOKEN}", body="客户=甲方"), dry_run=False)
        assert (action, reason) == ("rejected", "new_error")
        assert replies[0][0] == "新建没写成"
        assert "开始日期" in replies[0][1]
        n = db.conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        assert n == 0
    finally:
        db.close()


def test_new_required_flag_overrides_start_fallback(tmp_path, logs,
                                                    monkeypatch):
    _cfg_required(tmp_path, monkeypatch, {"customer": {"required": True}})
    db = _db(tmp_path, None, "req2.db")
    try:
        replies = []
        monkeypatch.setattr(
            remote_core, "reply",
            lambda conf, msg, subj, body, conn=None: replies.append((subj, body)))
        action, reason = remote_core.handle(
            db, _apply_conf(),
            _msg(subject=f"{TAG} NEW {TOKEN}", body="开始日期=2026-03-01"),
            dry_run=False)
        assert (action, reason) == ("rejected", "new_error")
        assert "客户" in replies[0][1]
        assert "开始日期" not in replies[0][1]
    finally:
        db.close()


def _follow_msg(key, body):
    return _msg(subject=f"{TAG} FOLLOW {TOKEN}", body=f"{key}\n{body}")


def _parse_follow(key, body):
    return command_core.parse(body, subject=f"{TAG} FOLLOW {TOKEN} {key}",
                              tag=TAG)


def test_followup_internals_write_and_keep_other_fields(tmp_path, cfg, logs):
    """命令层不开放，但实现保留：直接测 _apply_followup，将来放开时能接上。"""
    db = _db(tmp_path, cfg, "f.db")
    try:
        pid = db.create_project(manufacturer="甲", customer="客户甲")
        db.add_snapshot(pid, manufacturer="甲", customer="客户甲",
                        followup_note="第一条")
        parsed = _parse_follow(pid[:8], "第二次沟通，已发样册")
        allowed = remote_core.follow_allowed_fields(_conf())
        _pid, sid, extra = remote_core._apply_followup(db, parsed, allowed)
        assert sid
        cur = db.get_current(pid)
        assert "已发样册" in str(cur["followup_note"])
        assert cur["customer"] == "客户甲"          # 别的列不能被抹成 NULL
        assert "status" in extra
    finally:
        db.close()


def test_followup_ambiguous_does_not_write(tmp_path, cfg, logs):
    db = _db(tmp_path, cfg, "famb.db")
    try:
        for name in ("客户甲A", "客户甲B"):
            db.create_project(manufacturer="甲", customer=name)
        before = db.conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]
        parsed = _parse_follow("客户甲", "想写给谁？")
        allowed = remote_core.follow_allowed_fields(_conf())
        with pytest.raises(UserError) as ei:
            remote_core._apply_followup(db, parsed, allowed)
        assert "匹配到" in ei.value.message
        after = db.conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]
        assert before == after
    finally:
        db.close()


# ---------- 报表归档 ----------
def test_reports_saves_body_only(tmp_path, cfg, logs, monkeypatch):
    from pm_workbench.tools.mail import __main__ as mail_cli

    reports = [{"uid": "1", "date": "Mon, 07 Dec 2026 09:00:00 +0800",
                "subject": "[T] 待跟进 逾期1/今天0/本周2",
                "message_id": "<r1@x>",
                "body": "待跟进\n  逾期 1 / 今天 0 / 本周 2 / 未排期 0\n"}]
    monkeypatch.setattr(inbox_core, "fetch_reports",
                        lambda conf, prefix, since_days=30, limit=200: reports)
    monkeypatch.setattr(mail_cli.core, "load_config", lambda: {
        "prefix": "[T]", "remote": {}, "protocol": "imap",
        "host": "imap.x", "port": 993, "user": "u@x", "password": "p",
        "to": ["u@x"], "sender": "u@x", "smtp_host": "smtp.x",
        "smtp_port": 465, "tls": "ssl"})
    out = tmp_path / "reports"
    assert mail_cli.main(["reports", "--since", "7d", "--out", str(out)]) == 0
    files = list(out.glob("*.txt"))
    assert len(files) == 1
    text = files[0].read_text(encoding="utf-8")
    assert "逾期 1" in text and "主题：[T]" in text


# ---------- 默认配置 ----------
def test_default_commands_are_template_and_new(tmp_path, monkeypatch):
    data = {"protocol": "imap", "host": "imap.x.com", "port": 993,
            "user": "me@x.com", "password": "", "password_source": "keyring",
            "smtp_host": "smtp.x.com", "smtp_port": 465, "tls": "ssl",
            "to": ["me@x.com"], "from": "",
            "remote": {"enabled": True, "mailbox": "me@x.com",
                       "allowed_senders": ["me@x.com"], "token": TOKEN}}
    p = tmp_path / "mail.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(mail_core, "keyring_password", lambda user: "码")
    conf = mail_core.load_config(str(p))
    # 能力表里的默认值：template/new 开，follow 关（list/reports 未实现，不出现）
    assert conf["remote"]["commands"] == {"template": True, "new": True}
    assert conf["remote"]["subject_tag"] == TAG


# ---------- v6.22.14：安全加固（H1/M1/M2/M3/M4/L2/L3/H3） ----------
def test_reply_failure_does_not_duplicate_write(tmp_path, cfg, logs, monkeypatch):
    """H1：先落 Message-ID 再写库——回信失败也不会重复建项目。"""
    raw = _raw("boss@example.com", "客户=甲方\n开始日期=2026-03-01",
               f"{TAG} NEW {TOKEN}", msg_id="<dup@x>")
    fake = FakeIMAP([{"uid": "9", "raw": raw}])
    monkeypatch.setattr(inbox_core, "connect", lambda c, f=None: fake)

    def boom(*a, **k):
        raise RuntimeError("smtp down")
    monkeypatch.setattr(remote_core, "reply", boom)

    db = _db(tmp_path, cfg, "dup.db")
    try:
        remote_core.run_once(_apply_conf(), limit=5, dry_run=False, db=db)
        n1 = db.conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        remote_core.run_once(_apply_conf(), limit=5, dry_run=False, db=db)
        n2 = db.conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
    finally:
        db.close()
    assert n1 == 1 and n2 == 1          # 第二次不会因为"没回信"再来一次


def test_write_budget_blocks_after_limit(logs, cfg):
    """M1：每小时写库上限到了就不写。"""
    for _ in range(20):
        mail_core.mail_log if False else None
        from pm_workbench.tools.mail import mail_log
        mail_log.record("remote_ok", command="new", project="abc12345")
    ok, why = remote_core.write_budget(_apply_conf())
    assert ok is False and "上限" in why


def test_unsafe_imap_names_are_refused():
    """M2：引号/反斜/换行不能拼进 IMAP 命令。"""
    backslash = chr(92)
    for bad in ('INBOX" DELETE', "a" + backslash + "b",
                "a" + chr(13) + "b", "a" + chr(10) + "b"):
        with pytest.raises(UserError):
            inbox_core.safe_imap_name(bad, "remote.folder")
    assert inbox_core.safe_imap_name("pm_workbench", "x") == "pm_workbench"


def test_validate_rejects_unsafe_folder():
    problems = mail_core.validate({
        "protocol": "imap", "host": "h", "user": "u@x.com", "password": "x",
        "to": ["a@x.com"],
        "remote": {"enabled": True, "mailbox": "u@x.com",
                   "allowed_senders": ["u@x.com"], "token": TOKEN,
                   "folder": 'IN"BOX'}})
    assert any("remote.folder" in p for p in problems)


def test_too_big_mail_is_skipped(tmp_path, cfg, logs, monkeypatch):
    """M3：超过 max_mail_kb 的信直接跳过（不把大附件拉进内存）。"""
    big = _raw("boss@example.com", "x" * 3000, f"{TAG} NEW {TOKEN}")
    fake = FakeIMAP([{"uid": "1", "raw": big}])
    conf = _conf()
    conf["remote"]["max_mail_kb"] = 1        # 1KB
    mails = inbox_core.fetch_unread(conf, 5, conn=fake, subject=TAG)
    assert mails == []
    rows = __import__("pm_workbench.tools.mail.mail_log",
                      fromlist=["read"]).read(1, event="remote_skip")
    assert rows and rows[0]["reason"] == "too_big"


def test_seen_file_prunes(tmp_path, logs, monkeypatch):
    """M4：已处理清单不能无限长。"""
    path = remote_core.seen_path()
    assert path
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(f"h{i}" for i in range(6000)) + "\n")
    removed = remote_core.prune_seen(keep=100)
    assert removed > 0
    left = [ln for ln in open(path, encoding="utf-8").read().split("\n") if ln]
    assert len(left) <= 100


def test_bad_token_reply_is_throttled(logs, cfg, monkeypatch):
    """L2：同一发件人每小时只回一次"口令不对"。"""
    replies = []
    monkeypatch.setattr(remote_core, "_safe_reply",
                        lambda conf, msg, subj, body, conn=None: replies.append(subj) or True)
    for i in range(3):
        remote_core.handle(None, _conf(),
                           _msg(message_id=f"<bad{i}@x>",
                                subject=f"{TAG} TEMPLATE wrongtoken"),
                           dry_run=True)
    assert replies == ["口令不对"]           # 只回一次


def test_purge_backups(tmp_path, monkeypatch):
    """H3：--purge-backups 删掉历史备份（里面可能有明文）。"""
    target = tmp_path / "mail.json"
    target.write_text("{}", encoding="utf-8")
    for name in ("mail.json.20261201-101010.bak", "mail.json.20261202-101010.bak"):
        (tmp_path / name).write_text("{}", encoding="utf-8")
    removed, msg = mail_core.purge_backups(str(target))
    assert removed == 2
    assert not list(tmp_path.glob("mail.json.*.bak"))
    assert "2 个" in msg


def test_reports_skip_others_mail(monkeypatch):
    """L3：报表归档只认自己发出的。"""
    class Fake:
        def select(self, *a, **k):
            return ("OK", [b""])

        def uid(self, cmd, *args):
            if cmd == "SEARCH":
                return ("OK", [b"1 2"])
            if cmd == "FETCH":
                uid = args[0].decode() if isinstance(args[0], bytes) else str(args[0])
                sender = "me@example.com" if uid == "1" else "other@evil.com"
                return ("OK", [(b"1", _raw(sender, "报表正文",
                                           "[T] 待跟进"))])
            return ("OK", [b""])

        def close(self):
            return ("OK", [b""])

        def logout(self):
            return ("BYE", [b""])

    conf = _conf()
    conf["sender"] = "me@example.com"
    rows = inbox_core.fetch_reports(conf, "[T]", conn=Fake())
    assert len(rows) == 1
    assert "报表正文" in rows[0]["body"]


# ---------- v6.23.0 阶段 A：命令表 / 不回退整封 / 并发锁 / 空 Message-ID ----------
def test_unimplemented_command_replies_not_executed(cfg, logs, monkeypatch):
    """A3：配置拦不住时（比如手改文件后没校验），也绝不静默忽略。"""
    replies = []
    monkeypatch.setattr(remote_core, "reply",
                        lambda conf, msg, subj, body, conn=None: replies.append((subj, body)))
    msg = _msg(subject=f"{TAG} LIST {TOKEN}", body="")
    action, reason = remote_core.handle(None, _conf(), msg, dry_run=True)
    assert (action, reason) == ("rejected", "not_implemented")
    assert replies and "命令未开放" in replies[0][0]


def test_validate_rejects_enabling_unimplemented():
    problems = mail_core.validate({
        "protocol": "imap", "host": "h", "user": "u@x.com", "password": "x",
        "to": ["a@x.com"],
        "remote": {"enabled": True, "mailbox": "u@x.com",
                   "allowed_senders": ["u@x.com"], "token": TOKEN,
                   "commands": {"list": True}}})
    assert any("list 还没实现" in p for p in problems)


def test_commands_table_is_single_source():
    """A3：默认值、实现状态都从 COMMANDS 推出来。"""
    assert mail_core.DEFAULT_COMMANDS == {"template": True, "new": True}
    assert mail_core.IMPLEMENTED_COMMANDS == ("template", "new")
    for closed in ("follow", "list"):
        assert closed not in mail_core.IMPLEMENTED_COMMANDS
    assert "reports" not in mail_core.REMOTE_COMMANDS      # 不是邮件动词
    assert mail_core.TEMPLATE["remote"]["commands"] == \
        mail_core.DEFAULT_COMMANDS


def test_no_whole_message_fallback(logs):
    """A4：服务器不支持分段取时不再整封下载（附件会进内存）。"""
    class Fake:
        def login(self, *a):
            return ("OK", [b""])

        def select(self, *a, **k):
            return ("OK", [b""])

        def uid(self, cmd, *args):
            if cmd == "SEARCH":
                return ("OK", [b"1"])
            if cmd == "FETCH":
                return ("OK", [])          # 分段取拿不到
            return ("OK", [b""])

        def close(self):
            return ("OK", [b""])

        def logout(self):
            return ("BYE", [b""])

    mails = inbox_core.fetch_unread(_conf(), 5, conn=Fake(), subject=TAG)
    assert mails == []
    from pm_workbench.tools.mail import mail_log
    rows = mail_log.read(1, event="remote_skip")
    assert rows and rows[0]["reason"] == "no_partial"


def test_lock_blocks_second_round(logs, monkeypatch):
    """A5：同一时刻只允许一轮；拿不到锁就退出。"""
    lock = remote_core.acquire_lock()
    try:
        result = remote_core.run_once(_conf(), limit=5, dry_run=True)
        assert result["skipped"] is True and result["reason"] == "busy"
    finally:
        remote_core.release_lock(lock)


def test_stale_lock_is_taken_over(logs):
    """A5：超过 10 分钟的残留锁自动清掉。"""
    import os
    import time
    path = remote_core.acquire_lock()
    assert path
    remote_core.release_lock(path)
    with open(path, "w", encoding="utf-8") as f:
        f.write("999999")
    old = time.time() - 3600
    os.utime(path, (old, old))
    lock = remote_core.acquire_lock()
    assert lock is not None
    remote_core.release_lock(lock)


def test_empty_message_id_still_dedupes(tmp_path, cfg, logs, monkeypatch):
    """A6：没有 Message-ID 时按「主题+正文+日期+发件人」兜底去重。"""
    raw = _raw("boss@example.com", "", f"{TAG} TEMPLATE {TOKEN}",
               msg_id="").replace(b"Message-ID: \r\n", b"")
    fake = FakeIMAP([{"uid": "1", "raw": raw}])
    monkeypatch.setattr(inbox_core, "connect", lambda c, f=None: fake)
    monkeypatch.setattr(remote_core, "reply", lambda *a, **k: None)
    db = _db(tmp_path, cfg, "dedupe.db")
    try:
        first = remote_core.run_once(_conf(), limit=5, dry_run=True, db=db)
        second = remote_core.run_once(_conf(), limit=5, dry_run=True, db=db)
    finally:
        db.close()
    assert first["processed"] == 1
    assert second["processed"] == 0       # 同一内容不会被处理两次


# ---------- v6.23.1 阶段 B：字段白名单 / 操作 id / 太旧的邮件 ----------
def test_follow_rejects_main_data_fields(tmp_path, cfg, logs):
    """B1：FOLLOW 只允许写跟进类字段，客户/金额这类主数据必须回工作台改。"""
    db = _db(tmp_path, cfg, "b1.db")
    try:
        pid = db.create_project(manufacturer="甲", customer="客户甲")
        db.add_snapshot(pid, manufacturer="甲", customer="客户甲")
        parsed = _parse_follow(pid[:8], "客户=篡改客户\n跟进一句")
        allowed = remote_core.follow_allowed_fields(_conf())
        with pytest.raises(UserError) as ei:
            remote_core._apply_followup(db, parsed, allowed)
        assert "不允许远程写" in ei.value.message
        assert "FOLLOW 只允许写" in ei.value.hint
        cur = db.get_current(pid)
        assert cur["customer"] == "客户甲"        # 主数据没被改
    finally:
        db.close()


def test_follow_allows_note_and_next_date(tmp_path, cfg, logs):
    db = _db(tmp_path, cfg, "b1b.db")
    try:
        pid = db.create_project(manufacturer="甲", customer="客户甲")
        db.add_snapshot(pid, manufacturer="甲", customer="客户甲")
        parsed = _parse_follow(pid[:8], "下次跟进=2026-12-20\n电话沟通一次")
        allowed = remote_core.follow_allowed_fields(_conf())
        remote_core._apply_followup(db, parsed, allowed)
        cur = db.get_current(pid)
        assert cur["next_followup"] == "2026-12-20"
        assert "电话沟通一次" in str(cur["followup_note"])
    finally:
        db.close()


def test_receipt_carries_operation_id(tmp_path, cfg, logs, monkeypatch):
    """B2：回执带「操作：xxxxxxxx」，能在流水账里定位同一封。"""
    db = _db(tmp_path, cfg, "op.db")
    try:
        replies = []
        monkeypatch.setattr(remote_core, "reply",
                            lambda conf, msg, subj, body, conn=None: replies.append(body))
        remote_core.handle(
            db, _apply_conf(),
            _msg(subject=f"{TAG} NEW {TOKEN}", body="客户=甲方\n开始日期=2026-03-01",
                 message_id="<opid@x>"), dry_run=False)
        assert "操作：" in replies[0]
        expect = remote_core.op_id(_msg(message_id="<opid@x>"))
        assert expect in replies[0]
    finally:
        db.close()


def test_stale_mail_is_rejected_when_window_set(cfg, logs, monkeypatch):
    """C-B1：设了 max_age_hours 后，太旧的邮件不执行。"""
    conf = _conf()
    conf["remote"]["max_age_hours"] = 24
    replies = []
    monkeypatch.setattr(remote_core, "reply",
                        lambda conf_, msg, subj, body: replies.append(subj))
    old_msg = _msg(date="Mon, 01 Jan 2024 09:00:00 +0800")
    action, reason = remote_core.handle(None, conf, old_msg, dry_run=True)
    assert (action, reason) == ("rejected", "stale")
    assert replies == ["邮件太旧，没有执行"]


def test_fresh_mail_passes_window(cfg, logs, monkeypatch):
    from email.utils import formatdate
    conf = _conf()
    conf["remote"]["max_age_hours"] = 24
    monkeypatch.setattr(remote_core, "reply", lambda *a, **k: None)
    fresh = _msg(date=formatdate(localtime=True))
    action, reason = remote_core.handle(None, conf, fresh, dry_run=True)
    assert action == "replied" and reason == "template"


def test_validate_follow_fields_and_age():
    problems = mail_core.validate({
        "protocol": "imap", "host": "h", "user": "u@x.com", "password": "x",
        "to": ["a@x.com"],
        "fields": [{"name": "note", "label": "备注", "type": "text"}],
        "remote": {"enabled": True, "mailbox": "u@x.com",
                   "allowed_senders": ["u@x.com"], "token": TOKEN,
                   "follow_fields": ["不存在的列"], "max_age_hours": 99999}})
    text = " ".join(problems)
    assert "follow_fields 里没有这个字段" in text
    assert "max_age_hours" in text


# ---------- v6.23.2：FOLLOW/LIST 不开放；reports 从命令表移除 ----------
def test_follow_cannot_be_enabled_in_config():
    problems = mail_core.validate({
        "protocol": "imap", "host": "h", "user": "u@x.com", "password": "x",
        "to": ["a@x.com"],
        "remote": {"enabled": True, "mailbox": "u@x.com",
                   "allowed_senders": ["u@x.com"], "token": TOKEN,
                   "commands": {"follow": True}}})
    assert any("follow 还没实现" in p or "follow" in p and "不能开启" in p
               for p in problems)


def test_legacy_reports_key_is_tolerated(tmp_path, monkeypatch):
    """老配置里残留的 reports 键：不报错，读配置时直接忽略。"""
    data = {"protocol": "imap", "host": "imap.x.com", "port": 993,
            "user": "me@x.com", "password": "", "password_source": "keyring",
            "smtp_host": "smtp.x.com", "smtp_port": 465, "tls": "ssl",
            "to": ["me@x.com"], "from": "",
            "remote": {"enabled": True, "mailbox": "me@x.com",
                       "allowed_senders": ["me@x.com"], "token": TOKEN,
                       "commands": {"template": True, "new": True,
                                    "reports": True}}}
    p = tmp_path / "mail.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert mail_core.validate(data) == []          # 不报"不认识"
    monkeypatch.setattr(mail_core, "keyring_password", lambda user: "码")
    conf = mail_core.load_config(str(p))
    assert "reports" not in conf["remote"]["commands"]


# ---------- v6.25.2：服务器不认 SEARCH 写法时不许崩 ----------
class _StrictIMAP(FakeIMAP):
    """只认最朴素的 `UNSEEN`：带 SUBJECT / 括号的一律 BAD。

    对标 QQ / 163 那类实现——它们对 `(UNSEEN SUBJECT "x")` 直接回
    "invalid command or parameters"，imaplib 把它当异常抛出来。
    """

    def __init__(self, mails):
        super().__init__(mails)
        self.calls: list = []

    def uid(self, cmd, *args):
        if cmd == "SEARCH":
            criteria = str(args[-1])
            self.calls.append(criteria)
            if "SUBJECT" in criteria.upper() or "(" in criteria:
                raise imaplib.IMAP4.error(
                    "BAD [b'invalid command or parameters']")
            return ("OK", [b" ".join(m["uid"].encode() for m in self.mails)])
        return super().uid(cmd, *args)


def test_search_falls_back_when_server_rejects_subject(cfg, logs):
    """第一步主题检索被 BAD 之后，退到 UNSEEN，再在本地按标记过滤。"""
    mails = [{"uid": "7",
              "raw": _raw("boss@example.com", "正文",
                          f"{TAG} TEMPLATE {TOKEN}")},
             {"uid": "8", "raw": _raw("vendor@x.com", "广告信", "厂家促销")}]
    fake = _StrictIMAP(mails)
    got = inbox_core.fetch_unread(_conf(), limit=10, conn=fake, subject=TAG)
    assert [m["uid"] for m in got] == ["7"]      # 厂家来信在本地被筛掉
    assert fake.calls[0].startswith("UNSEEN SUBJECT")
    assert fake.calls[-1] == "UNSEEN"            # 最后退到最朴素的写法


def test_fetch_error_skips_mail_without_killing_round(cfg, logs):
    """单封 FETCH 被服务器拒绝：这封跳过，其它照常返回。"""
    class _HalfBroken(_StrictIMAP):
        def uid(self, cmd, *args):
            if cmd == "FETCH":
                uid = args[0].decode() if isinstance(args[0], bytes) else args[0]
                if str(uid) == "7":
                    raise imaplib.IMAP4.error("BAD fetch")
            return super().uid(cmd, *args)

    mails = [{"uid": "7", "raw": _raw("boss@example.com", "x",
                                      f"{TAG} NEW {TOKEN}")},
             {"uid": "9", "raw": _raw("boss@example.com", "y",
                                      f"{TAG} TEMPLATE {TOKEN}")}]
    got = inbox_core.fetch_unread(_conf(), limit=10, conn=_HalfBroken(mails),
                                  subject=TAG)
    assert [m["uid"] for m in got] == ["9"]


def test_watch_survives_a_failed_round(cfg, logs, monkeypatch):
    """常驻不能因为一轮失败就退出：报错交给 on_round，下一轮继续。"""
    results = [
        imaplib.IMAP4.error("BAD [b'invalid command or parameters']"),
        {"skipped": False, "processed": 0, "remaining": 0, "actions": []},
    ]

    def fake_run_once(*_a, **_k):
        item = results.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(remote_core, "run_once", fake_run_once)
    seen: list = []
    remote_core.watch(_conf(), rounds=2, sleep=lambda _s: None,
                      on_round=seen.append)
    assert len(seen) == 2
    assert seen[0]["reason"] == "error"
    assert "BAD" in seen[0]["error"]        # imaplib 的异常文本就是服务器原话
    assert seen[1]["processed"] == 0


def test_transport_failure_is_written_to_mail_log(cfg, logs, monkeypatch):
    """v6.25.2：连不上/服务器回错误时，`mail log` 里必须看得到这条 ERROR。

    以前这类错误只往终端抛，流水账里一条都没有——排障时等于瞎。
    """
    from pm_workbench.tools.mail import mail_log

    def boom(*_a, **_k):
        raise UserError("连不上收信服务器", "检查 host 与授权码")

    monkeypatch.setattr(inbox_core, "connect", boom)
    with pytest.raises(UserError):
        remote_core.run_once(_conf(), limit=1, dry_run=True, db=None)
    rows = mail_log.read(1, event="remote_err")
    assert rows and rows[0]["level"] == "ERROR"
    assert rows[0]["stage"] == "connect"
    assert "连不上" in rows[0]["reason"]


def test_mail_log_cli_surfaces_error_count(logs, monkeypatch, capsys):
    """`mail log` 明细前先给"共 N 条、其中异常 M 条"，并教怎么只看异常。"""
    from pm_workbench.tools.mail import __main__ as mail_cli
    from pm_workbench.tools.mail import mail_log

    mail_log.record("remote_round", processed=1)
    mail_log.record("remote_err", level="ERROR", stage="round",
                    reason="IMAP4.error")
    assert mail_cli.main(["log"]) == 0
    out = capsys.readouterr().out
    assert "其中异常 1 条" in out
    assert "mail log --level ERROR" in out


# ---------- v6.26.0：remote 变成一组动作（run / watch / gentoken） ----------
def test_remote_subcommands_dispatch(monkeypatch, capsys):
    from pm_workbench.tools.mail import __main__ as mail_cli

    calls: list = []
    monkeypatch.setattr(mail_cli, "_cmd_watch",
                        lambda a: calls.append(("watch", a.interval)) or 0)
    monkeypatch.setattr(mail_cli, "_cmd_remote",
                        lambda a: calls.append(("run", a.apply)) or 0)
    # `remote watch` → 常驻
    assert mail_cli.main(["remote", "watch", "--interval", "7"]) == 0
    # 旧写法 `mail watch` 自动映射到 `remote watch`
    assert mail_cli.main(["watch", "--interval", "9"]) == 0
    # `remote get --apply` → 取一轮且真写库（子命令参数不许被父级默认值覆盖）
    assert mail_cli.main(["remote", "get", "--apply"]) == 0
    # `remote --apply get` → 同样认
    assert mail_cli.main(["remote", "--apply", "get"]) == 0
    # 旧写法 `remote run` 也映射到 get
    assert mail_cli.main(["remote", "run"]) == 0
    # 裸 `remote` → 取一轮（兼容老写法），默认 dry-run
    assert mail_cli.main(["remote"]) == 0
    assert calls == [("watch", 7), ("watch", 9), ("run", True), ("run", True),
                     ("run", False), ("run", False)]


def test_remote_gentoken_and_old_token_alias(monkeypatch, capsys):
    from pm_workbench.tools.mail import __main__ as mail_cli

    made: list = []
    monkeypatch.setattr(mail_cli.core, "new_remote_token",
                        lambda: made.append(1) or "0123456789abcdef")
    assert mail_cli.main(["remote", "gentoken"]) == 0
    assert mail_cli.main(["remote", "token"]) == 0      # 旧名还能用
    assert len(made) == 2
    assert "0123456789abcdef" in capsys.readouterr().out


def test_remote_help_lists_actions_without_suppress_noise(capsys):
    """帮助里要能看到 run / watch / gentoken，且不许出现 "==SUPPRESS=="。"""
    from pm_workbench.tools.mail import __main__ as mail_cli
    with pytest.raises(SystemExit):
        mail_cli.main(["remote", "--help"])
    out = capsys.readouterr().out
    for word in ("get", "watch", "gentoken", "status"):
        assert word in out
    assert "SUPPRESS" not in out


def test_remote_status_shows_offline_facts(tmp_path, capsys):
    """status 不联网：开关 / 口令长度 / 白名单 / 上一轮，全从 mail.json 与流水账读。"""
    from pm_workbench.tools.mail import __main__ as mail_cli

    data = {"protocol": "imap", "host": "imap.x.com", "user": "me@x.com",
            "password": "", "password_source": "keyring",
            "smtp_host": "smtp.x.com", "to": ["me@x.com"],
            "remote": {"enabled": True, "mode": "apply", "mailbox": "me@x.com",
                       "allowed_senders": ["a@x.com", "b@x.com"],
                       "subject_tag": "pm_workbench",
                       "token": "0123456789abcdef"}}
    p = tmp_path / "mail.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert mail_cli.main(["remote", "status", "--path", str(p)]) == 0
    out = capsys.readouterr().out
    assert "已开启" in out and "apply" in out
    assert "白名单 2 人" in out
    assert "01…ef，16 位" in out
    assert "锁：空闲" in out


def test_remote_status_flags_short_token(tmp_path, capsys):
    from pm_workbench.tools.mail import __main__ as mail_cli

    p = tmp_path / "mail.json"
    p.write_text(json.dumps({"user": "me@x.com", "remote": {
        "enabled": True, "token": "abc12345"}}, ensure_ascii=False),
        encoding="utf-8")
    assert mail_cli.main(["remote", "status", "--path", str(p)]) == 0
    out = capsys.readouterr().out
    assert "长度不对（8 位" in out and "gentoken" in out


def test_remote_status_without_config(tmp_path, capsys):
    from pm_workbench.tools.mail import __main__ as mail_cli
    missing = tmp_path / "nope.json"
    assert mail_cli.main(["remote", "status", "--path", str(missing)]) == 1
    assert "先跑 mail init" in capsys.readouterr().out


# ---------- v6.26.1：默认听配置、并发说人话、只允许一个 watch ----------
def test_round_dry_follows_config_mode(cfg, monkeypatch):
    """不给参数时听 mail.json 的 mode；--dry-run / --apply 只覆盖这一轮。"""
    from pm_workbench.tools.mail import __main__ as mail_cli

    class A:
        force_dry = False
        apply = False

    conf = {"remote": {"mode": "apply"}}
    assert mail_cli._round_is_dry(A(), conf) is False
    conf_dry = {"remote": {"mode": "dry-run"}}
    assert mail_cli._round_is_dry(A(), conf_dry) is True
    A.apply = True
    assert mail_cli._round_is_dry(A(), conf_dry) is False   # --apply 硬覆盖
    A.force_dry = True
    assert mail_cli._round_is_dry(A(), conf) is True        # --dry-run 优先
    assert mail_cli._round_is_dry(A(), {}) is True          # 没配 = dry-run


def test_apply_flag_really_writes_when_config_says_dry(tmp_path, cfg, logs,
                                                       monkeypatch):
    """`--apply` 以前被 handle() 里的 mode 判断吞掉（提示说"真写库"其实没写）。"""
    db = _db(tmp_path, cfg, "forced.db")
    try:
        monkeypatch.setattr(remote_core, "reply", lambda *a, **k: None)
        conf = _conf(mode="dry-run")       # 配置说 dry-run，本轮 --apply
        action, reason = remote_core.handle(
            db, conf,
            _msg(subject=f"{TAG} NEW {TOKEN}",
                 body="客户=甲方\n开始日期=2026-03-01"), dry_run=False)
        assert (action, reason) == ("written", "new")
        n = db.conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        assert n == 1
    finally:
        db.close()


def test_busy_round_is_not_reported_as_disabled(monkeypatch, capsys):
    """另一个终端占着锁时，要报"另一轮正在跑"，不能报成"收信是关着的"。"""
    from pm_workbench.tools.mail import __main__ as mail_cli
    from pm_workbench.tools.mail import remote_core

    monkeypatch.setattr(mail_cli.core, "load_config",
                        lambda *a, **k: {"remote": {"enabled": True,
                                                    "mode": "dry-run"}})
    monkeypatch.setattr(remote_core, "run_once",
                        lambda *a, **k: {"skipped": True, "reason": "busy"})
    assert mail_cli.main(["remote", "get"]) == 1
    err = capsys.readouterr().err
    assert "另一轮正在跑" in err and "收信是关着的" not in err


def test_watch_slot_refuses_second_watch(cfg, logs):
    ok, _pid = remote_core.acquire_watch_slot()
    assert ok
    try:
        ok2, other = remote_core.acquire_watch_slot()
        assert ok2 is False and other
    finally:
        remote_core.release_watch_slot()
    assert remote_core.acquire_watch_slot()[0] is True   # 释放后能再抢
    remote_core.release_watch_slot()


def test_watch_slot_takes_over_stale_file(cfg, logs):
    import os as _os
    import time as _time

    ok, _ = remote_core.acquire_watch_slot()
    assert ok
    path = remote_core._watch_path()
    assert path
    old = _time.time() - 6 * 3600                     # 6 小时没心跳
    _os.utime(path, (old, old))
    ok2, _pid = remote_core.acquire_watch_slot(stale_minutes=90)
    assert ok2 is True                                # 残骸被接管
    remote_core.release_watch_slot()


def test_second_watch_cli_exits_with_hint(monkeypatch, capsys):
    from pm_workbench.tools.mail import __main__ as mail_cli
    from pm_workbench.tools.mail import remote_core

    monkeypatch.setattr(mail_cli.core, "load_config",
                        lambda *a, **k: {"remote": {"enabled": True,
                                                    "mode": "dry-run"}})
    monkeypatch.setattr(remote_core, "acquire_watch_slot",
                        lambda stale_minutes=90: (False, "4242"))
    assert mail_cli.main(["remote", "watch"]) == 1
    err = capsys.readouterr().err
    assert "已经有一个 watch 在跑" in err and "4242" in err


# ---------- v6.28.3：NEW 的字段值校验（类型/选项/日期/日期范围） ----------
def test_new_rejects_bad_number(tmp_path, cfg, logs, monkeypatch):
    """金额填字母：不写库，回信点名「金额」并说清要数字。"""
    db = _db(tmp_path, cfg, "badnum.db")
    try:
        replies = []
        monkeypatch.setattr(remote_core, "reply",
                            lambda conf, msg, subj, body, conn=None: replies.append((subj, body)))
        action, reason = remote_core.handle(
            db, _apply_conf(),
            _msg(subject=f"{TAG} NEW {TOKEN}",
                 body="客户=甲方\n开始日期=2026-03-01\n金额=abc"), dry_run=False)
        assert (action, reason) == ("rejected", "new_error")
        assert replies[0][0] == "新建没写成"
        assert "金额" in replies[0][1] and "数字" in replies[0][1]
        n = db.conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        assert n == 0
    finally:
        db.close()


def test_new_rejects_invalid_choice(tmp_path, cfg, logs, monkeypatch):
    db = _db(tmp_path, cfg, "badchoice.db")
    try:
        replies = []
        monkeypatch.setattr(remote_core, "reply",
                            lambda conf, msg, subj, body, conn=None: replies.append((subj, body)))
        action, _ = remote_core.handle(
            db, _apply_conf(),
            _msg(subject=f"{TAG} NEW {TOKEN}",
                 body="客户=甲方\n开始日期=2026-03-01\n阶段=乱写"), dry_run=False)
        assert action == "rejected"
        assert "阶段" in replies[0][1] and "只能是" in replies[0][1]
        assert db.conn.execute("SELECT COUNT(*) FROM projects"
                               ).fetchone()[0] == 0
    finally:
        db.close()


def test_new_rejects_impossible_date(tmp_path, cfg, logs, monkeypatch):
    """日期格式对但日子不存在（2 月 30 日）也要拦住。"""
    db = _db(tmp_path, cfg, "baddate.db")
    try:
        replies = []
        monkeypatch.setattr(remote_core, "reply",
                            lambda conf, msg, subj, body, conn=None: replies.append((subj, body)))
        action, _ = remote_core.handle(
            db, _apply_conf(),
            _msg(subject=f"{TAG} NEW {TOKEN}",
                 body="客户=甲方\n开始日期=2026-02-30"), dry_run=False)
        assert action == "rejected"
        assert "开始日期" in replies[0][1] and "不存在" in replies[0][1]
    finally:
        db.close()


def test_new_lists_all_problems_at_once(tmp_path, cfg, logs, monkeypatch):
    """多处错一次性回给用户，别让他改一处发一封。"""
    db = _db(tmp_path, cfg, "many.db")
    try:
        replies = []
        monkeypatch.setattr(remote_core, "reply",
                            lambda conf, msg, subj, body, conn=None: replies.append((subj, body)))
        remote_core.handle(
            db, _apply_conf(),
            _msg(subject=f"{TAG} NEW {TOKEN}",
                 body="客户=甲方\n开始日期=2026-02-30\n金额=abc\n阶段=乱写"),
            dry_run=False)
        text = replies[0][1]
        assert "3 处" in text
        for label in ("开始日期", "金额", "阶段"):
            assert label in text
        assert "改好后重新发一封" in text
    finally:
        db.close()


def test_new_normalizes_accepted_values(tmp_path, cfg, logs, monkeypatch):
    """合法值照常写：数字字符串变成数字、日期归一化。"""
    db = _db(tmp_path, cfg, "good.db")
    try:
        monkeypatch.setattr(remote_core, "reply", lambda *a, **k: None)
        action, reason = remote_core.handle(
            db, _apply_conf(),
            _msg(subject=f"{TAG} NEW {TOKEN}",
                 body="客户=甲方\n开始日期=2026/3/5\n金额=12.5\n数量=3"),
            dry_run=False)
        assert (action, reason) == ("written", "new")
        row = db.conn.execute(
            "SELECT start_date, amount, qty FROM snapshots "
            "ORDER BY rowid DESC LIMIT 1").fetchone()
        assert row["start_date"] == "2026-03-05"
        assert row["amount"] == 12.5 and row["qty"] == 3
    finally:
        db.close()


def test_new_rejects_date_out_of_range(tmp_path, monkeypatch, logs):
    """开了 date_check 时，关闭日期早于开始日期要拦（以前只有 GUI 拦）。"""
    data = conftest.minimal_config_data(
        date_check={"enabled": True, "fields": ["close_date"]})
    p = tmp_path / "fields.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    c = config.Config(path=str(p))
    conftest._patch_cfg(monkeypatch, c)
    db = _db(tmp_path, c, "range.db")
    try:
        replies = []
        monkeypatch.setattr(remote_core, "reply",
                            lambda conf, msg, subj, body, conn=None: replies.append((subj, body)))
        action, _ = remote_core.handle(
            db, _apply_conf(),
            _msg(subject=f"{TAG} NEW {TOKEN}",
                 body="客户=甲方\n开始日期=2026-03-01\n关闭日期=2026-02-01"),
            dry_run=False)
        assert action == "rejected"
        assert "关闭日期" in replies[0][1] and "晚于" in replies[0][1]
        assert db.conn.execute("SELECT COUNT(*) FROM projects"
                               ).fetchone()[0] == 0
    finally:
        db.close()


def test_template_lists_every_field(tmp_path, monkeypatch):
    """v6.28.4：字段多也不截断——回信就是给人照着填的，别让人去翻 fields.json。"""
    data = conftest.minimal_config_data()
    for i in range(15):
        data["fields"].append({"name": f"extra{i}", "label": f"额外{i}",
                               "type": "text"})
    p = tmp_path / "fields.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    conftest._patch_cfg(monkeypatch, config.Config(path=str(p)))
    text = command_core.render_template()
    for i in range(15):
        assert f"额外{i}=" in text
    assert "还有" not in text            # 不再有"还有 N 个没列出"


def test_remaining_counts_only_tagged_mail(tmp_path, cfg, logs, monkeypatch):
    """v6.28.5：厂家来信（无标记）不算"待处理"——它永远不会被执行。"""
    raws = [{"uid": "1",
             "raw": _raw("boss@example.com", "",
                         f"{TAG} TEMPLATE {TOKEN}", msg_id="<a@x>")},
            {"uid": "2",
             "raw": _raw("vendor@example.com", "促销",
                         "本周特价", msg_id="<b@x>")}]
    fake = FakeIMAP(raws)
    monkeypatch.setattr(inbox_core, "connect", lambda c, f=None: fake)
    monkeypatch.setattr(remote_core, "reply", lambda *a, **k: None)
    db = _db(tmp_path, cfg, "rem.db")
    try:
        result = remote_core.run_once(_conf(), limit=5, dry_run=True, db=db)
    finally:
        db.close()
    assert result["processed"] == 1          # 只处理带标记那封
    assert result["remaining"] == 0          # 厂家那封不该算进"待处理"


def test_remaining_without_subject_falls_back_to_unseen(cfg, logs):
    """服务器不认 SUBJECT 检索时退回数全部未读（宁可多报，不能谎报 0）。"""
    class _NoSubject(FakeIMAP):
        def uid(self, cmd, *args):
            if cmd == "SEARCH" and "SUBJECT" in str(args[-1]).upper():
                raise imaplib.IMAP4.error("BAD subject")
            return super().uid(cmd, *args)

    fake = _NoSubject([{"uid": "1", "raw": _raw("a@x.com", "", "无标记")}])
    assert inbox_core.count_unseen(fake, "pm_workbench") == 1


# ---------- v6.28.7：归档两边都补齐 ----------
def test_reply_is_appended_to_processed_folder(cfg, logs, monkeypatch):
    """发出去的回信也要放进 pm_workbench 夹里（IMAP APPEND 一份）。"""
    monkeypatch.setattr(remote_core.mail_core, "deliver", lambda m, c=None: "ok")
    calls: list = []
    monkeypatch.setattr(inbox_core, "append_copy",
                        lambda conf, folder, raw: calls.append((folder, raw))
                        or "appended")
    remote_core.reply(_conf(), _msg(message_id="<abc@x>"), "跟进模板", "正文")
    assert calls and calls[0][0] == "pm_workbench"
    raw = calls[0][1]
    assert raw.startswith(b"Subject: [T] Re: pm_workbench")
    assert b"In-Reply-To: <abc@x>" in raw


def test_seen_mail_is_archived_on_dedupe_hit(tmp_path, cfg, logs, monkeypatch):
    """处理过但上次归档失败的信：去重命中时要补一次归档，别永远挂在未读里。"""
    raw = _raw("boss@example.com", "", f"{TAG} TEMPLATE {TOKEN}", msg_id="<dup@x>")
    fake = FakeIMAP([{"uid": "5", "raw": raw}])
    monkeypatch.setattr(inbox_core, "connect", lambda c, f=None: fake)
    monkeypatch.setattr(remote_core, "reply", lambda *a, **k: None)
    # 先记成"已处理过"（模拟上一轮归档失败留在 INBOX 的那封）
    remote_core.remember(remote_core.dedupe_key(
        {"message_id": "<dup@x>", "subject": f"{TAG} TEMPLATE {TOKEN}",
         "body": "", "date": "", "from": "boss@example.com"}))
    db = _db(tmp_path, cfg, "dedupe.db")
    try:
        result = remote_core.run_once(_conf(), limit=5, dry_run=False, db=db)
    finally:
        db.close()
    assert result["processed"] == 0           # 不再执行
    assert fake.copied == ["pm_workbench"]    # 但补了归档
    assert "5" in fake.removed


def test_duplicate_delivery_is_skipped(tmp_path, cfg, logs, monkeypatch):
    """v6.28.7：同一封 Message-ID 被投递两次，第二次不再执行（以前去重是坏的）。"""
    raw = _raw("boss@example.com", "", f"{TAG} TEMPLATE {TOKEN}", msg_id="<dup2@x>")
    fake = FakeIMAP([{"uid": "1", "raw": raw},
                     {"uid": "2", "raw": raw}])     # 同一封，两个 UID
    monkeypatch.setattr(inbox_core, "connect", lambda c, f=None: fake)
    replies: list = []
    monkeypatch.setattr(remote_core, "reply",
                        lambda *a, **k: replies.append(1))
    db = _db(tmp_path, cfg, "dup2.db")
    try:
        result = remote_core.run_once(_conf(), limit=5, dry_run=True, db=db)
    finally:
        db.close()
    assert result["processed"] == 1
    assert len(replies) == 1          # 只回了一封信
    assert fake.copied.count("pm_workbench") == 2   # 两封都被归档（第二封是补归档）


def test_archived_mail_is_marked_read_first(tmp_path, cfg, logs, monkeypatch):
    """v6.28.8：归档副本要是"已读"——先 STORE Seen 再 COPY，顺序不能反。"""
    raw = _raw("boss@example.com", "", f"{TAG} TEMPLATE {TOKEN}", msg_id="<s@x>")
    fake = FakeIMAP([{"uid": "5", "raw": raw}])
    monkeypatch.setattr(inbox_core, "connect", lambda c, f=None: fake)
    monkeypatch.setattr(remote_core, "reply", lambda *a, **k: None)
    db = _db(tmp_path, cfg, "seen.db")
    try:
        remote_core.run_once(_conf(), limit=5, dry_run=True, db=db)
    finally:
        db.close()
    assert "5" in fake.seen                  # 原件标了已读
    kinds = [k for k, uid in fake.events if uid == "5"]
    assert kinds[:2] == ["SEEN", "COPY"]     # 先标已读，再复制（副本才带 Seen 旗标）
    assert fake.copied == ["pm_workbench"]


# ---------- v6.28.9：正文里的签名不许污染「跟进记录」 ----------
def test_explicit_empty_note_is_not_filled_from_body(tmp_path, cfg, logs,
                                                     monkeypatch):
    """显式写 `跟进记录=`（空）时，正文（含签名）不许顶进去——这就是报上来的那个 bug。"""
    db = _db(tmp_path, cfg, "note.db")
    try:
        monkeypatch.setattr(remote_core, "reply", lambda *a, **k: None)
        body = ("客户=甲方\n开始日期=2026-03-01\n跟进记录=\n"
                "下次跟进=\n关闭日期=\n备注=\n\n"
                "张伟\n某某科技有限公司\n手机：13800000000")
        action, reason = remote_core.handle(
            db, _apply_conf(),
            _msg(subject=f"{TAG} NEW {TOKEN}", body=body), dry_run=False)
        assert (action, reason) == ("written", "new")
        row = db.conn.execute(
            "SELECT followup_note FROM snapshots ORDER BY rowid DESC LIMIT 1"
        ).fetchone()
        assert row["followup_note"] in ("", None)
    finally:
        db.close()


def test_explicit_note_text_wins_over_body(tmp_path, cfg, logs, monkeypatch):
    """写了 `跟进记录=内容` 就用内容，正文不再覆盖。"""
    db = _db(tmp_path, cfg, "note2.db")
    try:
        monkeypatch.setattr(remote_core, "reply", lambda *a, **k: None)
        remote_core.handle(
            db, _apply_conf(),
            _msg(subject=f"{TAG} NEW {TOKEN}",
                 body="客户=甲方\n开始日期=2026-03-01\n跟进记录=已电话沟通\n\n张伟"),
            dry_run=False)
        row = db.conn.execute(
            "SELECT followup_note FROM snapshots ORDER BY rowid DESC LIMIT 1"
        ).fetchone()
        assert row["followup_note"] == "已电话沟通"
    finally:
        db.close()


def test_body_only_mail_still_fills_note(tmp_path, cfg, logs, monkeypatch):
    """没写 跟进记录= 这一行时，正文照旧兜底（但签名要切掉）。"""
    db = _db(tmp_path, cfg, "note3.db")
    try:
        monkeypatch.setattr(remote_core, "reply", lambda *a, **k: None)
        remote_core.handle(
            db, _apply_conf(),
            _msg(subject=f"{TAG} NEW {TOKEN}",
                 body="客户=甲方\n开始日期=2026-03-01\n本周已联系客户\n---\n张伟"),
            dry_run=False)
        row = db.conn.execute(
            "SELECT followup_note FROM snapshots ORDER BY rowid DESC LIMIT 1"
        ).fetchone()
        assert "本周已联系客户" in row["followup_note"]
        assert "张伟" not in row["followup_note"]
    finally:
        db.close()


def test_signature_separator_variants_are_cut():
    """===\u3001***\u3001___ 这类分隔线也要当签名起点（以前只认 -- 和 ——）。"""
    for sep in ("===", "***", "___", "————"):
        text = command_core.strip_signature(f"正文一句话\n{sep}\n签名")
        assert text == "正文一句话", (sep, text)


def test_unknown_colon_lines_go_to_body_not_error(cfg):
    """签名里的 `手机：138…` 这种行不该把整封拒收（只有 `=` 的未知键才报错）。"""
    parsed = command_core.parse("客户=甲方\n手机：13800000000\n地址: 上海市",
                                subject=f"{TAG} NEW {TOKEN}", tag=TAG)
    assert parsed["errors"] == []
    assert "手机" not in parsed["fields"] and "地址" not in parsed["fields"]
    assert "手机：13800000000" in parsed["body"]
    assert "地址: 上海市" in parsed["body"]


def test_unknown_equals_still_errors(cfg):
    """`字段=值` 是有意赋值：名字写错仍然要报，别悄悄当正文。"""
    parsed = command_core.parse("客户=甲方\n不存在的列=1",
                                subject=f"{TAG} NEW {TOKEN}", tag=TAG)
    assert any("不认识的字段" in e for e in parsed["errors"])
