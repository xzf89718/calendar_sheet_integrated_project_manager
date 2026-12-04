# -*- coding: utf-8 -*-
# 时间线算法（v3.8.0 首版；v3.8.1 返修；v3.8.3 用户贴图定版；
# v3.8.4 配置化 + CLI 改版，用户定）：
# 项目分类时间点可视化——HTML 整页，每项目一张表（v3.8.13 起只出 HTML；md 模式删除：markdown 表格宽度不可控，无法整体缩放适配窗口，浏览体验不可接受）。
#
# 命名定案（2026-11-10 用户定）：模块名就叫 **timeline**（项目分类时间点
# 可视化）。画的是离散时间点 + 类别，不画持续时间条 / 完成百分比 /
# 依赖关系，不做进度评估——给证据不给结论。
#
# v3.8.4 版式与口径（用户定，6 点）：
# - 项目名不是列；v3.8.6 起移出表格，作表格外单独一行标题（加粗
# 放大字体、不带数据）；3 个日期值 / 日差 / 状态在表内第一行
# 线段行；
# - 前导列名固定：开始 / 下一个跟进 / 关闭（不用 JSON label）；
# - 日差 < 0 时数字标红；
# - 头/尾列：延伸出窗口时直接画满 4 个标记字符（v3.8.10 用户定：
# 填 # / spot 填 $，不再填文字标注）；
# - 基准四列（开始→今日 / 最近跟进 / 下个跟进 / 关闭）的字段、派生
# 「最近跟进」列名、绘图模式（line 两日期连线 / spot 单日期画点）、
# 配色全部进 fields.json 的 timeline 段（派生列命名 last_snapshot，
# 不属于 fields 的 name）；--cols / --colors 删除；
# - CLI 增量：--add-col 字段（额外列 + 对应图行）、--add-plot
# line|spot（额外列的画法）、--add-colors（只给额外列配色）。
#
# 铁律：绝不写库（db_analysis 全模块同）。取数当前行口径。


import re

from pm_workbench.core.db import Database
from datetime import date

from .analysis_core import AnalysisError, _parse_where

# 4 行基准线段兜底配色（绿/蓝/橙/紫；JSON timeline.colors 优先）
DEFAULT_COLORS = ["#2e7d32", "#1565c0", "#e65100", "#7b1fa2"]
# 额外列（--add-col）兜底配色轮盘
DEFAULT_ADD_COLORS = ["#c62828", "#00695c", "#5d4037", "#455a64"]
# 每个月的周格数（用户定：4 个 # 分四周）
WEEKS_PER_MONTH = 4
# 日差为负的标红色（用户定）
DIFF_RED = "#c62828"
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def load_tl() -> dict:
    from pm_workbench.core.config import CFG
    tl = dict(CFG.timeline)
    ftypes = {f["name"]: f["type"] for f in CFG.fields}
    for k in ("start", "next", "close"):
        f = tl.get(k)
        if not f or ftypes.get(f) != "date":
            raise AnalysisError(
                f"timeline 配置缺少有效的 {k} 日期字段：{f!r}"
                f"（在 fields.json 的 timeline 段配置）")
    if tl["plot"] not in ("line", "spot"):
        raise AnalysisError(
            f"timeline.plot 只支持 line / spot：{tl['plot']!r}")
    colors = tl["colors"]
    if len(colors) < 4 or any(not _HEX.match(c) for c in colors):
        raise AnalysisError("timeline.colors 需要 4 个 #RRGGBB 颜色")
    return tl


def window_months(mode: str, today: date | None = None) -> list[tuple[int, int, str]]:
    t = today or date.today()
    if mode == "year":
        y, m0 = t.year, 1
    elif mode == "rolling":
        y, m0 = t.year, t.month - 6
        while m0 < 1:
            m0 += 12
            y -= 1
    else:
        raise AnalysisError(f"--mode 只支持 year / rolling：{mode!r}")
    out = []
    y, m = y, m0
    for _ in range(12):
        out.append((y, m, f"{y - 2000:02d}-{m:02d}"))
        m += 1
        if m > 12:
            m = 1
            y += 1
    return out


