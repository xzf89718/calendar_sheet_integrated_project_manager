# -*- coding: utf-8 -*-
# 趋势分析（v6.15.0 起；v6.18.0 加同比与健康度历史曲线）：近 N 个月的新增/跟进/关闭
# 带环比与同比，外加每月末的"距上次跟进天数"分档。只读。
# 对外入口：run(db, args)、months()、delta()、compute()、health_series()。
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


# 同比：去年同月的新增/跟进（没有数据就是 0，不报错）
def yoy(db: Any, ym: str) -> dict:
    last = f"{int(ym[:4]) - 1:04d}-{ym[5:7]}"
    new = db.conn.execute(
        "SELECT COUNT(*) FROM projects WHERE substr(created_at,1,7)=?",
        (last,)).fetchone()[0]
    snaps = db.conn.execute(
        "SELECT COUNT(*) FROM snapshots WHERE substr(snapshot_at,1,7)=?",
        (last,)).fetchone()[0]
    return {"ym": last, "new": int(new), "snaps": int(snaps)}


# 健康度历史：每个月末，对当时"在跟进中"的项目算距上次跟进天数，按配置分档计数。
# 只读；成本 = 月份数 × 项目数（30k 项目 × 6 个月 ≈ 一次几秒），故默认只在 --health 时算。
def health_series(db: Any, n: int = 6, today: "date | None" = None) -> list:
    from pm_workbench.tools.db_analysis import algo_health
    from datetime import date as _d
    conf = algo_health.config()
    out = []
    for ym in months(today, n):
        y, m = int(ym[:4]), int(ym[5:7])
        end = _d(y + (m // 12), (m % 12) + 1, 1).toordinal() - 1
        end_s = _d.fromordinal(end).isoformat()
        rows = db.conn.execute("""
            SELECT MAX(s.snapshot_at) AS last_at
            FROM projects p JOIN snapshots s ON s.project_id = p.id
            WHERE date(s.snapshot_at) <= ? AND p.created_at <= ?
            GROUP BY p.id""", (end_s, end_s + " 23:59:59")).fetchall()
        days = []
        for r in rows:
            got = algo_health._days(r["last_at"], _d.fromordinal(end))
            if got is not None:
                days.append(got)
        out.append({"ym": ym,
                    "buckets": algo_health.buckets(days, conf["buckets"]),
                    "n": len(days)})
    return out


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
    print(f"趋势（近 {n} 个月；环比=与上月比，同比=与去年同月比）")
    print("  月份      新增（环比/同比）      跟进（环比/同比）    关闭")
    for r in data:
        y = yoy(db, r["ym"])
        dn = f"{r['d_new']} / {r['new'] - y['new']:+d}" if r["d_new"] else ""
        ds = f"{r['d_snaps']} / {r['snaps'] - y['snaps']:+d}" if r["d_snaps"] else ""
        print(f"  {r['ym']}   {r['new']:4d} {dn:20s} {r['snaps']:4d} {ds:20s} "
              f"{r['closed']:4d}")
    if getattr(args, "health", False):
        print()
        print("健康度走势（每月末，距上次跟进天数分档）：")
        series = health_series(db, n)
        labels = [b[0] for b in series[-1]["buckets"]] if series else []
        print("  月份      " + "".join(f"{x:>10s}" for x in labels) + "   项目数")
        for row in series:
            cells = "".join(f"{c:>10d}" for _l, c in row["buckets"])
            print(f"  {row['ym']}  {cells}   {row['n']:5d}")
    if getattr(args, "csv", None):
        import csv
        import io
        from pm_workbench.core import atomic_io
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["月份", "新增项目", "跟进记录", "关闭项目",
                    "同比新增", "同比跟进"])
        for r in data:
            y = yoy(db, r["ym"])
            w.writerow([r["ym"], r["new"], r["snaps"], r["closed"],
                        y["new"], y["snaps"]])
        if getattr(args, "health", False):
            w.writerow([])
            for row in health_series(db, n):
                w.writerow([row["ym"]] + [c for _l, c in row["buckets"]])
        atomic_io.write_text(args.csv, buf.getvalue(),
                             encoding="utf-8-sig", newline="")
        print(f"已导出：{args.csv}")
    return 0
