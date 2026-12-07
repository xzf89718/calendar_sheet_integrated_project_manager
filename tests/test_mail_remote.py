# -*- coding: utf-8 -*-
"""邮件远程操作 P1（v6.22.1）：收信骨架 + 身份校验 + `模板` 命令。

钉住五件事：
① 收信只走 TLS（明文 IMAP 直接拒绝）；
② 三道身份关：白名单（外人不回信）、口令（错就回信说明）、收件人（To/Cc 必须含本邮箱）；
   自动回复 / 列表邮件 / 转发信一律丢；
③ `模板` 回信的字段清单来自 fields.json（改配置模板跟着变）；
④ 先落 Message-ID 再回信：同一封重放不会重复处理；
⑤ dry-run 一个字节不写库。
"""
import json

import pytest

import conftest
import pm_workbench.core.config as config
import pm_workbench.core.db as db_mod
from pm_workbench.core.errors import UserError
from pm_workbench.tools.mail import command_core, inbox_core, mail_core
from pm_workbench.tools.mail import remote_core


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
                       "token": "t" * 32,
                       "commands": {"template": True, "new": True,
                                    "follow": False, "list": False},
                       "folder": "INBOX", "processed_folder": "pm-workbench"}}
    data["remote"].update(remote)
    return data


def _msg(**over):
    base = {"uid": "1", "message_id": "<abc@example.com>",
            "from": "boss@example.com", "to": "me@example.com", "cc": "",
            "subject": "hi", "body": "模板\n口令=" + "t" * 32,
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

    monkeypatch.setattr(inbox_core.imaplib, "IMAP4",
                        lambda host, port: FakeConn())
    conf = _conf()
    conf["tls"] = "starttls"
    conf["port"] = 143
    inbox_core.connect(conf)
    assert used == {"tls": True, "login": True, "folder": "INBOX"}


# ---------- 身份校验 ----------
def test_sender_not_in_allowlist_is_ignored(cfg, logs):
    conf = _conf()
    ok, reason = remote_core.admit(_msg(from_=""), conf) \
        if False else remote_core.admit(_msg(**{"from": "stranger@evil.com"}), conf)
    assert (ok, reason) == (False, "not_allowed")


def test_forwarded_and_auto_mail_dropped(cfg, logs):
    conf = _conf()
    assert remote_core.admit(_msg(resent_from="x@y.z"), conf)[1] == "forwarded"
    body = "---------- Forwarded message ----------\n跟进 x"
    assert remote_core.admit(_msg(body=body), conf)[1] == "forwarded"
    assert remote_core.admit(_msg(auto_submitted="auto-replied"), conf)[1] == "auto"
    assert remote_core.admit(_msg(list_id="<list>"), conf)[1] == "list"
    assert remote_core.admit(
        _msg(authentication_results="dkim=fail header.d=evil"), conf
    )[1] == "auth_dkim"


def test_recipient_must_be_our_mailbox(cfg, logs):
    conf = _conf()
    assert remote_core.admit(_msg(to="someone@else.com"), conf)[1] == "wrong_recipient"
    assert remote_core.admit(_msg(to="", cc="me@example.com"), conf)[0] is True


def test_token_mismatch_replies_and_does_not_write(cfg, logs, monkeypatch):
    conf = _conf()
    sent = {}
    monkeypatch.setattr(remote_core, "reply",
                        lambda *a, **k: sent.setdefault("sub", a[2]))
    action, reason = remote_core.handle(
        None, conf, _msg(body="模板\n口令=wrong"), dry_run=True)
    assert (action, reason) == ("rejected", "bad_token")
    assert sent.get("sub") == "口令不对"


# ---------- 解析与模板 ----------
def test_parse_template_with_token():
    parsed = command_core.parse("模板\n口令=" + "t" * 32)
    assert parsed["verb"] == "template"
    assert parsed["token"] == "t" * 32
    assert parsed["errors"] == []


def test_parse_unknown_field_is_reported():
    parsed = command_core.parse("跟进 项目A\n不存在的列=1\n口令=" + "t" * 32)
    assert any("不认识的字段" in e for e in parsed["errors"])


def test_parse_field_alias_by_label(cfg):
    parsed = command_core.parse("跟进 项目A\n客户=甲方\n口令=" + "t" * 32)
    assert parsed["fields"].get("customer") == "甲方"
    assert not parsed["errors"]


def test_template_lists_fields_from_config(cfg):
    text = command_core.render_template()
    assert "FOLLOW <" in text and "口令=" in text
    assert "客户" in text            # 中文列名来自 fields.json
    assert "customer=" not in text   # 不写死英文 name


# ---------- 端到端：假 IMAP ----------
class FakeIMAP:
    """够用的假收信端：SEARCH 返回固定 UID，FETCH 返回预置邮件原文。"""

    def __init__(self, mails):
        self.mails = mails
        self.copied = []
        self.removed = set()          # 标记 \Deleted 的 uid（模拟挪走）
        self.logged_out = False

    def login(self, user, password):
        return ("OK", [b""])

    def select(self, folder, readonly=False):
        return ("OK", [b"1"])

    def uid(self, cmd, *args):
        if cmd == "SEARCH":
            left = [m["uid"] for m in self.mails if m["uid"] not in self.removed]
            return ("OK", [b" ".join(u.encode() for u in left)])
        if cmd == "FETCH":
            uid = args[0].decode() if isinstance(args[0], bytes) else str(args[0])
            for m in self.mails:
                if m["uid"] == uid:
                    return ("OK", [(b"1", m["raw"])])
            return ("OK", [])
        if cmd == "COPY":
            self.copied.append(args[1])
            return ("OK", [b""])
        if cmd == "STORE":
            uid = args[0].decode() if isinstance(args[0], bytes) else str(args[0])
            if any("Deleted" in str(x) for x in args[2:]):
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
        self.logged_out = True
        return ("BYE", [b""])


def _raw(sender, body, to="me@example.com", msg_id="<e2e@x>"):
    return (f"From: {sender}\r\nTo: {to}\r\nMessage-ID: {msg_id}\r\n"
            f"Subject: t\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n"
            f"{body}").encode("utf-8")


def test_run_once_replies_to_template_and_never_writes(cfg, logs, monkeypatch):
    fake = FakeIMAP([{"uid": "7", "raw": _raw("boss@example.com",
                                              "模板\n口令=" + "t" * 32)}])
    monkeypatch.setattr(inbox_core, "connect", lambda c, f=None: fake)
    replies = []
    monkeypatch.setattr(remote_core, "reply",
                        lambda conf, msg, subj, body: replies.append((subj, body)))
    database = db_mod.Database(str(logs.parent / "t.db"))
    try:
        result = remote_core.run_once(_conf(), limit=5, dry_run=True,
                                      factory=FakeIMAP, db=database)
    finally:
        database.close()
    assert result["processed"] == 1
    assert replies and replies[0][0] == "跟进模板"
    assert "FOLLOW <" in replies[0][1]
    assert "pm-workbench" in fake.copied        # 处理完挪进已处理夹


def test_run_once_skips_seen_message(cfg, logs, monkeypatch):
    raw = _raw("boss@example.com", "模板\n口令=" + "t" * 32)
    fake = FakeIMAP([{"uid": "7", "raw": raw}])
    monkeypatch.setattr(inbox_core, "connect", lambda c, f=None: fake)
    replies = []
    monkeypatch.setattr(remote_core, "reply",
                        lambda conf, msg, subj, body: replies.append(subj))
    database = db_mod.Database(str(logs.parent / "t2.db"))
    try:
        remote_core.run_once(_conf(), limit=5, dry_run=True, db=database)
        assert len(replies) == 1
        result = remote_core.run_once(_conf(), limit=5, dry_run=True,
                                      db=database)      # 同一封再来
    finally:
        database.close()
    assert result["processed"] == 0
    assert len(replies) == 1


def test_disabled_command_replies_not_enabled(cfg, logs, monkeypatch):
    conf = _conf()
    monkeypatch.setattr(inbox_core, "connect", lambda c, f=None: None)
    replies = []
    monkeypatch.setattr(remote_core, "reply",
                        lambda conf_, msg, subj, body: replies.append(subj))
    action, reason = remote_core.handle(
        None, conf, _msg(body="跟进 项目A\n口令=" + "t" * 32), dry_run=True)
    assert action == "rejected" and reason == "disabled"
    assert replies == ["命令未启用：follow"]


def test_validate_remote_section():
    problems = mail_core.validate({
        "protocol": "imap", "host": "imap.qq.com", "user": "me@qq.com",
        "password": "x", "to": ["me@qq.com"],
        "remote": {"enabled": True, "mailbox": "", "token": "short",
                   "allowed_senders": [], "mode": "bogus",
                   "commands": {"跟进": True}},
    })
    text = " ".join(problems)
    assert "remote.mailbox" in text
    assert "remote.token" in text
    assert "allowed_senders" in text
    assert "remote.mode 只能是" in text
    assert "不认识的命令" in text


# ---------- v6.22.2：跟进真写库 ----------
def _apply_conf(**remote):
    conf = _conf(**remote)
    conf["remote"].update({"mode": "apply",
                           "commands": {"template": True, "new": True,
                                        "follow": True, "list": False}})
    return conf


def _db(tmp_path, cfg):
    return db_mod.Database(str(tmp_path / "apply.db"))


def _follow_msg(key, body, token="t" * 32):
    return _msg(body=f"跟进 {key}\n{body}\n口令={token}")


def test_followup_writes_snapshot_by_id_prefix(tmp_path, cfg, logs, monkeypatch):
    db = _db(tmp_path, cfg)
    try:
        pid = db.create_project(manufacturer="甲", customer="客户甲")
        db.add_snapshot(pid, manufacturer="甲", customer="客户甲",
                        followup_note="第一条")
        replies = []
        monkeypatch.setattr(remote_core, "reply",
                            lambda conf, msg, subj, body: replies.append(body))
        action, reason = remote_core.handle(
            db, _apply_conf(), _follow_msg(pid[:8], "第二次沟通，已发样册"),
            dry_run=False)
        assert (action, reason) == ("written", "follow")
        assert "快照：" in replies[0]
        assert "状态：" in replies[0] and "下次跟进：" in replies[0]
        # 快照确实落库，正文进"跟进记录"
        cur = db.get_current(pid)
        assert "已发样册" in str(cur["followup_note"])
    finally:
        db.close()


def test_followup_resolves_by_title_and_keyword(tmp_path, cfg, logs, monkeypatch):
    db = _db(tmp_path, cfg)
    try:
        pid = db.create_project(manufacturer="甲", customer="客户甲")
        title = db.conn.execute("SELECT title FROM projects WHERE id=?",
                                (pid,)).fetchone()["title"]
        monkeypatch.setattr(remote_core, "reply", lambda *a, **k: None)
        assert remote_core.handle(
            db, _apply_conf(), _follow_msg(title, "按标题命中"), dry_run=False
        )[0] == "written"
        assert remote_core.handle(
            db, _apply_conf(), _follow_msg("客户甲", "按关键词命中"),
            dry_run=False)[0] == "written"
    finally:
        db.close()


def test_followup_ambiguous_does_not_write(tmp_path, cfg, logs, monkeypatch):
    db = _db(tmp_path, cfg)
    try:
        for name in ("客户甲A", "客户甲B"):
            db.create_project(manufacturer="甲", customer=name)
        replies = []
        monkeypatch.setattr(remote_core, "reply",
                            lambda conf, msg, subj, body: replies.append((subj, body)))
        before = db.conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]
        action, reason = remote_core.handle(
            db, _apply_conf(), _follow_msg("客户甲", "想写给谁？"), dry_run=False)
        after = db.conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]
        assert action == "rejected" and reason == "follow_error"
        assert before == after                      # 一个字节都没写
        assert "匹配到" in replies[0][1]
    finally:
        db.close()


