# -*- coding: utf-8 -*-
# 周期统计（v6.12.0）：本周 vs 上周的新增/跟进/关闭 + 客户维度 TOP + 月度趋势。
# 对外入口：run(db, args)；纯计算 parts()、compute() 可单测，验收靠与 SQL 手查对账。
import sys
from datetime import date, timedelta
from typing import Any


def _week_bounds(today: date) -> tuple:
    monday = today - timedelta(days=today.weekday())
    return monday, monday + timedelta(days=6)


def _count(db: Any, sql: str, args: tuple = ()) -> int:
    return int(db.conn.execute(sql, args).fetchone()[0] or 0)


def compute(db: Any, today: "date | None" = None) -> dict:
    from pm_workbench.core.config import CFG
    today = today or date.today()
    mon, sun = _week_bounds(today)
    prev_mon, prev_sun = mon - timedelta(days=7), mon - timedelta(days=1)
    d1, d2 = mon.isoformat(), sun.isoformat()
    p1, p2 = prev_mon.isoformat(), prev_sun.isoformat()

    def new_between(a: str, b: str) -> int:
        return _count(db, "SELECT COUNT(*) FROM projects "
                          "WHERE date(created_at) BETWEEN ? AND ?", (a, b))

    def snaps_between(a: str, b: str) -> int:
        return _count(db, "SELECT COUNT(*) FROM snapshots "
                          "WHERE date(snapshot_at) BETWEEN ? AND ?", (a, b))

    def closed_between(a: str, b: str) -> int:
        return _count(db, "SELECT COUNT(*) FROM projects "
                          "WHERE status = 'closed' AND "
                          "date(created_at) BETWEEN ? AND ?", (a, b))

    money = None
    for f in CFG.fields:
        if f.get("type") == "float":
            money = f["name"]
            break
    top_customers: list = []
    if money:
        rows = db.conn.execute(f"""
            SELECT trim(cur.customer) AS name, COUNT(*) AS n,
                   COALESCE(SUM(cur.{money}), 0) AS amount
            FROM projects p JOIN snapshots cur ON cur.id = p.current_id
            WHERE p.status = 'open' AND COALESCE(cur.customer, '') <> ''
            GROUP BY trim(cur.customer)
            ORDER BY n DESC, amount DESC LIMIT 10""").fetchall()
        top_customers = [(r["name"], int(r["n"]), float(r["amount"]))
                         for r in rows]
    months = db.conn.execute("""
        SELECT substr(snapshot_at, 1, 7) AS ym, COUNT(*) AS n
        FROM snapshots GROUP BY ym ORDER BY ym DESC LIMIT 6""").fetchall()
    return {"week": (d1, d2), "prev": (p1, p2),
            "this": {"new": new_between(d1, d2), "snaps": snaps_between(d1, d2),
                     "closed": closed_between(d1, d2)},
            "last": {"new": new_between(p1, p2), "snaps": snaps_between(p1, p2),
                     "closed": closed_between(p1, p2)},
            "money": money, "top": top_customers,
            "months": [(r["ym"], int(r["n"])) for r in months]}


def _delta(now: int, before: int) -> str:
    if now == before:
        return "持平"
    return f"{'+' if now > before else ''}{now - before}"


def run(db: Any, args: Any) -> int:
    data = compute(db)
    d1, d2 = data["week"]
    p1, p2 = data["prev"]
    print(f"本周 {d1} ~ {d2}（对比上周 {p1} ~ {p2}）")
    for key, label in (("new", "新增项目"), ("snaps", "跟进记录"),
                       ("closed", "关闭项目")):
        now, before = data["this"][key], data["last"][key]
        print(f"  {label}：{now}（上周 {before}，{_delta(now, before)}）")
    if data["top"]:
        print(f"\n客户 TOP（按项目数，金额取 {data['money']}）：")
        for name, n, amount in data["top"]:
            print(f"  {n:3d} 个  {amount:>12,.0f}  {name}")
    if data["months"]:
        print("\n月度跟进量（近 6 个月）：")
        for ym, n in data["months"]:
            print(f"  {ym}  {n:5d}  {'█' * min(30, n)}")
    return 0
