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


# ---------- 版本账本守门 + golden 库升级 ----------

FIXTURES = PROJECT_ROOT / "tests" / "fixtures"
DOC = PROJECT_ROOT / "docs" / "tasks" / "task_db_migrations.md"


def test_migration_ladder_is_consistent():
    """版本号 = 步骤序号，连续无跳号；每步都有说明与 docstring。"""
    versions = [v for v, _d, _f in db_migrate.MIGRATIONS]
    assert versions == list(range(1, len(versions) + 1))
    assert db_migrate.CURRENT_VERSION == len(db_migrate.MIGRATIONS)
    for v, desc, fn in db_migrate.MIGRATIONS:
        assert desc and len(desc) >= 8, f"v{v} 的说明太短，写清改了什么"
        assert callable(fn), f"v{v} 的步骤不是可调用对象"


def test_doc_ledger_matches_code():
    """docs/tasks/task_db_migrations.md 的版本表格与代码双向对账。"""
    import re
    text = DOC.read_text(encoding="utf-8")
    listed = [int(m) for m in re.findall(r"^\|\s*(\d+)\s*\|", text, re.M)]
    assert sorted(listed) == [v for v, _d, _f in db_migrate.MIGRATIONS]


def test_upgrade_from_golden_v1_fixture(tmp_path):
    """从 tests/fixtures/db_v1.db 升级：版本到 CURRENT、数据一条不丢。"""
    import shutil
    src = FIXTURES / "db_v1.db"
    assert src.exists(), "缺 tests/fixtures/db_v1.db"
    dst = tmp_path / "golden.db"
    shutil.copy2(src, dst)

    conn = sqlite3.connect(str(dst))
    before = (conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0],
              conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0],
              conn.execute("SELECT COUNT(*) FROM recycled_projects").fetchone()[0])
    conn.close()

    d = db_mod.Database(str(dst))
    try:
        assert d.conn.execute("PRAGMA user_version").fetchone()[0] == \
            db_migrate.CURRENT_VERSION
        after = (d.conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0],
                 d.conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0],
                 d.conn.execute("SELECT COUNT(*) FROM recycled_projects").fetchone()[0])
        assert after == before                      # 行数一致
        rows = d.list_projects(include_closed=True)
        assert len(rows) == before[0]
        for r in rows:                              # 每行都能读出完整快照
            assert d.get_current(r["id"]) is not None
        assert len(d.list_collections()) >= 1       # 收藏夹索引还在
    finally:
        d.close()


def test_user_version_lost_needs_column_check(tmp_path):
    """dump 丢 user_version 的库要看结构决定怎么走（v5.7.0 起有两档）。

    golden 库是 v1 结构（没有 parent_id）：不能直接盖章到最新版，得从 v2 起
    补列——这次要动结构，所以必须有备份。
    """
    import shutil
    dst = tmp_path / "dumped.db"
    shutil.copy2(FIXTURES / "db_v1.db", dst)
    conn = sqlite3.connect(str(dst))
    conn.execute("PRAGMA user_version=0")           # 模拟 dump 后丢版本
    conn.commit()
    conn.close()

    d = db_mod.Database(str(dst))
    try:
        assert d.conn.execute("PRAGMA user_version").fetchone()[0] == \
            db_migrate.CURRENT_VERSION
        assert len(d.list_projects(include_closed=True)) == 2
        cols = [r[1] for r in d.conn.execute("PRAGMA table_info(snapshots)")]
        assert "parent_id" in cols
    finally:
        d.close()
    assert list(tmp_path.glob("dumped.db.backup_*.db"))       # 补列要动结构


