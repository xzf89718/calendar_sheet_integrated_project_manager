# -*- coding: utf-8 -*-
# 趋势分析（v6.15.0）：近 N 个月的新增 / 跟进 / 关闭，带环比；只读。
# 对外入口：run(db, args)、months()、delta()。
from datetime import date
from typing import Any


def _shift(ym: str, back: int) -> str:
    y, m = int(ym[:4]), int(ym[5:7])
    total = y * 12 + (m - 1) - back
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def months(today: "date | None" = None, n: int = 6) -> list:
    today = today or date.today()
    cur = f"{today.year:04d}-{today.month:02d}"
    return [_shift(cur, i) for i in range(n - 1, -1, -1)]


def delta(now: int, before: int) -> str:
    if now == before:
        return "持平"
    pct = "" if not before else f" {100 * (now - before) / before:+.0f}%"
    return f"{now - before:+d}{pct}"


def compute(db: Any, n: int = 6, today: "date | None" = None) -> dict:
    out = []
    prev = None
    for ym in months(today, n):
        new = db.conn.execute(
            "SELECT COUNT(*) FROM projects WHERE substr(created_at,1,7)=?",
            (ym,)).fetchone()[0]
        snaps = db.conn.execute(
            "SELECT COUNT(*) FROM snapshots WHERE substr(snapshot_at,1,7)=?",
            (ym,)).fetchone()[0]
        closed = db.conn.execute(
            "SELECT COUNT(*) FROM projects WHERE status='closed' "
            "AND substr(created_at,1,7)=?", (ym,)).fetchone()[0]
        out.append({"ym": ym, "new": int(new), "snaps": int(snaps),
                    "closed": int(closed),
                    "d_new": "" if prev is None else delta(int(new), prev["new"]),
                    "d_snaps": "" if prev is None else delta(int(snaps), prev["snaps"])})
        prev = out[-1]
    return {"rows": out}


def run(db: Any, args: Any) -> int:
    n = max(2, min(24, int(getattr(args, "months", 6) or 6)))
    data = compute(db, n)["rows"]
    if not data or all(r["new"] == 0 and r["snaps"] == 0 for r in data):
        print("还没有可统计的数据（近 %d 个月既没有新项目也没有跟进）" % n)
        return 0
    print(f"趋势（近 {n} 个月；环比 = 与上月比）")
    print("  月份      新增项目        跟进记录     关闭")
    for r in data:
        tip = f"（{r['d_new']}）" if r["d_new"] else ""
        print(f"  {r['ym']}   {r['new']:4d} {tip:14s} {r['snaps']:4d}  "
              f"{r['closed']:4d}")
    if getattr(args, "csv", None):
        import csv
        with open(args.csv, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["月份", "新增项目", "跟进记录", "关闭项目"])
            for r in data:
                w.writerow([r["ym"], r["new"], r["snaps"], r["closed"]])
        print(f"已导出：{args.csv}")
    return 0
