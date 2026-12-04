#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 职责：pm_workbench 的本地一键分析入口——读本文件里的四张任务清单
#   （导出 / 周报 / 饼图 / 时间线），逐行调项目 CLI（python -m ...）。
#   实现拆在 scripts/myanalysis/（common / export_all / weekly / pie / timeline），
#   不 import 项目内部实现。
# 对外入口：main()；参数区 EXPORTS / WEEKLIES / PIES / TIMELINES / OUT_DIR。
# 依赖：myanalysis 五个模块 + 标准库；被调的是 pm_workbench 的各子包。
# 约束：只读为主（导出/周报/分析），改 pm_workbench 的只有 weekly 的清洗那一步；
#   日期小令牌 @today / @today-30d / @today-1m（日历月，同日钳制）可用在
#   where / from / to 的值里，例："start_date=@today-1m~@today" = 过去一个月。
#
# 用法（项目根目录下）：uv run python scripts/runmyanalysis.py
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent          # scripts/
PKG = HERE / "myanalysis"                        # scripts/myanalysis/
sys.path.insert(0, str(PKG))

import common
import export_all
import pie
import timeline
import weekly

# ============================ 参数区（只改这里） ============================

# 输出文件夹（自动创建；内部分 exports/ weekly/ clean/ pie/ timeline/）
OUT_DIR = Path(r"D:\pm_analysis")

# ---- 任务清单 1：导出（每行 = 一张 xlsx，文件名自动命名互不覆盖）--------
# 模板名 = fields.json templates 里的 name；留空 = 缺省模板（全选）。
# where = 筛选，形如 "manufacturer=厂家A" / "status=跟进中"；
#       日期字段支持 起~止 区间，可用 @today 令牌。
# closed = True 含已归档项目（默认只看进行中）。
EXPORTS = [
    {"name": "厂家A全量", "template": "全选",
     "where": ["manufacturer=厂家A"], "closed": True},
    # 过去一个月新增（@today-1m 令牌，永久有效不用每月改）
    {"name": "厂家A近一月新增", "template": "全选",
     "where": ["manufacturer=厂家A", "start_date=@today-1m~@today"],
     "closed": True},
    {"name": "厂家A跟进中", "template": "全选",
     "where": ["manufacturer=厂家A", "status=跟进中"], "closed": False},
    {"name": "厂家AUnder Negotiation", "template": "全选",
     "where": ["manufacturer=厂家A", "milestone=Under negotiation"],
     "closed": False},
    {"name": "厂家A成单", "template": "全选",
     "where": ["manufacturer=厂家A", "status=成单"], "closed": True},
    {"name": "厂家A关闭", "template": "全选",
     "where": ["manufacturer=厂家A", "status=关闭"], "closed": True},
]

# ---- 任务清单 2：周报（date/plan 留 None = 本周一~日 / 下周一~日）------
# clean = True 导出后顺手出清洗版到 clean/。
WEEKLIES = [
    {"name": "本周周报", "date_from": None, "date_to": None,
     "plan_from": None, "plan_to": None, "clean": True},
]

# ---- 任务清单 3：饼图（db_analysis pie 接口全开放）----------------------
# fields = 字段英文 name 列表，可多个（一字段一 PNG）
# closed / date_field / last / from / to / top 与 CLI 一一对应；
# last("1m"/"6m"/"1y") 与 from/to 二选一；png/dump 控制产出。
PIES = [
    {"name": "状态分布", "fields": ["status"],
     "where": ["manufacturer=厂家A"], "closed": True,
     "date_field": None, "last": None, "from": None, "to": None,
     "top": 9, "png": True, "dump": True},
    {"name": "城市分布近一年", "fields": ["city"],
     "where": [], "closed": True,
     "date_field": None, "last": "1y", "from": None, "to": None,
     "top": 9, "png": True, "dump": True},
]

# ---- 任务清单 4：时间线（db_analysis timeline 接口全开放）---------------
# split = 分章（逾期未跟进/待跟进/未排跟进/已关闭）；
# sort = 章内排序（字段名或 diff=日差），desc = 降序；
# add = 追加日期列 [{"col": 字段, "plot": "line"/"spot", "color": "#RRGGBB"}]
TIMELINES = [
    {"name": "厂家A分章", "where": ["manufacturer=厂家A"],
     "split": True, "sort": None, "desc": False, "add": []},
    {"name": "全量按日差", "where": [],
     "split": False, "sort": "diff", "desc": True, "add": []},
]

# ===========================================================================


# 把四张任务清单收成一次运行的上下文：{"out": Path, "exports": ..., ...}
def _ctx():
    return {
        "out": Path(OUT_DIR).expanduser(),
        "exports": EXPORTS,
        "weeklies": WEEKLIES,
        "pies": PIES,
        "timelines": TIMELINES,
    }


# 依次跑导出 / 周报 / 饼图 / 时间线；产出全进 OUT_DIR，最后打印清单
def main():
    ctx = _ctx()
    ctx["out"].mkdir(parents=True, exist_ok=True)
    print(f"输出文件夹：{ctx['out']}")
    print(f"项目根：{common.BASE_DIR}")

    export_all.run_exports(ctx)
    weekly.run_weeklies(ctx)
    pie.run_pies(ctx)
    timeline.run_timelines(ctx)

    print("\n=== 完成，产出文件：")
    for p in sorted(ctx["out"].rglob("*")):
        if p.is_file():
            print(f"  {p.relative_to(ctx['out'])}")


if __name__ == "__main__":
    main()
