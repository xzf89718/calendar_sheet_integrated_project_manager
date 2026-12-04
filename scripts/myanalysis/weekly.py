# -*- coding: utf-8 -*-
# 职责：周报任务——按 WEEKLIES 配置行逐行调 pm_workbench.ui weekly 导出周报；
#   该行 clean=True 时，顺手对它刚导出的最新 xlsx 跑
#   pm_workbench.tools.weekreport_clean，结果落在 <out>/clean/<原名>_cleaned.xlsx。
# 对外入口：run_weeklies(ctx)。
# 依赖：common（建目录、调 CLI）、pathlib。
# 约束：清洗对"无历史变动"的库会以退出码 1 拒绝写出——那是数据状态不是脚本
#   错误，所以那一步 check=False，永不中止流水线。
from pathlib import Path

from common import mkdir, run, with_on


# 每个 WEEKLIES 行都能设：date_from / date_to（跟进区间）、
# plan_from / plan_to（计划区间）、clean（导出后是否顺手清洗）
def run_weeklies(ctx):
    rows = with_on(ctx["weeklies"])
    if not rows:
        print("WEEKLIES 没有开启的行，跳过周报。")
        return
    for r in rows:
        label = r.get("name") or "weekly"
        out = mkdir(ctx["out"], "weekly")
        args = ["pm_workbench.ui", "weekly", out]
        for flag, key in (("--date-from", "date_from"),
                          ("--date-to", "date_to"),
                          ("--plan-from", "plan_from"),
                          ("--plan-to", "plan_to")):
            if r.get(key):
                args += [flag, r[key]]
        run(args, label=f"weekly:{label}")

        if not r.get("clean"):
            continue
        # 取本行刚导出的那一份（按 mtime 排序取最后）
        srcs = sorted(out.glob("*.xlsx"), key=lambda p: p.stat().st_mtime)
        if not srcs:
            print("weekly/ 里没有 xlsx，跳过清洗。")
            continue
        src = srcs[-1]
        dst_dir = mkdir(ctx["out"], "clean")
        run(["pm_workbench.tools.weekreport_clean", "clean", src, "-o",
             dst_dir / f"{Path(src).stem}_cleaned.xlsx"],
            label=f"clean:{label}", check=False)