def _where_sql(where: list[str] | None) -> tuple[list, list]:
    filters, ranges = _parse_where(where or [])
    wheres, args = [], []
    for name, vals in filters.items():
        marks = ",".join("?" * len(vals))
        wheres.append(f"(s.{name} IN ({marks})"
                      f" OR (s.{name} IS NULL AND '' IN ({marks})))")
        args.extend(list(vals) + list(vals))
    for name, r1, r2 in ranges:
        if r1:
            wheres.append("date(s.%s) >= date(?)" % name)
            args.append(r1)
        if r2:
            wheres.append("date(s.%s) <= date(?)" % name)
            args.append(r2)
    return wheres, args


def collect(db: Database, adds: tuple | list = (),
            where: list[str] | None = None) -> list[dict]:
    from pm_workbench.core.config import CFG
    tl = load_tl()
    for a in adds:
        ft = next((f["type"] for f in CFG.fields if f["name"] == a), None)
        if ft != "date":
            raise AnalysisError(f"--add-col 必须是 date 类型字段：{a}")
    status_field = next((f["name"] for f in CFG.fields
                         if f["type"] == "status"), None)
    base = [tl["start"], tl["next"], tl["close"]]
    sel_cols = base + [a for a in adds if a not in base]
    if status_field and status_field not in sel_cols:
        sel_cols.append(status_field)
    extra = sorted({f["name"] for f in CFG.fields} - set(sel_cols))
    sel = ", ".join(f"s.{c}" for c in sel_cols + extra)
    wheres, args = _where_sql(where)
    wh = ("WHERE " + " AND ".join(wheres)) if wheres else ""
    sql = (f"SELECT p.id, p.title, p.status AS pstatus, "
           f"l.last_at AS last_at, {sel} "
           f"FROM snapshots s "
           f"JOIN projects p ON p.id = s.project_id "
           f"AND s.id = p.current_id "
           f"LEFT JOIN (SELECT project_id, MAX(snapshot_at) AS last_at "
           f"FROM snapshots GROUP BY project_id) l "
           f"ON l.project_id = p.id {wh}")
    rows = []
    for r in db.conn.execute(sql, args).fetchall():
        rows.append({"id": r["id"], "title": r["title"],
                     "status_val": r[status_field] if status_field else "",
                     "archived": r["pstatus"] == "closed",
                     "vals": [r[tl["start"]],
                              r["last_at"][:10] if r["last_at"] else None,
                              r[tl["next"]], r[tl["close"]]],
                     "adds": {a: r[a] for a in adds},
                     "sortmap": {c: r[c] for c in sel_cols + extra},
                     "diff": None})
    return rows


def enrich(rows: list[dict], today: date | None = None) -> list[dict]:
    from pm_workbench.core.config import CFG
    t = today or date.today()
    name_cols = [c for c in CFG.name_fields if c in CFG.names]
    for row in rows:
        if not row["archived"] and row["vals"][2]:
            d0 = date.fromisoformat(row["vals"][2])
            row["diff"] = (d0 - t).days
        name = "-".join(str(row["sortmap"].get(c) or "")
                        for c in name_cols).strip("-")
        row["name"] = name or row["title"]
    return rows


def split_groups(rows: list[dict]) -> list[tuple[str, list[dict]]]:
    overdue, due, unscheduled, archived = [], [], [], []
    for r in rows:
        if r["archived"]:
            archived.append(r)
        elif r["diff"] is None:
            unscheduled.append(r)
        elif r["diff"] < 0:
            overdue.append(r)
        else:
            due.append(r)
    out = []
    for name, g in (("逾期未跟进", overdue), ("待跟进", due),
                    ("未排跟进", unscheduled), ("已关闭", archived)):
        if g:
            out.append((name, g))
    return out


