# -*- coding: utf-8 -*-
"""错误处理加固（v6.29.0）：P0/P1/P2 三批的守门测试。

覆盖：
① 回收站 --purge/--empty 必须确认（非交互要求 --yes）；
② 动库前自动备份；split 先写 .part 再原子改名；
③ 数据层防御性校验（strict）+ 可关闭；
④ 原子写工具不留半截文件；
⑤ 导入长任务的进度回调。
"""
import json
import os

import pytest

import pm_workbench.core.db as _db
from pm_workbench.core.db import Database


# ---------- ① 回收站确认 ----------
def _recycled_db(tmp_path):
    path = str(tmp_path / "rec.db")
    db = Database(path)
    pid = db.create_project(customer="甲", status="跟进中",
                            start_date="2026-01-01")
    db.delete_project(pid, deleted_by="测试")
    db.conn.commit()
    db.close()
    return path


def test_purge_requires_confirmation_when_not_tty(tmp_path, monkeypatch, capsys):
    from pm_workbench.tools.db_recycled import __main__ as cli

    path = _recycled_db(tmp_path)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    assert cli.main([path, "--empty"]) == 1
    assert "--yes" in capsys.readouterr().err
    # 库里还在
    db = Database(path)
    try:
        assert db.conn.execute(
            "SELECT COUNT(*) FROM recycled_projects").fetchone()[0] == 1
    finally:
        db.close()


def test_purge_with_yes_executes(tmp_path, monkeypatch, capsys):
    from pm_workbench.tools.db_recycled import __main__ as cli

    path = _recycled_db(tmp_path)
    assert cli.main([path, "--empty", "--yes"]) == 0
    db = Database(path)
    try:
        assert db.conn.execute(
            "SELECT COUNT(*) FROM recycled_projects").fetchone()[0] == 0
    finally:
        db.close()


# ---------- ② 备份与 .part ----------
def test_backup_file_copies_beside_db(tmp_path):
    path = str(tmp_path / "x.db")
    Database(path).close()
    bak = _db.backup_file(path)
    assert bak and os.path.exists(bak)
    assert "backup_" in os.path.basename(bak)


def test_assign_yes_makes_backup(tmp_path, capsys):
    from pm_workbench.tools.db_assign import __main__ as cli

    path = str(tmp_path / "assign.db")
    db = Database(path)
    db.create_project(customer="甲", status="跟进中",
                      start_date="2026-01-01")
    db.close()
    assert cli.main([path, "--field", "city", "--value", "上海",
                     "--yes"]) in (0, 1)
    assert list(tmp_path.glob("assign.db.backup_*.db"))


def test_copy_makes_backup_of_target(tmp_path, capsys):
    from pm_workbench.tools.db_copy import __main__ as cli

    a = str(tmp_path / "A.db")
    b = str(tmp_path / "B.db")
    for p in (a, b):
        Database(p).close()
    db = Database(a)
    db.create_project(customer="甲", status="跟进中",
                      start_date="2026-01-01")
    db.close()
    cli.main([a, b, "--all"])
    assert list(tmp_path.glob("B.db.backup_*.db"))


def test_split_writes_atomically(tmp_path):
    from pm_workbench.tools.db_split.split_core import split_by_key

    src = str(tmp_path / "src.db")
    db = Database(src)
    db.create_project(customer="甲", city="北京", status="跟进中",
                      start_date="2026-01-01")
    db.create_project(customer="乙", city="上海", status="跟进中",
                      start_date="2026-01-02")
    db.close()
    out = str(tmp_path / "out")
    db = Database(src)
    try:
        result = split_by_key(db, out, "city")
    finally:
        db.close()
    assert len(result) == 2
    assert not list((tmp_path / "out").glob("*.part"))   # 临时文件不残留


# ---------- ③ 数据层校验 ----------
def test_db_rejects_bad_choice_by_default(tmp_path):
    from pm_workbench.core.errors import UserError

    db = Database(str(tmp_path / "strict.db"))
    try:
        with pytest.raises(UserError) as ei:
            db.create_project(customer="甲", status="乱写")
        assert "没有写库" in ei.value.message
    finally:
        db.close()


def test_db_strict_can_be_turned_off(tmp_path):
    db = Database(str(tmp_path / "loose.db"))
    try:
        pid = db.create_project(customer="甲", status="乱写", _strict=False)
        assert pid
    finally:
        db.close()


def test_add_snapshot_also_validates(tmp_path):
    from pm_workbench.core.errors import UserError

    db = Database(str(tmp_path / "snap.db"))
    try:
        pid = db.create_project(customer="甲", status="跟进中",
                                start_date="2026-01-01")
        with pytest.raises(UserError):
            db.add_snapshot(pid, amount="abc")
    finally:
        db.close()


# ---------- ④ 原子写 ----------
def test_atomic_write_leaves_no_temp(tmp_path):
    from pm_workbench.core import atomic_io

    p = tmp_path / "x.txt"
    atomic_io.write_text(str(p), "第一版")
    atomic_io.write_text(str(p), "第二版")
    assert p.read_text(encoding="utf-8") == "第二版"
    leftovers = [n for n in os.listdir(tmp_path) if n.startswith(".tmp-")]
    assert not leftovers


# ---------- ⑤ 导入进度 ----------
def test_import_reports_progress(tmp_path):
    from pm_workbench.core import importer

    csv_path = tmp_path / "rows.csv"
    lines = ["厂家,客户,产品,开始日期"]
    for i in range(450):
        lines.append(f"厂家{i},客户{i},产品{i},2026-01-01")
    csv_path.write_text("\n".join(lines), encoding="utf-8")

    seen = []

    def progress(done, line):
        seen.append((done, line))

    db = Database(str(tmp_path / "imp.db"))
    try:
        created, _skipped, _unmapped, bad = importer.import_file(
            db, str(csv_path), fmt="csv",
            progress=progress)
    finally:
        db.close()
    assert created == 450 and not bad
    assert seen and seen[0][0] == 200 and seen[-1][0] == 400
