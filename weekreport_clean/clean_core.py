# -*- coding: utf-8 -*-
# 周报清洗核心：日期匹配去重。
#
# 规则：对每一行，取第一列（修改日期），规范化后与"跟进记录"列的
# 文本做子串匹配——日期出现在跟进记录里的行保留，其余丢弃。
# 纯函数设计，不依赖 GUI/CLI。

import re
from typing import Any


def norm_date(s: object) -> str:
    d = parse_date(s)
    if d:
        return f"{d[0]:04d}-{d[1]:02d}-{d[2]:02d}"
    return str(s or "").strip()


_DATE_RE = re.compile(
    r"(\d{4})\s*[年/\-.]\s*(\d{1,2})\s*[月/\-.]\s*(\d{1,2})\s*日?")


def parse_date(s: object) -> tuple[int, int, int] | None:
    m = _DATE_RE.search(str(s or ""))
    if m:
        return (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return None


def extract_dates(text: object) -> set[tuple[int, int, int]]:
    return {(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            for m in _DATE_RE.finditer(str(text or ""))}


def load_rows(ws: Any) -> tuple[list[str], list]:
    rows = [list(r) for r in ws.iter_rows(values_only=True) if r]
    if not rows:
        return [], []
    return ["" if h is None else str(h) for h in rows[0]], rows[1:]


def clean_rows(headers: list[str], rows: list,
               note_idx: int | None) -> tuple[list, int]:
    kept = []
    dropped = 0
    for r in rows:
        d = parse_date(r[0] if len(r) > 0 else None)   # 第一列 -> (y,m,d)
        note = (str(r[note_idx])
                if note_idx is not None and len(r) > note_idx
                and r[note_idx] else "")
        # 按日期三元组匹配：跟进记录里任何写法的同一天都算命中
        if d and d in extract_dates(note):
            kept.append(r)
        else:
            dropped += 1
    return kept, dropped


def find_note_idx(headers: list[str], prefer: str) -> int | None:
    for i, h in enumerate(headers):
        if prefer and h == prefer:
            return i
    for i, h in enumerate(headers):
        if "跟进" in h:
            return i
    return None


def weekly_note_label(templates: Any) -> str | None:
    tpl = next((t for t in templates if t.get("kind") == "weekly"), None)
    if tpl:
        for label, field, _c in tpl["columns"]:
            if field == "followup_note":
                return label
    return None
