# -*- coding: utf-8 -*-
"""凭据层（v6.22.0）：keyring 必装，mail.json 不再存明文授权码。

钉住四件事：
① 密码来源优先级：keyring → 环境变量（默认关，要 allow_env_password=true）→ 明文兜底；
② `mail config --migrate` 把明文搬进凭据管理器并清空文件字段；
③ 取不到密码时给人话（三条路），不吐 traceback；
④ 配置校验能拦住写错的 password_source。
"""
import json

import pytest

from pm_workbench.core.errors import UserError
from pm_workbench.tools.mail import mail_core


class FakeKeyring:
    """假凭据库：不碰系统真实存储，测试之间互不影响。"""

    def __init__(self):
        self.data = {}

    def get_keyring(self):
        return self

    def set_password(self, service, user, password):
        self.data[(service, user)] = password

    def get_password(self, service, user):
        return self.data.get((service, user))

    def delete_password(self, service, user):
        self.data.pop((service, user), None)


@pytest.fixture()
def kr(monkeypatch):
    fake = FakeKeyring()
    monkeypatch.setattr(mail_core, "keyring", fake)
    return fake


def _conf(**over):
    data = {
        "protocol": "imap", "host": "imap.qq.com", "port": 993,
        "user": "me@qq.com", "password": "",
        "password_source": "auto", "allow_env_password": False,
        "smtp_host": "smtp.qq.com", "smtp_port": 465, "tls": "ssl",
        "to": ["me@qq.com"], "from": "",
    }
    data.update(over)
    return data


def _write(tmp_path, data):
    p = tmp_path / "mail.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return str(p)


def test_password_comes_from_keyring_first(kr):
    kr.set_password(mail_core.KEYRING_SERVICE, "me@qq.com", "授权码在凭据库")
    pw, src = mail_core.resolve_password(
        _conf(password="文件里的明文", allow_env_password=True))
    assert (pw, src) == ("授权码在凭据库", "keyring")


def test_env_is_off_by_default(kr, monkeypatch):
    monkeypatch.setenv("PW_MAIL_PASSWORD", "环境变量里的授权码")
    pw, src = mail_core.resolve_password(_conf(password="明文"))
    assert src == "file" and pw == "明文"          # 没开 allow_env_password


def test_env_works_when_explicitly_enabled(kr, monkeypatch):
    monkeypatch.setenv("PW_MAIL_PASSWORD", "环境变量里的授权码")
    pw, src = mail_core.resolve_password(
        _conf(allow_env_password=True, password_source="env"))
    assert (pw, src) == ("环境变量里的授权码", "env")


def test_file_source_is_legacy_plaintext(kr):
    pw, src = mail_core.resolve_password(_conf(password_source="file",
                                               password="明文授权码"))
    assert (pw, src) == ("明文授权码", "file")


def test_no_password_at_all_gives_human_message(kr, tmp_path):
    path = _write(tmp_path, _conf())
    with pytest.raises(UserError) as ei:
        mail_core.load_config(path)
    assert "取不到邮箱授权码" in ei.value.message
    assert "mail config --password" in ei.value.hint


def test_load_config_reads_keyring(kr, tmp_path):
    kr.set_password(mail_core.KEYRING_SERVICE, "me@qq.com", "凭据库里的码")
    conf = mail_core.load_config(_write(tmp_path, _conf()))
    assert conf["password"] == "凭据库里的码"
    assert conf["password_source"] == "keyring"


def test_migrate_moves_plaintext_into_keyring(kr, tmp_path):
    path = _write(tmp_path, _conf(password="旧明文授权码"))
    user, msg = mail_core.migrate_to_keyring(path)
    assert user == "me@qq.com"
    assert "凭据管理器" in msg
    data = json.loads(open(path, encoding="utf-8").read())
    assert data["password"] == ""                 # 文件里不再有明文
    assert data["password_source"] == "keyring"
    assert kr.get_password(mail_core.KEYRING_SERVICE, "me@qq.com") == "旧明文授权码"


def test_migrate_without_plaintext_is_noop(kr, tmp_path):
    path = _write(tmp_path, _conf(password_source="keyring"))
    user, msg = mail_core.migrate_to_keyring(path)
    assert user == "" and "不需要迁移" in msg


def test_validate_rejects_bad_source():
    problems = mail_core.validate(_conf(password_source="md5"))
    assert any("password_source 只能是" in p for p in problems)


def test_validate_env_source_needs_flag():
    problems = mail_core.validate(_conf(password_source="env"))
    assert any("allow_env_password" in p for p in problems)


def test_validate_file_source_needs_password():
    problems = mail_core.validate(_conf(password_source="file"))
    assert any("不能为空" in p for p in problems)


def test_keyring_available_detects_fail_backend(monkeypatch):
    class FailKeyring:
        pass
    FailKeyring.__module__ = "keyring.backends.fail"

    class Stub:
        def get_keyring(self):
            return FailKeyring()

    monkeypatch.setattr(mail_core, "keyring", Stub())
    assert mail_core.keyring_available() is False


def test_store_and_forget_password(kr):
    assert mail_core.store_password("a@b.c", "码")
    assert mail_core.keyring_password("a@b.c") == "码"
    assert mail_core.forget_password("a@b.c")
    assert mail_core.keyring_password("a@b.c") == ""