def test_followup_unknown_project_replies(tmp_path, cfg, logs, monkeypatch):
    db = _db(tmp_path, cfg)
    try:
        replies = []
        monkeypatch.setattr(remote_core, "reply",
                            lambda conf, msg, subj, body: replies.append((subj, body)))
        action, _ = remote_core.handle(
            db, _apply_conf(), _follow_msg("根本不存在", "内容"), dry_run=False)
        assert action == "rejected"
        assert "没找到项目" in replies[0][1]
    finally:
        db.close()


def test_followup_dry_run_does_not_write(tmp_path, cfg, logs, monkeypatch):
    db = _db(tmp_path, cfg)
    try:
        pid = db.create_project(manufacturer="甲", customer="客户甲")
        before = db.conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]
        monkeypatch.setattr(remote_core, "reply", lambda *a, **k: None)
        action, reason = remote_core.handle(
            db, _apply_conf(), _follow_msg(pid[:8], "演练一下"), dry_run=True)
        after = db.conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]
        assert (action, reason) == ("replied", "follow_dry_run")
        assert before == after
    finally:
        db.close()


def test_followup_without_content_is_refused(tmp_path, cfg, logs, monkeypatch):
    db = _db(tmp_path, cfg)
    try:
        pid = db.create_project(manufacturer="甲", customer="客户甲")
        replies = []
        monkeypatch.setattr(remote_core, "reply",
                            lambda conf, msg, subj, body: replies.append((subj, body)))
        action, _ = remote_core.handle(
            db, _apply_conf(), _msg(body=f"跟进 {pid[:8]}\n口令=" + "t" * 32),
            dry_run=False)
        assert action == "rejected"
        assert "没内容" in replies[0][1]
    finally:
        db.close()


