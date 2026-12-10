# -*- coding: utf-8 -*-
"""A 批（v6.4.0）：待跟进查询、--doctor 诊断包、合并前结构校对。

三件事都只读或只动中间文件：待跟进是查询，doctor 打 zip，合并校对本就是
"apply 前再核对一次"。测试全部用 tmp_path 造库，不碰任何真实数据。
"""
import json
import sqlite3
import zipfile

import pytest

import pm_workbench.core.db as db_mod
from pm_workbench.core import diag
from pm_workbench.tools.db_merge import merge_core as core


# ---------------- A3 待跟进 ----------------

def _mk(db, cust, due):
    pid = db.create_project(customer=cust)
    if due:
        db.add_snapshot(pid, next_followup=due, followup_note=f"{cust} 记录")
    return pid


def test_due_groups_are_disjoint_and_ordered(cfg, tmp_path):
    """逾期 / 今天 / 本周（周一~周日）/ 未排期 四档，互不重叠。"""
    d = db_mod.Database(str(tmp_path / "due.db"))
    try:
        _mk(d, "逾期远", "2026-11-01")
        _mk(d, "逾期近", "2026-12-04")
        _mk(d, "今天", "2026-12-05")
        _mk(d, "本周日", "2026-12-06")
        _mk(d, "下周一", "2026-12-07")
        _mk(d, "未排期", "")

        r = d.due_projects(today="2026-12-05")      # 周六
        assert r["field"] == "next_followup"
        assert r["week_end"] == "2026-12-06"        # 本周到周日
        assert [x["title"] for x in r["overdue"]] == ["逾期远", "逾期近"]
        assert r["overdue"][0]["days_overdue"] == 34
        assert [x["title"] for x in r["today_items"]] == ["今天"]
        assert [x["title"] for x in r["week_items"]] == ["本周日"]
        assert r["unscheduled"] == 1
        # 下周一不属于本周（周一起算）
        assert "下周一" not in [x["title"] for x in
                                r["overdue"] + r["today_items"] + r["week_items"]]
        assert r["overdue"][0]["last_note"].startswith("逾期远")
    finally:
        d.close()


def test_due_monday_starts_a_new_week(cfg, tmp_path):
    """周一当天：本周窗口应是 周一..周日，周日之后的不进本周。"""
    d = db_mod.Database(str(tmp_path / "due2.db"))
    try:
        _mk(d, "本周五", "2026-12-11")
        _mk(d, "本周日", "2026-12-13")
        _mk(d, "下周一", "2026-12-14")
        r = d.due_projects(today="2026-12-07")      # 周一
        assert r["week_end"] == "2026-12-13"
        assert [x["title"] for x in r["week_items"]] == ["本周五", "本周日"]
    finally:
        d.close()


def test_due_ignores_bad_dates_and_closed(cfg, tmp_path):
    """脏日期算"未排期"；已关闭项目不进任何一档。"""
    d = db_mod.Database(str(tmp_path / "due3.db"))
    try:
        bad = d.create_project(customer="脏日期")
        d.add_snapshot(bad, next_followup="2026-13-45", _strict=False)
        closed = d.create_project(customer="已关闭")
        d.add_snapshot(closed, next_followup="2026-12-05")
        d.close_project(closed) if hasattr(d, "close_project") else None
        with d.conn:
            d.conn.execute("UPDATE projects SET status='closed' WHERE id=?",
                           (closed,))
        r = d.due_projects(today="2026-12-05")
        assert r["unscheduled"] == 1                # 只有脏日期那条
        assert r["today_items"] == []
    finally:
        d.close()


def test_due_text_and_notify_message(cfg, tmp_path):
    """终端文本与通知文案都要说清三档数字。"""
    from pm_workbench.core import notifier
    from pm_workbench.ui import bench_core as bc

    d = db_mod.Database(str(tmp_path / "due4.db"))
    try:
        _mk(d, "逾期项", "2026-12-01")
        _mk(d, "今天项", "2026-12-05")
        r = d.due_projects(today="2026-12-05")
        text = bc.due_text(r)
        assert "逾期项" in text and "逾期 4 天" in text and "今天项" in text
        title, lines = notifier.build_due_message(r)
        assert "逾期 1" in title and "今天 1" in title
        assert any("逾期项" in ln for ln in lines)
        empty = notifier.build_due_message(
            {"overdue": [], "today_items": [], "week_items": []})
        assert "0" in empty[0] and empty[1]
    finally:
        d.close()


# ---------------- A2 合并前结构校对 ----------------

