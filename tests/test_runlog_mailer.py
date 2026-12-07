# -*- coding: utf-8 -*-
"""运行日志（core/runlog.py）与邮件模块（tools/mail/mail_core.py）的守门测试。

这两块都不许"因为日志/邮件出问题就把主流程搞坏"：
  · 运行日志：一行一条、按天分文件、14 天轮转、写失败静默；
  · 邮件：配置缺项与没开都要给人话；密码只从环境变量取；发信失败翻成 UserError。
"""
import os
from datetime import date, timedelta

import pytest


def _use_tmp_logs(monkeypatch, tmp_path):
    from pm_workbench.core import diag
    monkeypatch.setattr(diag, "log_dir", lambda: str(tmp_path))
    return tmp_path


def test_runlog_writes_one_line_per_event(tmp_path, monkeypatch):
    from pm_workbench.core import runlog

    _use_tmp_logs(monkeypatch, tmp_path)
    runlog.log("启动", version="6.9.0", projects=6, view="aggregate")
    runlog.log("发邮件", subject="逾期 1 / 今天 0", result="smtp:465 → 1 人")
    path = runlog.path_for()
    lines = open(path, encoding="utf-8").read().splitlines()
    assert len(lines) == 2
    assert " INFO 启动 " in lines[0]
    assert "version=6.9.0" in lines[0] and "projects=6" in lines[0]
    assert "event" not in lines[0]                 # 事件名就是第二列
    assert "subject=逾期 1 / 今天 0" in lines[1]


def test_runlog_skips_empty_fields_and_flattens_newlines(tmp_path,
                                                         monkeypatch):
    from pm_workbench.core import runlog

    _use_tmp_logs(monkeypatch, tmp_path)
    runlog.log("导入", rows=12, note="第一行\n第二行", empty="")
    line = open(runlog.path_for(), encoding="utf-8").read().strip()
    assert "empty=" not in line
    assert "\n" not in line and "note=第一行 第二行" in line


def test_runlog_prune_keeps_recent_days(tmp_path, monkeypatch):
    from pm_workbench.core import runlog

    _use_tmp_logs(monkeypatch, tmp_path)
    old = tmp_path / f"run-{(date.today() - timedelta(days=40)):%Y%m%d}.log"
    old.write_text("旧", encoding="utf-8")
    keep = tmp_path / f"run-{(date.today() - timedelta(days=3)):%Y%m%d}.log"
    keep.write_text("新", encoding="utf-8")
    other = tmp_path / "error-20260101_000000-unexpected.log"
    other.write_text("别删我", encoding="utf-8")
    assert runlog.prune() == 1
    assert not old.exists() and keep.exists() and other.exists()


def test_runlog_is_silent_when_unwritable(monkeypatch, tmp_path):
    from pm_workbench.core import runlog

    _use_tmp_logs(monkeypatch, tmp_path)

    def boom(*a, **k):
        raise OSError("磁盘只读")

    monkeypatch.setattr("builtins.open", boom)
    runlog.log("启动")          # 不许抛


def test_runlog_startup_logs_and_prunes(tmp_path, monkeypatch):
    from pm_workbench.core import runlog

    _use_tmp_logs(monkeypatch, tmp_path)
    stale = tmp_path / f"run-{date.today() - timedelta(days=30):%Y%m%d}.log"
    stale.write_text("x", encoding="utf-8")
    runlog.startup(version="6.9.0", db_name="sales_pm.db", projects=3,
                   view="aggregate", elapsed_ms=123)
    text = open(runlog.path_for(), encoding="utf-8").read()
    assert "启动" in text and "elapsed_ms=123" in text
    assert not stale.exists()


def _conf(**kw):
    base = {"protocol": "imap", "host": "imap.test", "port": 993,
            "user": "me@test", "password": "授权码",
            "smtp_host": "smtp.test", "smtp_port": 465, "tls": "ssl",
            "to": ["a@test", "b@test"], "sender": "me@test", "prefix": "[T]"}
    base.update(kw)
    return base


