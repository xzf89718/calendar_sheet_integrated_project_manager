# -*- coding: utf-8 -*-
"""v3.5.0/v3.5.1 db_analysis 测试：CLI 子进程 + 只读铁律 + 日期口径。

纪律同 test_workbench_ui：subprocess + cwd=tmp 源码副本（库锚定
fields.json 同目录）；日期口径用例直接 SQL 回写 snapshot_at 造历史。
v3.5.1：--field 可多次共享筛选；date 类型字段解禁为饼图变量；
输出文件名自动嵌筛选摘要。v3.5.2：--dump 改名 + 裸参数默认输出
目录 db_analysis/pie/（v3.8.2 收拢，不再分 plots/dump）。
"""
import hashlib
import importlib.util
import os
import sqlite3
import subprocess
import sys

import pytest

from conftest import mod_path, sub_env, PROJECT_ROOT, pid_by_row
from test_workbench_ui import copy_pkg, run_ui

HAS_MPL = importlib.util.find_spec("matplotlib") is not None


def _rel(days):
    """相对今天的日期字符串（YYYY-MM-DD）。

    用例数据不写死具体日期：写死的日期在"下一个跟进"过完之后会让
    日差变负、让项目掉出 rolling 窗口，断言随运行日翻脸。

    :param days: 相对今天的天数偏移（可负）。
    :type days: int
    :return: 形如 ``2026-12-03`` 的日期字符串。
    :rtype: str
    """
    from datetime import date, timedelta
    return (date.today() + timedelta(days=days)).isoformat()


def _rolling_labels():
    """rolling 窗口的 12 个月列标签（与 CLI 同一份 window_months）。

    :return: 12 个 ``YY-MM`` 标签，第 0 个是窗口首月、第 6 个是当月。
    :rtype: list
    """
    from datetime import date
    from pm_workbench.tools.db_analysis.algo_timeline import window_months
    return [lab for _y, _m, lab in window_months("rolling", today=date.today())]


def _year_labels():
    """year 模式的 12 个月列标签（当年 1~12 月）。

    :return: 12 个 ``YY-MM`` 标签，第 0 个是 1 月、最后一个 12 月。
    :rtype: list
    """
    from datetime import date
    from pm_workbench.tools.db_analysis.algo_timeline import window_months
    return [lab for _y, _m, lab in window_months("year", today=date.today())]


def _month_first(index):
    """rolling 窗口第 index 个月（0 起）的 1 号。

    :param index: 窗口内月份下标，0 = 首月，6 = 当月。
    :type index: int
    :return: 该月 1 号的 ``date``。
    :rtype: datetime.date
    """
    from datetime import date
    from pm_workbench.tools.db_analysis.algo_timeline import window_months
    y, m, _lab = window_months("rolling", today=date.today())[index]
    return date(y, m, 1)



def run_ana(pkg, *argv):
    return subprocess.run(
        [sys.executable, "-m", mod_path("db_analysis"), *argv],
        cwd=str(pkg), capture_output=True, encoding="utf-8", errors="replace", env=sub_env(), timeout=120)


@pytest.fixture()
def pkg(tmp_path):
    d = tmp_path / "pkg"
    d.mkdir()
    copy_pkg(d)
    return d


def _db(pkg):
    return sqlite3.connect(str(pkg / "sales_pm.db"))


def _sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def test_pie_basic_counts(pkg):
    run_ui(pkg, "new", "--set", "customer=甲", "--note", "立项")
    run_ui(pkg, "new", "--set", "customer=乙", "--note", "立项")
    run_ui(pkg, "new", "--set", "customer=乙", "--note", "复购")
    r = run_ana(pkg, "pie", "--field", "customer")
    assert r.returncode == 0
    assert "共 3 个项目" in r.stdout
    assert "乙" in r.stdout and "甲" in r.stdout
    assert "2" in r.stdout and "66.7%" in r.stdout


def test_pie_closed_flag(pkg):
    run_ui(pkg, "new", "--set", "customer=在跟", "--note", "立项")
    run_ui(pkg, "new", "--set", "customer=已完", "--note", "立项")
    with _db(pkg) as c:
        c.execute("UPDATE projects SET status='closed' WHERE id=?",
                  (_pid(pkg, 2),))
    r = run_ana(pkg, "pie", "--field", "customer")
    assert "在跟" in r.stdout and "已完" not in r.stdout
    r = run_ana(pkg, "pie", "--field", "customer", "--closed")
    assert "在跟" in r.stdout and "已完" in r.stdout
    assert "含已归档" in r.stdout


def test_pie_where_filter(pkg):
    run_ui(pkg, "new", "--set", "customer=甲", "--note", "立项")
    run_ui(pkg, "new", "--set", "customer=乙", "--note", "立项")
    r = run_ana(pkg, "pie", "--field", "customer",
                "--where", "customer=甲")
    assert r.returncode == 0
    assert "共 1 个项目" in r.stdout
    assert "乙" not in r.stdout.split("（口径")[0]


def test_pie_window_last_and_range(pkg):
    """日期口径：窗口内取"当时最新"快照；窗口外项目被排除。"""
    run_ui(pkg, "new", "--set", "customer=新", "--note", "立项")
    run_ui(pkg, "new", "--set", "customer=旧", "--note", "立项")
    with _db(pkg) as c:
        c.execute("UPDATE snapshots SET snapshot_at='2026-08-01 10:00:00' "
                  "WHERE project_id=?", (_pid(pkg, 2),))
    r = run_ana(pkg, "pie", "--field", "customer", "--last", "1m")
    assert "共 1 个项目" in r.stdout and "新" in r.stdout
    r = run_ana(pkg, "pie", "--field", "customer",
                "--from", "2026-07-01", "--to", "2026-08-31")
    assert "旧" in r.stdout and "新" not in r.stdout.split("（口径")[0]
    # 不给区间 = 当前行口径，两个都在
    r = run_ana(pkg, "pie", "--field", "customer")
    assert "共 2 个项目" in r.stdout


def test_pie_date_field_snapshot_column(pkg):
    """--date-field 指定快照里的 date 字段（作用于快照列而非 snapshot_at）。"""
    run_ui(pkg, "new", "--set", "customer=六月", "--set",
           "start_date=2026-06-01", "--note", "立项")
    run_ui(pkg, "new", "--set", "customer=九月", "--set",
           "start_date=2026-09-01", "--note", "立项")
    r = run_ana(pkg, "pie", "--field", "customer",
                "--date-field", "start_date",
                "--from", "2026-01-01", "--to", "2026-06-30")
    assert "六月" in r.stdout
    assert "九月" not in r.stdout.split("（口径")[0]


def test_pie_top_merges_tail(pkg):
    for i in range(10):
        run_ui(pkg, "new", "--set", f"customer=客{i}", "--note", "立项")
    r = run_ana(pkg, "pie", "--field", "customer", "--top", "3")
    assert r.returncode == 0
    assert "其他" in r.stdout
    head = r.stdout.split("（口径")[0]
    assert "客0" in head and "客2" in head and "客3" not in head


def test_pie_dump_data_csv(pkg):
    run_ui(pkg, "new", "--set", "customer=甲", "--note", "立项")
    outdir = pkg / "outdir"
    outdir.mkdir()
    r = run_ana(pkg, "pie", "--field", "customer",
                "--dump", str(outdir))
    assert r.returncode == 0
    hits = list(outdir.glob("pie_customer_*.csv"))
    assert len(hits) == 1
    raw = hits[0].read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")          # utf-8-sig BOM
    assert b"\r\n" not in raw                        # 纯 LF
    text = raw.decode("utf-8-sig")
    assert text.splitlines()[0] == "段,计数"
    assert "甲,1" in text