# ---------- v6.22.3：常驻与积压语义 ----------
def test_run_once_reports_remaining(tmp_path, cfg, logs, monkeypatch):
    """每轮结束要能说出"本次 N / 还有 M"。"""
    raws = [{"uid": str(i), "raw": _raw("boss@example.com",
                                        "模板\n口令=" + "t" * 32,
                                        msg_id=f"<m{i}@x>")} for i in (1, 2, 3)]
    fake = FakeIMAP(raws)
    monkeypatch.setattr(inbox_core, "connect", lambda c, f=None: fake)
    monkeypatch.setattr(remote_core, "reply", lambda *a, **k: None)
    db = db_mod.Database(str(tmp_path / "r.db"))
    try:
        result = remote_core.run_once(_conf(), limit=2, dry_run=True, db=db)
    finally:
        db.close()
    assert result["processed"] == 2
    assert result["remaining"] == 1       # 3 封里处理掉 2 封，还剩 1 封


def test_watch_runs_rounds_and_stops(tmp_path, cfg, logs, monkeypatch):
    """常驻：跑满 rounds 就停，每轮回调一次。"""
    fake = FakeIMAP([{"uid": "1", "raw": _raw("boss@example.com",
                                              "模板\n口令=" + "t" * 32)}])
    monkeypatch.setattr(inbox_core, "connect", lambda c, f=None: fake)
    monkeypatch.setattr(remote_core, "reply", lambda *a, **k: None)
    slept = []
    rounds = []
    db = db_mod.Database(str(tmp_path / "w.db"))
    try:
        remote_core.watch(_conf(), interval=30, limit=5, dry_run=True,
                          rounds=2, sleep=lambda s: slept.append(s),
                          on_round=lambda r: rounds.append(r["processed"]))
    finally:
        db.close()
    assert len(rounds) == 2
    assert slept == [1800]                # 30 分钟 = 1800 秒，且最后一轮不再睡