def _two_dbs(tmp_path):
    a = db_mod.Database(str(tmp_path / "A.db"))
    b = db_mod.Database(str(tmp_path / "B.db"))
    pid = a.create_project(customer="甲")
    cols = ["id", "project_id", "snapshot_at", "parent_id"] + db_mod.SNAPSHOT_FIELDS
    b.conn.execute(
        "INSERT INTO projects(id,title,status,current_id,created_at) "
        "VALUES (?,?,'open',NULL,'2026-01-01 00:00:00')", (pid, "甲"))
    for row in a.get_snapshots(pid):
        b.conn.execute(
            f"INSERT INTO snapshots({','.join(cols)}) "
            f"VALUES ({','.join('?' * len(cols))})",
            [row[c] for c in cols])
    b.conn.execute("UPDATE projects SET current_id=? WHERE id=?",
                   (a.get_current(pid)["id"], pid))
    b.conn.commit()
    b.add_snapshot(pid, followup_note="B 侧进展")
    return a, b


def test_plan_records_schema_fingerprint(cfg, tmp_path):
    a, b = _two_dbs(tmp_path)
    try:
        plan = core.build_plan_3way(a, b, target_path=str(tmp_path / "A.db"),
                                    source_path=str(tmp_path / "B.db"))
        assert plan["schema"]["target"] == plan["schema"]["source"]
        assert len(plan["schema"]["target"]) == 16
    finally:
        a.close()
        b.close()


def test_apply_rejects_schema_drift(cfg, tmp_path):
    """生成计划后库结构变了 → apply 拒绝，库里数据不动。"""
    a, b = _two_dbs(tmp_path)
    try:
        plan = core.build_plan_3way(a, b, target_path=str(tmp_path / "A.db"),
                                    source_path=str(tmp_path / "B.db"))
        core.approve_plan_3way(plan, all_ok=True)
        with b.conn:
            b.conn.execute("ALTER TABLE snapshots ADD COLUMN 新列 TEXT")
        before = a.conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]
        with pytest.raises(core.MergeError) as ei:
            core.apply_plan_3way(plan, a, b)
        assert "结构变了" in str(ei.value)
        assert a.conn.execute(
            "SELECT COUNT(*) FROM snapshots").fetchone()[0] == before
    finally:
        a.close()
        b.close()


def test_apply_rejects_old_plan_without_schema(cfg, tmp_path):
    """老计划没有结构指纹 → 要求重新生成（用户 2026-12-05 定）。"""
    a, b = _two_dbs(tmp_path)
    try:
        plan = core.build_plan_3way(a, b, target_path=str(tmp_path / "A.db"),
                                    source_path=str(tmp_path / "B.db"))
        core.approve_plan_3way(plan, all_ok=True)
        plan.pop("schema")
        with pytest.raises(core.MergeError) as ei:
            core.apply_plan_3way(plan, a, b)
        assert "旧格式" in str(ei.value) and "重新生成" in str(ei.value)
    finally:
        a.close()
        b.close()


# ---------------- A1 --doctor ----------------

def _zip_text(path):
    z = zipfile.ZipFile(path)
    return {n: z.read(n).decode("utf-8", "replace") for n in z.namelist()}


def test_doctor_bundle_has_four_parts_and_no_business_rows(cfg, tmp_path,
                                                           monkeypatch):
    monkeypatch.setattr(diag.config, "BASE_DIR", str(tmp_path))
    d = db_mod.Database(str(tmp_path / cfg.db_name))
    d.create_project(customer="绝对不该出现在诊断包里的客户名")
    d.close()
    out = tmp_path / "doc.zip"
    path = diag.write_doctor_bundle(str(out))
    assert path == str(out)
    parts = _zip_text(path)
    assert "selfcheck.txt" in parts
    assert "fields-summary.json" in parts
    assert "db-schema.txt" in parts
    # 配置只放摘要：字段名/类型有，模板正文没有
    summary = json.loads(parts["fields-summary.json"])
    assert {f["name"] for f in summary["fields"]} >= {"customer", "status"}
    assert "templates" not in parts["fields-summary.json"]
    # 库结构只有计数与列名，不含任何业务行内容
    assert "snapshots 列：" in parts["db-schema.txt"]
    assert "customer:" not in parts["db-schema.txt"]
    joined = "".join(parts.values())
    assert "绝对不该出现在诊断包里的客户名" not in joined


def test_doctor_bundle_includes_recent_error_logs(cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(diag.config, "BASE_DIR", str(tmp_path))
    try:
        raise ValueError("模拟崩溃")
    except ValueError as e:
        diag.write_exception_log(type(e), e, e.__traceback__)
    path = diag.write_doctor_bundle(str(tmp_path / "doc2.zip"))
    names = zipfile.ZipFile(path).namelist()
    assert any(n.startswith("logs/error-") for n in names)