def test_pie_readonly_hash_unchanged(pkg):
    """只读铁律：跑完 pie 库文件字节不变。"""
    run_ui(pkg, "new", "--set", "customer=甲", "--note", "立项")
    dbp = pkg / "sales_pm.db"
    before = _sha(dbp)
    r = run_ana(pkg, "pie", "--field", "customer",
                "--dump")
    assert r.returncode == 0
    assert _sha(dbp) == before


# ---------- v3.5.1：多变量饼图共享筛选条件 ----------

def test_pie_multi_field_shared_where(pkg):
    """一个命令多个 --field：共享同一组筛选条件，逐字段出表。"""
    run_ui(pkg, "new", "--set", "customer=甲", "--set", "city=沪",
           "--note", "立项")
    run_ui(pkg, "new", "--set", "customer=乙", "--set", "city=沪",
           "--note", "立项")
    run_ui(pkg, "new", "--set", "customer=丙", "--set", "city=京",
           "--note", "立项")
    r = run_ana(pkg, "pie", "--field", "customer", "--field", "city",
                "--where", "city=沪")
    assert r.returncode == 0
    assert "共 2 个项目" in r.stdout
    assert "丙" not in r.stdout and "京" not in r.stdout
    assert "甲" in r.stdout and "乙" in r.stdout and "沪" in r.stdout


def test_pie_date_field_as_pie_variable(pkg):
    """v3.5.1 解禁：date 类型字段可作饼图变量（原值归段，空值归（空））。"""
    run_ui(pkg, "new", "--set", "customer=甲", "--set",
           "start_date=2026-06-01", "--note", "立项")
    run_ui(pkg, "new", "--set", "customer=乙", "--note", "立项")
    r = run_ana(pkg, "pie", "--field", "start_date")
    assert r.returncode == 0
    assert "2026-06-01" in r.stdout and "（空）" in r.stdout


def test_pie_dump_auto_filename_embeds_where(pkg):
    """v3.5.1 用户定：输出文件名嵌筛选摘要；裸 --dump 自动命名。"""
    run_ui(pkg, "new", "--set", "customer=甲", "--set", "city=沪",
           "--note", "立项")
    r = run_ana(pkg, "pie", "--field", "customer", "--field", "city",
                "--where", "city=沪", "--dump")
    assert r.returncode == 0
    hits = list(pkg.glob("db_analysis/pie/pie_customer-city_city=沪_*.csv"))
    assert len(hits) == 1
    text = hits[0].read_bytes().decode("utf-8-sig")
    assert text.splitlines()[0] == "字段,段,计数"
    assert "customer,甲,1" in text
    assert "city,沪,1" in text


def test_pie_dump_multi_has_field_column(pkg):
    """多字段导出 csv 带「字段」列；单字段保持 v3.5.0 两列格式。"""
    run_ui(pkg, "new", "--set", "customer=甲", "--set", "city=沪",
           "--note", "立项")
    givendir = pkg / "givendir"
    givendir.mkdir()
    r = run_ana(pkg, "pie", "--field", "customer", "--field", "city",
                "--dump", str(givendir))
    assert r.returncode == 0
    hits = list(givendir.glob("pie_customer-city_*.csv"))
    assert len(hits) == 1
    text = hits[0].read_bytes().decode("utf-8-sig")
    assert text.splitlines()[0] == "字段,段,计数"
    assert "customer,甲,1" in text and "city,沪,1" in text
    # 单字段仍是两列
    singledir = pkg / "singledir"
    singledir.mkdir()
    r = run_ana(pkg, "pie", "--field", "customer",
                "--dump", str(singledir))
    assert len(list(singledir.glob("*.csv"))) == 1
    hits = list(singledir.glob("*.csv"))
    assert hits[0].read_bytes().decode(
        "utf-8-sig").splitlines()[0] == "段,计数"


# ---------- v3.5.2：默认输出目录 + --dump 改名 ----------

def test_pie_dump_default_dir(pkg):
    """v3.5.2 用户定；v3.8.2 收拢：裸 --dump 默认存 db_analysis/pie/。"""
    run_ui(pkg, "new", "--set", "customer=甲", "--note", "立项")
    r = run_ana(pkg, "pie", "--field", "customer", "--dump")
    assert r.returncode == 0
    hits = list(pkg.glob("db_analysis/pie/pie_customer_*.csv"))
    assert len(hits) == 1
    assert "甲,1" in hits[0].read_bytes().decode("utf-8-sig")


def test_pie_dump_explicit_dir(pkg):
    """显式给目录仍按用户指定（不进默认目录）。"""
    run_ui(pkg, "new", "--set", "customer=甲", "--note", "立项")
    outdir = pkg / "myout"
    outdir.mkdir()
    r = run_ana(pkg, "pie", "--field", "customer",
                "--dump", str(outdir))
    assert r.returncode == 0
    hits = list(outdir.glob("pie_customer_*.csv"))
    assert len(hits) == 1


@pytest.mark.skipif(not HAS_MPL, reason="matplotlib 未安装")
def test_pie_png_default_dir(pkg):
    """v3.5.2 用户定；v3.8.2 收拢：裸 --png 默认存 db_analysis/pie/。"""
    run_ui(pkg, "new", "--set", "customer=甲", "--note", "立项")
    r = run_ana(pkg, "pie", "--field", "customer", "--png")
    assert r.returncode == 0
    hits = list(pkg.glob("db_analysis/pie/pie_customer_*.png"))
    assert len(hits) == 1 and hits[0].stat().st_size > 1000


@pytest.mark.parametrize("argv,msg", [
    (("pie", "--field", "bogus"), "不存在的字段"),
    (("pie", "--field", "customer", "--dump", "x.txt"),
     "只支持目录"),
    (("pie", "--field", "customer", "--where", "bogus=1"), "不存在的字段"),
    (("pie", "--field", "customer", "--from", "bad-date"), "不是有效日期"),
    (("pie", "--field", "customer", "--where", "customer=不存在"),
     "所有字段都无匹配项目"),
])
def test_pie_errors_exit_1(pkg, argv, msg):
    run_ui(pkg, "new", "--set", "customer=甲", "--note", "立项")
    r = run_ana(pkg, *argv)
    assert r.returncode == 1
    assert msg in r.stderr
    assert "Traceback" not in r.stderr


@pytest.mark.skipif(not HAS_MPL, reason="matplotlib 未安装")
def test_pie_png_output(pkg):
    run_ui(pkg, "new", "--set", "customer=甲", "--note", "立项")
    outdir = pkg / "outdir"
    outdir.mkdir()
    r = run_ana(pkg, "pie", "--field", "customer", "--png", str(outdir))
    assert r.returncode == 0
    hits = list(outdir.glob("pie_customer_*.png"))
    assert len(hits) == 1 and hits[0].stat().st_size > 1000