def sort_rows(rows: list[dict], key: str | None = None,
              desc: bool = False) -> list[dict]:
    if key is None or key == "diff":
        def bad(r: dict) -> bool:
            return r["diff"] is None

        def keyv(r: dict) -> object:
            return r["diff"]
    else:
        def bad(r: dict) -> bool:
            return r["sortmap"].get(key) in (None, "")

        def keyv(r: dict) -> object:
            return str(r["sortmap"].get(key) or "")
    head = [r for r in rows if not bad(r)]
    head.sort(key=keyv, reverse=desc)  # type: ignore[arg-type]
    rows[:] = head + [r for r in rows if bad(r)]
    return rows


def _ym_week(dstr: str) -> tuple[tuple[int, int], int]:
    return (int(dstr[:4]), int(dstr[5:7])), (int(dstr[8:10]) - 1) // 7


def _cell_index(dstr: str, months: list[tuple[int, int, str]]) -> int:
    ym, wk = _ym_week(dstr)
    hit = [i for i, (y, m, _l) in enumerate(months) if (y, m) == ym]
    if not hit:
        return 0 if ym < (months[0][0], months[0][1]) \
            else len(months) * WEEKS_PER_MONTH - 1
    return hit[0] * WEEKS_PER_MONTH + min(wk, WEEKS_PER_MONTH - 1)


def _seg_cells(start: str | None, end: str | None,
               months: list[tuple[int, int, str]]) -> set[int]:
    if not start or not end:
        return set()
    si = _cell_index(start, months)
    ei = _cell_index(end, months)
    if si > ei:
        return set()
    cells = set(range(si, ei + 1))
    # v3.8.8（用户定）：延伸出窗口 → 边缘月格一律填满 4 个 #，
    # 不再按夹边界后的周数画残格（避免看起来像中间断开）
    lo = (months[0][0], months[0][1])
    hi = (months[-1][0], months[-1][1])
    if (int(start[:4]), int(start[5:7])) < lo:
        cells.update(range(0, WEEKS_PER_MONTH))
    if (int(end[:4]), int(end[5:7])) > hi:
        base = (len(months) - 1) * WEEKS_PER_MONTH
        cells.update(range(base, base + WEEKS_PER_MONTH))
    return cells


def _spot_cells(end: str | None, months: list[tuple[int, int, str]]) -> set[int]:
    if not end:
        return set()
    return {_cell_index(end, months)}


def _plot_cells(mode: str, start: str | None, end: str | None,
                months: list[tuple[int, int, str]]) -> set[int]:
    if mode == "spot":
        return _spot_cells(end, months)
    return _seg_cells(start, end, months)


def _month_cells(cells: set[int], ch: str = "#", pad: str = "-") -> list[str]:
    if not cells:
        return [" " * WEEKS_PER_MONTH] * 12
    si, ei = min(cells), max(cells)
    out = []
    for mi in range(12):
        lo = mi * WEEKS_PER_MONTH
        hi = lo + WEEKS_PER_MONTH - 1
        if hi < si or lo > ei:
            out.append(" " * WEEKS_PER_MONTH)
        else:
            out.append("".join(ch if w in cells else pad
                               for w in range(lo, hi + 1)))
    return out


def _outside_marks(dates: list, months: list[tuple[int, int, str]],
                   ch: str = "#") -> tuple[str, str]:
    lo = (months[0][0], months[0][1])
    hi = (months[-1][0], months[-1][1])
    head = tail = False
    for d in dates:
        if not d:
            continue
        ym = (int(d[:4]), int(d[5:7]))
        if ym < lo:
            head = True
        elif ym > hi:
            tail = True
    mark = ch * WEEKS_PER_MONTH
    return (mark if head else "", mark if tail else "")


def _base_segments(row: dict, today: date) -> list[tuple[str, str | None]]:
    return [("最近跟进", row["vals"][1]),
            ("今日", today.isoformat()),
            ("下一个跟进", row["vals"][2]),
            ("关闭", row["vals"][3])]


