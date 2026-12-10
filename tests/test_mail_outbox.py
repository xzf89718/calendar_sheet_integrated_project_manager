# -*- coding: utf-8 -*-
"""回执队列（v6.27.1）：写库成功但回信失败时，确认不能丢。

钉住五件事：
① 回信失败 → 回执进本地队列（`logs/mail-outbox.jsonl`），不静默丢；
② 下一轮先补发，发出去就从队列删掉；
③ 补发仍失败 → 累加 attempts，到上限或超 48 小时丢弃并记 `reply_drop` ERROR；
④ 同一条（收件人 + 主题 + 原信 Message-ID）只留一份，不会越堆越多；
⑤ 授权码都没取到时不算"试过失败"，别把重试次数烧光。
"""
import json

import pytest

import pm_workbench.core.diag as diag
from pm_workbench.tools.mail import mail_log, outbox


@pytest.fixture()
def logs(tmp_path, monkeypatch):
    folder = tmp_path / "logs"
    folder.mkdir()
    monkeypatch.setattr(diag, "log_dir", lambda: str(folder))
    return folder


def _msg(frm="boss@example.com", mid="<abc@x>"):
    return {"from": frm, "message_id": mid, "subject": "x"}


def _conf(password="码"):
    return {"password": password, "user": "me@x.com", "to": ["me@x.com"],
            "sender": "me@x.com", "prefix": "[T]", "tls": "none",
            "smtp_host": "smtp.x", "smtp_port": 25, "allow_plaintext": True,
            "remote": {"subject_tag": "pm_workbench"}}


def test_enqueue_then_pending(logs):
    assert outbox.count() == 0
    assert outbox.enqueue(_conf(), _msg(), "已新建项目", "项目：ab12cd34")
    assert outbox.count() == 1
    item = outbox.pending()[0]
    assert item["subject"] == "Re: pm_workbench 已新建项目"
    assert item["body"] == "项目：ab12cd34"
    assert item["to"] == "boss@example.com"
    assert item["attempts"] == 0


def test_enqueue_dedupes_same_receipt(logs):
    conf = _conf()
    outbox.enqueue(conf, _msg(), "已新建项目", "第一次")
    outbox.enqueue(conf, _msg(), "已新建项目", "第二次")
    assert outbox.count() == 1
    assert outbox.pending()[0]["body"] == "第二次"


def test_flush_sends_and_clears(logs, monkeypatch):
    sent: list = []
    from pm_workbench.tools.mail import mail_core
    monkeypatch.setattr(mail_core, "deliver",
                        lambda m, conf=None: sent.append(
                            (m["Subject"], m.get_content(), m["To"])))
    outbox.enqueue(_conf(), _msg(), "已新建项目", "项目：ab12cd34")
    got, left = outbox.flush(_conf())
    assert (got, left) == (1, 0)
    assert sent and sent[0][0] == "[T] Re: pm_workbench 已新建项目"
    assert outbox.count() == 0
    assert any("reply_retry_ok" in ln for ln in _lines(logs))


def test_flush_failure_keeps_and_counts_attempts(logs, monkeypatch):
    from pm_workbench.tools.mail import mail_core

    def boom(*_a, **_k):
        raise OSError("smtp down")

    monkeypatch.setattr(mail_core, "deliver", boom)
    outbox.enqueue(_conf(), _msg(), "已新建项目", "x")
    got, left = outbox.flush(_conf())
    assert (got, left) == (0, 1)
    assert outbox.pending()[0]["attempts"] == 1
    assert outbox.pending()[0]["last_error"] == "OSError"


def test_flush_drops_after_max_attempts(logs, monkeypatch):
    from pm_workbench.tools.mail import mail_core
    monkeypatch.setattr(mail_core, "deliver",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("no")))
    outbox.enqueue(_conf(), _msg(), "已新建项目", "x")
    for _ in range(outbox.MAX_ATTEMPTS):
        outbox.flush(_conf())
    assert outbox.count() == 0                      # 试够次数就丢
    assert any("reply_drop" in ln for ln in _lines(logs))


def test_flush_drops_expired_receipt(logs, monkeypatch):
    from pm_workbench.tools.mail import mail_core
    monkeypatch.setattr(mail_core, "deliver", lambda *a, **k: None)
    outbox.enqueue(_conf(), _msg(), "已新建项目", "x")
    items = outbox.pending()
    items[0]["ts"] = "2020-01-01 00:00:00"
    outbox._write(items)
    got, left = outbox.flush(_conf())
    assert (got, left) == (0, 0)
    assert outbox.count() == 0


def test_flush_without_password_does_not_burn_attempts(logs):
    outbox.enqueue(_conf(), _msg(), "已新建项目", "x")
    got, left = outbox.flush(_conf(password=""))
    assert (got, left) == (0, 1)
    assert outbox.pending()[0]["attempts"] == 0


def test_safe_reply_queues_on_failure(logs, monkeypatch):
    from pm_workbench.tools.mail import remote_core

    def boom(*_a, **_k):
        raise OSError("smtp down")

    monkeypatch.setattr(remote_core, "reply", boom)
    ok = remote_core._safe_reply(_conf(), _msg(), "已新建项目", "x")
    assert ok is False
    assert outbox.count() == 1


def _lines(folder):
    import glob
    out: list = []
    for path in sorted(glob.glob(str(folder / "mail-*.log"))):
        with open(path, encoding="utf-8") as f:
            out.extend(x.rstrip() for x in f if x.strip())
    return out


def test_safe_reply_success_is_logged(logs, monkeypatch):
    """v6.28.6：成功回信也记一条 reply_ok（只记 Message-ID 哈希，不记主题/正文）。"""
    from pm_workbench.tools.mail import remote_core

    monkeypatch.setattr(remote_core, "reply", lambda *a, **k: "ok")
    ok = remote_core._safe_reply(_conf(), _msg(), "已新建项目", "项目：ab12cd34")
    assert ok is True
    lines = _lines(logs)
    assert any("reply_ok" in ln for ln in lines)
    assert outbox.count() == 0
    # 主题带口令，正文是回执——一律不许进流水账
    assert all("已新建项目" not in ln and "ab12cd34" not in ln for ln in lines)


def test_safe_reply_failure_logs_failed_not_ok(logs, monkeypatch):
    from pm_workbench.tools.mail import remote_core

    def boom(*_a, **_k):
        raise OSError("smtp down")

    monkeypatch.setattr(remote_core, "reply", boom)
    assert remote_core._safe_reply(_conf(), _msg(), "已新建项目", "x") is False
    lines = _lines(logs)
    assert any("reply_failed" in ln for ln in lines)
    assert not any("reply_ok" in ln for ln in lines)