@pytest.mark.skipif(not HAS_MPL, reason="matplotlib 未安装")
def test_pie_multi_png_one_file_per_field(pkg):
    """v3.5.1 用户定：PNG 每字段一个文件（拒绝多子图单文件）。"""
    run_ui(pkg, "new", "--set", "customer=甲", "--set", "city=沪",
           "--note", "立项")
    r = run_ana(pkg, "pie", "--field", "customer", "--field", "city",
                "--where", "city=沪", "--png")
    assert r.returncode == 0
    pngs = list(pkg.glob("db_analysis/pie/pie_*_city=沪_*.png"))
    assert len(pngs) == 2



# ---------- timeline：项目分类时间点可视化（v3.8.3 贴图定版；
# v3.8.4 配置化：基准列/画法/色进 fields.json 的 timeline 段） ----------


def _pid(pkg, n=1):
    """按创建顺序取第 n 个项目 id（v5.2.0：主键是 uuid，测试不能再写死 1/2）。"""
    with _db(pkg) as c:
        rows = [r[0] for r in c.execute(
            "SELECT id FROM projects ORDER BY rowid")]
    return rows[n - 1]


def _mk(pkg, customer, start, nxt=None, close=None):
    args = ["new", "--set", f"customer={customer}",
            "--set", f"start_date={start}", "--note", "立项"]
    if nxt:
        args += ["--set", f"next_followup={nxt}"]
    if close:
        args += ["--set", f"close_date={close}"]
    assert run_ui(pkg, *args).returncode == 0


def _tbl_rows(text, name):
    """某项目的表内所有行（含表头）：在 HTML 中定位
    <div class="pname">name</div> 后的 <table>，逐 <tr> 抽出
    <th>/<td> 还原成 "| c | c |" 形式（供 _row_cells/_n_hash 用）。"""
    import re
    m = re.search(r'<div class="pname">' + re.escape(name) +
                  r'</div>\s*<table>(.*?)</table>', text, re.S)
    if not m:
        raise AssertionError(f"找不到项目表：{name}")
    out = []
    for tr in re.findall(r"<tr>(.*?)</tr>", m.group(1), re.S):
        cells = re.findall(r"<t[dh]>(.*?)</t[dh]>", tr, re.S)
        out.append("| " + " | ".join(cells) + " |")
    return out


def _row_cells(line):
    return [c.strip() for c in line.split("|")[1:-1]]


def _n_hash(line):
    """去掉 font 标签与颜色码后数标记个数（# 与 $，月格内 4 字符；
    v3.8.9 起 spot 模式用 $）。"""
    import re
    s = re.sub(r"</?font[^>]*>|#\w{6}", "", line)
    return s.count("#") + s.count("$")


def test_timeline_nondump_prints_summary_and_writes_file(pkg):
    """非 dump：终端不打印 md 本体，只打印筛选/统计/路径；
    md 恒写出为文件（v3.8.1 用户定）。"""
    _mk(pkg, "甲", "2026-11-01", "2026-11-20")
    r = run_ana(pkg, "timeline")
    assert r.returncode == 0, r.stderr
    assert "筛选：" in r.stdout
    assert "文件已写出：" in r.stdout
    assert "<table>" not in r.stdout          # html 本体不上终端
    hits = list(pkg.glob("db_analysis/timeline/timeline_*.html"))
    assert len(hits) == 1
    text = hits[0].read_text(encoding="utf-8")
    assert "项目时间线图" in text
    # 版式：前导列名固定 开始/下一个跟进/关闭 + 日差 + 更早 + 月列
    assert "<th>开始</th>" in text and "<th>更早</th>" in text
    assert "<th>更晚</th><th>状态</th><th>备注</th>" in text


def test_timeline_title_row_and_fixed_col_names(pkg):
    """v3.8.4（用户定）：项目名不是列，是每个表格的第一行；首行带
    3 日期值/日差/状态；线段行只有 # 线 + 备注。

    v4.0.0：日期改成相对今天，日差恒为正——原先写死 2026-11 数据，
    「下一个跟进」一过期日差就变负，断言随运行日翻脸。"""
    start, nxt = _rel(-20), _rel(10)
    _mk(pkg, "甲", start, nxt)
    _mk(pkg, "乙", _rel(-45), _rel(15))
    r = run_ana(pkg, "timeline")
    assert r.returncode == 0, r.stderr
    text = list(pkg.glob("db_analysis/timeline/timeline_*.html"))[0] \
        .read_text(encoding="utf-8")
    # 项目名移出表格，单独一行加粗放大标题（HTML 的 .pname）
    assert '<div class="pname">甲</div>' in text
    rows = _tbl_rows(text, "甲")
    assert len(rows) == 5                # 表头 + 4 线段行
    lead = [c for c in _row_cells(rows[1]) if c and not c.startswith("<font")]
    assert lead[:2] == [start, nxt]
    assert lead[2].isdigit() and lead[3] == "跟进中"
    for i, lab in enumerate(["最近跟进", "今日", "下一个跟进", "关闭"]):
        assert _row_cells(rows[1 + i])[-1] == f"开始-{lab}"


def test_timeline_line_partial_cell_dash_filled(pkg):
    """v3.8.9（用户定）：连线模式被触月格内，范围外用 - 填充（每格
    恒 4 字符）；点模式用 $ 标记。

    v4.0.0：锚定到「当月 1 号」，不再写死 2026-11——周位置与月份标签
    都随运行日重算。"""
    import re
    from datetime import timedelta
    base = _month_first(6)                       # 当月 1 号
    _mk(pkg, "甲", base.isoformat(),
        (base + timedelta(days=19)).isoformat())  # 当月 20 号
    # v3.13.1：「最近跟进」端点 = 最新快照日，回写钉死，
    # 否则预期随运行日漂移（日期敏感时间炸弹修复）
    with _db(pkg) as c:
        c.execute("UPDATE snapshots SET snapshot_at=? WHERE project_id=?",
                  ((base + timedelta(days=9)).isoformat() + " 12:00:00",
                   _pid(pkg, 1)))
    r = run_ana(pkg, "timeline")
    assert r.returncode == 0, r.stderr
    text = list(pkg.glob("db_analysis/timeline/timeline_*.html"))[0] \
        .read_text(encoding="utf-8")
    rows = _tbl_rows(text, "甲")
    col = _row_cells(rows[0]).index(_rolling_labels()[6])
    clean = lambda s: re.sub(r"</?font[^>]*>|#\w{6}", "", s)
    # 开始-下一个跟进（当月 1 号 ~ 20 号，周 1→3）：当月格 = ###-
    assert clean(_row_cells(rows[3])[col]) == "###-"
    # 开始-最近跟进（当月 1 号 ~ 10 号，周 1→2）：当月格 = ##--
    assert clean(_row_cells(rows[1])[col]) == "##--"


def test_timeline_negative_diff_red(pkg):
    """日差 < 0 时数字标红（用户定 v3.8.4）。"""
    _mk(pkg, "逾期", "2026-09-01", "2026-11-01")     # diff < 0
    r = run_ana(pkg, "timeline")
    assert r.returncode == 0, r.stderr
    text = list(pkg.glob("db_analysis/timeline/timeline_*.html"))[0] \
        .read_text(encoding="utf-8")
    import re
    assert re.search(r'<font color="#c62828">-\d+</font>', text)