def test_mailer_template_and_write(tmp_path):
    from pm_workbench.tools.mail import mail_core as mailer

    path = tmp_path / "mail.json"
    assert not path.exists()
    mailer.write_config(path=str(path))
    text = path.read_text(encoding="utf-8")
    assert "protocol" in text and "password" in text
    # 已有配置时不允许静默覆盖
    import pytest
    with pytest.raises(mailer.UserError) as ei:
        mailer.write_config(path=str(path))
    assert "已经存在" in ei.value.message


def test_mailer_write_updates_keys(tmp_path):
    from pm_workbench.tools.mail import mail_core as mailer

    path = tmp_path / "mail.json"
    mailer.write_config({"protocol": "pop3", "host": "pop.qq.com",
                         "port": 995, "user": "u@x", "password": "k",
                         "to": ["a@x"], "sender": "u@x"}, path=str(path))
    conf = mailer.load_config(str(path))
    assert conf["protocol"] == "pop3"
    assert conf["port"] == 995          # pop3 预设
    assert conf["smtp_port"] == 465
    assert conf["to"] == ["a@x"]


def test_mailer_config_errors_are_human(tmp_path):
    import json

    import pytest

    from pm_workbench.tools.mail import mail_core as mailer

    missing = tmp_path / "mail.json"
    with pytest.raises(mailer.UserError) as ei:
        mailer.load_config(str(missing))
    assert "还没有邮件配置" in ei.value.message

    missing.write_text("{坏 json", encoding="utf-8")
    with pytest.raises(mailer.UserError) as ei:
        mailer.load_config(str(missing))
    assert "读不了" in ei.value.message

    partial = tmp_path / "p.json"
    partial.write_text(json.dumps({"host": "imap.x", "user": "u"}),
                       encoding="utf-8")
    with pytest.raises(mailer.UserError) as ei:
        mailer.load_config(str(partial))
    assert "处要改" in ei.value.message and "mail check" in ei.value.hint
    assert "user" in ei.value.hint or "to" in ei.value.hint


def test_mailer_requires_password(tmp_path):
    import json

    import pytest

    from pm_workbench.tools.mail import mail_core as mailer

    path = tmp_path / "mail.json"
    # 其余字段都合法，只留密码空白 —— 这样才会走到"取不到授权码"那条路
    path.write_text(json.dumps({"host": "imap.x.com", "user": "u@x.com",
                                "to": ["a@x.com"], "password": ""}),
                    encoding="utf-8")
    with pytest.raises(mailer.UserError) as ei:
        mailer.load_config(str(path))
    # v6.22.0：空白密码走"取不到授权码"，提示里给出三条路
    assert "取不到邮箱授权码" in ei.value.message
    assert "mail config --password" in ei.value.hint


def test_mailer_send_uses_smtp(monkeypatch):
    from pm_workbench.tools.mail import mail_core as mailer

    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=None, context=None):
            sent["host"], sent["port"] = host, port

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def login(self, user, pw):
            sent["login"] = (user, pw)

        def send_message(self, msg):
            sent["subject"] = msg["Subject"]
            sent["to"] = msg["To"]
            sent["body"] = msg.get_content()

    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", FakeSMTP)
    info = mailer.send("逾期 1 / 今天 0", "正文", _conf())
    assert sent["host"] == "smtp.test" and sent["port"] == 465
    assert sent["login"] == ("me@test", "授权码")
    assert sent["subject"] == "[T] 逾期 1 / 今天 0"
    assert "a@test" in sent["to"] and "正文" in sent["body"]
    assert "2 人" in info


def test_mailer_smtp_error_becomes_user_error(monkeypatch):
    import pytest

    from pm_workbench.tools.mail import mail_core as mailer

    class BadSMTP:
        def __init__(self, *a, **k):
            raise OSError("连不上")

    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", BadSMTP)
    with pytest.raises(mailer.UserError) as ei:
        mailer.send("s", "b", _conf())
    assert "发信失败" in ei.value.message and "smtp.test" in ei.value.hint


