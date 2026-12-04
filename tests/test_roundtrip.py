# -*- coding: utf-8 -*-
"""导入导出往返一致性 + 单元格转换规则。

往返 = 导出 query_projects 的行 -> 新库导入 -> 行集（业务字段）相等。
导出/导入与查询同管线，这是"导出所见 = 筛选结果"合同的回归锁。
"""
from datetime import datetime

from openpyxl import load_workbook

from pm_workbench.core.db import normalize_date
from pm_workbench.core.exporter import export_excel, export_with_template
from pm_workbench.core.importer import _cell_to_field, import_file


def _row_dicts(rows, fields):
    return sorted(
        tuple(str(r.get(f) or "") for f in fields) for r in rows)


def test_export_import_roundtrip(seeded, dbs, tmp_path, cfg):
    rows, _ = seeded.query_projects(include_closed=True, sort="id")
    path = tmp_path / "out.xlsx"
    n = export_excel(rows, str(path))
    assert n == 5

    db2_path = tmp_path / "roundtrip.db"
    import pm_workbench.core.db as db_mod
    db2 = db_mod.Database(str(db2_path))
    try:
        created, skipped, unmapped, bad_rows = import_file(db2, str(path))
        assert created == 5 and skipped == [] and unmapped == []
        assert bad_rows == []
        rows2, total2 = db2.query_projects(include_closed=True, sort="id")
        assert total2 == 5
        fields = ["manufacturer", "customer", "product", "amount",
                  "qty", "start_date", "next_followup", "close_date",
                  "stage", "status", "note"]
        assert _row_dicts(rows, fields) == _row_dicts(rows2, fields)
    finally:
        db2.close()


def test_roundtrip_dates_survive(seeded, tmp_path):
    rows, _ = seeded.query_projects(include_closed=True)
    path = tmp_path / "d.xlsx"
    export_excel(rows, str(path))
    db2_path = tmp_path / "rt2.db"
    import pm_workbench.core.db as db_mod
    db2 = db_mod.Database(str(db2_path))
    try:
        import_file(db2, str(path))
        # v5.2.0：id 是 uuid，"按 id 排序"没有意义；比对日期多重集合
        got = sorted(r["start_date"] for r in
                     db2.query_projects(include_closed=True)[0])
        want = sorted(r["start_date"] for r in rows)
        assert got == want
    finally:
        db2.close()


def test_export_template_const_column(seeded, cfg, tmp_path):
    rows, _ = seeded.query_projects(include_closed=True)
    template = {
        "name": "汇报",
        "columns": [("厂家", "manufacturer", None),
                    ("拥有者", None, "张三"),
                    ("备注", "note", None)],
        "defaults": {},
    }
    path = tmp_path / "t.xlsx"
    export_with_template(rows, str(path), template)
    ws = load_workbook(str(path)).active
    data = list(ws.iter_rows(values_only=True))
    assert data[0] == ("厂家", "拥有者", "备注")
    assert all(r[1] == "张三" for r in data[1:])
    assert len(data) == 6                        # 表头 + 5 行


def test_import_csv_with_unmapped_header(seeded, dbs, tmp_path):
    p = tmp_path / "in.csv"
    p.write_text("厂家,客户,产品,不存在的列\n丁,戊,己,垃圾\n",
                 encoding="utf-8-sig")
    created, skipped, unmapped, _bad = import_file(dbs, str(p))
    assert created == 1
    assert unmapped == ["不存在的列"]
    rows, total = dbs.query_projects(keywords=["丁"],
                                     search_fields=["manufacturer"])
    assert total == 1


def test_import_skips_blank_and_repeated_header(seeded, dbs, tmp_path):
    p = tmp_path / "in.csv"
    p.write_text("厂家,客户,产品\n,,,\n厂家,客户,产品\n庚,辛,壬\n",
                 encoding="utf-8-sig")
    created, skipped, _u, _bad = import_file(dbs, str(p))
    # ",,,"行在读入时被整行过滤（importer 只留非空行），
    # 重复表头行被识别跳过 -> skipped = [2]
    assert created == 1 and skipped == [2]


# ---------- _cell_to_field 转换规则 ----------

def test_cell_datetime(cfg):
    assert _cell_to_field("start_date", datetime(2026, 3, 1)) == "2026-03-01"
    assert _cell_to_field("note", datetime(2026, 3, 1)) == "2026-03-01 00:00:00"


def test_cell_excel_serial_date(cfg):
    # Excel 序列号 46082 = 2026-03-01（1899-12-30 起算）
    assert _cell_to_field("start_date", 46082) == "2026-03-01"


def test_cell_numeric_strings(cfg):
    assert _cell_to_field("qty", "25%") == 25
    assert _cell_to_field("amount", "3.14") == 3.14
    # v5.0.1：解析失败保留原值，交给 db.validate_field_input 报错
    assert _cell_to_field("qty", "abc") == "abc"


def test_cell_empty_variants(cfg):
    assert _cell_to_field("note", "") is None
    assert _cell_to_field("note", "None") is None
    assert _cell_to_field("note", None) is None
    assert _cell_to_field("note", "  保留  ") == "保留"


def test_cell_date_string_normalized(cfg):
    assert _cell_to_field("start_date", "2026年3月1日") == "2026-03-01"
    assert _cell_to_field("start_date", "胡说") == "胡说"


