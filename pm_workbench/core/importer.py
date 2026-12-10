# -*- coding: utf-8 -*-
# 职责：xlsx / csv 导入——把一行记录还原成"项目 + 一条起始快照"。
# 对外入口：import_file。
# 依赖：openpyxl、config.CFG（列序与别名）、db 的校验与写库接口。
# 约束：单元格转换口径与 exporter 对称（空串不写库、日期统一 YYYY-MM-DD）；
#   列序与《导入模板.xlsx》保持一致。

import csv
from typing import Callable
from datetime import datetime

from pm_workbench.core.db import (Database, normalize_date,
                                 validate_snapshot_fields)
from pm_workbench.core.config import CFG

DATE_FIELDS = set(CFG.date_fields)
INT_FIELDS = set(CFG.int_fields)
FLOAT_FIELDS = set(CFG.float_fields)

# 表头匹配：只认 fields.json 里定义的 显示名 和 字段名（精确匹配）
ALIASES = CFG.header_map


def _cell_to_field(field: dict, val: object) -> object:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.strftime("%Y-%m-%d") if field in DATE_FIELDS else str(val)
    if isinstance(val, (int, float)) and not isinstance(val, bool) \
            and field in DATE_FIELDS:
        # Excel 序列号：单元格是数字格式时 openpyxl 不转日期，
        # 日期列里的数字按序列号解释（1899-12-30 起的天数）
        from datetime import timedelta
        try:
            d = datetime(1899, 12, 30) + timedelta(days=float(val))
            return d.strftime("%Y-%m-%d")
        except (OverflowError, ValueError, OSError):
            return None
    s = str(val).strip()
    if s == "" or s.lower() == "none":
        return None
    # 解析失败不在这一层吞掉：原样返回字符串，交给 db.validate_field_input
    # 出"必须是有效日期 / 必须是整数"这类友好报错，坏行随后整行跳过并汇总
    if field in DATE_FIELDS:
        return normalize_date(s) or s
    if field in INT_FIELDS:
        try:
            return int(float(s.rstrip("%")))
        except ValueError:
            return s
    if field in FLOAT_FIELDS:
        try:
            return float(s)
        except ValueError:
            return s
    return s


def import_file(db: Database, path: str, template: dict | None = None,
                changed_by: str = "导入", fmt: str | None = None,
                progress: "Callable[[int, int], None] | None" = None
                ) -> tuple[int, list[int], list[str], list[tuple[int, str]]]:
    lower = path.lower()
    if fmt == "csv" and not lower.endswith(".csv"):
        raise ValueError("--csv 只接受 .csv 文件："
                         + path + "（默认按 Excel 导入，别加 --csv）")
    if fmt == "excel" and not lower.endswith((".xlsx", ".xlsm")):
        raise ValueError("默认按 Excel(xlsx) 导入，该文件不是 .xlsx："
                         + path + "（CSV 请加 --csv）")
    if (fmt or ("csv" if lower.endswith(".csv") else "excel")) == "csv":
        with open(path, newline="", encoding="utf-8-sig") as f:
            rows = [r for r in csv.reader(f) if any(x.strip() for x in r)]
    else:
        from openpyxl import load_workbook
        ws = load_workbook(path, read_only=True).active
        rows = [list(r) for r in ws.iter_rows(values_only=True) if r]
    if not rows:
        return 0, [], [], []

    header = [str(h).strip() if h is not None else "" for h in rows[0]]
    # 周报模板仅用于导出（周报是只读视图），不参与导入
    if template is not None:
        # 模板表头 + 该字段在"通用"里的标准名 都认：
        # 如"跟进历史"(模板名) 和 "跟进记录"(通用名) 是同一个字段，
        # 写哪个都能导入。不在库里的 const 列(如拥有者)自动忽略。
        table = {}
        for label, field, _c in template["columns"]:
            if field is None:
                continue
            table[label] = field
            standard = CFG.labels.get(field)
            if standard and standard != label:
                table[standard] = field
    else:
        table = ALIASES
    mapping, unmapped = {}, []
    for i, h in enumerate(header):
        field = table.get(h)
        if field:
            mapping[i] = field
        elif h:
            unmapped.append(h)

    created, skipped, bad_rows = 0, [], []
    header_set = {h for h in header if h}
    for lineno, row in enumerate(rows[1:], start=2):
        cells = [str(v).strip() for v in row
                 if v is not None and str(v).strip()]
        # 整行全空 -> 跳过；与表头同名的行（重复表头）-> 跳过
        if not cells or all(c in header_set for c in cells):
            skipped.append(lineno)
            continue
        fields = {}
        for i, field in mapping.items():
            val = row[i] if i < len(row) else None
            fields[field] = _cell_to_field(field, val)
        # 补空优先级：字段 default < 模板 defaults（更具体者覆盖），
        # 行里已有的值永不被覆盖
        # 补空：空串与 None 才算"没填"，0 / 0.0 是合法数据
        for f_name, f_val in CFG.field_defaults.items():
            if fields.get(f_name) in (None, ""):
                fields[f_name] = f_val
        if template is not None:
            for f_name, f_val in template.get("defaults", {}).items():
                if fields.get(f_name) in (None, ""):
                    fields[f_name] = f_val
        # 状态兜底：导入时状态为空 -> 配置里的默认值
        if CFG.import_default_status                 and fields.get(CFG.status_field) in (None, ""):
            fields[CFG.status_field] = CFG.import_default_status
        # 行级校验：坏行跳过并记录原因，不中断整批（v5.0.1）
        cleaned, errs = validate_snapshot_fields(fields)
        if errs:
            bad_rows.append((lineno, "；".join(errs)))
            continue
        db.create_project(changed_by=changed_by,
                          change_summary="Excel导入", **cleaned)
        created += 1
        # 长任务给一行进度（v6.29.0）：几千行导入时用户至少知道它没死
        if progress is not None and created % 200 == 0:
            progress(created, lineno)
    return created, skipped, unmapped, bad_rows
