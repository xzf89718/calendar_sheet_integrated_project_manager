# -*- coding: utf-8 -*-
"""回收站（v3.1.0，B 方案）核心逻辑 + CLI 测试。

合同要点（设计定稿）：
- 开关关闭：删除 = 物理删除（与 v2.7.3 等价，回归锁在 test_db）
- 开关开启：删除 = 整行搬进 recycled_* 三张独立表，主表查询天然不命中
- 恢复：原 id 空闲则原样放回 + 收藏夹索引带回；id 被占才发新 id
- 彻底删除/清空：物理销毁，只在 db_recycled
"""
import os
import subprocess
import sys

import pytest

tk = pytest.importorskip("tkinter",
                         reason="tkinter 不可用，跳过 GUI 用例")

import pm_workbench.tools.db_recycled as db_recycled
from pm_workbench.core.db import Database
from conftest import mod_path, sub_env, PROJECT_ROOT


@pytest.fixture()
def seeded_rec(db_rec):
    """回收站开启 + 3 项目（项目3 有两条快照）。

    v5.2.0：主键是 uuid，测试拿不到"1/2/3"，所以把创建顺序的 id 挂在
    db_rec.pids 上（0 起），用例里用 pids[n-1] 取。
    """
    ids = [db_rec.create_project(manufacturer="甲", status="进行中"),
           db_rec.create_project(manufacturer="乙", status="进行中")]
    p3 = db_rec.create_project(manufacturer="丙", status="进行中")
    ids.append(p3)
    db_rec.add_snapshot(p3, manufacturer="丙", note="第二跟",
                        status="进行中")
    db_rec.pids = ids
    return db_rec


@pytest.fixture()
def pkg_rec(tmp_path, cfg_rec):
    """pkg 沙箱 + 回收站开启的库：子进程与测试进程用同一份 fields.json。

    v6.2.0 起开库不再自动补列，所以"造库用的配置"和"子进程读到的配置"
    必须一致；pkg 里那份 fields.json 就是两者的共同来源。
    """
    import json as _json

    from conftest import minimal_config_data
    from conftest import copy_pkg

    pkg = tmp_path / "pkg"
    pkg.mkdir()
    copy_pkg(pkg)
    (pkg / "fields.json").write_text(_json.dumps(
        minimal_config_data(recycle_bin={"enabled": True}),
        ensure_ascii=False), encoding="utf-8")
    db = Database(str(pkg / "rec.db"))
    ids = [db.create_project(manufacturer="甲", status="进行中"),
           db.create_project(manufacturer="乙", status="进行中")]
    p3 = db.create_project(manufacturer="丙", status="进行中")
    db.add_snapshot(p3, manufacturer="丙", note="第二跟", status="进行中")
    ids.append(p3)
    db.pids = ids
    try:
        yield db
    finally:
        db.close()


# ---------- 开关行为 ----------

def test_disabled_default_physical_delete(dbs):
    # 开关关闭（默认）= 物理删除，回收表不存在
    pid = dbs.create_project(manufacturer="甲", status="进行中")
    dbs.delete_project(pid)
    assert dbs.get_project(pid) is None
    assert not dbs._table_exists("recycled_projects")


def test_enabled_delete_moves_to_recycle(seeded_rec):
    pid = seeded_rec.pids[2 - 1]
    seeded_rec.delete_project(pid)
    assert seeded_rec.get_project(pid) is None
    rows = db_recycled.list_recycled(seeded_rec)
    assert [r[0] for r in rows] == [pid]
    snaps = db_recycled.snapshots_of(seeded_rec, pid)
    assert len(snaps) == 1
    assert seeded_rec.conn.execute(
        "SELECT COUNT(*) FROM snapshots WHERE project_id=2").fetchone()[0] == 0


# ---------- 主表全部供给天然排除（B 方案的回归锁） ----------

def test_all_queries_exclude_recycled(seeded_rec):
    seeded_rec.delete_project(seeded_rec.pids[2 - 1])
    _rows, total = seeded_rec.query_projects(include_closed=True)
    assert total == 2
    assert len(seeded_rec.list_projects(include_closed=True)) == 2
    assert len(seeded_rec.query_project_ids(include_closed=True)) == 2
    assert len(seeded_rec.snapshots_between("2000-01-01", "2100-01-01")) == 3
    assert {e["project_id"] for e in seeded_rec.calendar_entries(
        2026, 1)} <= {seeded_rec.pids[0], seeded_rec.pids[2]}
    # 工具级 SQL 也天然排除（db_assign 式的全表枚举）
    assert seeded_rec.pids[1] not in [r[0] for r in seeded_rec.conn.execute(
        "SELECT id FROM projects")]


