# -*- coding: utf-8 -*-
"""mail 配置体检工具（v6.22.8，类比 quick_config）：打印生效值、解释键、校验文件。

钉住三件事：
① 打印出来的配置里，口令与密码永远只有打码；
② 不认识的键直接说"没找到"，并给出可查的键，不猜；
③ 配置没填全（比如还没设授权码）也能看，不抛异常。
"""
import json

import pytest

from pm_workbench.tools.mail import command_core
from pm_workbench.tools.mail import config_core
from pm_workbench.tools.mail import mail_core
from pm_workbench.tools.mail import remote_core


def _conf(**over):
    data = {"protocol": "imap", "host": "imap.qq.com", "port": 993,
            "user": "me@qq.com", "password": "明文授权码",
            "password_source": "file",
            "smtp_host": "smtp.qq.com", "smtp_port": 465, "tls": "ssl",
            "to": ["me@qq.com"], "from": "", "subject_prefix": "[项目跟进]",
            "weekdays_only": True, "digest": {"sections": ["due", "trend"]},
            "remote": {"enabled": True, "mode": "dry-run",
                       "mailbox": "me@qq.com",
                       "allowed_senders": ["me@qq.com"],
                       "token": "abcdef0123456789",
                       "commands": {"template": True, "new": True,
                                    "follow": False}}}
    data.update(over)
    return data


def test_describe_masks_token():
    lines = "\n".join(config_core.describe(_conf()))
    assert "abcdef0123456789" not in lines          # 口令不能整串出现
    assert "ab" in lines and "cdef0123456789" not in lines
    assert "系统凭据管理器" in lines or "mail.json 明文" in lines


def test_describe_lists_enabled_commands():
    lines = "\n".join(config_core.describe(_conf()))
    assert "template、new" in lines
    assert "follow" not in lines.split("已开命令：")[1].split("\n")[0]


def test_explain_known_and_unknown():
    assert "收信服务器" in config_core.explain("host")
    assert "口令" in config_core.explain("remote.token")
    unknown = config_core.explain("remote.tokenx")
    assert "没找到" in unknown


def test_check_file_reports_problems(tmp_path):
    p = tmp_path / "mail.json"
    p.write_text(json.dumps({"tls": "bogus", "protocol": "imap",
                             "host": "h", "user": "u", "to": ["a@b.c"],
                             "password": "x"}),
                 encoding="utf-8")
    ok, lines = config_core.check_file(str(p))
    assert ok is False
    assert any("tls" in line for line in lines)


def test_check_file_passes_on_good_config(tmp_path):
    p = tmp_path / "mail.json"
    p.write_text(json.dumps(_conf(), ensure_ascii=False), encoding="utf-8")
    ok, lines = config_core.check_file(str(p))
    assert ok is True and "通过" in lines[0]


def test_check_file_warns_about_plaintext_password(tmp_path):
    """v6.24.0：授权码还躺在 mail.json 里 → 校验通过但给一句迁移提示。"""
    data = _conf(password="明文码", password_source="file")
    p = tmp_path / "mail.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    ok, lines = config_core.check_file(str(p))
    assert ok is True
    assert any("凭据管理器" in ln for ln in lines)


def test_check_file_no_warning_when_password_not_in_file(tmp_path):
    data = _conf(password="", password_source="keyring")
    p = tmp_path / "mail.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    ok, lines = config_core.check_file(str(p))
    assert ok is True and not any("凭据管理器" in ln for ln in lines)


def test_old_short_token_is_refused():
    """v6.24.0：8~15 位旧口令不再接受，报错里带"重新生成"。"""
    data = _conf()
    data["remote"]["token"] = "abcdef01"
    problems = mail_core.validate(data)
    assert any("16" in p and "mail remote gentoken" in p for p in problems)


def test_new_token_is_16_chars_and_valid():
    import secrets
    assert command_core.TOKEN_LEN == 16
    data = _conf()
    data["remote"]["token"] = secrets.token_hex(8)
    assert len(data["remote"]["token"]) == 16
    assert not any("token" in p for p in mail_core.validate(data))


