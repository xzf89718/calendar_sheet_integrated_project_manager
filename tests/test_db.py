# -*- coding: utf-8 -*-
"""db.py 纯逻辑单测：查询引擎 / 快照写入 / 项目名 / 状态联动 / 收藏夹。

不启动 GUI。所有用例走 conftest 的最小配置与临时库。
"""
import pytest

from pm_workbench.core.db import diff_summary, normalize_date


# ---------- normalize_date：全角/中文/混合分隔符 ----------

@pytest.mark.parametrize("raw,expect", [
    ("2026年3月19日", "2026-03-19"),
    ("２０２６／３／１９", "2026-03-19"),
    ("2026/3/5", "2026-03-05"),
    ("2026-03-05", "2026-03-05"),
    ("  2026 . 3 . 5  ", "2026-03-05"),
    ("", None),
    (None, None),
    ("下周四", None),
])
def test_normalize_date(raw, expect):
    assert normalize_date(raw) == expect


# ---------- diff_summary ----------

def test_diff_summary_create():
    assert diff_summary(None, {"note": "x"}) == "创建项目"


def test_diff_summary_changes(cfg):
    old = {"manufacturer": "甲", "amount": 10, "note": ""}
    new = {"manufacturer": "乙", "amount": 10}
    s = diff_summary(old, new)
    assert "manufacturer: 甲 → 乙" in s


def test_diff_summary_no_change(cfg):
    old = {"manufacturer": "甲"}
    new = {"manufacturer": "甲"}
    assert diff_summary(old, new) == "无字段变化（仅跟进记录）"


def test_diff_summary_zero_to_value(cfg):
    s = diff_summary({"amount": 0}, {"amount": 30})
    assert "amount: 0 → 30" in s


def test_diff_summary_value_to_zero(cfg):
    s = diff_summary({"amount": 30}, {"amount": 0})
    assert "amount: 30 → 0" in s


def test_diff_summary_none_to_zero(cfg):
    s = diff_summary({}, {"amount": 0})
    assert "amount: None → 0" in s


def test_diff_summary_zero_to_none(cfg):
    s = diff_summary({"amount": 0}, {"amount": None})
    assert "amount: 0 → None" in s


def test_diff_summary_zero_vs_empty_is_change(cfg):
    # 0 ≠ 空：清零与未填写是两种语义，必须出现在摘要里
    s = diff_summary({"amount": 0}, {"amount": ""})
    assert "amount" in s


def test_diff_summary_empty_vs_none_no_change(cfg):
    # None 与空字符串等价（都视为"未填写"）
    s = diff_summary({"note": ""}, {"note": None})
    assert s == "无字段变化（仅跟进记录）"


def test_diff_summary_zero_equals_zero(cfg):
    s = diff_summary({"qty": 0}, {"qty": 0})
    assert s == "无字段变化（仅跟进记录）"


# ---------- 创建项目：默认值 / 命名 / 状态联动 ----------

def test_create_applies_defaults(dbs, cfg):
    pid = dbs.create_project(manufacturer="甲", customer="乙",
                             product="丙", status="进行中")
    cur = dbs.get_current(pid)
    assert cur["start_date"] == "2026-01-01"   # fields.json 的 default


def test_create_name_from_fields(dbs):
    pid = dbs.create_project(manufacturer="甲", customer="乙",
                             product="丙", status="进行中")
    assert dbs.get_project(pid)["title"] == "甲-乙-丙"


def test_create_name_fallback(dbs):
    pid = dbs.create_project(status="进行中")
    # v5.2.0：uuid 太长，兜底标题只取前 8 位
    assert dbs.get_project(pid)["title"] == f"项目{pid[:8]}"


def test_create_partial_name_skips_empty(dbs):
    pid = dbs.create_project(manufacturer="甲", product="丙",
                             status="进行中")
    assert dbs.get_project(pid)["title"] == "甲-丙"


def test_status_closed_linkage(dbs):
    pid = dbs.create_project(manufacturer="甲", status="赢单")
    assert dbs.get_project(pid)["status"] == "closed"
    dbs.add_snapshot(pid, status="进行中")
    assert dbs.get_project(pid)["status"] == "open"
    dbs.add_snapshot(pid, status="输单")
    assert dbs.get_project(pid)["status"] == "closed"


