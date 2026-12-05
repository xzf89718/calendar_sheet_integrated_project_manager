# -*- coding: utf-8 -*-
"""数据库版本迁移（v5.3.0）：端到端升级、数据完整性、失败回滚。

这里的用例**真的打开库、跑软件读数据**：造一个整数主键的旧库，放进源码树副本，
然后用 `python -m pm_workbench.ui list` / `db_analysis` 去读，验证迁移后业务数据一条不丢。
"""
import json
import sqlite3
import subprocess
import sys

import pytest

import pm_workbench.core.db as db_mod
from pm_workbench.core import db_migrate
from conftest import mod_path, sub_env, PROJECT_ROOT
from test_workbench_ui import copy_pkg


def _run(mod, *argv, cwd):
    return subprocess.run([sys.executable, "-m", mod_path(mod), *argv],
                          capture_output=True, encoding="utf-8", errors="replace", env=sub_env(), timeout=120,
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


def _sha(path) -> str:
    import hashlib
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_e2e_legacy_db_only_gets_a_hint_from_the_app(pkg):
    """v5.20.0：主程序只**提示**、不迁移——库文件一个字节都不许动。"""
    _make_legacy_db(pkg)
    db_file = pkg / "sales_pm.db"
    before = _sha(db_file)

    r = _run("workbench_ui", "list", cwd=pkg)
    assert r.returncode == 1
    assert "还是旧结构" in r.stderr
    assert "db_migrate upgrade" in r.stderr        # 告诉用户去哪儿迁移
    assert _sha(db_file) == before, "只提示、不许动库"
    assert not list(pkg.glob("sales_pm.db.backup_*.db")), "没迁移就不该有备份"

    r = _run("db_analysis", "pie", "--field", "customer", cwd=pkg)
    assert r.returncode == 1
    assert "还是旧结构" in r.stderr
    assert _sha(db_file) == before


def test_e2e_migrate_tool_then_software_reads_it(pkg):
    """迁移工具升级 → 软件读得到；数据条数不变、id 已是 uuid、留了备份。"""
    _make_legacy_db(pkg)
    db_file = pkg / "sales_pm.db"

    # ① 先看会跑哪几步（只读）
    before = _sha(db_file)
    r = _run("db_migrate", "status", str(db_file), cwd=pkg)
    assert r.returncode == 0, r.stderr
    assert "当前结构版本：v0" in r.stdout
    assert _sha(db_file) == before, "status 只读"

    # ② 真迁移
    r = _run("db_migrate", "upgrade", str(db_file), "--yes", cwd=pkg)
    assert r.returncode == 0, r.stderr
    assert "迁移完成" in r.stdout
    backups = list(pkg.glob("sales_pm.db.backup_*.db"))
    assert len(backups) == 1

    # ③ 软件现在读得到
    r = _run("workbench_ui", "list", cwd=pkg)          # 默认只看 open
    assert r.returncode == 0, r.stderr
    assert "共 1 条" in r.stdout and "武汉" in r.stdout

    r = _run("workbench_ui", "list", "--closed", cwd=pkg)
    assert r.returncode == 0, r.stderr
    assert "共 2 条" in r.stdout and "戊" in r.stdout

    # 数据完整性：迁移后仍是 2 个项目 3 条快照，且 id 已是 uuid
    conn = sqlite3.connect(str(db_file))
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

    # 再跑一次迁移工具：已是最新，不新增备份（幂等）
    r = _run("db_migrate", "upgrade", str(db_file), "--yes", cwd=pkg)
    assert r.returncode == 0, r.stderr
    assert "不需要迁移" in r.stdout
    assert len(list(pkg.glob("sales_pm.db.backup_*.db"))) == 1


def test_e2e_migrated_db_works_for_analysis(pkg):
    """迁移后的库能被只读分析工具正常读（pie 出统计）。"""
    _make_legacy_db(pkg)
    r = _run("db_migrate", "upgrade", str(pkg / "sales_pm.db"), "--yes",
             cwd=pkg)
    assert r.returncode == 0, r.stderr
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
        Database(str(pkg / "sales_pm.db"), migrate=True)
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

    d = db_mod.Database(str(dst), migrate=True)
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

    d = db_mod.Database(str(dst), migrate=True)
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
    db_mod.Database(str(dst), migrate=True).close()  # 先升到最新结构
    for bak in tmp_path.glob("dumped.db.backup_*.db"):
        bak.unlink()                                # 清掉上一次的备份

    conn = sqlite3.connect(str(dst))
    conn.execute("PRAGMA user_version=0")           # 再丢一次版本
    conn.commit()
    conn.close()

    d = db_mod.Database(str(dst), migrate=True)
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
    import pm_workbench.tools.db_recycled.recycled_core as core
    d = db_rec
    if True:
        pid = d.create_project(customer="甲")
        d.delete_project(pid)
        core.purge_project(d, pid)                    # 回收站行被物理删掉
        assert d.get_project(pid) is None
        assert pid in {r[0] for r in d.list_deletions()}   # 墓碑仍在


def test_restore_clears_tombstone(db_rec):
    """恢复 = 撤销删除，墓碑要清掉（否则合并时还会被当成删除）。"""
    import pm_workbench.tools.db_recycled.recycled_core as core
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

    d = db_mod.Database(str(dst), migrate=True)
    try:
        assert d.conn.execute("PRAGMA user_version").fetchone()[0] == \
            db_migrate.CURRENT_VERSION
        tombs = {r[0] for r in d.list_deletions()}
        assert set(recycled) <= tombs
    finally:
        d.close()


# ---------- v5.7.0：golden 库参数化——从每个历史版本升到当前 ----------

GOLDEN = sorted(FIXTURES.glob("db_v*.db"))


@pytest.mark.parametrize("fixture", GOLDEN, ids=lambda p: p.stem)
def test_upgrade_from_each_golden_fixture(fixture, tmp_path):
    """每个历史结构的 golden 库都能升到当前版本，且一条数据都不丢。

    断言口径只认**行数**与**链的完整性**，不认具体 id：v0 走 uuid 化会重编
    项目 id，这是设计。
    """
    import shutil
    dst = tmp_path / fixture.name
    shutil.copy2(fixture, dst)

    conn = sqlite3.connect(str(dst))
    tables = ("projects", "snapshots", "recycled_projects",
              "recycled_snapshots", "collections", "collection_items")
    before = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in tables}
    rules_before = 0
    try:
        rules_before = conn.execute(
            "SELECT COUNT(*) FROM collections WHERE rule IS NOT NULL"
        ).fetchone()[0]
    except sqlite3.OperationalError:
        pass                      # 老库还没有 rule 列（v5 之前）
    ver_before = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()

    d = db_mod.Database(str(dst), migrate=True)
    try:
        assert d.conn.execute("PRAGMA user_version").fetchone()[0] == \
            db_migrate.CURRENT_VERSION, f"{fixture.stem} 版本不对"
        after = {t: d.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                 for t in tables}
        # 业务表一行都不能少；收藏夹是本机 UI 状态，v5 起会预置 3 条规则夹
        business = ("projects", "snapshots", "recycled_projects",
                    "recycled_snapshots", "collection_items")
        assert {t: after[t] for t in business} ==             {t: before[t] for t in business},             f"{fixture.stem} 迁移后业务行数变了"
        rules_after = d.conn.execute(
            "SELECT COUNT(*) FROM collections WHERE rule IS NOT NULL"
        ).fetchone()[0]
        assert rules_after >= 3, f"{fixture.stem} 迁移后没有预置规则夹"
        assert after["collections"] ==             before["collections"] + (rules_after - rules_before),             f"{fixture.stem} 收藏夹行数与预置规则数对不上"

        # 主表与回收表的父链：首条 NULL，其余逐条相扣
        for table, getter in (("snapshots", d.get_snapshots),
                              ("recycled_snapshots", None)):
            if table == "snapshots":
                for r in d.list_projects(include_closed=True):
                    snaps = getter(r["id"])
                    ids = [s["id"] for s in snaps]
                    assert [s["parent_id"] for s in snaps] == \
                        [None] + ids[:-1], f"{fixture.stem} 链断了"
            else:
                for row in d.conn.execute(
                        "SELECT DISTINCT project_id FROM recycled_snapshots"):
                    rows = d.conn.execute(
                        "SELECT id, parent_id FROM recycled_snapshots "
                        "WHERE project_id=? ORDER BY snapshot_at, rowid",
                        (row[0],)).fetchall()
                    ids = [x["id"] for x in rows]
                    assert [x["parent_id"] for x in rows] == [None] + ids[:-1], \
                        f"{fixture.stem} 回收表链断了"

        # 每个项目都有当前快照可读（迁移最怕 current_id 指丢）
        for r in d.list_projects(include_closed=True):
            assert d.get_current(r["id"]) is not None
    finally:
        d.close()

    # 真的动过结构就要留备份
    if ver_before != db_migrate.CURRENT_VERSION:
        assert list(tmp_path.glob(f"{fixture.name}.backup_*.db")), \
            f"{fixture.stem} 迁移前应留备份"