def test_weekly_plan_excludes_recycled(seeded_rec):
    seeded_rec.add_snapshot(seeded_rec.pids[0], manufacturer="甲",
                            next_followup="2026-04-01",
                            status="进行中")
    seeded_rec.delete_project(seeded_rec.pids[1 - 1])
    assert seeded_rec.weekly_plan("2026-03-30", "2026-04-05") == []


# ---------- 恢复 ----------

def test_restore_keeps_id_and_history(seeded_rec):
    pid = seeded_rec.pids[3 - 1]
    seeded_rec.delete_project(pid)
    new_id, changed = db_recycled.restore_project(seeded_rec, pid)
    assert (new_id, changed) == (pid, False)     # v5.2.0：uuid 无冲突原位放回
    assert seeded_rec.get_project(pid)["title"] == "丙"
    snaps = seeded_rec.get_snapshots(pid)
    assert len(snaps) == 2
    # current 指针仍然指向"第二跟"那条
    assert seeded_rec.get_current(pid)["note"] == "第二跟"
    assert db_recycled.list_recycled(seeded_rec) == []


def test_restore_with_id_taken_gets_new_id(seeded_rec):
    pid = seeded_rec.pids[0]
    seeded_rec.delete_project(pid)                                 # 先回收
    # v5.2.0：uuid 不会自然冲突，手工插一行显式占住原 id 来造冲突
    with seeded_rec.conn:
        seeded_rec.conn.execute(
            "INSERT INTO projects(id, title, status) VALUES (?, '占位', 'open')",
            (pid,))
    nid, changed = db_recycled.restore_project(seeded_rec, pid)
    assert changed is True and nid != pid
    assert seeded_rec.get_project(nid)["title"].startswith("甲")
    assert len(seeded_rec.get_snapshots(nid)) == 1


def test_restore_unknown_id_raises(seeded_rec):
    with pytest.raises(ValueError):
        db_recycled.restore_project(seeded_rec, 999)


# ---------- 收藏夹索引备份/带回 ----------

def test_fav_items_backed_up_and_restored(db_rec_fav):
    db = db_rec_fav
    pid = db.create_project(manufacturer="甲", status="进行中")
    cid = db.create_collection("重点")
    db.collection_add(cid, [pid])
    db.delete_project(pid)
    assert db.collection_projects(cid) == []           # 索引随项目进回收站
    nid, _c = db_recycled.restore_project(db, pid)
    assert db.collection_projects(cid) == [nid]        # 索引跟着回来


def test_fav_disabled_no_index_backup(db_rec):
    pid = db_rec.create_project(manufacturer="甲", status="进行中")
    db_rec.delete_project(pid)                          # 不炸即可
    assert db_recycled.list_recycled(db_rec)[0][0] == pid


# ---------- 彻底删除 / 清空 ----------

def test_purge_physically_removes(seeded_rec):
    seeded_rec.delete_project(seeded_rec.pids[3 - 1])
    db_recycled.purge_project(seeded_rec, seeded_rec.pids[3 - 1])
    assert db_recycled.list_recycled(seeded_rec) == []
    assert seeded_rec.conn.execute(
        "SELECT COUNT(*) FROM recycled_snapshots").fetchone()[0] == 0
    assert seeded_rec.get_project(3) is None


def test_empty_recycle(seeded_rec):
    for pid in seeded_rec.pids:
        seeded_rec.delete_project(pid)
    db_recycled.empty_recycle(seeded_rec)
    assert db_recycled.list_recycled(seeded_rec) == []
    assert seeded_rec.query_projects(include_closed=True)[1] == 0


def test_recycle_restore_cycle_idempotent(seeded_rec):
    seeded_rec.delete_project(seeded_rec.pids[2 - 1])
    db_recycled.restore_project(seeded_rec, seeded_rec.pids[2 - 1])
    # 恢复后再删除再恢复，历史完整、不重复
    seeded_rec.add_snapshot(seeded_rec.pids[1], manufacturer="乙",
                            note="三", status="进行中")
    seeded_rec.delete_project(seeded_rec.pids[2 - 1])
    nid, changed = db_recycled.restore_project(seeded_rec, seeded_rec.pids[2 - 1])
    assert (nid, changed) == (seeded_rec.pids[1], False)
    assert len(seeded_rec.get_snapshots(seeded_rec.pids[1])) == 2


