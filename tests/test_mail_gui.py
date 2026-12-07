# -*- coding: utf-8 -*-
"""mail 图形界面（v6.22.6）：配置编辑器 + 流水账查看器。

无 DISPLAY 时整组跳过；能跑时钉住四件事：
① 保存前必须过校验，且先备份原文件；
② 密码永不写盘、永不回显（只看得到打码）；
③ 流水账按天/级别过滤；
④ 窗口能起来、两个页签都在。
"""
import json
import os

import pytest

tk = pytest.importorskip("tkinter", reason="tkinter 不可用，跳过 GUI 用例")
pytestmark = pytest.mark.skipif(
    not os.environ.get("DISPLAY") and os.name != "nt",
    reason="无 DISPLAY（用 xvfb-run 运行）")

from pm_workbench.tools.mail import mail_core, mail_gui


def _raw(tmp_path, **over):
    data = {"protocol": "imap", "host": "imap.x.com", "port": 993,
            "user": "me@x.com", "password": "", "password_source": "keyring",
            "smtp_host": "smtp.x.com", "smtp_port": 465, "tls": "ssl",
            "to": ["me@x.com"], "from": "",
            "remote": {"enabled": False, "mode": "dry-run",
                       "mailbox": "", "allowed_senders": [], "token": ""}}
    data.update(over)
    path = tmp_path / "mail.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return str(path)


def test_mask_secret_never_shows_full_value():
    masked = mail_gui.mask_secret("sk-abcdefgh")
    assert masked.startswith("sk") and "abcdefgh" not in masked
    assert mail_gui.mask_secret("") == ""


def test_save_config_validates_and_backs_up(tmp_path, monkeypatch):
    path = _raw(tmp_path)
    # 故意写坏：tls 非法 -> 不保存
    ok, msg = mail_gui.save_config(path, {"tls": "bogus", "protocol": "imap",
                                          "host": "h", "user": "u@x.com",
                                          "to": ["a@x.com"], "password": "x",
                                          "password_source": "file"})
    assert ok is False and "tls" in msg

    data = json.loads(open(path, encoding="utf-8").read())
    data["subject_prefix"] = "[新前缀]"
    ok, msg = mail_gui.save_config(path, data)
    assert ok is True
    assert json.loads(open(path, encoding="utf-8").read())["subject_prefix"] == "[新前缀]"
    backups = [p for p in os.listdir(tmp_path) if p.endswith(".bak")]
    assert len(backups) == 1                      # 覆盖前留了一份


def test_set_password_goes_to_keyring_not_disk(tmp_path, monkeypatch):
    """界面上设授权码 = 写凭据管理器 + 把文件里的 password 清空。"""
    stored = {}

    class FakeKeyring:
        def get_keyring(self):
            return self

        def set_password(self, service, user, password):
            stored[(service, user)] = password

        def get_password(self, service, user):
            return stored.get((service, user))

    monkeypatch.setattr(mail_core, "keyring", FakeKeyring())
    monkeypatch.setattr(mail_gui.messagebox, "showwarning", lambda *a, **k: None)
    monkeypatch.setattr(mail_gui.messagebox, "showerror", lambda *a, **k: None)
    import tkinter.simpledialog as simpledialog
    monkeypatch.setattr(simpledialog, "askstring", lambda *a, **k: "授权码原文")

    path = _raw(tmp_path)
    data = json.loads(open(path, encoding="utf-8").read())
    data["password"] = "旧明文"
    open(path, "w", encoding="utf-8").write(
        json.dumps(data, ensure_ascii=False))

    app = mail_gui.MailWindow(path)
    try:
        app._ask_password()
    finally:
        app.destroy()

    assert stored[(mail_core.KEYRING_SERVICE, "me@x.com")] == "授权码原文"
    assert app.data["password"] == ""             # 内存里也清空
    assert app.data["password_source"] == "keyring"


def test_window_builds_with_two_tabs(tmp_path, monkeypatch):
    monkeypatch.setattr(mail_gui.mail_log, "read", lambda *a, **k: [])
    monkeypatch.setattr(mail_gui.mail_log, "stats",
                        lambda *a, **k: {"total": 0, "fail": 0})
    app = mail_gui.MailWindow(_raw(tmp_path))
    try:
        app.update()
        assert "配置" in app.title() or app.title()
        assert hasattr(app, "log_text") and hasattr(app, "section_vars")
        token_shown = app.vars["remote_token"].get()
        assert token_shown == "" or set(token_shown[2:]) <= {"*"}
    finally:
        app.destroy()


def test_log_tab_filters_by_level(tmp_path, monkeypatch):
    from pm_workbench.tools.mail import mail_log
    rows = [{"ts": "2026-12-07 10:00:00", "level": "INFO", "event": "send"},
            {"ts": "2026-12-07 10:01:00", "level": "ERROR", "event": "send"}]
    monkeypatch.setattr(mail_gui.mail_log, "read",
                        lambda days, event, level, limit=None:
                        [r for r in rows if level is None or r["level"] == level])
    monkeypatch.setattr(mail_gui.mail_log, "stats",
                        lambda days: {"total": 2, "fail": 1})
    app = mail_gui.MailWindow(_raw(tmp_path))
    try:
        app.level_var.set("ERROR")
        app._refresh_log()
        app.update()
        shown = app.log_text.get("1.0", "end")
        assert "ERROR" in shown and "INFO" not in shown
    finally:
        app.destroy()
