# -*- coding: utf-8 -*-
# 职责：导出任务——按 EXPORTS 配置行逐行调 pm_workbench.ui export，每行一张表，
#   文件名自动命名（嵌筛选摘要），同目录多行互不覆盖。
# 对外入口：run_exports(ctx)。
# 依赖：common（展开令牌、建目录、调 CLI）。
# 约束：一行配置一次调用；输出目录固定为 <out>/exports。
from common import expand_where, mkdir, run, with_on


# 每个 EXPORTS 行都能设：template（模板名）、where（筛选，日期值可用令牌）、
# closed（含已归档项目）
def run_exports(ctx):
    rows = with_on(ctx["exports"])
    if not rows:
        print("EXPORTS 没有开启的行，跳过导出。")
        return
    out = mkdir(ctx["out"], "exports")
    for r in rows:
        label = r.get("name") or "export"
        args = ["pm_workbench.ui", "export", out]
        if r.get("template"):
            args += ["--template", r["template"]]
        for w in r.get("where", []):
            args += ["--where", expand_where(w)]
        if r.get("closed"):
            args.append("--closed")
        run(args, label=f"export:{label}")
