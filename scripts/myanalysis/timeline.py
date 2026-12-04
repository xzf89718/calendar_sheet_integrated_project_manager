# -*- coding: utf-8 -*-
# 职责：时间线任务——按 TIMELINES 配置行逐行调
#   pm_workbench.tools.db_analysis timeline，每行写出一个 HTML 整页（只读）。
# 对外入口：run_timelines(ctx)。
# 依赖：common（展开令牌、建目录、调 CLI）。
# 约束：一行配置一次调用；输出目录固定为 <out>/timeline。
from common import expand_where, mkdir, run, with_on


# 每个 TIMELINES 行都能设这些键：where（日期值可用 @today/@today-1m）、
# split（按 逾期未跟进/待跟进/未排跟进/已关闭 分章）、sort（章内排序字段或
# diff=日差，缺省按 diff 升序）、desc（降序）、add（额外日期列：
# {"col": 字段, "plot": "line"/"spot", "color": "#RRGGBB"}，color 空则走内置轮盘）
def run_timelines(ctx):
    rows = with_on(ctx["timelines"])
    if not rows:
        print("TIMELINES 没有开启的行，跳过时间线。")
        return
    out = mkdir(ctx["out"], "timeline")
    for r in rows:
        label = r.get("name") or "timeline"
        args = ["pm_workbench.tools.db_analysis", "timeline"]
        for w in r.get("where", []):
            args += ["--where", expand_where(w)]
        if r.get("split"):
            args.append("--split")
        if r.get("sort"):
            args += ["--sort", r["sort"]]
        if r.get("desc"):
            args.append("--desc")
        for a in r.get("add", []):
            args += ["--add-col", a["col"]]
            if a.get("plot"):
                args += ["--add-plot", a["plot"]]
            if a.get("color"):
                args += ["--add-colors", a["color"]]
        args += ["--path", out]
        run(args, label=f"timeline:{label}")