def _lead(adds: list, add_labels: list[str],
          months: list[tuple[int, int, str]]) -> list[str]:
    return (["开始", "下一个跟进", "关闭"] + add_labels
            + ["日差", "更早"] + [lab for _y, _m, lab in months]
            + ["更晚", "状态", "备注"])


def _anchor(gname: str, n: int) -> str:
    h = f"{gname}（{n} 个项目）"
    h = re.sub(r"[（）()]", "", h)
    return "#" + re.sub(r"\s+", "-", h.strip().lower())


def _diff_text(r: dict) -> str:
    if r["diff"] is None:
        return ""
    txt = str(r["diff"])
    if r["diff"] < 0:
        return f'<font color="{DIFF_RED}">{txt}</font>'
    return txt


def _render_rows(r: dict, tl: dict, adds: list, add_labels: list[str],
                 add_plot: str, add_colors: list[str],
                 months: list[tuple[int, int, str]], t: date) -> list:
    from pm_workbench.core.config import CFG
    n_lead = 3 + len(adds)
    # 数据值放第一行线段行的前导列：开始/下一个跟进/关闭 + 额外列
    out = []
    first_vals = ([r["vals"][0] or "", r["vals"][2] or "",
                   r["vals"][3] or ""]
                  + [r["adds"].get(a) or "" for a in adds])
    segs = [(f"开始-{lab}", end, tl["plot"], tl["colors"][i])
            for i, (lab, end) in enumerate(_base_segments(r, t))]
    for ai, a in enumerate(adds):
        lab = add_labels[ai]
        note = f"开始-{lab}" if add_plot == "line" else lab
        segs.append((note, r["adds"].get(a), add_plot,
                     add_colors[ai % len(add_colors)]))
    for si, (note, end, mode, color) in enumerate(segs):
        start = r["vals"][0] if mode == "line" else None
        ch = "$" if mode == "spot" else "#"
        cells = _plot_cells(mode, start, end, months)
        head, tail = _outside_marks(
            [start, end] if mode == "line" else [end], months, ch)
        lead_vals = first_vals if si == 0 else [""] * n_lead
        row = lead_vals + [_diff_text(r) if si == 0 else "",
                           f'<font color="{color}">{head}</font>'
                           if head else ""]
        row += [f'<font color="{color}">{c}</font>'
                if ch in c else c
                for c in _month_cells(cells, ch=ch)]
        row += [f'<font color="{color}">{tail}</font>' if tail else "",
                r["status_val"] if si == 0 and r["status_val"] else "",
                note]
        out.append(row)
    return out


_HTML_HEAD = """<!doctype html>
<html><head><meta charset="utf-8">
<title>项目时间线图</title>
<style>
body{font-family:Microsoft YaHei,sans-serif;margin:10px}
.pname{font-weight:bold;font-size:22px;margin:14px 0 4px}
table{border-collapse:collapse;margin-bottom:14px}
td,th{border:1px solid #999;padding:2px 8px;white-space:pre;
      font-family:Consolas,Menlo,monospace;text-align:center}
h2{margin:18px 0 6px}
a{color:#1565c0}
#bar{position:fixed;top:6px;right:10px;z-index:9;background:#fff;
     border:1px solid #aaa;padding:4px 10px;font-size:14px}
#bar button{font-size:16px;margin:0 2px}
</style></head><body>
<div id="bar"><button onclick="zoom(1.25)">+</button>
<button onclick="zoom(0.8)">-</button>
<button onclick="fit()">fit</button></div>
<div id="page">
"""

_HTML_TAIL = """</div>
<script>
var z=1;
function apply(){document.getElementById('page').style.zoom=z;}
function zoom(f){z*=f;apply();}
function fit(){var w=document.documentElement.clientWidth-30;var tw=0;
document.querySelectorAll('#page table').forEach(function(t){
tw=Math.max(tw,t.offsetWidth);});
if(tw>0){z=Math.min(Math.max(w/tw,0.2),4);}apply();}
window.addEventListener('load',fit);
</script></body></html>
"""