def test_mailer_digest_from_db(seeded):
    from pm_workbench.tools.mail import mail_core as mailer

    subject, body = mailer.build_digest(seeded)
    assert "逾期" in subject and "今天" in subject
    assert "待跟进" in body and "pm_workbench" in body


def test_mailer_digest_without_db():
    from pm_workbench.tools.mail import mail_core as mailer

    subject, body = mailer.build_digest(None)
    assert "没有打开数据库" in subject and body


def test_mail_test_message_hides_password():
    """测试邮件只报配置摘要，密码一个字节都不许出现在正文里。"""
    from pm_workbench.tools.mail import mail_core as mailer

    subject, body = mailer.build_test_message(_conf(password="超级机密"))
    assert "测试邮件" in subject
    assert "smtp.test:465" in body and "me@test" in body
    assert "超级机密" not in body and "password" not in body.lower()


def test_schedule_command_and_cron_line():
    """计划任务跑的是同一个解释器 + 模块名，不依赖 PATH 上的短命令。"""
    from pm_workbench.tools.mail import schedule_core as sched

    cmd = sched.command()
    assert "-m pm_workbench.tools.mail send" in cmd
    line = sched.cron_line("18:30")
    assert line.startswith("30 18 * * 1-5")
    assert "pm_workbench.tools.mail send" in line


def test_schedule_install_windows(monkeypatch):
    """install 调 schtasks：参数里有任务名、时间、命令行。"""
    from pm_workbench.tools.mail import schedule_core as sched

    seen = {}

    class R:
        returncode = 0
        stdout = stderr = ""

    def fake(args):
        seen["args"] = args
        return R()

    monkeypatch.setattr(sched.os, "name", "nt")
    monkeypatch.setattr(sched, "_run", fake)
    msg = sched.install("07:05")
    assert "07:05" in msg
    args = seen["args"]
    assert args[0] == "schtasks" and "pm_workbench_mail" in args
    assert "07:05" in args and any("mail send" in x for x in args)


def test_schedule_install_failure_is_human(monkeypatch):
    import pytest

    from pm_workbench.tools.mail import schedule_core as sched

    class R:
        returncode = 1
        stdout = ""
        stderr = "拒绝访问"

    monkeypatch.setattr(sched.os, "name", "nt")
    monkeypatch.setattr(sched, "_run", lambda args: R())
    with pytest.raises(sched.UserError) as ei:
        sched.install("09:00")
    assert "注册计划任务失败" in ei.value.message
    assert "管理员" in ei.value.hint


def test_schedule_status_when_missing(monkeypatch):
    from pm_workbench.tools.mail import schedule_core as sched

    class R:
        returncode = 1
        stdout = ""
        stderr = "找不到"

    monkeypatch.setattr(sched.os, "name", "nt")
    monkeypatch.setattr(sched, "_run", lambda args: R())
    assert "还没注册" in sched.status()


def test_schedule_pause_resume(monkeypatch):
    from pm_workbench.tools.mail import schedule_core as sched

    calls = []

    class R:
        returncode = 0
        stdout = stderr = ""

    def fake(args):
        calls.append(args[1])
        return R()

    monkeypatch.setattr(sched.os, "name", "nt")
    monkeypatch.setattr(sched, "_run", fake)
    assert "已暂停" in sched.pause()
    assert "已恢复" in sched.resume()
    assert calls == ["/Change", "/Change"]


def _cfgdata(**kw):
    base = {"protocol": "imap", "host": "imap.qq.com", "port": 993,
            "user": "me@qq.com", "password": "授权码",
            "smtp_host": "smtp.qq.com", "smtp_port": 465, "tls": "ssl",
            "to": ["me@qq.com"]}
    base.update(kw)
    return base


