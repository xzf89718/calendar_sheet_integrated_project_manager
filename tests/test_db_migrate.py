# -*- coding: utf-8 -*-
"""数据库版本迁移（v5.3.0）：端到端升级、数据完整性、失败回滚。

这里的用例**真的打开库、跑软件读数据**：造一个整数主键的旧库，放进源码树副本，
然后用 `python -m workbench_ui list` / `db_analysis` 去读，验证迁移后业务数据一条不丢。
"""
import json
import sqlite3
import subprocess
import sys

import pytest

import db as db_mod
import db_migrate
from conftest import PROJECT_ROOT
from test_workbench_ui import copy_pkg


def _run(mod, *argv, cwd):
    return subprocess.run([sys.executable, "-m", mod, *argv],
                          capture_output=True, text=True, timeout=120,
                          cwd=str(cwd))


@pytest.fixture()
def pkg(tmp_path):
    d = tmp_path / "pkg"
    d.mkdir()
    copy_pkg(d)
    return d


def _legacy_schema():
    """把当前 schema 的三处 TEXT 主键改回 INTEGER AUTOINCREMENT（v5.2.0 之前）。"""
    s = db_mod._SCHEMA
    s = s.replace("id          TEXT PRIMARY KEY,",
                  "id INTEGER PRIMARY KEY AUTOINCREMENT,")
    s = s.replace("id              TEXT PRIMARY KEY,",
                  "id INTEGER PRIMARY KEY AUTOINCREMENT,")
    s = s.replace("current_id  TEXT,", "current_id INTEGER,")
    s = s.replace("project_id      TEXT NOT NULL REFERENCES projects(id),",
                  "project_id INTEGER NOT NULL REFERENCES projects(id),")
    s = s.replace("project_id  TEXT NOT NULL,", "project_id INTEGER NOT NULL,")
    return s


def _make_legacy_db(pkg):
    """在 pkg/sales_pm.db 造一个带真实业务数据的旧库（整数主键）。"""
    conn = sqlite3.connect(str(pkg / "sales_pm.db"))
    try:
        conn.executescript(_legacy_schema())
        conn.execute(
            "INSERT INTO projects(id, title, status, created_at) "
            "VALUES (1, '客户乙-武汉', 'open', '2026-01-05 10:00:00')")
        conn.execute(
            "INSERT INTO projects(id, title, status, created_at) "
            "VALUES (2, '客户戊-上海', 'closed', '2026-02-01 10:00:00')")
        for pid, cust, snap_at, note in [
                (1, "乙", "2026-01-05 10:00:00", "立项"),
                (1, "乙", "2026-01-20 10:00:00", "已报价"),
                (2, "戊", "2026-02-01 10:00:00", "立项")]:
            conn.execute(
                "INSERT INTO snapshots(project_id, snapshot_at, customer,"
                " city, product, start_date, followup_note, status,"
                " amount, change_summary)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                (pid, snap_at, cust, "武汉" if pid == 1 else "上海",
                 "丙" if pid == 1 else "己", "2026-01-05", note,
                 "进行中", 0, note))
            # 把 projects.current_id 指到最新一条
            conn.execute(
                "UPDATE projects SET current_id=(SELECT MAX(id) FROM snapshots"
                " WHERE project_id=?) WHERE id=?", (pid, pid))
        conn.commit()
    finally:
        conn.close()


def test_e2e_legacy_db_is_migrated_and_readable_by_software(pkg):
    """端到端：旧库被软件打开时自动迁移，list 读得到、数据条数不变、留备份。"""
    _make_legacy_db(pkg)
    assert (pkg / "sales_pm.db").exists()

    r = _run("workbench_ui", "list", cwd=pkg)          # 默认只看 open
    assert r.returncode == 0, r.stderr
    assert "共 1 条" in r.stdout and "武汉" in r.stdout

    r = _run("workbench_ui", "list", "--closed", cwd=pkg)
    assert r.returncode == 0, r.stderr
    assert "共 2 条" in r.stdout and "戊" in r.stdout

    # 数据完整性：迁移后仍是 2 个项目 3 条快照，且 id 已是 uuid
    conn = sqlite3.connect(str(pkg / "sales_pm.db"))
    try:
        assert conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] == 3
        ids = [r[0] for r in conn.execute("SELECT id FROM projects")]
        assert all(len(i) == 32 for i in ids)
        assert conn.execute("PRAGMA user_version").fetchone()[0] >= 1
        # current_id 已重指向 uuid 快照
        for cid in [r[0] for r in conn.execute("SELECT current_id FROM projects")]:
            assert cid is not None and len(cid) == 32
    finally:
        conn.close()

    backups = list(pkg.glob("sales_pm.db.backup_*.db"))
    assert len(backups) == 1

    # 再跑一次：不再迁移、不新增备份（幂等）
    r = _run("workbench_ui", "list", cwd=pkg)
    assert r.returncode == 0, r.stderr
    assert len(list(pkg.glob("sales_pm.db.backup_*.db"))) == 1


def test_e2e_migrated_db_works_for_analysis(pkg):
    """迁移后的库能被只读分析工具正常读（pie 出统计）。"""
    _make_legacy_db(pkg)
    r = _run("db_analysis", "pie", "--field", "customer", "--closed",
             cwd=pkg)
    assert r.returncode == 0, r.stderr
    assert "共 2 个项目" in r.stdout          # 两个项目（含已关闭）
    assert "乙" in r.stdout and "戊" in r.stdout


def test_migration_failure_rolls_back(pkg, monkeypatch):
    """注入必失败的迁移步骤：库回滚、数据不变、备份在、抛 MigrationError。"""
    _make_legacy_db(pkg)

    def _boom(conn, ctx):
        raise RuntimeError("注入的失败")

    monkeypatch.setattr(db_migrate, "MIGRATIONS",
                        [(1, "注入失败步骤", _boom)])
    with pytest.raises(db_migrate.MigrationError) as ei:
        Database = db_mod.Database
        Database(str(pkg / "sales_pm.db"))
    assert "注入的失败" in str(ei.value)
    assert "backup_" in str(ei.value)        # 留痕里带备份路径
    assert len(list(pkg.glob("sales_pm.db.backup_*.db"))) == 1

    # 数据仍是迁移前的样子（整数主键、2 项目 3 快照、版本号未被盖章）
    conn = sqlite3.connect(str(pkg / "sales_pm.db"))
    try:
        assert conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] == 3
        ids = [str(r[0]) for r in conn.execute("SELECT id FROM projects")]
        assert ids == ["1", "2"]             # 没换成 uuid
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 0
    finally:
        conn.close()