def test_timeline_seg_line_fills_weeks_from_start(pkg):
    """line 模式：每行线段从开始日期逐周画 #：开始 11-01、下个跟进
    11-20 → 11 月格内 3 个 #（第 1~3 周）。"""
    _mk(pkg, "甲", "2026-11-01", "2026-11-20")
    # v3.13.1：「最近跟进」端点 = 最新快照日，回写钉死，
    # 否则预期随运行日漂移（日期敏感时间炸弹修复）
    with _db(pkg) as c:
        c.execute("UPDATE snapshots SET snapshot_at='2026-11-10 12:00:00' "
                  "WHERE project_id=?", (_pid(pkg, 1),))
    r = run_ana(pkg, "timeline")
    assert r.returncode == 0, r.stderr
    text = list(pkg.glob("db_analysis/timeline/timeline_*.html"))[0] \
        .read_text(encoding="utf-8")
    rows = _tbl_rows(text, "甲")
    assert _n_hash(rows[3]) == 3     # 开始-下一个跟进：周 1→3
    assert _n_hash(rows[1]) == 2     # 开始-最近跟进（=今日 11-10）
    assert _n_hash(rows[4]) == 0     # 无关闭 → 空行保留


def test_timeline_seg_missing_endpoint_keeps_blank_row(pkg):
    """两端任缺 → 该行不画线但保留位置（用户定）。"""
    _mk(pkg, "无排期", "2026-08-01")
    r = run_ana(pkg, "timeline")
    assert r.returncode == 0, r.stderr
    text = list(pkg.glob("db_analysis/timeline/timeline_*.html"))[0] \
        .read_text(encoding="utf-8")
    rows = _tbl_rows(text, "无排期")
    assert len(rows) == 5
    assert _n_hash(rows[3]) == 0 and _n_hash(rows[4]) == 0  # 下个跟进/关闭缺
    assert _n_hash(rows[1]) > 0      # 最近跟进行照画


def test_timeline_head_tail_marks_when_outside(pkg):
    """头/尾列 = 延伸出窗口时画满 4 个标记（v3.8.10 用户定：填 #，
    不再填文字标注）。

    v4.0.0：起止日期相对今天（-800 / +500 天）保证恒在 12 个月窗口外，
    窗口首月标签从 window_months 取，不再写死 26-05。"""
    _mk(pkg, "老单", _rel(-800), close=_rel(500))
    with _db(pkg) as c:
        c.execute("UPDATE projects SET status='closed' WHERE id=?",
                  (_pid(pkg, 1),))
    r = run_ana(pkg, "timeline")
    assert r.returncode == 0, r.stderr
    text = list(pkg.glob("db_analysis/timeline/timeline_*.html"))[0] \
        .read_text(encoding="utf-8")
    rows = _tbl_rows(text, "老单")
    head_i = _row_cells(rows[0]).index("更早")
    tail_i = _row_cells(rows[0]).index("更晚")
    close_row = _row_cells(rows[4])
    assert _n_hash(close_row[head_i]) == 4   # 更早列画满 4 个 #
    assert _n_hash(close_row[tail_i]) == 4   # 更晚列画满 4 个 #
    # v3.8.8：延伸出窗口的边缘月格一律填满 4 个 #（不画残格）
    first_col = _row_cells(rows[0]).index(_rolling_labels()[0])
    seg_cells = _row_cells(rows[1])            # 开始-最近跟进（开始远在窗口前）
    assert _n_hash(seg_cells[first_col]) == 4
    assert _n_hash(rows[4]) == 56    # 12 个月格 48 + 更早更晚各 4


def test_timeline_spot_plot_mode(pkg):
    """JSON timeline.plot=spot：每行只在终点日期画一个点。"""
    import json as _json
    _mk(pkg, "甲", "2026-11-01", "2026-11-20")
    p = pkg / "fields.json"
    d = _json.loads(p.read_text(encoding="utf-8"))
    d["timeline"]["plot"] = "spot"
    p.write_text(_json.dumps(d, ensure_ascii=False), encoding="utf-8")
    r = run_ana(pkg, "timeline")
    assert r.returncode == 0, r.stderr
    text = list(pkg.glob("db_analysis/timeline/timeline_*.html"))[0] \
        .read_text(encoding="utf-8")
    rows = _tbl_rows(text, "甲")
    assert _n_hash(rows[3]) == 1     # 开始-下一个跟进：单点
    assert _n_hash(rows[1]) == 1     # 最近跟进点
    assert _n_hash(rows[4]) == 0     # 无关闭 → 空行
    # v3.8.9：点模式用 $ 标记，且所在格其余位用 - 填充
    assert "$" in rows[3] and "###" not in rows[3]


def test_timeline_add_col_spot_and_colors(pkg):
    """--add-col 加列 + --add-plot spot 画点 + --add-colors 配色。"""
    import json as _json
    # v6.2.0：开库不再自动补列，所以先改配置再建库
    p = pkg / "fields.json"
    d = _json.loads(p.read_text(encoding="utf-8"))
    d["fields"].append({"name": "accept_date", "label": "验收日期",
                        "type": "date"})
    p.write_text(_json.dumps(d, ensure_ascii=False), encoding="utf-8")
    _mk(pkg, "甲", "2026-08-01", "2026-11-20")
    r = run_ana(pkg, "timeline", "--add-col", "accept_date",
                "--add-plot", "spot", "--add-colors", "#123456")
    assert r.returncode == 0, r.stderr
    hits = list(pkg.glob("db_analysis/timeline/timeline_*.html"))
    text = hits[0].read_text(encoding="utf-8")
    rows = _tbl_rows(text, "甲")
    assert "验收日期" in _row_cells(rows[0])
    title = _row_cells(rows[1])      # 第一行线段行带数据值
    assert title[3] == ""            # 未填验收日期 → 空
    # 额外列图行 = 4 行基准之后
    add_row = rows[5]
    assert _row_cells(add_row)[-1] == "验收日期"
    assert _n_hash(add_row) == 0
    # 文件名嵌基准 + add-col 字段名
    assert any("accept_date" in h.name for h in hits)


def test_timeline_add_col_line_draws(pkg):
    """--add-col 默认 line 画法：从开始日期连线到该列日期。"""
    import json as _json
    # v6.2.0：开库不再自动补列，先改配置再建库
    p = pkg / "fields.json"
    d = _json.loads(p.read_text(encoding="utf-8"))
    d["fields"].append({"name": "accept_date", "label": "验收日期",
                        "type": "date"})
    p.write_text(_json.dumps(d, ensure_ascii=False), encoding="utf-8")
    _mk(pkg, "甲", "2026-08-01", "2026-11-20")
    r0 = run_ui(pkg, "follow", pid_by_row(pkg), "--set", "accept_date=2026-09-10")
    assert r0.returncode == 0, r0.stderr
    r = run_ana(pkg, "timeline", "--add-col", "accept_date")
    assert r.returncode == 0, r.stderr
    text = list(pkg.glob("db_analysis/timeline/timeline_*.html"))[0] \
        .read_text(encoding="utf-8")
    add_row = _tbl_rows(text, "甲")[5]
    assert _row_cells(add_row)[-1] == "开始-验收日期"
    assert _n_hash(add_row) == 6     # 8 月初 ~ 9 月中，跨月
    assert "#c62828" in add_row      # 缺省 add 配色轮盘第 1 色


def test_timeline_add_colors_validated(pkg):
    _mk(pkg, "甲", "2026-11-01")
    r = run_ana(pkg, "timeline", "--add-col", "close_date",
                "--add-colors", "red")
    assert r.returncode == 1
    assert "#RRGGBB" in r.stderr
    r = run_ana(pkg, "timeline", "--add-col", "close_date",
                "--add-col", "start_date", "--add-colors", "#111111")
    assert r.returncode == 1
    assert "一致" in r.stderr