# ---------- v6.22.4：报表归档（只存正文） ----------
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


# ---------- v6.22.5：DMARC + 邮件签名剥离 ----------
def test_dmarc_fail_is_dropped(cfg, logs):
    conf = _conf()
    ok, reason = remote_core.admit(
        _msg(authentication_results="dmarc=fail header.from=evil.com"), conf)
    assert (ok, reason) == (False, "auth_dmarc")


def test_strip_signature_markers():
    body = ("跟进 3f9a12cd\n上周已发报价\n口令=" + "t" * 32 + "\n\n"
            "-- \n张工\n电话 138xxxx\n公司地址\n")
    text = command_core.strip_signature(body)
    assert "张工" not in text and "138xxxx" not in text
    assert "上周已发报价" in text
    parsed = command_core.parse(body)
    assert parsed["body"] == "上周已发报价"
    assert parsed["token"] == "t" * 32


def test_strip_signature_iphone_and_chinese_quote():
    body = ("跟进 aaaa1111\n电话沟通\n口令=" + "t" * 32 + "\n发自我的iPhone\n")
    assert "iPhone" not in command_core.strip_signature(body)

    quoted = ("跟进 aaaa1111\n电话沟通\n口令=" + "t" * 32 +
              "\n\n在 2026年12月7日 10:00，某人 写道：\n> 旧内容\n")
    parsed = command_core.parse(quoted)
    assert parsed["body"] == "电话沟通"
    assert parsed["token"] == "t" * 32