def test_empty_string_becomes_null(dbs):
    pid = dbs.create_project(manufacturer="甲", note="", status="进行中")
    row = dbs.conn.execute(
        "SELECT note FROM snapshots WHERE project_id=?", (pid,)).fetchone()
    assert row["note"] is None


# v3.13.0：0 / 0.0 是有效数值，禁止 truthiness 折叠成 NULL
def test_snapshot_preserves_integer_zero(dbs):
    pid = dbs.create_project(manufacturer="甲", qty=0, status="进行中")
    row = dbs.conn.execute(
        "SELECT qty FROM snapshots WHERE project_id=?", (pid,)).fetchone()
    assert row["qty"] == 0

    dbs.add_snapshot(pid, manufacturer="甲", qty=0, status="进行中")
    row = dbs.conn.execute(
        "SELECT qty FROM snapshots WHERE project_id=? ORDER BY id DESC",
        (pid,)).fetchone()
    assert row["qty"] == 0


def test_snapshot_preserves_float_zero(dbs):
    pid = dbs.create_project(manufacturer="甲", amount=0.0, status="进行中")
    row = dbs.conn.execute(
        "SELECT amount FROM snapshots WHERE project_id=?", (pid,)).fetchone()
    assert row["amount"] == 0.0

    dbs.add_snapshot(pid, manufacturer="甲", amount=0.0, status="进行中")
    row = dbs.conn.execute(
        "SELECT amount FROM snapshots WHERE project_id=? ORDER BY id DESC",
        (pid,)).fetchone()
    assert row["amount"] == 0.0


def test_follow_empty_string_becomes_null(dbs):
    # 跟进路径：空字符串同样落 NULL（与创建路径同一套规范化）
    pid = dbs.create_project(manufacturer="甲", note="", status="进行中")
    dbs.add_snapshot(pid, manufacturer="甲", note="", status="进行中")
    row = dbs.conn.execute(
        "SELECT note FROM snapshots WHERE project_id=? ORDER BY id DESC",
        (pid,)).fetchone()
    assert row["note"] is None


def test_follow_none_stays_null(dbs):
    pid = dbs.create_project(manufacturer="甲", note=None, status="进行中")
    dbs.add_snapshot(pid, manufacturer="甲", note=None, status="进行中")
    row = dbs.conn.execute(
        "SELECT note FROM snapshots WHERE project_id=? ORDER BY id DESC",
        (pid,)).fetchone()
    assert row["note"] is None


def test_create_summary_defaults_to_create(dbs):
    pid = dbs.create_project(manufacturer="甲", status="进行中",
                             changed_by="测试员")
    snap = dbs.get_snapshots(pid)[0]
    assert snap["change_summary"] == "创建项目"
    assert snap["changed_by"] == "测试员"


# ---------- add_snapshot ----------

def test_add_snapshot_moves_current_and_summarizes(dbs):
    # 注意：add_snapshot 要求全量字段（缺省字段会退化为 NULL，
    # 这是交接文档明示的行为，测试按合同来而不是按愿望来）
    pid = dbs.create_project(manufacturer="甲", amount=1, status="进行中")
    sid = dbs.add_snapshot(pid, manufacturer="甲", amount=2,
                           status="进行中", changed_by="李四")
    assert dbs.get_project(pid)["current_id"] == sid
    assert "amount: 1.0 → 2" in dbs.get_current(pid)["change_summary"]
    assert len(dbs.get_snapshots(pid)) == 2


def test_add_snapshot_custom_summary_wins(dbs):
    pid = dbs.create_project(manufacturer="甲", status="进行中")
    dbs.add_snapshot(pid, amount=9, change_summary="电话沟通")
    assert dbs.get_current(pid)["change_summary"] == "电话沟通"


# ---------- 列表查询引擎 ----------

