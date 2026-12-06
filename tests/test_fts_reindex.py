# -*- coding: utf-8 -*-
"""全文索引列对账（v6.19.0）：改了 search.fts_fields，只有 db_migrate reindex 能生效。

为什么需要它：`snapshots_fts` 是 FTS5 虚拟表，列在建表那一刻就固定；
migration 里用的是 `CREATE VIRTUAL TABLE IF NOT EXISTS`，已存在的表不会改列，
第 6 步又只在结构版本 < 6 时跑。所以老库换索引列只能显式 DROP + 重建。
"""
import json
import sqlite3

import conftest
import pm_workbench.core.config as config
import pm_workbench.core.db as db_mod
from pm_workbench.core.db_migrate import __main__ as cli


def _cfg(tmp_path, monkeypatch, **search):
    data = conftest.minimal_config_data()
    data["search"] = search
    p = tmp_path / "fields.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    c = config.Config(path=str(p))
    conftest._patch_cfg(monkeypatch, c)
    return c


def _index_cols(path):
    conn = sqlite3.connect(str(path))
    try:
        return [r[1] for r in conn.execute(
            "PRAGMA table_info('snapshots_fts')")]
    finally:
        conn.close()


def _mk_db(tmp_path, name="t.db"):
    database = db_mod.Database(str(tmp_path / name))
    try:
        database.create_project(manufacturer="甲", customer="客户乙")
    finally:
        database.close()
    return str(tmp_path / name)


def test_reindex_builds_missing_index(tmp_path, monkeypatch, capsys):
    """建库时 search.fts = false（没有索引表），改成 true 后 reindex 能建出来。"""
    _cfg(tmp_path, monkeypatch, fts=False, fts_fields=["customer"])
    path = _mk_db(tmp_path, "a.db")
    assert _index_cols(path) == []

    _cfg(tmp_path, monkeypatch, fts=True, fts_fields=["customer"])
    assert cli.main(["reindex", path, "--yes"]) == 0
    out = capsys.readouterr().out
    assert "索引已重建" in out
    assert _index_cols(path) == ["customer"]


def test_reindex_rebuilds_when_config_columns_change(tmp_path, monkeypatch,
                                                     capsys):
    """配置换成两列 -> 旧索引列被丢掉，按新配置重建。"""
    _cfg(tmp_path, monkeypatch, fts=True, fts_fields=["customer"])
    path = _mk_db(tmp_path, "b.db")
    assert _index_cols(path) == ["customer"]

    _cfg(tmp_path, monkeypatch, fts=True,
         fts_fields=["customer", "manufacturer"])
    assert cli.main(["reindex", path, "--yes"]) == 0
    out = capsys.readouterr().out
    assert "索引已重建" in out
    assert _index_cols(path) == ["customer", "manufacturer"]


def test_reindex_noop_when_already_matching(tmp_path, monkeypatch, capsys):
    _cfg(tmp_path, monkeypatch, fts=True, fts_fields=["customer"])
    path = _mk_db(tmp_path, "c.db")
    assert cli.main(["reindex", path, "--yes"]) == 0
    assert "不用重建" in capsys.readouterr().out


def test_reindex_dry_run_keeps_index(tmp_path, monkeypatch, capsys):
    _cfg(tmp_path, monkeypatch, fts=True, fts_fields=["customer"])
    path = _mk_db(tmp_path, "d.db")
    _cfg(tmp_path, monkeypatch, fts=True,
         fts_fields=["customer", "manufacturer"])
    assert cli.main(["reindex", path, "--dry-run"]) == 0
    assert "索引没有改动" in capsys.readouterr().out
    assert _index_cols(path) == ["customer"]


def test_reindex_refuses_when_fts_disabled(tmp_path, monkeypatch, capsys):
    _cfg(tmp_path, monkeypatch, fts=True, fts_fields=["customer"])
    path = _mk_db(tmp_path, "e.db")
    _cfg(tmp_path, monkeypatch, fts=False, fts_fields=["customer"])
    assert cli.main(["reindex", path, "--yes"]) == 1
    assert "search.fts = false" in capsys.readouterr().err


def test_status_reports_index_mismatch(tmp_path, monkeypatch, capsys):
    _cfg(tmp_path, monkeypatch, fts=True, fts_fields=["customer"])
    path = _mk_db(tmp_path, "f.db")
    _cfg(tmp_path, monkeypatch, fts=True,
         fts_fields=["customer", "manufacturer"])
    cli.main(["status", path])
    out = capsys.readouterr().out
    assert "全文索引列与配置不一致" in out
    assert "db_migrate" in out and "reindex" in out


def test_plan_reports_need_only_on_real_difference(tmp_path, monkeypatch):
    """fts_plan 是 reindex / status / quick_config 的共同依据，先钉住它。"""
    from pm_workbench.core import db_migrate as mig

    _cfg(tmp_path, monkeypatch, fts=True, fts_fields=["customer"])
    path = _mk_db(tmp_path, "g.db")
    conn = sqlite3.connect(path)
    try:
        have, want, need = mig.fts_plan(conn)
    finally:
        conn.close()
    assert have == ["customer"]
    assert want == ["customer"]
    assert need is False