def test_strip_signature_keeps_dashes_inside_content():
    """正文中间出现的短横线不能被当成签名切掉。"""
    body = "跟进 aaaa1111\n进度 -- 已发样册\n口令=" + "t" * 32
    parsed = command_core.parse(body)
    assert "已发样册" in parsed["body"]


# ---------- v6.22.7：英文动词 + 只开 template / new ----------
def test_verbs_align_with_workbench_ui():
    """动词与 workbench_ui 的子命令同名：new / follow / list（template 是邮件专属）。"""
    assert command_core.parse("new\n口令=" + "t" * 32)["verb"] == "new"
    assert command_core.parse("follow aaaa1111\n口令=" + "t" * 32)["verb"] == "follow"
    assert command_core.parse("list 报价\n口令=" + "t" * 32)["verb"] == "list"
    assert command_core.parse("template\n口令=" + "t" * 32)["verb"] == "template"


def test_chinese_verbs_still_work_as_alias():
    assert command_core.parse("模板\n口令=" + "t" * 32)["verb"] == "template"
    assert command_core.parse("新建\n口令=" + "t" * 32)["verb"] == "new"
    assert command_core.parse("跟进 aaaa1111\n口令=" + "t" * 32)["verb"] == "follow"


def test_new_writes_project(tmp_path, cfg, logs, monkeypatch):
    db = _db(tmp_path, cfg)
    try:
        replies = []
        monkeypatch.setattr(remote_core, "reply",
                            lambda conf, msg, subj, body: replies.append((subj, body)))
        before = db.conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        action, reason = remote_core.handle(
            db, _apply_conf(),
            _msg(body="new\n客户=甲方集团\n产品=报价单\n口令=" + "t" * 32),
            dry_run=False)
        after = db.conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        assert (action, reason) == ("written", "new")
        assert after == before + 1
        assert "已新建项目" == replies[0][0]
        assert "项目：" in replies[0][1]
        row = db.conn.execute(
            "SELECT title FROM projects ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        assert "甲方集团" in row["title"]
    finally:
        db.close()


def test_new_dry_run_does_not_write(tmp_path, cfg, logs, monkeypatch):
    db = _db(tmp_path, cfg)
    try:
        before = db.conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        monkeypatch.setattr(remote_core, "reply", lambda *a, **k: None)
        action, reason = remote_core.handle(
            db, _apply_conf(),
            _msg(body="new\n客户=甲方\n口令=" + "t" * 32), dry_run=True)
        after = db.conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        assert (action, reason) == ("replied", "new_dry_run")
        assert before == after
    finally:
        db.close()


def test_default_commands_are_template_and_new(tmp_path, monkeypatch):
    """开箱只开 template 与 new，其余关。"""
    from pm_workbench.tools.mail import mail_core
    data = {"protocol": "imap", "host": "imap.x.com", "port": 993,
            "user": "me@x.com", "password": "", "password_source": "keyring",
            "smtp_host": "smtp.x.com", "smtp_port": 465, "tls": "ssl",
            "to": ["me@x.com"], "from": "",
            "remote": {"enabled": True, "mailbox": "me@x.com",
                       "allowed_senders": ["me@x.com"], "token": "t" * 32}}
    p = tmp_path / "mail.json"
    p.write_text(__import__("json").dumps(data, ensure_ascii=False),
                 encoding="utf-8")
    monkeypatch.setattr(mail_core, "keyring_password", lambda user: "码")
    conf = mail_core.load_config(str(p))
    assert conf["remote"]["commands"] == {"template": True, "new": True}


# ---------- v6.22.9：指令一律大写写，解析大小写都认 ----------
def test_uppercase_commands_parse():
    for word, verb in (("TEMPLATE", "template"), ("NEW", "new"),
                       ("FOLLOW", "follow"), ("LIST", "list")):
        assert command_core.parse(word + "\n口令=" + "t" * 32)["verb"] == verb


def test_lowercase_still_accepted():
    assert command_core.parse("template\n口令=" + "t" * 32)["verb"] == "template"


def test_template_reply_uses_uppercase_and_mentions_new(cfg):
    text = command_core.render_template()
    assert "pm_workbench FOLLOW <" in text
    assert "NEW" in text
    assert "口令=" in text


# ---------- v6.22.10：主题必须带标记，动词写在主题里 ----------
def _tagged_conf(**remote):
    conf = _conf(**remote)
    conf["remote"]["subject_tag"] = "pm_workbench"
    return conf


def test_subject_tag_required(tmp_path, cfg, logs, monkeypatch):
    """主题不带 pm_workbench → 静默忽略（不回信、不写库）。

    共享邮箱里有大量厂家来信，给它们回信是骚扰，所以这里故意不回。"""
    db = _db(tmp_path, cfg)
    try:
        replies = []
        monkeypatch.setattr(remote_core, "reply",
                            lambda conf, msg, subj, body: replies.append(body))
        action, reason = remote_core.handle(
            db, _tagged_conf(),
            _msg(subject="随便写", body="NEW\n客户=甲方\n口令=" + "t" * 32),
            dry_run=False)
        assert (action, reason) == ("ignored", "no_tag")
        assert replies == []
        assert db.conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0] == 0
    finally:
        db.close()