def test_stale_mail_window_defaults_to_72h():
    """v6.24.0：max_age_hours 默认 72，不是"不检查"。

    日期按"相对现在"构造：以前写死 2026-12-07，过几天这封"新信"自己就过期了
    （v6.28.7 修成相对时间，别再挂时间炸弹）。
    """
    from datetime import datetime, timedelta, timezone
    from email.utils import format_datetime

    assert mail_core.TEMPLATE["remote"]["max_age_hours"] == 72
    conf = {"remote": {"token": command_core.TOKEN_LEN * "x",
                       "max_age_hours": 72}}
    now = datetime.now(timezone.utc)
    fresh = {"date": format_datetime(now - timedelta(hours=1))}
    assert remote_core.too_old(fresh, conf) is False
    old = {"date": format_datetime(now - timedelta(days=5))}
    assert remote_core.too_old(old, conf) is True


def test_describe_file_works_without_password(tmp_path):
    """还没设授权码也能看配置——这正是用它排障的时机。"""
    p = tmp_path / "mail.json"
    data = _conf(password="", password_source="keyring")
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    ok, lines = config_core.describe_file(str(p))
    assert ok is True
    assert any("收信" in ln for ln in lines)


def test_describe_file_handles_bad_json(tmp_path):
    p = tmp_path / "mail.json"
    p.write_text("{ 坏 json", encoding="utf-8")
    ok, lines = config_core.describe_file(str(p))
    assert ok is False and "JSON" in lines[0]


