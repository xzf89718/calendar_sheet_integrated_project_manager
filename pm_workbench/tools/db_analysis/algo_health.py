# -*- coding: utf-8 -*-
# 跟进健康度（v6.11.0）：距上次跟进的天数分布 + 停滞 TOP N（只读）。
# 对外入口：run(db, args)；纯计算部分 buckets()、compute() 可单测。

import sys
from datetime import date, datetime
from typing import Any

BUCKETS = [(0, 7, "0-7 天"), (8, 30, "8-30 天"), (31, 60, "31-60 天"),
           (61, 90, "61-90 天"), (91, None, ">90 天")]
STALE_DAYS = 30
TOPN = 10


# 配置来源：fields.json 的 analysis.health（改完即生效，不用迁移）。
# 段缺失/写坏就整段回落代码默认值——分析工具不该因为配置笔误罢工。
def config() -> dict:
    from pm_workbench.core.config import CFG
    sec = (getattr(CFG, "analysis", None) or {}).get("health") or {}
    buckets = BUCKETS
    raw = sec.get("buckets")
    if isinstance(raw, list) and raw:
        try:
            parsed = [(int(a), None if b is None else int(b), str(c))
                      for a, b, c in raw]
            if all(parsed[i][0] <= parsed[i + 1][0]
                   for i in range(len(parsed) - 1)):
                buckets = parsed
        except (TypeError, ValueError):
            buckets = BUCKETS
    def num(key: str, default: int) -> int:
        try:
            v = int(sec.get(key, default))
            return v if v > 0 else default
        except (TypeError, ValueError):
            return default
    return {"buckets": buckets, "stale_days": num("stale_days", STALE_DAYS),
            "top": num("top", TOPN)}


def _days(text: Any, today: date) -> "int | None":
    raw = str(text or "").strip()[:10]
    try:
        return (today - datetime.strptime(raw, "%Y-%m-%d").date()).days
    except ValueError:
        return None


def buckets(days: list, ranges: "list | None" = None) -> list:
    nums: list = [int(d) for d in days if isinstance(d, int)]
    out = []
    for low, high, label in (ranges or BUCKETS):
        n = 0
        for d in nums:
            if d >= low and (high is None or d <= high):
                n += 1
        out.append((label, n))
    return out


def compute(rows: list, today: "date | None" = None,
            stale_days: "int | None" = None, top: "int | None" = None,
            ranges: "list | None" = None) -> dict:
    conf = config()
    stale_days = conf["stale_days"] if stale_days is None else stale_days
    top = conf["top"] if top is None else top
    ranges = conf["buckets"] if ranges is None else ranges
    today = today or date.today()
    items = []
    for r in rows:
        r = dict(r) if not isinstance(r, dict) else r
        d = _days(r.get("last_at"), today)
        if d is None:
            continue
        items.append({"title": r.get("title") or "(无标题)", "days": d,
                      "note": (r.get("followup_note") or "")[:40]})
    days = [int(i["days"]) for i in items]
    stale = sorted((i for i in items if int(i["days"]) >= stale_days),
                   key=lambda i: -int(i["days"]))[:top]
    return {"total": len(items), "buckets": buckets(days, ranges),
            "stale_days": stale_days, "stale": stale,
            "avg": round(sum(days) / len(days), 1) if days else 0.0}


def _note_column() -> str:
    from pm_workbench.core.db import followup_field_name
    return followup_field_name() or ""


def run(db: Any, args: Any) -> int:
    note = _note_column()
    note_col = f"s2.{note}" if note else "''"
    sql = f"""
    SELECT p.title AS title,
           (SELECT MAX(s.snapshot_at) FROM snapshots s
             WHERE s.project_id = p.id) AS last_at,
           (SELECT {note_col} FROM snapshots s2
             WHERE s2.project_id = p.id
             ORDER BY s2.snapshot_at DESC LIMIT 1) AS followup_note
    FROM projects p WHERE p.status = 'open'
    """
    data = compute(db.conn.execute(sql).fetchall(),
                   stale_days=getattr(args, "stale_days", None),
                   top=getattr(args, "top", None))
    if data["total"] == 0:
        print("还没有可统计的项目（库里没有带跟进记录的项目）")
        return 0
    if getattr(args, "csv", None):
        import csv
        import io
        from pm_workbench.core import atomic_io
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["分档", "项目数"])
        w.writerows(data["buckets"])
        w.writerow([])
        w.writerow(["项目", "静止天数", "最后跟进摘要"])
        for i in data["stale"]:
            w.writerow([i["title"], i["days"], i["note"]])
        atomic_io.write_text(args.csv, buf.getvalue(),
                             encoding="utf-8-sig", newline="")
        print(f"已导出：{args.csv}")
        return 0
    print(f"跟进健康度：{data['total']} 个进行中项目，"
          f"平均 {data['avg']} 天没跟进")
    for label, n in data["buckets"]:
        bar = "█" * min(40, n)
        print(f"  {label:9s} {n:4d}  {bar}")
    if not data["stale"]:
        print(f"没有超过 {data['stale_days']} 天没跟进的项目")
        return 0
    print(f"\n停滞 TOP {len(data['stale'])}"
          f"（≥{data['stale_days']} 天没跟进）：")
    for i in data["stale"]:
        note = f"  —— {i['note']}" if i["note"] else ""
        print(f"  {i['days']:4d} 天  {i['title']}{note}")
    return 0
