# -*- coding: utf-8 -*-
"""运行日志（core/runlog.py）与邮件推送（core/mailer.py）的守门测试。

这两块都不许"因为日志/邮件出问题就把主流程搞坏"：
  · 运行日志：一行一条、按天分文件、14 天轮转、写失败静默；
  · 邮件：配置缺项与没开都要给人话；密码只从环境变量取；发信失败翻成 UserError。
"""
import os
from datetime import date, timedelta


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
    base = {"host": "smtp.test", "port": 465, "user": "me@test",
            "password_env": "PM_TEST_PW", "to": ["a@test", "b@test"],
            "sender": "me@test", "tls": "ssl", "prefix": "[T]"}
    base.update(kw)
    return base


class _Cfg:
    def __init__(self, notify):
        self.notify = notify


def test_mailer_config_errors_are_human():
    import pytest

    from pm_workbench.core import mailer

    with pytest.raises(mailer.UserError) as ei:
        mailer.load_config(_Cfg({}))
    assert "还没有配置" in ei.value.message and ei.value.hint

    with pytest.raises(mailer.UserError) as ei:
        mailer.load_config(_Cfg({"email": {"enabled": False}}))
    assert "没开" in ei.value.message

    with pytest.raises(mailer.UserError) as ei:
        mailer.load_config(_Cfg({"email": {"host": "h", "user": "u"}}))
    assert "缺这几项" in ei.value.message


def test_mailer_config_normalizes_to_list():
    from pm_workbench.core import mailer

    conf = mailer.load_config(_Cfg({"email": {
        "host": "h", "user": "u", "password_env": "E", "to": "a@x; b@x"}}))
    assert conf["to"] == ["a@x", "b@x"]
    assert conf["tls"] == "ssl" and conf["port"] == 465


def test_mailer_requires_password_env():
    import pytest

    from pm_workbench.core import mailer

    os.environ.pop("PM_TEST_PW", None)
    with pytest.raises(mailer.UserError) as ei:
        mailer.send("主题", "正文", _conf())
    assert "PM_TEST_PW" in ei.value.message


def test_mailer_send_uses_smtp(monkeypatch):
    from pm_workbench.core import mailer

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

    monkeypatch.setenv("PM_TEST_PW", "授权码")
    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", FakeSMTP)
    info = mailer.send("逾期 1 / 今天 0", "正文", _conf())
    assert sent["host"] == "smtp.test" and sent["port"] == 465
    assert sent["login"] == ("me@test", "授权码")
    assert sent["subject"] == "[T] 逾期 1 / 今天 0"
    assert "a@test" in sent["to"] and "正文" in sent["body"]
    assert "2 人" in info


def test_mailer_smtp_error_becomes_user_error(monkeypatch):
    import pytest

    from pm_workbench.core import mailer

    class BadSMTP:
        def __init__(self, *a, **k):
            raise OSError("连不上")

    monkeypatch.setenv("PM_TEST_PW", "x")
    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", BadSMTP)
    with pytest.raises(mailer.UserError) as ei:
        mailer.send("s", "b", _conf())
    assert "发信失败" in ei.value.message and "smtp.test" in ei.value.hint


def test_mailer_digest_from_db(seeded):
    from pm_workbench.core import mailer

    subject, body = mailer.build_digest(seeded)
    assert "逾期" in subject and "今天" in subject
    assert "待跟进" in body and "pm_workbench" in body


def test_mailer_digest_without_db():
    from pm_workbench.core import mailer

    subject, body = mailer.build_digest(None)
    assert "没有打开数据库" in subject and body
