# -*- coding: utf-8 -*-
# 职责：db_analysis 的只读内核——按日期口径选快照、解析 --where、聚合计数，
#   供 algo_pie / algo_timeline / algo_chi2 复用。
# 对外入口：AnalysisError、collect_rows、collect_pairs、aggregate、parse_where。
# 依赖：db（只读查询）、config.CFG。
# 约束：只发 SELECT，绝不写库；字段参数一律用 fields.json 的英文 name；
#   业务错误统一抛 AnalysisError（CLI 打印 stderr、退出码 1、不打 traceback）。

from pm_workbench.core.config import CFG
from pm_workbench.core.db import Database, normalize_date


# 业务错误异常。
#
# db_analysis 各层抛出的可预期错误一律是 AnalysisError；CLI 端捕获
# 后打印 stderr、退出码 1（无 traceback）。
class AnalysisError(Exception):
    pass


# ---------- 数据口径 ----------

def _pick_snapshot_sql(date_field: str | None, d1: object,
                       d2: object) -> tuple[str, list]:
    if date_field is None:
        return "s.id = p.current_id", []
    col = "snapshot_at" if date_field == "__snap__" else date_field
    sql = (f"s.id = (SELECT s2.id FROM snapshots s2 "
           f"WHERE s2.project_id = s.project_id "
           f"AND date(s2.{col}) BETWEEN ? AND ? "
           f"ORDER BY s2.snapshot_at DESC, s2.id DESC LIMIT 1)")
    return sql, [d1, d2]


def _parse_where(items: list[str]) -> tuple[dict, list]:
    filters: dict = {}
    ranges: list = []
    ftypes = {f["name"]: f["type"] for f in CFG.fields}
    for item in items or []:
        if "=" not in item:
            raise AnalysisError(f"--where 需要 字段=值 形式：{item!r}")
        name, _, raw = item.partition("=")
        name = name.strip()
        if name not in ftypes:
            raise AnalysisError(f"不存在的字段：{name}"
                                f"（可用：{'、'.join(CFG.names)}）")
        if "~" in raw:
            # v3.8.14：与 workbench_ui 对齐——非日期字段用 ~ 明确报错，
            # 非法日期/反向区间不再静默落到误导性的空结果
            if ftypes[name] != "date":
                raise AnalysisError(f"字段 {name} 不是日期字段，"
                                    f"不能用 ~ 区间：{item!r}")
            d1: str | None
            d2: str | None
            d1, _, d2 = raw.partition("~")
            d1 = normalize_date(d1.strip()) if d1.strip() else None
            d2 = normalize_date(d2.strip()) if d2.strip() else None
            if d1 is None and d2 is None:
                raise AnalysisError(f"区间不是有效日期：{raw!r}（应为 "
                                    f"起~止，任一端可省略）")
            if d1 and d2 and d1 > d2:
                raise AnalysisError(f"区间起点晚于终点：{d1}~{d2}")
            ranges.append((name, d1, d2))
        else:
            filters.setdefault(name, set()).add(raw.strip())
    return filters, ranges


def _validate_field(field: str) -> str:
    ftypes = {f["name"]: f["type"] for f in CFG.fields}
    if field not in ftypes:
        raise AnalysisError(f"不存在的字段：{field}"
                            f"（可用：{'、'.join(CFG.names)}）")
    return ftypes[field]


def _where_sql(closed: bool, where: list[str] | None,
               date_field: str | None, d1: object, d2: object
               ) -> tuple[list, list]:
    filters, ranges = _parse_where(where or [])
    pick_sql, pick_args = _pick_snapshot_sql(date_field, d1, d2)
    wheres = [pick_sql]
    args = list(pick_args)
    if not closed:
        wheres.append("p.status = 'open'")
    for name, vals in filters.items():
        marks = ",".join("?" * len(vals))
        wheres.append(f"(s.{name} IN ({marks})"
                      f" OR (s.{name} IS NULL AND '' IN ({marks})))")
        args.extend(list(vals) + list(vals))
    for name, r1, r2 in ranges:
        if r1:
            wheres.append(f"date(s.{name}) >= date(?)")
            args.append(r1)
        if r2:
            wheres.append(f"date(s.{name}) <= date(?)")
            args.append(r2)
    return wheres, args


def collect_rows(db: Database, field: str, closed: bool = False,
                 where: list[str] | None = None,
                 date_field: str | None = None, d1: object = None,
                 d2: object = None) -> list:
    _validate_field(field)
    wheres, args = _where_sql(closed, where, date_field, d1, d2)
    sql = (f"SELECT s.{field} FROM snapshots s "
           f"JOIN projects p ON p.id = s.project_id "
           f"WHERE {' AND '.join(wheres)}")
    return [r[0] for r in db.conn.execute(sql, args).fetchall()]


def collect_pairs(db: Database, row: str, col: str, closed: bool = False,
                  where: list[str] | None = None,
                  date_field: str | None = None, d1: object = None,
                  d2: object = None) -> list[tuple]:
    _validate_field(row)
    _validate_field(col)
    wheres, args = _where_sql(closed, where, date_field, d1, d2)
    sql = (f"SELECT s.{row}, s.{col} FROM snapshots s "
           f"JOIN projects p ON p.id = s.project_id "
           f"WHERE {' AND '.join(wheres)}")
    return [(r[0], r[1])
            for r in db.conn.execute(sql, args).fetchall()]


def aggregate(values: list, top: int = 9) -> list:
    counts: dict = {}
    for v in values:
        key = str(v) if v not in (None, "") else "（空）"
        counts[key] = counts.get(key, 0) + 1
    ordered = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    if len(ordered) > top:
        head, tail = ordered[:top], ordered[top:]
        merged = sum(n for _k, n in tail)
        ordered = head + [("其他", merged)]
    return ordered