def test_validate_catches_common_mistakes():
    from pm_workbench.tools.mail import mail_core as m

    assert m.validate(_cfgdata()) == []

    bad = m.validate(_cfgdata(protocol="imaap", tls="tsl", port="abc",
                              host="http://imap.qq.com",
                              user="me", to=["a@x", "b"],
                              password="", passwd="typo"))
    text = " ".join(bad)
    for want in ("protocol 只能是", "tls 只能是", "port 要写数字",
                 "host 只写域名", "user 应该",
                 "收件人不像邮箱", "不认识"):
        assert want in text, want
    # v6.22.0 起密码不再在 validate 里判空：keyring / 环境变量都可能提供，
    # 真正的"取不到授权码"由 load_config 报（见 tests/test_mail_keyring.py）


def test_validate_flags_port_tls_mismatch():
    from pm_workbench.tools.mail import mail_core as m

    problems = m.validate(_cfgdata(smtp_port=587, tls="ssl"))
    assert any("587 一般配 tls=starttls" in p for p in problems)
    problems = m.validate(_cfgdata(port=70000))
    assert any("65535" in p for p in problems)


def test_validate_flags_protocol_host_mismatch():
    from pm_workbench.tools.mail import mail_core as m

    problems = m.validate(_cfgdata(host="smtp.qq.com", protocol="imap"))
    assert any("收信" in p for p in problems)


def test_load_config_reports_all_problems(tmp_path):
    import json

    import pytest

    from pm_workbench.tools.mail import mail_core as m

    p = tmp_path / "mail.json"
    p.write_text(json.dumps({"host": "imap.x", "user": "u"}), encoding="utf-8")
    with pytest.raises(m.UserError) as ei:
        m.load_config(str(p))
    assert "有" in ei.value.message and "处要改" in ei.value.message
    assert "mail check" in ei.value.hint


def test_check_connection_ok(monkeypatch):
    from pm_workbench.tools.mail import mail_core as m

    class OK:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def login(self, u, pw):
            assert pw == "授权码"

    monkeypatch.setattr(m.smtplib, "SMTP_SSL", OK)
    assert "正常" in m.check_connection(_conf())


def test_check_connection_auth_error(monkeypatch):
    import smtplib

    import pytest

    from pm_workbench.tools.mail import mail_core as m

    class Bad:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def login(self, u, pw):
            raise smtplib.SMTPAuthenticationError(535, b"bad")

    monkeypatch.setattr(m.smtplib, "SMTP_SSL", Bad)
    with pytest.raises(m.UserError) as ei:
        m.check_connection(_conf())
    assert "授权码不对" in ei.value.message


def test_weekdays_only_default_and_override(monkeypatch):
    """工作日开关：默认只在周一到周五发；配置关掉就每天都发。"""
    import datetime as dt

    from pm_workbench.tools.mail import mail_core as m

    mon, sat = dt.date(2026, 6, 1), dt.date(2026, 6, 6)
    assert m.is_weekday(mon, {"weekdays_only": True}) is True
    assert m.is_weekday(sat, {"weekdays_only": True}) is False
    assert m.is_weekday(sat, {"weekdays_only": False}) is True
    # 模板默认开
    assert m.TEMPLATE["weekdays_only"] is True


def test_schedule_uses_weekly_for_weekdays(monkeypatch):
    from pm_workbench.tools.mail import schedule_core as sched

    seen = {}

    class R:
        returncode = 0
        stdout = stderr = ""

    monkeypatch.setattr(sched.os, "name", "nt")
    monkeypatch.setattr(sched, "_weekdays_only", lambda: True)
    monkeypatch.setattr(sched, "_run", lambda a: (seen.setdefault("args", a), R())[1])
    msg = sched.install("09:00")
    assert "工作日" in msg
    assert "/SC" in seen["args"] and "WEEKLY" in seen["args"]
    assert "MON,TUE,WED,THU,FRI" in seen["args"]

    monkeypatch.setattr(sched, "_weekdays_only", lambda: False)
    seen.clear()
    msg = sched.install("09:00")
    assert "每天" in msg and "DAILY" in seen["args"]
    assert sched.cron_line("09:00", weekdays_only=True).split()[4] == "1-5"
    assert sched.cron_line("09:00", weekdays_only=False).split()[4] == "*"


