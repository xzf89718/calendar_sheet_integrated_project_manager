# -*- coding: utf-8 -*-
"""mail 模块的流水账（tools/mail/mail_log.py）：可查、可监控、绝不落邮件内容。

钉住四件事：
① 一条事件一行 JSON，带时间与动作，能按天/事件/级别查询与汇总；
② 隐私红线：正文/主题/字段值/口令一律不写，邮箱地址打码，Message-ID 只存哈希；
③ 写盘失败静默，不连累发信；
④ `mail log` 子命令能查明细、看汇总、出 JSON。
"""
import json

import pytest

from pm_workbench.tools.mail import mail_log as L


@pytest.fixture()
def logs(tmp_path, monkeypatch):
    folder = tmp_path / "logs"
    folder.mkdir()
    monkeypatch.setattr(L.diag, "log_dir", lambda: str(folder))
    return folder


def _lines(folder, day=None):
    path = L.path_for(day)
    assert path
    with open(path, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def test_record_writes_one_json_line_per_event(logs):
    assert L.record("send", host="smtp.qq.com", to_count=2, elapsed_ms=88)
    L.record("digest", result="ok")
    rows = _lines(logs)
    assert len(rows) == 2
    assert rows[0]["event"] == "send"
    assert rows[0]["level"] == "INFO"
    assert rows[0]["ts"].count(":") == 2          # 精确到秒
    assert rows[1]["result"] == "ok"


def test_email_content_is_never_written(logs):
    """正文/主题/字段值/口令/附件名一个字都不许进日志。"""
    L.record("remote", body="客户甲要报价单", subject="甲方项目",
             fields={"customer": "甲方"}, password="授权码",
             token="abcdefghijklmnop", attachment="合同.pdf",
             snippet="上周已发报价")
    text = open(L.path_for(), encoding="utf-8").read()
    for leaked in ("客户甲", "甲方项目", "授权码", "abcdefghijklmnop",
                   "合同.pdf", "上周已发报价"):
        assert leaked not in text
    assert _lines(logs)[0]["event"] == "remote"


def test_addresses_are_masked_and_ids_hashed(logs):
    L.record("remote", sender="alice@example.com",
             message_id=L.hash_id("<abc123@qq.com>"))
    row = _lines(logs)[0]
    assert row["sender"] == "a***@example.com"
    assert "abc123" not in json.dumps(row, ensure_ascii=False)
    assert len(row["message_id"]) == 12


def test_long_values_are_truncated(logs):
    L.record("send", result="x" * 500)
    row = _lines(logs)[0]
    assert len(row["result"]) <= L.MAX_VALUE_CHARS + 1
    assert row["result"].endswith("…")


def test_read_filters_and_orders_newest_first(logs):
    L.record("send")
    L.record("send", level="ERROR", reason="auth")
    L.record("preview")
    assert [r["event"] for r in L.read(1)] == ["preview", "send", "send"]
    assert len(L.read(1, event="send")) == 2
    assert len(L.read(1, level="error")) == 1
    assert L.read(1, limit=1)[0]["event"] == "preview"
    assert L.read(1, event="不存在") == []


def test_stats_counts_by_day_and_event(logs):
    L.record("send")
    L.record("send", level="ERROR", reason="smtp")
    L.record("preview")
    data = L.stats(3)
    assert data["total"] == 3 and data["ok"] == 2 and data["fail"] == 1
    assert data["by_event"]["send"] == 2
    today = data["by_day"][0]
    assert today["total"] == 3 and today["fail"] == 1


def test_failed_write_is_silent(tmp_path, monkeypatch):
    monkeypatch.setattr(L.diag, "log_dir", lambda: str(tmp_path / "没有这个目录"))
    assert L.record("send") is False              # 不抛异常，只返回 False


def test_prune_removes_old_files(logs):
    from datetime import date, timedelta
    old = L.path_for(date.today() - timedelta(days=90))
    assert old
    open(old, "w", encoding="utf-8").close()
    kept = L.path_for()
    open(kept, "w", encoding="utf-8").close()
    assert L.prune(30) == 1
    import os
    assert not os.path.exists(old) and os.path.exists(kept)


def test_cli_log_detail_and_stats(logs, capsys):
    from pm_workbench.tools.mail import __main__ as mail_cli

    L.record("send", host="smtp.qq.com", to_count=1)
    L.record("send", level="ERROR", reason="auth")
    assert mail_cli.main(["log"]) == 0
    out = capsys.readouterr().out
    assert "ERROR" in out and "auth" in out

    assert mail_cli.main(["log", "--stats"]) == 0
    stats_out = capsys.readouterr().out
    assert "条事件" in stats_out and "异常 1" in stats_out

    assert mail_cli.main(["log", "--level", "ERROR", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert len(rows) == 1 and rows[0]["reason"] == "auth"


def test_send_records_a_log_line(logs, monkeypatch):
    """发信无论成败都留一条：动作、结果、耗时——不记标题正文。"""
    from pm_workbench.tools.mail import mail_core

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def login(self, user, password):
            pass

        def send_message(self, msg):
            pass

    monkeypatch.setattr(mail_core.smtplib, "SMTP", FakeSMTP)
    conf = {"protocol": "smtp", "host": "smtp.test", "port": 465,
            "user": "u@test", "password": "pw", "smtp_host": "smtp.test",
            "smtp_port": 25, "tls": "none", "to": ["a@test"],
            "sender": "u@test", "prefix": "[T]", "weekdays_only": True,
            "allow_plaintext": True}
    mail_core.send("标题不许进日志", "正文也不许", conf)
    row = _lines(logs)[-1]
    assert row["event"] == "send"
    assert row["to_count"] == 1
    assert "标题不许进日志" not in json.dumps(row, ensure_ascii=False)