def test_verb_from_subject(tmp_path, cfg, logs, monkeypatch):
    """主题写 pm_workbench NEW 项目名，正文只写字段。"""
    db = _db(tmp_path, cfg)
    try:
        replies = []
        monkeypatch.setattr(remote_core, "reply",
                            lambda conf, msg, subj, body: replies.append(subj))
        action, reason = remote_core.handle(
            db, _tagged_conf(mode="apply",
                             commands={"template": True, "new": True}),
            _msg(subject="pm_workbench NEW 甲方集团报价单",
                 body="客户=甲方集团\n产品=报价单\n口令=" + "t" * 32),
            dry_run=False)
        assert (action, reason) == ("written", "new")
        # reply() 被替身接住，这里看它收到的主题；加标记的逻辑由
        # test_reply_subject_carries_tag 单独验证
        assert replies[0] == "已新建项目"
    finally:
        db.close()


def test_subject_tag_case_insensitive():
    verb, key, err = command_core.parse_subject("PM_WORKBENCH new 报价单",
                                                "pm_workbench")
    assert (verb, key, err) == ("new", "报价单", "")


def test_subject_without_verb_still_works():
    """主题只有标记，动词写在正文第一行也认。"""
    parsed = command_core.parse("TEMPLATE\n口令=" + "t" * 32,
                                subject="pm_workbench", tag="pm_workbench")
    assert parsed["verb"] == "template" and not parsed["errors"]


def test_reply_subject_carries_tag(cfg, logs, monkeypatch):
    conf = _tagged_conf()
    sent = {}
    monkeypatch.setattr(remote_core.mail_core, "send",
                        lambda subject, body, c=None, **k: sent.setdefault(
                            "subject", subject) or "ok")
    remote_core.reply(conf, _msg(), "跟进模板", "正文")
    assert sent["subject"].startswith("pm_workbench ")


# ---------- v6.22.11：共享邮箱里只认带标记的信 ----------
def test_vendor_mail_without_tag_is_silently_ignored(tmp_path, cfg, logs, monkeypatch):
    """厂家来信没有标记：不回信、不写库、不当成口令错。"""
    db = _db(tmp_path, cfg)
    try:
        replies = []
        monkeypatch.setattr(remote_core, "reply",
                            lambda *a, **k: replies.append(a))
        action, reason = remote_core.handle(
            db, _tagged_conf(),
            _msg(subject="【某某厂家】12月报价单", body="这是厂家发来的报价单"),
            dry_run=False)
        assert (action, reason) == ("ignored", "no_tag")
        assert replies == []                      # 绝不回信给厂家
        assert db.conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] == 0
    finally:
        db.close()


def test_bracket_styles_are_accepted():
    for subject in ("pm_workbench NEW A", "[pm_workbench] NEW A",
                    "【pm_workbench】NEW A", "(pm_workbench) NEW A"):
        verb, key, err = command_core.parse_subject(subject, "pm_workbench")
        assert (verb, key) == ("new", "A") and not err, subject


def test_fetch_uses_subject_criteria(logs, monkeypatch):
    """主题过滤要下推给 IMAP（否则每轮都要拉厂家来信的正文）。"""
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
            return ("OK", [])

        def close(self):
            return ("OK", [b""])

        def logout(self):
            return ("BYE", [b""])

    fake = Fake()
    conf = _tagged_conf()
    inbox_core.fetch_unread(conf, 5, conn=fake, subject="pm_workbench")
    assert "SUBJECT" in str(seen["criteria"])
    assert "pm_workbench" in str(seen["criteria"])