def test_schedule_status_mentions_weekday_cron(monkeypatch):
    from pm_workbench.tools.mail import schedule_core as sched

    monkeypatch.setattr(sched.os, "name", "posix")
    monkeypatch.setattr(sched, "_weekdays_only", lambda: True)
    assert "1-5" in sched.status()


# ---------- v6.19.3：不带子命令不许直接发信 ----------
def test_no_subcommand_prints_usage_and_does_not_send(monkeypatch, capsys):
    """setup 之后顺手敲 `mail` 不能把邮件发出去（以前默认 send）。"""
    from pm_workbench.tools.mail import __main__ as mail_cli
    from pm_workbench.tools.mail import mail_core

    called = {}

    def fail_send(*a, **k):
        called["send"] = True
        raise AssertionError("没写子命令不该发信")

    monkeypatch.setattr(mail_core, "send", fail_send)
    monkeypatch.setattr(mail_core, "send_due_digest", fail_send)
    assert mail_cli.main([]) == 2
    out = capsys.readouterr().out
    assert "usage: mail" in out
    assert "mail send" in out
    assert not called


def test_explicit_send_still_works(monkeypatch, capsys):
    """显式写 send 才发；用假的 send 验证确实走到了发送逻辑。"""
    from pm_workbench.tools.mail import __main__ as mail_cli
    from pm_workbench.tools.mail import mail_core

    monkeypatch.setattr(mail_core, "load_config", lambda: {
        "smtp_host": "smtp.example.com", "smtp_port": 465, "tls": "ssl",
        "user": "u", "password": "p", "to": ["a@b.c"], "sender": "u",
        "prefix": "[测试]", "host": "imap.example.com", "port": 993,
        "protocol": "imap", "weekdays_only": True})
    sent = {}

    def fake_digest(db=None, conf=None):
        sent["ok"] = True
        return "标题", "smtp.example.com:465 → 1 人"

    monkeypatch.setattr(mail_core, "send_due_digest", fake_digest)

    class _FakeDb:
        def close(self):
            pass

    monkeypatch.setattr(mail_cli, "_open_db", lambda: _FakeDb())
    assert mail_cli.main(["send"]) == 0
    assert sent.get("ok")


# ---------- v6.19.4：tls=none 不许对公网明文发信 ----------
def _plain_conf(**over):
    base = {
        "protocol": "smtp", "host": "smtp.example.com", "port": 465,
        "user": "u@example.com", "password": "授权码", "smtp_host":
        "smtp.example.com", "smtp_port": 25, "tls": "none",
        "to": ["a@example.com"], "sender": "u@example.com",
        "prefix": "[测试]", "weekdays_only": True,
        "allow_plaintext": False,
    }
    base.update(over)
    return base


class _FakeSMTP:
    """记下被调用过就够；真连网会拖慢测试、也不该连。"""

    instances = []

    def __init__(self, host, port, timeout=None):
        _FakeSMTP.instances.append((host, port))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def login(self, user, password):
        pass

    def send_message(self, msg):
        pass


def test_plaintext_to_public_host_is_refused(monkeypatch):
    from pm_workbench.tools.mail import mail_core
    from pm_workbench.core.errors import UserError

    _FakeSMTP.instances = []
    monkeypatch.setattr(mail_core.smtplib, "SMTP", _FakeSMTP)
    with pytest.raises(UserError) as ei:
        mail_core.send("标题", "正文", _plain_conf())
    assert "明文" in ei.value.message
    assert not _FakeSMTP.instances, "拒绝时不能真的去连服务器"