def test_query_all_open_only(seeded):
    rows, total = seeded.query_projects()
    assert total == 3                     # 2 个 closed 被排除
    assert {r["title"] for r in rows} == {"厂家A-客户X-产品P1",
                                          "厂家B-客户Y-产品P2",
                                          "厂家a-客户X-产品P4"}


def test_query_include_closed(seeded):
    _rows, total = seeded.query_projects(include_closed=True)
    assert total == 5


def test_query_choice_filter(seeded):
    rows, total = seeded.query_projects(filters={"stage": {"报价"}})
    assert total == 0                     # seeded 里没人设 stage
    rows, total = seeded.query_projects(filters={"status": {"进行中"}})
    assert total == 3


def test_query_empty_choice_set_shows_nothing(seeded):
    _rows, total = seeded.query_projects(filters={"status": set()})
    assert total == 0                     # 空集 = 全不显示


def test_query_none_filter_ignored(seeded):
    _rows, total = seeded.query_projects(filters={"status": None})
    assert total == 3


def test_query_date_range(seeded):
    _rows, total = seeded.query_projects(
        filters={"start_date": ("2026-01-01", "2026-01-31")})
    assert total == 1                     # 只有项目1（1-05）在 1 月内
    _rows, total = seeded.query_projects(
        filters={"start_date": ("2026-02-01", "2026-12-31")})
    assert total == 2                     # 项目2、项目4


def test_query_keywords_and_semantics(seeded):
    # "客户X" 命中项目1和项目4；"急" 只在项目4备注里 -> AND = 项目4
    rows, total = seeded.query_projects(
        keywords=["客户x", "急"], search_fields=["customer", "note"])
    assert total == 1
    assert rows[0]["title"] == "厂家a-客户X-产品P4"


def test_query_keyword_only_snapshot_fields(seeded):
    # title 不是快照字段，混入 search_fields 必须被忽略而不是报错
    _rows, total = seeded.query_projects(
        keywords=["甲"], search_fields=["title", "note"])
    assert total == 0


def test_query_sort_numeric(seeded):
    rows, _ = seeded.query_projects(
        include_closed=True, sort="amount", sort_desc=True)
    amounts = [r["amount"] for r in rows]
    assert amounts == sorted(amounts, reverse=True)
    assert rows[0]["amount"] == 100


def test_query_sort_text_nocase(seeded):
    rows, _ = seeded.query_projects(
        include_closed=True, sort="manufacturer")
    names = [r["manufacturer"] for r in rows]
    assert names == sorted(names, key=str.lower)


def test_query_pagination(seeded):
    rows, total = seeded.query_projects(include_closed=True,
                                        sort="id", limit=2, offset=0)
    assert total == 5 and len(rows) == 2
    rows2, _ = seeded.query_projects(include_closed=True,
                                     sort="id", limit=2, offset=2)
    # v5.2.0：id 不是自增整数，按分页语义断言"两页不重叠"
    assert not ({r["id"] for r in rows2} & {r["id"] for r in rows})


def test_query_id_filter_like_favorites(seeded):
    ids = [r["id"] for r in seeded.query_projects()[0]]
    rows, total = seeded.query_projects(filters={"id": set(ids[:2])})
    assert total == 2
    _rows, total = seeded.query_projects(filters={"id": set()})
    assert total == 0                     # 收藏夹空集 = 全不显示


def test_query_project_ids(seeded):
    ids = seeded.query_project_ids(filters={"status": {"进行中"}})
    assert len(ids) == 3


def test_query_missing_current_joined_out(seeded):
    # 没有 current_id 的项目不出现在列表（防御性：孤儿项目不炸列表）
    #
    # 必须明确挑一个**进行中**的项目：list_projects 按 created_at DESC, title 排，
    # 而 created_at 只有秒级精度——5 个项目若跨秒创建，排序会变，取到已关闭的
    # 项目就清不掉一条 open，断言随之偶发失败（这就是那次 assert 3 == 2）。
    pid = seeded.list_projects()[0]["id"]          # 默认只列进行中，稳
    seeded.conn.execute("UPDATE projects SET current_id=NULL WHERE id=?", (pid,))
    rows, total = seeded.query_projects()
    assert total == 2