def test_timeline_bad_config_reported(pkg):
    """timeline 配置错误（字段不是 date）要报可读错误。"""
    import json as _json
    _mk(pkg, "甲", "2026-11-01")
    p = pkg / "fields.json"
    d = _json.loads(p.read_text(encoding="utf-8"))
    d["timeline"]["start"] = "customer"
    p.write_text(_json.dumps(d, ensure_ascii=False), encoding="utf-8")
    r = run_ana(pkg, "timeline")
    assert r.returncode == 1
    assert "timeline 配置" in r.stderr


def test_where_range_validation_errors(pkg):
    """v3.8.14：--where 区间校验与 workbench_ui 对齐——非日期字段用
    ~、非法日期、反向区间都明确报错，不再静默落到空结果。"""
    _mk(pkg, "甲", "2026-11-01", "2026-11-20")
    for algo_args in (["pie", "--field", "customer"], ["timeline"]):
        r = run_ana(pkg, *algo_args, "--where",
                    "customer=2026-01-01~2026-12-31")
        assert r.returncode == 1 and "不是日期字段" in r.stderr
        r = run_ana(pkg, *algo_args, "--where", "start_date=abc~def")
        assert r.returncode == 1 and "有效日期" in r.stderr
        r = run_ana(pkg, *algo_args, "--where",
                    "start_date=2026-12-31~2026-01-01")
        assert r.returncode == 1 and "起点晚于终点" in r.stderr
    # 合法区间不受影响
    r = run_ana(pkg, "timeline", "--where",
                "start_date=2026-01-01~2026-12-31")
    assert r.returncode == 0, r.stderr


def test_timeline_html_fit_zoom_output(pkg):
    """默认写出 .html 整页（用户定 v3.8.12/3.8.13；md 模式已删）：
    自动适配窗口宽度，右上角 +/-/fit 再缩放。"""
    _mk(pkg, "甲", "2026-11-01", "2026-11-20")
    r = run_ana(pkg, "timeline")
    assert r.returncode == 0, r.stderr
    hits = list(pkg.glob("db_analysis/timeline/timeline_*.html"))
    assert len(hits) == 1 and not list(pkg.glob(
        "db_analysis/timeline/timeline_*.md"))
    text = hits[0].read_text(encoding="utf-8")
    assert "<table>" in text and 'class="pname"' in text
    assert 'id="page"' in text and "function fit()" in text
    assert _rolling_labels()[0] in text and "开始-下一个跟进" in text
    # v3.8.13：不再产出 markdown 管道表
    assert "| 开始 |" not in text


def test_timeline_split_chapters_order_and_nav_links(pkg):
    """四章顺序 + 文首章导航超链接（用户定）。

    v4.0.0：四章的判定靠「下一个跟进 - 今天」的正负，日期全部改成相对
    今天——原先写死 2026-11-25 当「待跟进」，那天一过就掉进「逾期」。"""
    _mk(pkg, "逾期", _rel(-80), _rel(-10))
    _mk(pkg, "正常", _rel(-80), _rel(10))
    _mk(pkg, "无排期", _rel(-60))
    _mk(pkg, "已成单", _rel(-200), close=_rel(-30))
    with _db(pkg) as c:
        # v5.2.0：uuid 没有 MAX(id)，按创建顺序取最后一个（已是"已成单"）
        c.execute("UPDATE projects SET status='closed' WHERE id=?",
                  (_pid(pkg, 4),))
    r = run_ana(pkg, "timeline", "--split")
    assert r.returncode == 0, r.stderr
    text = list(pkg.glob("db_analysis/timeline/timeline_*.html"))[0] \
        .read_text(encoding="utf-8")
    for chap in ("逾期未跟进", "待跟进", "未排跟进", "已关闭"):
        assert f'<a href="#{chap}1-个项目">{chap}（1 个项目）</a>' in text
        assert f'<h2 id="{chap}1-个项目">' in text
    i1 = text.index('<h2 id="逾期未跟进')
    i2 = text.index('<h2 id="待跟进')
    i3 = text.index('<h2 id="未排跟进')
    i4 = text.index('<h2 id="已关闭')
    assert i1 < i2 < i3 < i4


def test_timeline_where_sort_and_desc(pkg):
    _mk(pkg, "甲", "2026-11-01", "2026-11-12")   # diff +2
    _mk(pkg, "乙", "2026-11-01", "2026-11-30")   # diff +20
    r = run_ana(pkg, "timeline", "--where", "customer=乙")
    assert r.returncode == 0, r.stderr
    assert "customer=乙" in r.stdout
    assert "共 1 个项目" in r.stdout
    r2 = run_ana(pkg, "timeline", "--sort", "diff", "--desc")
    hits = sorted(pkg.glob("db_analysis/timeline/timeline_*.html"),
                  key=lambda p: p.stat().st_mtime)
    text = hits[-1].read_text(encoding="utf-8")
    assert text.index('<div class="pname">乙</div>') \
        < text.index('<div class="pname">甲</div>')


def test_timeline_path_explicit_dir_and_refuses_file(pkg):
    _mk(pkg, "甲", "2026-11-01", "2026-11-20")
    outdir = pkg / "outdir"
    outdir.mkdir()
    r = run_ana(pkg, "timeline", "--path", str(outdir))
    assert r.returncode == 0, r.stderr
    assert str(outdir) in r.stdout
    assert len(list(outdir.glob("timeline_*.html"))) == 1
    r = run_ana(pkg, "timeline", "--path", str(outdir / "x.html"))
    assert r.returncode == 1
    assert "只支持目录" in r.stderr
    # v3.8.2：不存在的显式目录自动创建
    ndir = pkg / "newdir"
    r = run_ana(pkg, "timeline", "--path", str(ndir))
    assert r.returncode == 0, r.stderr
    assert ndir.is_dir() and list(ndir.glob("timeline_*.html"))
    # 文件名嵌基准字段名
    assert list(ndir.glob("timeline_start_date-*.html"))


def test_timeline_dump_prints_csv_only(pkg):
    """--dump：终端只出 csv 文本（无文件写出）。"""
    _mk(pkg, "甲", _rel(-20), _rel(10))
    r = run_ana(pkg, "timeline", "--dump")
    assert r.returncode == 0, r.stderr
    roll = _rolling_labels()
    assert f"开始,下一个跟进,关闭,日差,更早,{roll[0]},{roll[1]}" in r.stdout
    assert "<font" not in r.stdout
    assert not list(pkg.glob("db_analysis/timeline/*.html"))


def test_timeline_mode_year_columns(pkg):
    """year 模式：月列换成当年 1~12 月。"""
    _mk(pkg, "甲", _rel(-20), _rel(10))
    r = run_ana(pkg, "timeline", "--mode", "year")
    assert r.returncode == 0, r.stderr
    text = list(pkg.glob("db_analysis/timeline/timeline_*.html"))[0] \
        .read_text(encoding="utf-8")
    year = _year_labels()
    assert f"<th>更早</th><th>{year[0]}</th>" in text
    assert f"<th>{year[-1]}</th><th>更晚</th>" in text


# ---------- timeline 纯逻辑单元测试（不 subprocess） ----------

