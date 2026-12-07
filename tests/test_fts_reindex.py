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
    # 带上有内容的可索引列：覆盖率只统计"有可索引内容"的行（trigram 要 ≥3 字符）
    database = db_mod.Database(str(tmp_path / name))
    try:
        database.create_project(manufacturer="甲", customer="客户乙",
                                product="报价单说明",
                                followup_note="上周已发报价单，等回复")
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


# ---------- v6.19.2：批量写快照的工具必须把索引补齐 ----------
def _fts_fields():
    return ["followup_note", "product"]


def _mk_src(tmp_path, monkeypatch):
    from pm_workbench.core.search_fts import deep_search

    _cfg(tmp_path, monkeypatch, fts=True, fts_fields=_fts_fields())
    path = str(tmp_path / "src.db")
    database = db_mod.Database(path)
    pid = database.create_project(manufacturer="甲", customer="乙方",
                                  product="报价单说明")
    database.add_snapshot(pid, manufacturer="甲", customer="乙方",
                          product="报价单说明",
                          followup_note="上周已发报价单，等回复")
    hits = deep_search(database, ["报价单说明"])["ids"]
    database.close()
    assert hits, "源库自己的索引应当能搜到"
    return path, pid


def _hits(path, keyword="报价单说明"):
    from pm_workbench.core.search_fts import deep_search
    database = db_mod.Database(path)
    try:
        return deep_search(database, [keyword])
    finally:
        database.close()


def _coverage(path):
    from pm_workbench.core import db_migrate as mig
    conn = sqlite3.connect(path)
    try:
        return mig.fts_coverage(conn)
    finally:
        conn.close()


def test_copy_project_keeps_fts_in_sync(tmp_path, monkeypatch):
    """复制进来的项目以前在 --fts 搜索里查不到（裸 INSERT 不写索引）。"""
    from pm_workbench.tools.db_copy import copy_core

    src_path, pid = _mk_src(tmp_path, monkeypatch)
    dst_path = str(tmp_path / "dst.db")
    src = db_mod.Database(src_path)
    dst = db_mod.Database(dst_path)
    try:
        copy_core.copy_projects(src, dst, [pid])
    finally:
        src.close()
        dst.close()
    assert _hits(dst_path)["ids"], "复制后应当能搜到"
    assert _coverage(dst_path)["ok"], "复制后索引覆盖率应一致"


def test_append_sources_keeps_fts_in_sync(tmp_path, monkeypatch):
    from pm_workbench.tools.db_append import append_core

    src_path, _pid = _mk_src(tmp_path, monkeypatch)
    dst_path = str(tmp_path / "append_dst.db")
    src = db_mod.Database(src_path)
    dst = db_mod.Database(dst_path)
    try:
        append_core.append_sources(dst, [src])
    finally:
        src.close()
        dst.close()
    assert _hits(dst_path)["ids"], "追加后应当能搜到"
    assert _coverage(dst_path)["ok"]


def test_recycled_restore_keeps_fts_in_sync(tmp_path, monkeypatch):
    from pm_workbench.tools.db_recycled import recycled_core

    cfg = _cfg(tmp_path, monkeypatch, fts=True, fts_fields=_fts_fields())
    cfg_obj = conftest.minimal_config_data(
        recycle_bin={"enabled": True},
        search={"fts": True, "fts_fields": _fts_fields()})
    p = tmp_path / "fields.json"
    p.write_text(json.dumps(cfg_obj, ensure_ascii=False), encoding="utf-8")
    conftest._patch_cfg(monkeypatch, config.Config(path=str(p)))

    path = str(tmp_path / "rec.db")
    database = db_mod.Database(path)
    try:
        pid = database.create_project(manufacturer="甲", customer="乙方",
                                      product="报价单说明",
                                      followup_note="上周已发报价单")
        database.delete_project(pid, deleted_by="测试")
        assert not _hits(path)["ids"], "进了回收站就不该被搜到"
        recycled_core.restore_project(database, pid)
    finally:
        database.close()
    assert _hits(path)["ids"], "恢复后应当又能搜到"
    assert _coverage(path)["ok"]


def test_status_reports_missing_index_rows(tmp_path, monkeypatch, capsys):
    """索引列对但缺行：status 要报（v6.19.2 之前查不出来）。"""
    _cfg(tmp_path, monkeypatch, fts=True, fts_fields=_fts_fields())
    path = _mk_db(tmp_path, "gaps.db")
    conn = sqlite3.connect(path)
    conn.execute("INSERT INTO snapshots_fts(snapshots_fts) VALUES('delete-all')")
    conn.commit()
    conn.close()
    assert _coverage(path)["ok"] is False
    cli.main(["status", path])
    out = capsys.readouterr().out
    assert "全文索引缺行" in out
    assert "reindex" in out


def test_reindex_fixes_missing_rows(tmp_path, monkeypatch, capsys):
    _cfg(tmp_path, monkeypatch, fts=True, fts_fields=_fts_fields())
    path = _mk_db(tmp_path, "fix.db")
    conn = sqlite3.connect(path)
    conn.execute("INSERT INTO snapshots_fts(snapshots_fts) VALUES('delete-all')")
    conn.commit()
    conn.close()
    assert cli.main(["reindex", path, "--yes"]) == 0
    assert _coverage(path)["ok"]