# ---------- 收藏夹（纯索引） ----------

def test_fav_disabled_no_tables(cfg, dbs):
    tables = {r[0] for r in dbs.conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    assert "collections" not in tables


def test_fav_crud(db_fav):
    # collection_items 对 projects 有外键：必须先有真实项目
    p1 = db_fav.create_collection("重点")
    c2 = db_fav.create_collection("备选")
    # v6.5.0：收藏夹里预置了 3 条"动态规则夹"，这里只比静态夹
    assert [c[1] for c in db_fav.list_collections()
            if not db_fav.collection_rule(c[0])] == ["重点", "备选"]
    db_fav.collection_rename(c2, "二期")
    assert db_fav.collection_name(c2) == "二期"
    pid1 = db_fav.create_project(manufacturer="甲", status="进行中")
    pid2 = db_fav.create_project(manufacturer="乙", status="进行中")
    c1 = p1
    db_fav.collection_add(c1, [pid1, pid2, pid2])          # 重复加入幂等
    assert db_fav.collection_projects(c1) == [pid1, pid2]
    db_fav.collection_remove(c1, pid1)
    assert db_fav.collection_projects(c1) == [pid2]
    detail = dict(db_fav.collection_items_detail(c1))
    assert pid2 in detail
    db_fav.delete_collection(c2)
    # 预置动态夹还在，静态只剩 c1
    assert [c[0] for c in db_fav.list_collections()
            if not db_fav.collection_rule(c[0])] == [c1]


def test_fav_prunes_deleted_projects(db_fav):
    c1 = db_fav.create_collection("重点")
    pid1 = db_fav.create_project(manufacturer="甲", status="进行中")
    db_fav.collection_add(c1, [pid1])
    db_fav.delete_project(pid1)
    assert db_fav.collection_projects(c1) == []


# ---------- 周报供给 ----------

def test_snapshots_between(seeded):
    snaps = seeded.snapshots_between("2000-01-01", "2100-01-01")
    assert len(snaps) == 5
    assert all("ptitle" in s.keys() for s in snaps)


def test_weekly_plan(seeded):
    # 同上的排序问题：weekly_plan 默认只查进行中项目，必须挑 open 的
    pid = seeded.list_projects()[0]["id"]
    seeded.add_snapshot(pid, next_followup="2026-04-01")
    rows = seeded.weekly_plan("2026-03-30", "2026-04-05")
    assert len(rows) == 1 and rows[0]["id"] == pid


# ---------- 日历供给 ----------

def test_calendar_entries_current_month(seeded):
    entries = seeded.calendar_entries(2026, 3)
    kinds = {e["kind"] for e in entries}
    assert entries and all(e["date"].startswith("2026-03") for e in entries)
    assert "start" in kinds
    # closed 项目不上日历
    assert all("厂家C" not in e["text"] and "厂家E" not in e["text"]
               for e in entries)


def test_calendar_entries_for_subset(seeded):
    # v6.3.2：按厂家取 id，不再用 list_projects 的下标——同一秒创建的项目
    # 排序不稳定，取下标会随运行时机漂移（这条用例历史上偶发红过）
    rows = {r["manufacturer"]: r["id"]
            for r in seeded.list_projects(include_closed=True)}
    a, b = rows["厂家A"], rows["厂家B"]     # 开始日 2026-01-05 / 2026-02-01
    entries = seeded.calendar_entries_for([a, b], 2026, 3)
    assert entries == []                  # 这两个项目三月都没有日期
    entries = seeded.calendar_entries_for([a], 2026, 1)
    assert len(entries) == 1              # 只有 1 月的开始日


# ---------- 删除 ----------

def test_delete_project_removes_all(seeded):
    seeded.delete_project(1)
    assert seeded.get_project(1) is None
    assert seeded.get_snapshots(1) == []


# ---------- 部分字段跟进（v3.3.2 回归：联动判定必须继承项目当前行） ----------

def test_partial_snapshot_keeps_title_and_status(cfg, dbs, monkeypatch):
    """add_snapshot 允许部分字段：标题不得被"项目N"覆盖，
    已完结状态不得被误标回 open。"""
    from conftest import _patch_cfg
    _patch_cfg(monkeypatch, cfg)
    db = dbs
    pid = db.create_project(customer="厂家甲", product="P1",
                            status=cfg.status_closed[0])
    assert db.get_project(pid)["title"] == "厂家甲-P1"
    # 只传两个字段的跟进
    db.add_snapshot(pid, followup_note="补记一条", probability=50)
    p = db.get_project(pid)
    assert p["title"] == "厂家甲-P1"           # 原标题保持
    assert p["status"] == "closed"             # 完结不被翻回 open


def test_create_empty_name_falls_back(cfg, dbs, monkeypatch):
    """新建且名称字段全空：仍用兜底编号（保持旧行为）。"""
    from conftest import _patch_cfg
    _patch_cfg(monkeypatch, cfg)
    db = dbs
    pid = db.create_project(brief="只有简述")
    assert db.get_project(pid)["title"] == f"项目{pid[:8]}"


# ---------- v5.0.1（阶段一 3.3）：字段值域 / 越界 / 导入坏行 ----------

def test_validate_choice_and_status_domain(cfg):
    """choice / status 越界必须拒绝，并列出合法取值。"""
    from pm_workbench.core.db import validate_field_input
    v, err = validate_field_input("stage", "报价")
    assert (v, err) == ("报价", None)
    v, err = validate_field_input("stage", "已取消")
    assert v == "已取消" and err and "线索" in err
    v, err = validate_field_input("status", "进行中")
    assert (v, err) == ("进行中", None)
    _v, err = validate_field_input("status", "随便写")
    assert err and "进行中" in err
    # 空值 = 未填，任何字段都允许
    assert validate_field_input("stage", "") == ("", None)


def test_validate_number_bounds(cfg, monkeypatch):
    """int/float 的 min/max 只在 fields.json 配了才生效。"""
    from pm_workbench.core.db import validate_field_input
    assert validate_field_input("qty", "5") == (5, None)
    # 没配 min/max -> 不凭空造范围
    assert validate_field_input("qty", "9999") == (9999, None)

    fields = [dict(f) for f in cfg.fields]
    for f in fields:
        if f["name"] == "qty":
            f["min"], f["max"] = 0, 100
        if f["name"] == "amount":
            f["min"], f["max"] = 0, 1e9
    monkeypatch.setattr(cfg, "fields", fields)

    assert validate_field_input("qty", "100") == (100, None)
    v, err = validate_field_input("qty", "101")
    assert v == "101" and err == "不能大于 100"
    v, err = validate_field_input("qty", "-1")
    assert v == "-1" and err == "不能小于 0"
    v, err = validate_field_input("amount", "-0.5")
    assert v == "-0.5" and err == "不能小于 0"


def test_validate_snapshot_collects_all_errors(cfg):
    """多字段同时出错要一次列全，不是短路。"""
    from pm_workbench.core.db import validate_snapshot_fields
    cleaned, errs = validate_snapshot_fields(
        {"qty": "abc", "start_date": "胡说", "stage": "不存在",
         "amount": "1.5"})
    assert cleaned["amount"] == 1.5
    assert len(errs) == 3
    assert any("数量" in e for e in errs)
    assert any("开始日期" in e for e in errs)
    assert any("阶段" in e for e in errs)


# ---------- v5.2.0：主键改 UUID（内容寻址） ----------

def test_new_id_shape(cfg):
    """项目 ID 是 32 位小写十六进制，且每次都不同。"""
    from pm_workbench.core.db import new_id
    a, b = new_id(), new_id()
    assert len(a) == 32 and a.islower()
    int(a, 16)                      # 能当十六进制解析
    assert a != b


def test_fingerprint_field_order_irrelevant(cfg):
    """字段顺序不影响快照 ID（配置顺序变了 ID 不该变）。"""
    from pm_workbench.core.db import snapshot_fingerprint as fp
    a = fp("p1", "2026-01-01 10:00:00.000000", {"b": 0, "a": "x"})
    b = fp("p1", "2026-01-01 10:00:00.000000", {"a": "x", "b": 0})
    assert a == b


def test_fingerprint_distinguishes_null_empty_zero(cfg):
    """v3.13.0 红线：None / "" / 0 必须是三个不同的 ID。"""
    from pm_workbench.core.db import snapshot_fingerprint as fp
    base = "2026-01-01 10:00:00.000000"
    zero = fp("p1", base, {"a": "x", "b": 0})
    empty = fp("p1", base, {"a": "x", "b": ""})
    none = fp("p1", base, {"a": "x", "b": None})
    assert len({zero, empty, none}) == 3


def test_fingerprint_time_and_project_matter(cfg):
    """微秒不同 / 项目不同 -> ID 不同（同项目同内容同时间才算重复）。"""
    from pm_workbench.core.db import snapshot_fingerprint as fp
    a = fp("p1", "2026-01-01 10:00:00.000000", {"a": "x"})
    b = fp("p1", "2026-01-01 10:00:00.000001", {"a": "x"})
    c = fp("p2", "2026-01-01 10:00:00.000000", {"a": "x"})
    assert a != b and a != c and b != c


# ---------- v5.2.0：旧库（整数主键）只读打开 ----------

def _make_legacy_db(path):
    """造一个 v5.2.0 之前的整数主键库（结构和老版本一致）。"""
    import sqlite3 as _s
    conn = _s.connect(str(path))
    conn.executescript(
        """
        CREATE TABLE projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            current_id INTEGER,
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        );
        CREATE TABLE snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL REFERENCES projects(id),
            snapshot_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            manufacturer TEXT, customer TEXT, product TEXT,
            start_date TEXT,
            followup_note TEXT,
            changed_by TEXT, change_summary TEXT
        );
        """)
    conn.execute("INSERT INTO projects(title) VALUES ('老项目')")
    conn.execute(
        "INSERT INTO snapshots(project_id, snapshot_at, manufacturer, "
        "customer, product, start_date, followup_note) "
        "VALUES (1, '2026-01-01 10:00:00', '甲', '乙', '丙', '2026-01-01', '立项')")
    conn.execute("UPDATE projects SET current_id=1 WHERE id=1")
    conn.commit()
    conn.close()


def test_legacy_db_is_migrated(tmp_path, cfg):
    """v5.3.0：旧库（整数主键）打开时就地迁移成 uuid，数据不丢、有备份。"""
    path = tmp_path / "legacy.db"
    _make_legacy_db(path)

    from pm_workbench.core.db import Database as _Db
    d = _Db(str(path), migrate=True)
    try:
        rows = d.conn.execute("SELECT * FROM projects").fetchall()
        assert len(rows) == 1
        pid = rows[0]["id"]
        assert len(pid) == 32 and pid.islower()      # 已换成 uuid
        snaps = d.get_snapshots(pid)
        assert len(snaps) == 1
        assert snaps[0]["manufacturer"] == "甲"       # 数据原样保留
        assert d.get_project(pid)["title"] == "老项目"
        # 版本号已升到当前版本
        ver = d.conn.execute("PRAGMA user_version").fetchone()[0]
        assert ver >= 1
    finally:
        d.close()
    backups = list(tmp_path.glob("legacy.db.backup_*.db"))
    assert len(backups) == 1                      # 迁移前留了备份


def test_legacy_migration_is_idempotent(tmp_path, cfg):
    """再开一次：不再迁移、不再产生新备份。"""
    from pm_workbench.core.db import Database as _Db
    path = tmp_path / "legacy.db"
    _make_legacy_db(path)
    d = _Db(str(path), migrate=True)
    d.close()
    first = len(list(tmp_path.glob("legacy.db.backup_*.db")))
    d = _Db(str(path), migrate=True)
    d.close()
    assert len(list(tmp_path.glob("legacy.db.backup_*.db"))) == first


def test_new_db_is_writable(tmp_path, cfg):
    """新库（TEXT 主键）正常可写，readonly 为 False。"""
    from pm_workbench.core.db import Database as _Db
    d = _Db(str(tmp_path / "new.db"))
    try:
        pid = d.create_project(customer="甲")
        assert len(pid) == 32
        assert len(d.list_projects()) == 1
    finally:
        d.close()


# ---------- v5.2.0：id 前缀定位（CLI 只写前 8 位） ----------

def test_resolve_project_id_prefix(cfg, dbs):
    """前缀唯一时解析成完整 id；完整 id 原样返回。"""
    pid = dbs.create_project(customer="甲")
    assert dbs.resolve_project_id(pid) == pid
    assert dbs.resolve_project_id(pid[:8]) == pid
    with pytest.raises(ValueError):
        dbs.resolve_project_id("zzzz")          # 找不到
    with pytest.raises(ValueError):
        dbs.resolve_project_id(pid[:2])         # 前缀太短


def test_resolve_project_id_ambiguous(cfg, dbs, monkeypatch):
    """前缀命中多个时列候选，不猜第一个。"""
    a = dbs.create_project(customer="甲")
    b = dbs.create_project(customer="乙")
    # 造一个共同前缀：连同快照的 project_id 一起改（有外键）
    with dbs.conn:
        dbs.conn.execute("PRAGMA foreign_keys=OFF")
        dbs.conn.execute("UPDATE snapshots SET project_id='abcd0001' "
                         "WHERE project_id=?", (a,))
        dbs.conn.execute("UPDATE projects SET id='abcd0001' WHERE id=?", (a,))
        dbs.conn.execute("UPDATE snapshots SET project_id='abcd0002' "
                         "WHERE project_id=?", (b,))
        dbs.conn.execute("UPDATE projects SET id='abcd0002' WHERE id=?", (b,))
        dbs.conn.execute("PRAGMA foreign_keys=ON")
    with pytest.raises(ValueError) as ei:
        dbs.resolve_project_id("abcd")
    assert "命中 2 个" in str(ei.value)


def test_short_id_display(cfg):
    from pm_workbench.core.db import short_id
    assert short_id("0123456789abcdef") == "01234567"
    assert short_id("abc") == "abc"

# ---------- v6.1.0：只读打开与补列提示 ----------

def test_readonly_open_does_not_touch_the_file(cfg, tmp_path, capsys):
    """只读打开：不建表、不补列、不写 user_version——库文件一个字节都不动。"""
    import hashlib
    import sqlite3

    from pm_workbench.core import db as db_mod

    path = tmp_path / "ro.db"
    d = db_mod.Database(str(path))
    pid = d.create_project(customer="甲")
    d.close()

    conn = sqlite3.connect(str(path))
    with conn:                       # 抹掉一个字段列，模拟"库里缺列"
        conn.execute("ALTER TABLE snapshots DROP COLUMN followup_note")
    conn.close()
    before = hashlib.sha256(path.read_bytes()).hexdigest()

    ro = db_mod.Database(str(path), readonly=True)
    try:
        cols = {r[1] for r in ro.conn.execute("PRAGMA table_info(snapshots)")}
        assert "followup_note" not in cols      # 缺口如实呈现，没被自己补上
        n = ro.conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        assert n == 1                           # 只读连接照样能查
    finally:
        ro.close()
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
    assert "已补列" not in capsys.readouterr().err


def test_open_refuses_when_a_column_is_missing(cfg, tmp_path):
    """v6.2.0：开库不再静默补列——缺列就拒绝，并指路给迁移工具。"""
    import sqlite3

    from pm_workbench.core import db as db_mod
    from pm_workbench.core import db_migrate

    path = tmp_path / "gap.db"
    db_mod.Database(str(path)).close()
    conn = sqlite3.connect(str(path))
    with conn:
        conn.execute("ALTER TABLE snapshots DROP COLUMN followup_note")
        conn.execute("ALTER TABLE snapshots ADD COLUMN 老字段 TEXT")
    conn.close()

    with pytest.raises(db_migrate.NeedSetup) as ei:
        db_mod.Database(str(path))
    msg = db_migrate.hint(ei.value)
    assert "followup_note" in msg                 # 缺的列点名
    assert "老字段" in msg                        # 多出来的列也说出来
    assert "db_migrate upgrade" in msg            # 指路

    # 拒绝发生在写之前：库文件没有被补列
    conn = sqlite3.connect(str(path))
    cols = {r[1] for r in conn.execute("PRAGMA table_info(snapshots)")}
    conn.close()
    assert "followup_note" not in cols


def test_migrate_allow_adds_the_missing_column(cfg, tmp_path):
    """`Database(path, migrate=True)` 是唯一会补列的路径（迁移工具走它）。"""
    import sqlite3

    from pm_workbench.core import db as db_mod

    path = tmp_path / "gap2.db"
    db_mod.Database(str(path)).close()
    conn = sqlite3.connect(str(path))
    with conn:
        conn.execute("ALTER TABLE snapshots DROP COLUMN followup_note")
    conn.close()

    d = db_mod.Database(str(path), migrate=True)
    try:
        cols = {r[1] for r in d.conn.execute("PRAGMA table_info(snapshots)")}
        assert "followup_note" in cols
    finally:
        d.close()


def test_fresh_database_has_every_configured_column(cfg, tmp_path):
    """全新库照旧按配置建全列（这条防的是"开库不建表"过头）。"""
    from pm_workbench.core import db as db_mod
    from pm_workbench.core.config import CFG

    path = tmp_path / "new.db"
    d = db_mod.Database(str(path))
    try:
        cols = {r[1] for r in d.conn.execute("PRAGMA table_info(snapshots)")}
        assert set(CFG.names) <= cols
    finally:
        d.close()


# ---------- v6.6.0：日历取数下沉 SQL ----------

def test_calendar_entries_filter_by_month_in_sql(cfg, tmp_path):
    """只返回当月有日期的项目；跨月项目出现在各自月份。"""
    from pm_workbench.core import db as _dbm
    d = _dbm.Database(str(tmp_path / "cal.db"))
    try:
        a = d.create_project(customer="一月")
        d.add_snapshot(a, customer="一月", start_date="2026-01-05")
        b = d.create_project(customer="二月")
        d.add_snapshot(b, customer="二月", start_date="2026-02-10",
                       next_followup="2026-01-20")
        jan = d.calendar_entries(2026, 1)
        feb = d.calendar_entries(2026, 2)
        assert {e["project_id"] for e in jan} == {a, b}   # b 的一月在 1 月
        assert {e["project_id"] for e in feb} == {b}
        assert all(e["date"].startswith("2026-01") for e in jan)
    finally:
        d.close()


def test_calendar_entries_filtered_applies_filters_and_keywords(cfg, tmp_path):
    """筛选后的日历走同一条 SQL：列筛选、搜索词与月份同时生效。"""
    from pm_workbench.core import db as _dbm
    d = _dbm.Database(str(tmp_path / "cal2.db"))
    try:
        a = d.create_project(customer="甲")
        d.add_snapshot(a, customer="甲", start_date="2026-03-05")
        b = d.create_project(customer="乙")
        d.add_snapshot(b, customer="乙", start_date="2026-03-06")
        only_a = d.calendar_entries_filtered(
            2026, 3, filters={"customer": ["甲"]})
        assert [e["project_id"] for e in only_a] == [a]
        kw = d.calendar_entries_filtered(2026, 3, keywords=["乙"])
        assert [e["project_id"] for e in kw] == [b]
        assert d.calendar_entries_filtered(2026, 4) == []
    finally:
        d.close()


def test_calendar_entries_for_still_works(cfg, tmp_path):
    """老接口 calendar_entries_for 保持不变（合并/收藏夹历史调用点还在用）。"""
    from pm_workbench.core import db as _dbm
    d = _dbm.Database(str(tmp_path / "cal3.db"))
    try:
        a = d.create_project(customer="甲")
        d.add_snapshot(a, customer="甲", start_date="2026-05-05")
        b = d.create_project(customer="乙")
        d.add_snapshot(b, customer="乙", start_date="2026-05-06")
        got = d.calendar_entries_for([a], 2026, 5)
        assert [e["project_id"] for e in got] == [a]
        assert d.calendar_entries_for([], 2026, 5) == []
    finally:
        d.close()
