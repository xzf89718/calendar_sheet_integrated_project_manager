#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 职责：pm_workbench 的本地一键分析入口——读本文件里的四张任务清单
#   （导出 / 周报 / 饼图 / 时间线），逐行调项目 CLI（python -m ...）。
#   实现拆在 scripts/myanalysis/（common / export_all / weekly / pie / timeline），
#   不 import 项目内部实现。
# 对外入口：main()；参数区 EXPORTS / WEEKLIES / PIES / TIMELINES / OUT_DIR，
#   环境变量 PW_ANA_OUTPUT（输出目录，缺省 <仓库根>/analysis_out）。
# 依赖：myanalysis 五个模块 + 标准库；被调的是 pm_workbench 的各子包。
# 约束：只读为主（导出/周报/分析），改 pm_workbench 的只有 weekly 的清洗那一步；
#   日期小令牌 @today / @today-30d / @today-1m（日历月，同日钳制）可用在
#   where / from / to 的值里，例："start_date=@today-1m~@today" = 过去一个月。
#
# 用法（项目根目录下）：
#   uv run python scripts/runmyanalysis.py
#   PW_ANA_OUTPUT=D:/pm_analysis uv run python scripts/runmyanalysis.py
from pathlib import Path
import os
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

# 输出文件夹：优先取环境变量 PW_ANA_OUTPUT，缺省 <仓库根>/analysis_out
# （同目录还会分 exports/ weekly/ clean/ pie/ timeline/）。
# 不存在时 main() 会问一句要不要建；路径不合法（空串、拿不到绝对路径）直接报错退出。
OUT_DIR = Path(os.environ.get("PW_ANA_OUTPUT") or
               (common.BASE_DIR / "analysis_out"))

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


# 输出目录校验：返回可用的绝对路径，不合法就抛 SystemExit（报错退出，别带病跑）
def _resolve_out(raw):
    text = str(raw).strip()
    if not text:
        raise SystemExit("PW_ANA_OUTPUT 是空的；要么删掉这个环境变量，"
                         "要么给一个目录（如 D:\\pm_analysis）。")
    try:
        out = Path(text).expanduser()
        if not out.is_absolute():          # 相对路径含义随 cwd 漂，不接受
            raise SystemExit(f"输出目录必须是绝对路径：{text}\n"
                             f"  Windows 例：PW_ANA_OUTPUT=D:\\pm_analysis")
        # resolve() 对不存在的路径也能给出规范形式；非法字符/盘符不存在这里会炸
        return out.resolve()
    except OSError as e:
        raise SystemExit(f"输出目录路径不合法：{text}（{e}）") from None


# 目录不存在时问一句要不要建；非交互环境（管道、计划任务）直接拒绝
def _ensure_out(out):
    if out.exists():
        if not out.is_dir():
            raise SystemExit(f"输出目录已被同名文件占用：{out}")
        return
    hint = f"输出目录不存在：{out}\n现在创建吗？[y/N] "
    if not sys.stdin or not sys.stdin.isatty():
        raise SystemExit(f"输出目录不存在：{out}\n"
                         f"（当前不是交互终端，不自动创建）先手动建好，"
                         f"或改 PW_ANA_OUTPUT。")
    if input(hint).strip().lower() not in ("y", "yes"):
        raise SystemExit(f"已取消：输出目录 {out} 不存在。")
    try:
        out.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise SystemExit(f"建不了输出目录 {out}：{e}") from None
    print(f"已创建：{out}")


# 依次跑导出 / 周报 / 饼图 / 时间线；产出全进 OUT_DIR，最后打印清单
def main():
    ctx = _ctx()
    ctx["out"] = _resolve_out(ctx["out"])
    _ensure_out(ctx["out"])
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