def test_user_version_lost_and_structure_is_current(tmp_path):
    """.dump 恢复的库丢了版本、但结构已经是最新：直接盖章，不跑迁移不备份。"""
    import shutil
    dst = tmp_path / "dumped.db"
    shutil.copy2(FIXTURES / "db_v1.db", dst)
    conn = sqlite3.connect(str(dst))
    conn.execute("PRAGMA user_version=0")
    conn.commit()
    conn.close()
    db_mod.Database(str(dst)).close()               # 先升到最新结构
    for bak in tmp_path.glob("dumped.db.backup_*.db"):
        bak.unlink()                                # 清掉上一次的备份

    conn = sqlite3.connect(str(dst))
    conn.execute("PRAGMA user_version=0")           # 再丢一次版本
    conn.commit()
    conn.close()

    d = db_mod.Database(str(dst))
    try:
        assert d.conn.execute("PRAGMA user_version").fetchone()[0] == \
            db_migrate.CURRENT_VERSION
        assert len(d.list_projects(include_closed=True)) == 2
    finally:
        d.close()
    assert not list(tmp_path.glob("dumped.db.backup_*.db"))   # 没跑迁移、没备份


# ---------- v5.4.0：删除墓碑（跨库合并的地基） ----------

def test_delete_writes_tombstone(cfg, tmp_path):
    """删除（回收站开/关两条路径）都要写墓碑。"""
    for enabled in (True, False):
        d = db_mod.Database(str(tmp_path / f"t_{enabled}.db"))
        try:
            pid = d.create_project(customer="甲")
            d.delete_project(pid)
            dels = {r[0]: r for r in d.list_deletions()}
            assert pid in dels
            assert dels[pid][1]                       # deleted_at 有值
        finally:
            d.close()


def test_purge_keeps_tombstone(db_rec):
    """彻底删除后墓碑仍在——否则对端下次一合就把项目复活。"""
    import db_recycled.recycled_core as core
    d = db_rec
    if True:
        pid = d.create_project(customer="甲")
        d.delete_project(pid)
        core.purge_project(d, pid)                    # 回收站行被物理删掉
        assert d.get_project(pid) is None
        assert pid in {r[0] for r in d.list_deletions()}   # 墓碑仍在


def test_restore_clears_tombstone(db_rec):
    """恢复 = 撤销删除，墓碑要清掉（否则合并时还会被当成删除）。"""
    import db_recycled.recycled_core as core
    d = db_rec
    if True:
        pid = d.create_project(customer="甲")
        d.delete_project(pid)
        assert pid in {r[0] for r in d.list_deletions()}
        core.restore_project(d, pid)
        assert pid not in {r[0] for r in d.list_deletions()}


def test_migration_v1_backfills_tombstones(tmp_path):
    """从 golden v1 库升到最新：墓碑表建出来，回收站里的删除被回填成墓碑。"""
    import shutil
    dst = tmp_path / "g.db"
    shutil.copy2(FIXTURES / "db_v1.db", dst)
    conn = sqlite3.connect(str(dst))
    recycled = [r[0] for r in conn.execute(
        "SELECT id FROM recycled_projects")]
    conn.close()
    assert recycled, "golden 库里应有 1 个回收项目"

    d = db_mod.Database(str(dst))
    try:
        assert d.conn.execute("PRAGMA user_version").fetchone()[0] == \
            db_migrate.CURRENT_VERSION
        tombs = {r[0] for r in d.list_deletions()}
        assert set(recycled) <= tombs
    finally:
        d.close()


# ---------- v5.7.0：旧库带回收站 / 收藏夹数据时必须能升上来 ----------