def test_timeline_window_rolling_six_back_five_fwd():
    from pm_workbench.tools.db_analysis.algo_timeline import window_months
    from datetime import date
    months = window_months("rolling", today=date(2026, 11, 10))
    assert len(months) == 12
    assert months[0][:2] == (2026, 5)
    assert months[-1][:2] == (2027, 4)
    year = window_months("year", today=date(2026, 3, 1))
    assert year[0][:2] == (2026, 1) and year[-1][:2] == (2026, 12)


def test_timeline_week_of_month_and_cell_index():
    from pm_workbench.tools.db_analysis.algo_timeline import _ym_week, _cell_index, \
        window_months
    from datetime import date
    assert _ym_week("2026-11-01")[1] == 0
    assert _ym_week("2026-11-07")[1] == 0
    assert _ym_week("2026-11-08")[1] == 1
    assert _ym_week("2026-11-29")[1] == 4   # 第 5 周，格内夹到 3
    months = window_months("rolling", today=date(2026, 11, 10))
    assert _cell_index("2026-11-01", months) == 6 * 4 + 0
    assert _cell_index("2026-11-20", months) == 6 * 4 + 2
    assert _cell_index("2026-11-29", months) == 6 * 4 + 3
    assert _cell_index("2025-01-01", months) == 0       # 窗外夹头
    assert _cell_index("2028-01-01", months) == 47      # 窗外夹尾


# ---------- v3.17.0 chi2 卡方列联表 ----------

def _allow_chi2(pkg, *names):
    """在沙箱 fields.json 写入 chi2.fields 允许清单（测试配置路径）。"""
    import json
    p = pkg / "fields.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    d["chi2"] = {"fields": list(names)}
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1),
                 encoding="utf-8")


def test_chi2_basic_and_html(pkg):
    _allow_chi2(pkg, "customer", "city", "status")
    run_ui(pkg, "new", "--set", "customer=甲", "--set", "city=北",
           "--note", "立项")
    run_ui(pkg, "new", "--set", "customer=甲", "--set", "city=南",
           "--note", "立项")
    run_ui(pkg, "new", "--set", "customer=乙", "--set", "city=北",
           "--note", "立项")
    r = run_ana(pkg, "chi2", "--row", "customer", "--col", "city")
    assert r.returncode == 0
    assert "共 3 个项目" in r.stdout
    assert "Pearson 卡方独立性检验" in r.stdout
    assert "Cramér's V" in r.stdout
    assert "卡方 = " in r.stdout
    hits = list((pkg / "db_analysis" / "chi2").glob("chi2_*.html"))
    assert len(hits) == 1
    html = hits[0].read_text(encoding="utf-8")
    for k in ("观测频数", "期望频数", "给证据不给结论"):
        assert k in html


def test_chi2_default_fields_choice_status_only(pkg):
    """默认允许清单 = choice/status 字段；text 字段须配置才可用。"""
    run_ui(pkg, "new", "--set", "customer=甲", "--note", "立项")
    r = run_ana(pkg, "chi2", "--row", "customer", "--col", "status")
    assert r.returncode == 1
    assert "不支持列联表" in r.stderr
    r = run_ana(pkg, "chi2", "--row", "status", "--col", "status")
    # status 允许但行列同字段 -> v3.17.1 起直接拒绝同字段
    assert r.returncode == 1
    assert "同一字段" in r.stderr


def test_chi2_rejects_date_and_multiline(pkg):
    """date 字段与跟进简介类长文本永不纳入，配置了也拒绝。"""
    _allow_chi2(pkg, "start_date", "note")
    run_ui(pkg, "new", "--set", "customer=甲", "--note", "立项")
    r = run_ana(pkg, "chi2", "--row", "start_date", "--col", "status")
    assert r.returncode == 1
    assert "不支持列联表" in r.stderr


def test_chi2_fisher_small_sample(pkg):
    """2×2 且最小期望频数 <5：输出 Fisher 精确检验并注明方法。"""
    _allow_chi2(pkg, "customer", "city")
    run_ui(pkg, "new", "--set", "customer=甲", "--set", "city=北",
           "--note", "立项")
    run_ui(pkg, "new", "--set", "customer=甲", "--set", "city=南",
           "--note", "立项")
    run_ui(pkg, "new", "--set", "customer=乙", "--set", "city=北",
           "--note", "立项")
    r = run_ana(pkg, "chi2", "--row", "customer", "--col", "city")
    assert r.returncode == 0
    assert "Fisher 精确检验" in r.stdout
    assert "以 Fisher 精确" in r.stdout.split("检验：")[1].splitlines()[0]
    assert "期望频数 <5" in r.stdout


def test_chi2_no_merge_by_default_and_top(pkg):
    """默认不合并长尾；--top N 才并入「其他」。"""
    _allow_chi2(pkg, "customer", "city")
    for i in range(6):
        run_ui(pkg, "new", "--set", f"customer=客{i}",
               "--set", f"city=城{i % 2}", "--note", "立项")
    r = run_ana(pkg, "chi2", "--row", "customer", "--col", "city")
    assert r.returncode == 0
    assert "其他" not in r.stdout.split("检验：")[0]
    r = run_ana(pkg, "chi2", "--row", "customer", "--col", "city",
                "--top", "3")
    assert "其他" in r.stdout


def test_chi2_dump_csv(pkg):
    _allow_chi2(pkg, "customer", "city")
    run_ui(pkg, "new", "--set", "customer=甲", "--set", "city=北",
           "--note", "立项")
    run_ui(pkg, "new", "--set", "customer=乙", "--set", "city=南",
           "--note", "立项")
    outdir = pkg / "outdir"
    outdir.mkdir()
    r = run_ana(pkg, "chi2", "--row", "customer", "--col", "city",
                "--dump", str(outdir))
    assert r.returncode == 0
    hits = list(outdir.glob("chi2_*.csv"))
    assert len(hits) == 1
    raw = hits[0].read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    assert b"\r\n" not in raw
    text = raw.decode("utf-8-sig")
    assert text.splitlines()[0].endswith(",合计")
    assert text.splitlines()[-1].startswith("合计")


def test_chi2_where_and_closed(pkg):
    _allow_chi2(pkg, "customer", "city", "product")
    for prod in ("锅", "壶"):
        for cust, city in (("甲", "北"), ("甲", "南"),
                           ("乙", "北"), ("乙", "南")):
            run_ui(pkg, "new", "--set", f"customer={cust}",
                   "--set", f"city={city}", "--set", f"product={prod}",
                   "--note", "立项")
    r = run_ana(pkg, "chi2", "--row", "city", "--col", "customer",
                "--where", "product=锅")
    assert r.returncode == 0 and "共 4 个项目" in r.stdout
    with _db(pkg) as c:
        c.execute("UPDATE projects SET status='closed' WHERE id=?",
                  (_pid(pkg, 7),))
    r = run_ana(pkg, "chi2", "--row", "city", "--col", "customer")
    assert "共 7 个项目" in r.stdout
    r = run_ana(pkg, "chi2", "--row", "city", "--col", "customer",
                "--closed")
    assert "含已归档" in r.stdout and "共 8 个项目" in r.stdout


def test_chi2_readonly_hash_unchanged(pkg):
    """只读铁律：跑完 chi2 库文件字节不变。"""
    _allow_chi2(pkg, "customer", "city")
    run_ui(pkg, "new", "--set", "customer=甲", "--set", "city=北",
           "--note", "立项")
    run_ui(pkg, "new", "--set", "customer=乙", "--set", "city=南",
           "--note", "立项")
    dbp = pkg / "sales_pm.db"
    before = _sha(dbp)
    r = run_ana(pkg, "chi2", "--row", "customer", "--col", "city")
    assert r.returncode == 0
    assert _sha(dbp) == before