def render_html(rows_groups: list, tl: dict, adds: list,
                add_labels: list[str], add_plot: str, add_colors: list[str],
                months: list[tuple[int, int, str]], mode_label: str,
                today: date | None = None,
                split: bool = False) -> str:
    t = today or date.today()
    lead = _lead(adds, add_labels, months)
    out = [_HTML_HEAD, f"<h1>项目时间线图（{mode_label}）</h1>"]
    if split:
        out.append("<p>" + "  ".join(
            f'<a href="{_anchor(n, len(g))}">{n}（{len(g)} 个项目）</a>'
            for n, g in rows_groups) + "</p>")
    legend = [f'<font color="{tl["colors"][i]}">■</font>开始-{lab}'
              for i, (lab, _e) in enumerate(_base_segments(
                  {"vals": [None] * 4}, t))]
    legend += [f'<font color="{add_colors[i % len(add_colors)]}">■</font>'
               + (f"开始-{lab}" if add_plot == "line" else lab)
               for i, lab in enumerate(add_labels)]
    out.append("<p>" + "  ".join(legend) + "</p>")
    for gname, grows in rows_groups:
        out.append(f'<h2 id="{_anchor(gname, len(grows)).lstrip("#")}">'
                   f"{gname}（{len(grows)} 个项目）</h2>")
        for r in grows:
            out.append(f'<div class="pname">{r["name"]}</div>')
            out.append("<table>")
            out.append("<tr>" + "".join(f"<th>{c}</th>" for c in lead)
                       + "</tr>")
            for row in _render_rows(r, tl, adds, add_labels, add_plot,
                                    add_colors, months, t):
                out.append("<tr>" + "".join(f"<td>{c}</td>" for c in row)
                           + "</tr>")
            out.append("</table>")
    out.append(_HTML_TAIL)
    return "\n".join(out)


def dump_csv_text(rows_groups: list, tl: dict, adds: list,
                  add_labels: list[str], add_plot: str, add_colors: list[str],
                  months: list[tuple[int, int, str]],
                  today: date | None = None) -> str:
    t = today or date.today()
    lead = _lead(adds, add_labels, months)
    out = [",".join(lead)]
    for gname, grows in rows_groups:
        out.append(f"# {gname}（{len(grows)} 个项目）")
        for r in grows:
            for row in _csv_rows(r, tl, adds, add_labels, add_plot,
                                 add_colors, months, t):
                out.append(",".join(row))
    return "\n".join(out)


def _csv_rows(r: dict, tl: dict, adds: list, add_labels: list[str],
              add_plot: str, add_colors: list[str],
              months: list[tuple[int, int, str]], t: date) -> list:
    n_lead = 3 + len(adds)
    out = [[r["name"]] + [""] * (n_lead + 1 + 1 + 12 + 3 - 1)]  # 项目名行
    first_vals = ([r["vals"][0] or "", r["vals"][2] or "",
                   r["vals"][3] or ""]
                  + [r["adds"].get(a) or "" for a in adds])
    segs = [(lab, end, tl["plot"])
            for lab, end in _base_segments(r, t)]
    for ai, a in enumerate(adds):
        lab = add_labels[ai]
        note = f"开始-{lab}" if add_plot == "line" else lab
        segs.append((note, r["adds"].get(a), add_plot))
    for si, (note, end, mode) in enumerate(segs):
        start = r["vals"][0] if mode == "line" else None
        cells = _plot_cells(mode, start, end, months)
        head, tail = _outside_marks(
            [start, end] if mode == "line" else [end], months,
            "$" if mode == "spot" else "#")
        lead_vals = first_vals if si == 0 else [""] * n_lead
        out.append(lead_vals
                   + [str(r["diff"]) if si == 0 and r["diff"] is not None
                      else "", head]
                   + _month_cells(cells, ch="$" if mode == "spot"
                                  else "#")
                   + [tail,
                      r["status_val"] if si == 0 and r["status_val"] else "",
                      note])
    return out