def test_cli_show_explain_check(tmp_path, monkeypatch, capsys):
    from pm_workbench.tools.mail import mail_core
    from pm_workbench.tools.mail import __main__ as mail_cli

    p = tmp_path / "mail.json"
    p.write_text(json.dumps(_conf(), ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(mail_core, "config_path", lambda base=None: str(p))

    assert mail_cli.main(["config", "--show"]) == 0
    out = capsys.readouterr().out
    assert "收信：" in out and "abcdef0123456789" not in out

    assert mail_cli.main(["config", "--explain", "remote.mode"]) == 0
    assert "dry-run" in capsys.readouterr().out

    assert mail_cli.main(["config", "--check"]) == 0
    assert "通过" in capsys.readouterr().out


# ---------- v6.22.16：--ask-password 的输入体验 ----------
def _fake_getpass(monkeypatch, values):
    import getpass
    seq = list(values)

    def fake(prompt=""):
        return seq.pop(0) if seq else ""
    monkeypatch.setattr(getpass, "getpass", fake)

    class Tty:
        def isatty(self):
            return True
    from pm_workbench.tools.mail import __main__ as mail_cli
    monkeypatch.setattr(mail_cli.sys, "stdin", Tty())
    return fake


def test_ask_secret_refuses_non_tty(monkeypatch, capsys):
    """stdin 被重定向时不假装能输入（Git Bash 常见）。"""
    from pm_workbench.tools.mail import __main__ as mail_cli

    class Pipe:
        def isatty(self):
            return False
    monkeypatch.setattr(mail_cli.sys, "stdin", Pipe())
    assert mail_cli._ask_secret() == ""
    out = capsys.readouterr().out
    assert "不是交互终端" in out and "mail gui" in out


def test_ask_secret_needs_two_matching_entries(monkeypatch, capsys):
    from pm_workbench.tools.mail import __main__ as mail_cli
    _fake_getpass(monkeypatch, ["abc12345", "abc12345"])
    assert mail_cli._ask_secret() == "abc12345"


def test_ask_secret_reprompts_on_mismatch(monkeypatch, capsys):
    from pm_workbench.tools.mail import __main__ as mail_cli
    _fake_getpass(monkeypatch, ["abc12345", "abc99999", "ok888888", "ok888888"])
    assert mail_cli._ask_secret() == "ok888888"
    assert "两次不一致" in capsys.readouterr().out


def test_ask_secret_gives_up_after_three_mismatches(monkeypatch):
    from pm_workbench.tools.mail import __main__ as mail_cli
    _fake_getpass(monkeypatch, ["a1", "b1", "a2", "b2", "a3", "b3"])
    assert mail_cli._ask_secret() == ""


def test_ask_secret_handles_empty_first_try(monkeypatch):
    from pm_workbench.tools.mail import __main__ as mail_cli
    _fake_getpass(monkeypatch, ["", "abc12345", "abc12345"])
    assert mail_cli._ask_secret() == "abc12345"


def test_ask_password_reports_length_not_content(tmp_path, monkeypatch, capsys):
    """存完只报长度，不把授权码打到屏幕上。"""
    from pm_workbench.tools.mail import __main__ as mail_cli

    p = tmp_path / "mail.json"
    p.write_text(json.dumps(_conf(password="", password_source="file"),
                            ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(mail_cli.core, "config_path", lambda base=None: str(p))
    monkeypatch.setattr(mail_cli.core, "load_config", lambda path=None: {
        "user": "me@qq.com", "protocol": "imap", "host": "imap.qq.com",
        "port": 993, "to": ["me@qq.com"], "prefix": "[T]",
        "smtp_host": "smtp.qq.com", "smtp_port": 465, "tls": "ssl"})
    stored = {}
    monkeypatch.setattr(mail_cli.core, "store_password",
                        lambda user, secret: stored.setdefault(user, secret) or True)
    monkeypatch.setattr(mail_cli, "_ask_secret", lambda: "abc12345")

    assert mail_cli.main(["config", "--user", "me@qq.com", "--ask-password"]) == 0
    out = capsys.readouterr().out
    assert stored["me@qq.com"] == "abc12345"
    assert "长度 8 位" in out
    assert "abc12345" not in out          # 内容不回显


# ---------- v6.22.17：--forget-password ----------
def test_forget_password_deletes(tmp_path, monkeypatch, capsys):
    from pm_workbench.tools.mail import __main__ as mail_cli

    p = tmp_path / "mail.json"
    p.write_text(json.dumps(_conf(), ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(mail_cli.core, "config_path", lambda base=None: str(p))
    called = {}
    monkeypatch.setattr(mail_cli.core, "forget_password",
                        lambda user: called.setdefault("user", user) or True)

    assert mail_cli.main(["config", "--forget-password", "--yes"]) == 0
    out = capsys.readouterr().out
    assert called["user"] == "me@qq.com"
    assert "已删除" in out and "mail config --ask-password" in out


def test_forget_password_without_credential(tmp_path, monkeypatch, capsys):
    from pm_workbench.tools.mail import __main__ as mail_cli

    p = tmp_path / "mail.json"
    p.write_text(json.dumps(_conf(), ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(mail_cli.core, "config_path", lambda base=None: str(p))
    monkeypatch.setattr(mail_cli.core, "forget_password", lambda user: False)
    assert mail_cli.main(["config", "--forget-password", "--yes"]) == 1
    assert "没有" in capsys.readouterr().out


def test_forget_password_needs_user(tmp_path, monkeypatch, capsys):
    from pm_workbench.tools.mail import __main__ as mail_cli

    p = tmp_path / "mail.json"
    p.write_text(json.dumps({"protocol": "imap"}), encoding="utf-8")
    monkeypatch.setattr(mail_cli.core, "config_path", lambda base=None: str(p))
    monkeypatch.setattr(mail_cli.core, "configured_user", lambda path=None: "")
    assert mail_cli.main(["config", "--forget-password", "--yes"]) == 1
    assert "--user" in capsys.readouterr().err


def test_forget_password_asks_before_delete(tmp_path, monkeypatch, capsys):
    from pm_workbench.tools.mail import __main__ as mail_cli

    p = tmp_path / "mail.json"
    p.write_text(json.dumps(_conf(), ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(mail_cli.core, "config_path", lambda base=None: str(p))
    called = []
    monkeypatch.setattr(mail_cli.core, "forget_password",
                        lambda user: called.append(user) or True)

    class TtyStdin:
        def isatty(self):
            return True

    monkeypatch.setattr(mail_cli.sys, "stdin", TtyStdin())
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")
    assert mail_cli.main(["config", "--forget-password"]) == 1
    assert called == []                    # 答 n 就不删
    assert "已取消" in capsys.readouterr().out


def test_ask_secret_falls_back_to_visible_input(monkeypatch, capsys):
    """mintty 这类终端 getpass 读不到键盘：第二次空输入后改用可见输入。"""
    import getpass
    from pm_workbench.tools.mail import __main__ as mail_cli

    seq = ["", "", "可见输入的码", "可见输入的码"]

    def fake(prompt=""):
        return seq.pop(0) if seq else ""
    monkeypatch.setattr(getpass, "getpass", fake)

    class Tty:
        def isatty(self):
            return True

        def readline(self):
            return ""
    monkeypatch.setattr(mail_cli.sys, "stdin", Tty())

    answers = iter(["可见输入的码", "可见输入的码"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    assert mail_cli._ask_secret() == "可见输入的码"
    assert "改用可见输入" in capsys.readouterr().out


# ---------- v6.27.0：mail config upgrade（mail.json 不进 git，得能跟上新版本） ----------
def test_upgrade_plan_fills_missing_and_keeps_values():
    data = {"host": "imap.x.com", "user": "me@x.com",
            "to": ["me@x.com"], "remote": {"enabled": True,
                                           "mode": "apply"}}
    new, added = config_core.upgrade_plan(data)
    assert "remote.max_age_hours" in added
    assert "digest.trend_months" in added
    assert new["remote"]["mode"] == "apply"          # 已有值不动
    assert new["remote"]["enabled"] is True
    assert new["remote"]["max_age_hours"] == 72
    # 身份/地址类绝不替你填（补个占位地址比缺着更糟）
    assert new["host"] == "imap.x.com" and new["user"] == "me@x.com"
    assert "smtp_host" not in added and "smtp_host" not in new


def test_upgrade_plan_does_not_touch_unknown_keys():
    data = {"remote": {"my_own_key": 1}}
    new, _added = config_core.upgrade_plan(data)
    assert new["remote"]["my_own_key"] == 1


def test_upgrade_file_writes_with_backup_and_is_idempotent(tmp_path):
    p = tmp_path / "mail.json"
    p.write_text(json.dumps({"user": "me@x.com", "remote": {"enabled": True}},
                            ensure_ascii=False), encoding="utf-8")
    lines, n = config_core.upgrade_file(str(p))
    assert n > 0 and any("已写入" in x for x in lines)
    assert list(tmp_path.glob("mail.json.bak_*"))
    data = json.loads(p.read_text(encoding="utf-8"))
    assert data["remote"]["max_age_hours"] == 72
    again, n2 = config_core.upgrade_file(str(p))
    assert n2 == 0 and "已经是最新" in again[0]


def test_upgrade_file_dry_run_does_not_write(tmp_path):
    p = tmp_path / "mail.json"
    p.write_text(json.dumps({"user": "me@x.com"}, ensure_ascii=False),
                 encoding="utf-8")
    before = p.read_text(encoding="utf-8")
    lines, n = config_core.upgrade_file(str(p), dry_run=True)
    assert n > 0 and any("dry-run" in x for x in lines)
    assert p.read_text(encoding="utf-8") == before
    assert not list(tmp_path.glob("mail.json.bak_*"))


def test_upgrade_file_refuses_broken_json(tmp_path):
    p = tmp_path / "mail.json"
    p.write_text("{bad", encoding="utf-8")
    lines, n = config_core.upgrade_file(str(p))
    assert n == 0 and any("不是合法 JSON" in x for x in lines)


def test_check_hints_upgradable_keys(tmp_path):
    p = tmp_path / "mail.json"
    p.write_text(json.dumps({"host": "imap.x.com", "user": "me@x.com",
                             "to": ["me@x.com"], "password": "",
                             "password_source": "keyring"},
                            ensure_ascii=False), encoding="utf-8")
    ok, lines = config_core.check_file(str(p))
    assert ok is True
    assert any("mail config upgrade" in x for x in lines)


def test_cli_config_upgrade_alias(tmp_path, monkeypatch, capsys):
    """`mail config upgrade` 与 `--upgrade` 等价（argv 映射）。"""
    from pm_workbench.tools.mail import __main__ as mail_cli

    p = tmp_path / "mail.json"
    p.write_text(json.dumps({"user": "me@x.com"}, ensure_ascii=False),
                 encoding="utf-8")
    monkeypatch.setattr(mail_cli.core, "config_path", lambda: str(p))
    assert mail_cli.main(["config", "upgrade", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "要补" in out and "dry-run" in out