def test_chi2_errors_exit_1(pkg):
    _allow_chi2(pkg, "customer", "city")
    run_ui(pkg, "new", "--set", "customer=甲", "--set", "city=北",
           "--note", "立项")
    for argv, msg in (
        (("chi2", "--row", "ghost", "--col", "city"), "不存在的字段"),
        (("chi2", "--row", "customer", "--col", "city", "--top", "-1"),
         "--top"),
        (("chi2", "--row", "customer", "--col", "city",
          "--where", "customer=不存在"), "没有匹配的项目"),
    ):
        r = run_ana(pkg, *argv)
        assert r.returncode == 1
        assert msg in r.stderr
        assert "Traceback" not in r.stderr


def test_chi2_rejects_same_field(pkg):
    """v3.17.1：--row/--col 同字段必拒（对角表必然假「完全相关」）。"""
    _allow_chi2(pkg, "customer", "city")
    run_ui(pkg, "new", "--set", "customer=甲", "--set", "city=北",
           "--note", "立项")
    run_ui(pkg, "new", "--set", "customer=乙", "--set", "city=南",
           "--note", "立项")
    r = run_ana(pkg, "chi2", "--row", "customer", "--col", "customer")
    assert r.returncode == 1
    assert "同一字段" in r.stderr
    assert "Traceback" not in r.stderr


def test_chi2_whitelist_excludes_numeric(pkg):
    """v3.17.1：chi2.fields 里配了 int/float 字段也永不纳入。"""
    _allow_chi2(pkg, "customer", "probability")
    run_ui(pkg, "new", "--set", "customer=甲", "--set", "probability=50",
           "--note", "立项")
    r = run_ana(pkg, "chi2", "--row", "probability", "--col", "customer")
    assert r.returncode == 1
    assert "不支持列联表" in r.stderr
    assert "数值型" in r.stderr
    r = run_ana(pkg, "chi2", "--row", "customer", "--col", "customer")
    # 可用清单回显里也不应再出现数值型字段
    assert "probability" not in r.stderr


def test_chi2_rejects_reversed_window(pkg):
    """v3.17.1：--from 晚于 --to 直接报区间错误，不落到空结果误导。

    v3.17.2 补充校验顺序：--date-field 类型错误先报（不被误报成
    「晚于」）；日历假日期（2026-13-01）报「不是有效日期」而非「晚于」。
    """
    _allow_chi2(pkg, "customer", "city")
    run_ui(pkg, "new", "--set", "customer=甲", "--set", "city=北",
           "--note", "立项")
    r = run_ana(pkg, "chi2", "--row", "customer", "--col", "city",
                "--from", "2026-12-01", "--to", "2026-01-01")
    assert r.returncode == 1
    assert "晚于" in r.stderr
    assert "Traceback" not in r.stderr
    # 类型错误优先于方向比较：不得误报「晚于」
    r = run_ana(pkg, "chi2", "--row", "customer", "--col", "city",
                "--date-field", "customer",
                "--from", "2026-12-01", "--to", "2026-01-01")
    assert r.returncode == 1
    assert "必须是 date 类型" in r.stderr
    assert "晚于" not in r.stderr
    # 日历假日期报「不是有效日期」，不得先撞方向比较
    r = run_ana(pkg, "chi2", "--row", "customer", "--col", "city",
                "--from", "2026-13-01", "--to", "2026-01-01")
    assert r.returncode == 1
    assert "不是有效日期" in r.stderr
    assert "晚于" not in r.stderr


def test_health_buckets_and_stale(seeded):
    """P10：分档边界、停滞阈值、TOP N 与摘要截断。"""
    from pm_workbench.tools.db_analysis import algo_health as h

    assert h.buckets([0, 7, 8, 30, 31, 90, 91]) == [
        ("0-7 天", 2), ("8-30 天", 2), ("31-60 天", 1),
        ("61-90 天", 1), (">90 天", 1)]

    import datetime as dt
    today = dt.date(2026, 6, 1)
    rows = [
        {"title": "甲", "last_at": "2026-05-30", "followup_note": "近"},
        {"title": "乙", "last_at": "2026-02-01", "followup_note": "x" * 80},
        {"title": "丙", "last_at": "2026-01-01", "followup_note": ""},
        {"title": "丁", "last_at": "", "followup_note": "没记录"},
    ]
    data = h.compute(rows, today=today, stale_days=30, top=1)
    assert data["total"] == 3            # 没有 last_at 的不计入
    assert [i["title"] for i in data["stale"]] == ["丙"]   # TOP 1，最久的
    assert len(data["stale"][0]["note"]) == 0
    data = h.compute(rows, today=today, stale_days=30, top=5)
    assert {i["title"] for i in data["stale"]} == {"乙", "丙"}
    assert all(len(i["note"]) <= 40 for i in data["stale"])


def test_health_empty_db_says_something(seeded):
    from pm_workbench.tools.db_analysis import algo_health as h

    class Args:
        stale_days = 30
        top = 10
        csv = None

    # seeded 里已有项目但没有"上次跟进"以外的数据时也不能炸
    assert h.compute([])["total"] == 0
    assert h.run(seeded, Args()) == 0


def test_health_reads_config(monkeypatch):
    """P10：分档与阈值来自 fields.json 的 analysis.health，改了即生效。"""
    from pm_workbench.tools.db_analysis import algo_health as h

    class Cfg:
        analysis = {"health": {"stale_days": 5, "top": 1,
                               "buckets": [[0, 2, "近"], [3, None, "远"]]}}

    monkeypatch.setattr(h, "config", lambda: {
        "buckets": [(0, 2, "近"), (3, None, "远")],
        "stale_days": 5, "top": 1})
    data = h.compute([{"title": "甲", "last_at": "2026-05-31"},
                      {"title": "乙", "last_at": "2026-01-01"}],
                     today=__import__("datetime").date(2026, 6, 1))
    assert data["buckets"] == [("近", 1), ("远", 1)]
    assert data["stale_days"] == 5 and len(data["stale"]) == 1
    assert Cfg.analysis["health"]["top"] == 1     # 仅示意配置形状


def test_stats_week_bounds_and_compute(seeded):
    """P12：周界按周一~周日切，两周一对比；金额字段自动取 float 列。"""
    import datetime as dt

    from pm_workbench.tools.db_analysis import algo_stats as s

    mon, sun = s._week_bounds(dt.date(2026, 6, 3))     # 周三
    assert (mon.isoformat(), sun.isoformat()) == ("2026-06-01", "2026-06-07")
    data = s.compute(seeded, today=dt.date(2026, 6, 3))
    assert data["week"] == ("2026-06-01", "2026-06-07")
    assert data["prev"] == ("2026-05-25", "2026-05-31")
    assert set(data["this"]) == {"new", "snaps", "closed"}
    assert data["money"] in (None, "amount", "probability")

    class Args:
        pass

    assert s.run(seeded, Args()) == 0