def _make_legacy_with_side_tables(path):
    """整数主键的旧库，且**回收站与收藏夹里都有数据**（v3.1.0 ~ v5.1.x 的形态）。

    这两类表不在主 schema 里（分别由 _ensure_recycled_tables /
    _ensure_fav_tables 按配置创建），v1 迁移曾经因此炸"no such table"。
    """
    conn = sqlite3.connect(str(path))
    try:
        conn.executescript(_legacy_schema())
        conn.executescript("""
        CREATE TABLE recycled_projects (
            id INTEGER PRIMARY KEY, title TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open', current_id INTEGER,
            created_at TEXT NOT NULL,
            recycled_at TEXT NOT NULL DEFAULT (datetime('now','localtime')));
        CREATE TABLE recycled_snapshots (
            id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL,
            snapshot_at TEXT NOT NULL, customer TEXT, city TEXT,
            product TEXT, start_date TEXT, followup_note TEXT, status TEXT,
            amount REAL, changed_by TEXT, change_summary TEXT,
            recycled_at TEXT NOT NULL DEFAULT (datetime('now','localtime')));
        CREATE TABLE recycled_collection_items (
            collection_id INTEGER NOT NULL, project_id INTEGER NOT NULL,
            position INTEGER NOT NULL DEFAULT 0,
            recycled_at TEXT NOT NULL DEFAULT (datetime('now','localtime')));
        CREATE TABLE collections (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
            created_at TEXT NOT NULL);
        CREATE TABLE collection_items (
            collection_id INTEGER NOT NULL, project_id INTEGER NOT NULL,
            position INTEGER NOT NULL DEFAULT 0,
            UNIQUE(collection_id, project_id));
        """)
        conn.execute("INSERT INTO projects(id, title, created_at)"
                     " VALUES (1, '活着的项目', '2026-01-01 00:00:00')")
        conn.execute("INSERT INTO snapshots(project_id, snapshot_at, customer)"
                     " VALUES (1, '2026-01-01 00:00:00', '甲')")
        conn.execute("INSERT INTO snapshots(project_id, snapshot_at, customer)"
                     " VALUES (1, '2026-02-01 00:00:00', '甲')")
        conn.execute("UPDATE projects SET current_id=2 WHERE id=1")
        conn.execute("INSERT INTO collections(id, name, created_at)"
                     " VALUES (1, '重点', '2026-01-01 00:00:00')")
        conn.execute("INSERT INTO collection_items VALUES (1, 1, 0)")
        conn.execute("INSERT INTO recycled_projects(id, title, created_at,"
                     " current_id, recycled_at) VALUES (9, '删掉的项目',"
                     " '2026-01-03 00:00:00', 11, '2026-03-01 00:00:00')")
        conn.execute("INSERT INTO recycled_snapshots(id, project_id,"
                     " snapshot_at, customer, recycled_at) VALUES"
                     " (10, 9, '2026-01-03 00:00:00', '乙', '2026-03-01 00:00:00')")
        conn.execute("INSERT INTO recycled_snapshots(id, project_id,"
                     " snapshot_at, customer, recycled_at) VALUES"
                     " (11, 9, '2026-01-04 00:00:00', '乙', '2026-03-01 00:00:00')")
        conn.commit()
    finally:
        conn.close()


def test_legacy_db_with_recycle_and_favorites_migrates(tmp_path):
    """回收站 / 收藏夹里有数据的远古库能升到最新，数据与父链都不丢。"""
    path = tmp_path / "legacy.db"
    _make_legacy_with_side_tables(path)

    d = db_mod.Database(str(path))
    try:
        assert d.conn.execute("PRAGMA user_version").fetchone()[0] == \
            db_migrate.CURRENT_VERSION
        pid = d.list_projects()[0]["id"]
        snaps = d.get_snapshots(pid)
        assert len(snaps) == 2
        assert [s["parent_id"] for s in snaps] == [None, snaps[0]["id"]]
        assert len(d.list_collections()) == 1
        assert d.collection_projects(d.list_collections()[0]["id"])
        assert d.conn.execute(
            "SELECT COUNT(*) FROM recycled_snapshots").fetchone()[0] == 2
        rc = d.conn.execute(
            "SELECT id, parent_id FROM recycled_snapshots "
            "ORDER BY snapshot_at").fetchall()
        assert rc[0]["parent_id"] is None
        assert rc[1]["parent_id"] == rc[0]["id"]
    finally:
        d.close()