# ---------- CLI ----------

# 子进程用 cwd 里的那份 pm_workbench（python -m 会把 cwd 放进 sys.path），
# 这样它读的 fields.json 就是 cwd 那份——CLI 用例必须照着这个来造库
def _run_cli(cwd, db_path, *argv):
    return subprocess.run(
        [sys.executable, "-m", mod_path("db_recycled"),
         str(db_path), *argv],
        capture_output=True, encoding="utf-8", errors="replace",
        env=sub_env(), timeout=60, cwd=str(cwd))


def test_cli_list_and_restore_and_purge(pkg_rec):
    import os as _os
    sub = _os.path.dirname(str(pkg_rec.db_path))    # pkg 目录（子进程的 cwd）
    path = str(pkg_rec.db_path)
    pkg_rec.delete_project(pkg_rec.pids[0])
    pkg_rec.conn.commit()
    r = _run_cli(sub, path)                         # 无参数 = 列出回收站
    assert "甲" in r.stdout
    r = _run_cli(sub, path, "--restore", pkg_rec.pids[0])
    assert "已恢复" in r.stdout
    assert pkg_rec.get_project(pkg_rec.pids[0]) is not None
    pkg_rec.delete_project(pkg_rec.pids[0])
    pkg_rec.conn.commit()
    r = _run_cli(sub, path, "--purge", pkg_rec.pids[0], "--yes")
    assert "已永久删除" in r.stdout
    assert db_recycled.list_recycled(pkg_rec) == []
    for pid in (pkg_rec.pids[1], pkg_rec.pids[2]):
        pkg_rec.delete_project(pid)
    pkg_rec.conn.commit()
    r = _run_cli(sub, path, "--empty", "--yes")
    assert "已清空" in r.stdout


def test_cli_restore_all(pkg_rec):
    import os as _os
    sub = _os.path.dirname(str(pkg_rec.db_path))
    for pid in pkg_rec.pids:
        pkg_rec.delete_project(pid)
    pkg_rec.conn.commit()
    r = _run_cli(sub, str(pkg_rec.db_path), "--restore", "all")
    assert "共恢复 3 个项目" in r.stdout
    assert pkg_rec.query_projects(include_closed=True)[1] == 3


# ---------- GUI 删除入口（reader._delete 的回收站分支） ----------
# 无 DISPLAY 时跳过（与 test_gui_layout 同一约定；Windows 不查 DISPLAY）
pytestmark = pytest.mark.skipif(
    not os.environ.get("DISPLAY") and os.name != "nt",
    reason="无 DISPLAY（用 xvfb-run 运行）")


def test_reader_delete_confirm_mentions_recycle_bin(seeded_rec, monkeypatch):
    """回归：回收站开启时，reader 的删除确认文案必须提示"回收站"，
    且 reader 模块级能拿到 CFG（曾因局部导入导致 NameError）。"""
    import pm_workbench.ui.reader as reader
    assert hasattr(reader, "CFG")          # 模块级 CFG 必须存在
    root = tk.Tk()
    try:
        captured = {}

        class _FakeDialog:
            def __init__(self, master, title, msg):
                captured["msg"] = msg
                self.result = False        # 不真删

        monkeypatch.setattr(reader, "ConfirmDialog", _FakeDialog)
        win = reader.ProjectReader(root, seeded_rec, seeded_rec.pids[0])
        win._delete()
        assert "回收站" in captured["msg"]
    finally:
        root.destroy()


def test_reader_delete_confirm_physical_when_disabled(seeded, monkeypatch):
    """回收站关闭时，确认文案必须是物理删除提示。"""
    import pm_workbench.ui.reader as reader
    root = tk.Tk()
    try:
        captured = {}

        class _FakeDialog:
            def __init__(self, master, title, msg):
                captured["msg"] = msg
                self.result = False

        monkeypatch.setattr(reader, "ConfirmDialog", _FakeDialog)
        pid = seeded.list_projects(include_closed=True)[0]["id"]
        win = reader.ProjectReader(root, seeded, pid)
        win._delete()
        assert "回收站" not in captured["msg"]
        assert "不可恢复" in captured["msg"]
    finally:
        root.destroy()