def test_plaintext_to_loopback_is_allowed(monkeypatch):
    from pm_workbench.tools.mail import mail_core

    _FakeSMTP.instances = []
    monkeypatch.setattr(mail_core.smtplib, "SMTP", _FakeSMTP)
    mail_core.send("标题", "正文", _plain_conf(smtp_host="127.0.0.1"))
    assert _FakeSMTP.instances == [("127.0.0.1", 25)]


def test_plaintext_allowed_when_explicitly_opted_in(monkeypatch):
    from pm_workbench.tools.mail import mail_core

    _FakeSMTP.instances = []
    monkeypatch.setattr(mail_core.smtplib, "SMTP", _FakeSMTP)
    mail_core.send("标题", "正文", _plain_conf(allow_plaintext=True))
    assert _FakeSMTP.instances


def test_check_connection_also_refuses_plaintext(monkeypatch):
    from pm_workbench.tools.mail import mail_core
    from pm_workbench.core.errors import UserError

    _FakeSMTP.instances = []
    monkeypatch.setattr(mail_core.smtplib, "SMTP", _FakeSMTP)
    with pytest.raises(UserError):
        mail_core.check_connection(_plain_conf())
    assert not _FakeSMTP.instances


def test_validate_flags_plaintext_to_public_host():
    from pm_workbench.tools.mail import mail_core

    problems = mail_core.validate({
        "protocol": "smtp", "host": "smtp.example.com", "user": "u@e.com",
        "password": "x", "to": ["a@e.com"], "tls": "none",
        "smtp_host": "smtp.example.com",
    })
    assert any("明文" in p for p in problems)

    ok = mail_core.validate({
        "protocol": "smtp", "host": "smtp.example.com", "user": "u@e.com",
        "password": "x", "to": ["a@e.com"], "tls": "none",
        "smtp_host": "localhost",
    })
    assert not any("明文" in p for p in ok)


# ---------- v6.19.5：预览叫 preview；send 也认 --dry-run ----------
def _patch_digest(monkeypatch, sent):
    from pm_workbench.tools.mail import __main__ as mail_cli
    from pm_workbench.tools.mail import mail_core

    def fake_build(db=None, conf=None):
        return "标题", "正文"

    def fake_send(*a, **k):
        sent["sent"] = True
        return "标题", "smtp:465 → 1 人"

    class _FakeDb:
        def close(self):
            pass

    monkeypatch.setattr(mail_cli, "_open_db", lambda: _FakeDb())
    monkeypatch.setattr(mail_core, "build_digest", fake_build)
    monkeypatch.setattr(mail_core, "send_due_digest", fake_send)
    monkeypatch.setattr(mail_core, "load_config", lambda: {})


def test_preview_prints_body_without_sending(monkeypatch, capsys):
    from pm_workbench.tools.mail import __main__ as mail_cli

    sent = {}
    _patch_digest(monkeypatch, sent)
    assert mail_cli.main(["preview"]) == 0
    out = capsys.readouterr().out
    assert "标题：标题" in out and "正文" in out
    assert not sent, "preview 不该发信"


def test_send_with_dry_run_flag_does_not_send(monkeypatch, capsys):
    from pm_workbench.tools.mail import __main__ as mail_cli

    sent = {}
    _patch_digest(monkeypatch, sent)
    assert mail_cli.main(["send", "--dry-run"]) == 0
    assert "正文" in capsys.readouterr().out
    assert not sent, "send --dry-run 不该发信"


def test_send_without_flag_sends(monkeypatch, capsys):
    from pm_workbench.tools.mail import __main__ as mail_cli

    sent = {}
    _patch_digest(monkeypatch, sent)
    assert mail_cli.main(["send"]) == 0
    assert sent.get("sent"), "没有 --dry-run 就该真发（这里被替身接住）"


def test_dry_run_subcommand_is_gone(capsys):
    """旧名 dry-run 已退役：写它应该被 argparse 拒（退出码 2）。"""
    from pm_workbench.tools.mail import __main__ as mail_cli

    with pytest.raises(SystemExit) as ei:
        mail_cli.main(["dry-run"])
    assert ei.value.code == 2