def test_normalize_date_is_importer_dependency():
    # normalize_date 是导入管线的根基，独立锁一下行为
    assert normalize_date("２０２６／１２／３１") == "2026-12-31"
    assert normalize_date("12/31/2026") is None     # 非 ISO 顺序不认


# ---------- v5.0.1：0 值与空串的导出语义（沿用 v3.13.0 红线） ----------

def test_fill_zero_is_value_not_blank(cfg):
    """0 / 0.0 是合法数据，不能被默认值或空值顶掉。"""
    import pm_workbench.core.exporter as exporter
    assert exporter._fill(0, "qty") == 0
    assert exporter._fill(0.0, "amount") == 0.0
    assert exporter._fill("0", "note") == "0"


def test_fill_blank_uses_default_but_zero_default_survives(cfg, monkeypatch):
    """空串/None 才补默认值；默认值本身是 0 时必须落 0（老实现 `or None` 会吞掉）。"""
    import pm_workbench.core.exporter as exporter
    assert exporter._fill("", "note") is None            # 无默认值 -> 空
    assert exporter._fill(None, "start_date") == "2026-01-01"
    monkeypatch.setitem(exporter.CFG.field_defaults, "qty", 0)
    assert exporter._fill(None, "qty") == 0
    assert exporter._fill("", "qty") == 0


def test_export_keeps_zero_cells(seeded, cfg, tmp_path):
    """端到端：amount=0 / qty=0 落进 xlsx 的必须是 0，不是空也不是默认值。"""
    import pm_workbench.core.db as db_mod
    path = tmp_path / "zero.db"
    d = db_mod.Database(str(path))
    try:
        d.create_project(manufacturer="甲", customer="乙", product="丙",
                         amount=0, qty=0, start_date="2026-01-01",
                         status="进行中", followup_note="立项")
        rows, _ = d.query_projects(include_closed=True)
    finally:
        d.close()

    out = tmp_path / "zero.xlsx"
    assert export_excel(rows, str(out)) == 1
    ws = load_workbook(out).active
    heads = [c.value for c in ws[1]]
    cells = {h: v for h, v in zip(heads, [c.value for c in ws[2]])}
    assert cells["金额"] == 0
    assert cells["数量"] == 0


def test_weekly_cell_keeps_zero(cfg):
    """周报两表的格子同样：0 不许变成空。"""
    import pm_workbench.core.exporter as exporter
    snap = {"snapshot_at": "2026-01-05 10:00:00", "ptitle": "甲-乙",
            "amount": 0, "note": ""}
    assert exporter._weekly_cell(snap, "amount") == 0
    assert exporter._weekly_cell(snap, "note") is None


# ---------- v5.0.1（阶段一 3.3）：导入脏数据不中断整批 ----------

def _write_csv(path, header, rows):
    import csv as _csv
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = _csv.writer(f)
        w.writerow(header)
        for r in rows:
            w.writerow(r)


def test_import_bad_rows_skipped_and_reported(seeded, dbs, tmp_path, cfg):
    """坏行（数字写成汉字、日期不存在）跳过并带行号+原因，好行照常入库。"""
    p = tmp_path / "dirty.csv"
    _write_csv(p, ["厂家", "客户", "产品", "金额", "数量", "开始日期"],
               [
                   ["甲", "乙", "丙", "1.5", "3", "2026-01-05"],   # 好行
                   ["甲", "乙", "坏数量", "1.5", "abc", "2026-01-06"],
                   ["甲", "乙", "坏日期", "1.5", "3", "2026-13-45"],
                   ["甲", "乙", "坏金额", "很贵", "3", "2026-01-07"],
               ])
    created, skipped, unmapped, bad_rows = import_file(
        dbs, str(p), fmt="csv")
    assert created == 1
    assert skipped == []
    assert unmapped == []
    assert [r[0] for r in bad_rows] == [3, 4, 5]
    joined = "；".join(r[1] for r in bad_rows)
    assert "数量" in joined and "整数" in joined
    assert "开始日期" in joined and "日期" in joined
    assert "金额" in joined and "数字" in joined


def test_import_zero_value_not_overwritten_by_default(seeded, dbs,
                                                      tmp_path, cfg):
    """导入时 0 是合法值，不能被字段默认值顶掉（与导出同一条红线）。"""
    p = tmp_path / "zero_import.csv"
    _write_csv(p, ["厂家", "客户", "产品", "金额", "数量"],
               [["甲", "乙", "零值", "0", "0"]])
    created, _sk, _un, bad = import_file(dbs, str(p), fmt="csv")
    assert created == 1 and bad == []
    # v5.2.0：uuid 无序，取"客户=乙"的那条（刚导入的项目）
    row = dbs.conn.execute(
        "SELECT amount, qty FROM snapshots WHERE customer='乙' "
        "ORDER BY rowid DESC LIMIT 1").fetchone()
    assert row["amount"] == 0
    assert row["qty"] == 0


def test_import_status_domain_enforced(seeded, dbs, tmp_path, cfg):
    """状态列写了值域外的词 -> 该行跳过并提示合法取值，不静默写库。"""
    p = tmp_path / "bad_status.csv"
    _write_csv(p, ["厂家", "客户", "产品", "状态"],
               [["甲", "乙", "正常", "进行中"],
                ["甲", "乙", "乱写", "已完成一半"]])
    created, _sk, _un, bad = import_file(dbs, str(p), fmt="csv")
    assert created == 1
    assert len(bad) == 1 and bad[0][0] == 3
    assert "状态" in bad[0][1] and "进行中" in bad[0][1]
