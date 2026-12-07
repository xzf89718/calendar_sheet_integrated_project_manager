# -*- coding: utf-8 -*-
"""日报正文改版（v6.21.0）：只出计数，零项目信息；五个区块可配。

钉住四件事：
① 正文里绝不出现项目标题、客户名、产品名、项目 id（邮箱长期可见，不能带业务明细）；
② `digest.sections` 增删区块直接反映到正文；关了就不出现；
③ 各区块的数字与库里的真实计数一致（due / health / stats / trend）；
④ 配置写坏时能给出人话（未知区块、trend_months 越界）。
"""
import json

import pytest

import conftest
import pm_workbench.core.config as config
import pm_workbench.core.db as db_mod
from pm_workbench.tools.mail import mail_core


@pytest.fixture()
def cfg(tmp_path, monkeypatch):
    data = conftest.minimal_config_data()
    p = tmp_path / "fields.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    c = config.Config(path=str(p))
    conftest._patch_cfg(monkeypatch, c)
    return c


@pytest.fixture()
def db(cfg, tmp_path):
    database = db_mod.Database(str(tmp_path / "d.db"))
    yield database
    database.close()


def _seed(db):
    """两个项目：一个今天跟进过，一个 40 天前跟进（用来验证健康度分档）。"""
    from datetime import date, timedelta
    pid1 = db.create_project(manufacturer="甲厂", customer="客户甲",
                             product="产品甲", followup_note="今天聊过")
    pid2 = db.create_project(manufacturer="乙厂", customer="客户乙",
                             product="产品乙", followup_note="很久没动")
    old = (date.today() - timedelta(days=40)).isoformat()
    db.conn.execute("UPDATE snapshots SET snapshot_at=? WHERE project_id=?",
                    (old + " 10:00:00.000000", pid2))
    db.conn.execute("DELETE FROM snapshots WHERE project_id=? AND "
                    "rowid NOT IN (SELECT MIN(rowid) FROM snapshots "
                    "WHERE project_id=?)", (pid2, pid2))
    db.conn.execute("UPDATE projects SET created_at=? WHERE id=?",
                    (old + " 10:00:00", pid2))
    db.conn.commit()
    return pid1, pid2


def test_digest_has_no_project_information(db):
    pid1, pid2 = _seed(db)
    subject, body = mail_core.build_digest(db)
    for leaked in ("客户甲", "客户乙", "产品甲", "产品乙", "甲厂", "乙厂",
                   "今天聊过", "很久没动", pid1, pid2):
        assert leaked not in body, f"日报正文泄漏了 {leaked}"
    assert leaked not in subject
    # 但计数要在
    assert "未排期 2" in body
    assert "本周 vs 上周" in body


def test_sections_toggle(db):
    _seed(db)
    only_due = {"digest": {"sections": ["due"]}}
    _subject, body = mail_core.build_digest(db, only_due)
    assert "待跟进" in body
    for gone in ("跟进健康度", "本周 vs 上周", "阶段漏斗", "趋势"):
        assert gone not in body

    only_trend = {"digest": {"sections": ["trend"], "trend_months": 2}}
    _subject, body2 = mail_core.build_digest(db, only_trend)
    assert "近 2 个月趋势" in body2
    assert "待跟进" not in body2
    assert len([ln for ln in body2.splitlines() if ln.startswith("  20")]) == 2


def test_stats_numbers_match_db(db):
    _seed(db)
    _subject, body = mail_core.build_digest(db, {"digest": {"sections": ["stats"]}})
    new_now = db.conn.execute(
        "SELECT COUNT(*) FROM projects WHERE date(created_at)=date('now','localtime')"
    ).fetchone()[0]
    assert f"新增 {int(new_now)}" in body


def test_health_buckets_and_stale_count(db):
    _seed(db)
    _subject, body = mail_core.build_digest(db, {"digest": {"sections": ["health"]}})
    assert "停滞 ≥30 天：1 个" in body
    assert "0-7 天：1 个" in body


def test_empty_db_does_not_crash(db):
    _subject, body = mail_core.build_digest(db)
    assert "待跟进" in body
    assert "（还没有可统计的项目）" in body or "0 个" in body


def test_build_digest_without_db():
    subject, body = mail_core.build_digest(None)
    assert "没有打开数据库" in subject
    assert "没有可用的库" in body


def test_validate_rejects_unknown_section_and_bad_months():
    bad = {"protocol": "imap", "host": "imap.qq.com", "user": "a@b.c",
           "password": "x", "to": ["a@b.c"],
           "digest": {"sections": ["due", "不存在的区块"]}}
    problems = mail_core.validate(bad)
    assert any("不认识的区块" in p for p in problems)

    bad2 = {"protocol": "imap", "host": "imap.qq.com", "user": "a@b.c",
            "password": "x", "to": ["a@b.c"],
            "digest": {"trend_months": 99}}
    assert any("trend_months" in p for p in mail_core.validate(bad2))


def test_load_digest_conf_works_without_credentials(tmp_path, monkeypatch):
    """预览时凭据还没填全：只读 digest 段，不校验 password。"""
    p = tmp_path / "mail.json"
    p.write_text(json.dumps({"digest": {"sections": ["due"]}}),
                 encoding="utf-8")
    monkeypatch.setattr(mail_core, "config_path", lambda base=None: str(p))
    assert mail_core.load_digest_conf()["digest"]["sections"] == ["due"]
