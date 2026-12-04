# -*- coding: utf-8 -*-
# 职责：饼图任务——按 PIES 配置行逐行调 pm_workbench.tools.db_analysis pie
#   （只读分析，绝不写库）；matplotlib 缺失时自动降级为只出计数 CSV。
# 对外入口：run_pies(ctx)。
# 依赖：common（展开令牌、建目录、调 CLI、探测 matplotlib）。
# 约束：一行配置一次调用；字段为空的行跳过，不猜。
from common import expand_where, has_matplotlib, mkdir, run, with_on


# 每个 PIES 行都能设这些键：fields（英文 name，可多个，一字段一张图）、
# where（"city=某城市"，日期值可用 @today/@today-1m）、closed（含已归档）、
# date_field（区间作用列，缺省 snapshot_at）、last（1m/6m/1y）、
# from / to（明确日期窗）、top（段数上限，缺省 9）、png / dump（出图 / 计数 CSV）
def run_pies(ctx):
    rows = with_on(ctx["pies"])
    if not rows:
        print("PIES 没有开启的行，跳过饼图。")
        return
    out = mkdir(ctx["out"], "pie")
    no_mpl = not has_matplotlib()
    if no_mpl:
        print("（未安装 matplotlib，PNG 自动降级为只出计数 CSV；"
              "uv sync --extra plot 后自动恢复）")
    for r in rows:
        label = r.get("name") or "pie"
        fields = [f for f in r.get("fields", []) if f]
        if not fields:
            print(f"[{label}] fields 为空，跳过本行。")
            continue
        args = ["pm_workbench.tools.db_analysis", "pie"]
        for f in fields:
            args += ["--field", f]
        for w in r.get("where", []):
            args += ["--where", expand_where(w)]
        if r.get("closed"):
            args.append("--closed")
        if r.get("date_field"):
            args += ["--date-field", r["date_field"]]
        if r.get("last"):
            args += ["--last", r["last"]]
        else:
            if r.get("from"):
                args += ["--from", r["from"]]
            if r.get("to"):
                args += ["--to", r["to"]]
        if r.get("top"):
            args += ["--top", str(r["top"])]
        if r.get("png", True) and not no_mpl:
            args += ["--png", out]
        if r.get("dump", True):
            args += ["--dump", out]
        run(args, label=f"pie:{label}")