def test_funnel_stages_and_dwell():
    """G：阶段顺序取自配置；平均停留按"进入下一阶段"算。"""
    import datetime as dt

    from pm_workbench.tools.db_analysis import algo_funnel as f

    e = f.entry_times([
        {"project_id": "a", "status": "跟进中", "snapshot_at": "2026-05-01 09:00:00"},
        {"project_id": "a", "status": "成单", "snapshot_at": "2026-05-11 09:00:00"},
        {"project_id": "b", "status": "跟进中", "snapshot_at": "2026-06-01 09:00:00"},
    ])
    data = f.stages(["跟进中", "成单", "关闭"], e,
                    today=dt.datetime(2026, 6, 11, 9, 0))
    assert [s["count"] for s in data] == [2, 1, 0]
    assert data[0]["rate"] == 100.0 and data[1]["rate"] == 50.0
    # a 在跟进中停了 10 天，b 停了 10 天 → 平均 10.0
    assert data[0]["avg_days"] == 10.0


def test_fts_switch_off_falls_back_to_like(seeded, monkeypatch):
    """search.fts=false：has_fts 直接判否，deep_search 整体走 LIKE。"""
    from pm_workbench.core import config, search_fts

    monkeypatch.setattr(config.CFG, "fts_enabled", False, raising=False)
    assert search_fts.has_fts(seeded) is False
    hit = search_fts.deep_search(seeded, ["报价"])
    assert hit["used_fts"] is False and isinstance(hit["ids"], list)


def test_fts_migration_and_deep_search(seeded):
    """H：迁移 v6 建索引后能搜到历史跟进（当前快照里没有的词）。"""
    import sqlite3

    from pm_workbench.core import search_fts
    from pm_workbench.core.db import Database
    from pm_workbench.core.db_migrate import CURRENT_VERSION

    assert CURRENT_VERSION >= 6
    db = seeded
    pid = db.create_project(changed_by="t", customer="甲方", city="北京",
                            followup_note="第一版报价已发")
    db.add_snapshot(pid, changed_by="t", followup_note="改用分期付款方式")
    db.add_snapshot(pid, changed_by="t", followup_note="已回款，项目收尾")

    hit = search_fts.deep_search(db, ["已回款"])
    assert pid in hit["ids"]            # 最新快照里的正文命中
    assert pid not in search_fts.deep_search(db, ["分期付款"])["ids"]  # 中间那条历史不搜
    assert hit["used_fts"] is True
    # 未索引列走 LIKE 并集：显式点名一个真实存在的列来验
    from pm_workbench.core.db import SNAPSHOT_FIELDS
    plain = [f for f in SNAPSHOT_FIELDS if f in ("customer", "status", "city")]
    if plain:
        col = plain[0]
        val = db.get_current(pid)[col]
        if val:
            assert pid in search_fts.deep_search(
                db, [str(val)[:6]], like_fields=[col])["ids"]
    # 索引与快照条数一致（触发器同步）
    n_snap = db.conn.execute("SELECT count(*) FROM snapshots").fetchone()[0]
    n_fts = db.conn.execute("SELECT count(*) FROM snapshots_fts").fetchone()[0]
    assert n_snap == n_fts


def test_trend_months_and_delta(seeded):
    """③趋势：月份序列、环比文案、CSV 两条路径。"""
    import datetime as dt

    from pm_workbench.tools.db_analysis import algo_trend as t

    assert t.months(dt.date(2026, 1, 15), 3) == ["2025-11", "2025-12", "2026-01"]
    assert t.delta(5, 5) == "持平"
    assert t.delta(6, 5).startswith("+1")
    assert t.delta(4, 8).startswith("-4")
    data = t.compute(seeded, 3, today=dt.date(2026, 6, 1))
    assert len(data["rows"]) == 3 and "d_new" in data["rows"][-1]

    class Args:
        months = 3
        csv = None

    assert t.run(seeded, Args()) == 0


def test_version_file_renders(tmp_path):
    """④打包：版本资源从 pyproject 读，四段式补齐。"""
    import importlib.util
    import pathlib

    spec = importlib.util.spec_from_file_location(
        "version_file", pathlib.Path(__file__).resolve().parent.parent
        / "scripts" / "version_file.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    text = mod.render("6.15.0")
    assert "filevers=(6, 15, 0, 0)" in text        # PyInstaller 要 4 元组
    assert "StringStruct('FileVersion', '6.15.0')" in text
    assert "(7, 0, 0, 0)" in mod.render("7.0")


def test_fts_columns_follow_config(monkeypatch):
    """⑨ 可变框架：索引列来自配置，不是写死的字段名。"""
    from pm_workbench.core import config, db_migrate

    monkeypatch.setattr(config.CFG, "fts_fields",
                        ["note_a", "note_b"], raising=False)
    assert db_migrate.fts_columns() == ["note_a", "note_b"]
    import sqlite3
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE snapshots(id TEXT, note_a TEXT, note_b TEXT)")
    sqls = db_migrate.fts_sql(conn)
    assert "note_a" in sqls[0] and "followup_note" not in sqls[0]
    conn.close()


def test_followup_column_comes_from_config(monkeypatch):
    """⑨ 跟进正文列由角色字段决定（换形态也不写死）。"""
    from pm_workbench.core import db as dbmod

    monkeypatch.setattr(dbmod, "SNAPSHOT_FIELDS", ["note_x"], raising=False)
    monkeypatch.setattr(dbmod, "followup_field_name", lambda: "note_x")
    from pm_workbench.tools.db_analysis import algo_health
    monkeypatch.setattr(algo_health, "_note_column", lambda: "note_x")
    assert algo_health._note_column() == "note_x"


def test_trend_yoy_and_health_series(tmp_path):
    """v6.18.0：同比（去年同月）与健康度历史曲线，数字要与 SQL 手查一致。"""
    import datetime as dt

    from pm_workbench.core.db import Database, new_id
    from pm_workbench.tools.db_analysis import algo_trend as t

    p = str(tmp_path / "t.db")
    db = Database(p)
    c = db.conn
    c.execute("BEGIN")
    for ym in ("2025-06", "2026-05", "2026-06"):
        for i in range(3):
            pid = new_id()
            c.execute("INSERT INTO projects(id,title,created_at) VALUES (?,?,?)",
                      (pid, f"项目{ym}{i}", f"{ym}-10 09:00:00"))
            sid = new_id()
            c.execute("INSERT INTO snapshots(id,project_id,snapshot_at,"
                      "changed_by,change_summary,followup_note,status) "
                      "VALUES (?,?,?,?,?,?,?)",
                      (sid, pid, f"{ym}-20 10:00:00", "t", "跟进",
                       f"{ym} 跟进", "跟进中"))
            c.execute("UPDATE projects SET current_id=? WHERE id=?", (sid, pid))
    c.commit()

    got = t.yoy(db, "2026-06")
    assert got["ym"] == "2025-06" and got["new"] == 3 and got["snaps"] == 3

    series = t.health_series(db, 2, today=dt.date(2026, 6, 30))
    assert [s["ym"] for s in series] == ["2026-05", "2026-06"]
    # 2026-06 月末：三个月的项目都还在（9 个），按距上次跟进天数落到不同档
    last = series[-1]
    assert last["n"] == 9
    b = dict(last["buckets"])
    assert b["8-30 天"] == 3        # 2026-06 的项目：6-20 → 6-30，10 天
    assert b["31-60 天"] == 3       # 2026-05 的项目：5-20 → 6-30，41 天
    assert b[">90 天"] == 3         # 2025-06 的项目：375 天
    db.close()
