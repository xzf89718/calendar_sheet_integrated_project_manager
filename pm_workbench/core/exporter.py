# -*- coding: utf-8 -*-
# 职责：导出——列表结果导出 xlsx / csv，周报模板导出，周报两表导出。
# 对外入口：export_excel、export_csv、export_with_template、export_weekly、
#   export_weekly_csv。
# 依赖：openpyxl、config.CFG（列序、标签、默认值）。
# 约束：导出列序与 fields.json 的 fields 顺序一致；CSV 一律 utf-8-sig + 纯 LF；
#   空串 / 零值 / None 的落格口径要与 db._db_value 对齐（禁 truthiness 判断）。

from openpyxl import Workbook

from pm_workbench.core.config import CFG
from typing import Callable

COLS = CFG.names
HEADS = [CFG.labels[c] for c in COLS]


def _fill(v: object, field: str) -> object:
    # v5.0.1（沿用 v3.13.0 数据语义红线）：空串与 None 才算"没填"；
    # 0 / 0.0 是合法数据（金额、概率、数量都可能为 0），不能被当成空。
    # CFG.field_defaults 构造时已剔除 None/""，所以这里不能用 `or None`
    # 兜底——那会把默认值 0 一起吞掉。
    if v is not None and v != "":
        return v
    return CFG.field_defaults.get(field)


def export_excel(rows: list[dict], path: str) -> int:
    wb = Workbook()
    ws = wb.active
    ws.append(HEADS)
    for r in rows:
        ws.append([_fill(r.get(c), c) for c in COLS])
    wb.save(path)
    return len(rows)


def export_with_template(rows: list[dict], path: str,
                         template: dict) -> int:
    wb = Workbook()
    ws = wb.active
    ws.append([label for label, _f, _c in template["columns"]])
    for r in rows:
        row = []
        for _label, field, const in template["columns"]:
            if field is None:
                row.append(const)          # 固定值原样导出（空=空单元格）
            else:
                row.append(_fill(r.get(field), field))
        ws.append(row)
    wb.save(path)
    return len(rows)


def export_csv(rows: list[dict], path: str, template: dict) -> int:
    import csv
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow([label for label, _f, _c in template["columns"]])
        for r in rows:
            w.writerow([const if field is None
                        else _fill(r.get(field), field)
                        for _label, field, const in template["columns"]])
    return len(rows)


# ---------- 周报 ----------
def _weekly_cell(snap: dict, field: str) -> object:
    if field == "__date__":
        return snap["snapshot_at"][:10]
    if field == "__name__":
        return snap["ptitle"]
    return snap[field] if snap[field] not in (None, "") else None


def _weekly_plan_cell(proj: dict, field: str) -> object:
    if field == "__date__":
        return proj["next_followup"]
    if field == "__name__":
        return proj["title"]
    return proj[field] if proj[field] not in (None, "") else None


def export_weekly(rows_follow: list[dict], rows_plan: list[dict],
                  template: dict, path: str) -> tuple[int, int]:
    wb = Workbook()
    heads = [label for label, _f, _c in template["columns"]]
    ws1 = wb.active
    ws1.title = "本周跟进"
    ws1.append(heads)
    for s in rows_follow:
        ws1.append([_weekly_cell(s, f) for _l, f, _c in template["columns"]])
    ws2 = wb.create_sheet("下周计划")
    ws2.append(heads)
    for p in rows_plan:
        ws2.append([_weekly_plan_cell(p, f) for _l, f, _c in
                    template["columns"]])
    wb.save(path)
    return len(rows_follow), len(rows_plan)


def export_weekly_csv(rows_follow: list[dict], rows_plan: list[dict],
                      template: dict, path: str) -> tuple[int, int]:
    import csv
    heads = [label for label, _f, _c in template["columns"]]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["本周跟进"])
        w.writerow(heads)
        for s in rows_follow:
            w.writerow(["" if (v := _weekly_cell(s, fld)) is None else v
                        for _l, fld, _c in template["columns"]])
        w.writerow([])
        w.writerow(["下周计划"])
        w.writerow(heads)
        for p in rows_plan:
            w.writerow(["" if (v := _weekly_plan_cell(p, fld)) is None else v
                        for _l, fld, _c in template["columns"]])
    return len(rows_follow), len(rows_plan)
