# -*- coding: utf-8 -*-
# 职责：程序入口——参数解析（--view / --check-config / --show-icon）、
#   `--check-config` 的配置自检，以及把 GUI 交给 workbench_ui.app。
#   界面本体的实现在 workbench_ui/app.py（v5.22.0 起分出去），这里不写界面。
# 对外入口：main()；--check-config 的内核 _run_check_config()（GUI 与测试共用）。
# 依赖：config（只读 CFG 摘要）、quick_config.lint_core（配置校验）、
#   workbench_ui.app（GUI，延迟 import——配置坏了不能连累 --check-config）。
# 约束：**不要在这里实现界面**；`python main.py` 这条老命令必须继续可用。

import os
import sys
from typing import TYPE_CHECKING, Any

import pm_workbench.core.console_io as console_io
if TYPE_CHECKING:
    from pm_workbench.core.config import Config

# fields.json 损坏时 CFG 为 None（下面 except 分支）：--check-config 靠它判断要不要
# 打印摘要；GUI 路径在 CFG 为 None 时直接退出，不会走到 workbench_ui.app。
CFG: Any
_CFG_ERR: str | None

try:
    from pm_workbench.core.config import CFG
except ValueError as _cfg_err:
    CFG = None
    _CFG_ERR = str(_cfg_err)
else:
    _CFG_ERR = None

# 三视图模式（v3.2.0）：启动时选定，运行中不切换
VIEWS = ("aggregate", "calendar", "table")


def _resolve_view(cli_view: Any) -> Any:
    if cli_view:
        return cli_view
    if CFG is not None:
        return CFG.default_view
    return "aggregate"


def _print_cfg_summary(out: Any)-> None:
    from pm_workbench.core import diag as _diag
    from pm_workbench.core import diag as _diag
    print("生效配置摘要：", file=out)
    print(f"  产品名: {CFG.product_name}", file=out)
    print(f"  数据库: {CFG.db_name}（fields.json 同目录）", file=out)
    print(f"  字段: {len(CFG.names)} 个；显示列 {len(CFG.display_cols)} 个",
          file=out)
    print(f"  日历模式: {CFG.calendar_mode}；每日条数上限："
          f"聚合 {CFG.cal_ui.get('max_per_day', 1)}"
          f" / 纯日历 {CFG.cal_ui.get('max_per_day_view', 5)}", file=out)
    print(f"  收藏夹: {'开' if CFG.favorites_enabled else '关'}；"
          f"回收站: {'开' if CFG.recycle_bin_enabled else '关'}", file=out)
    print(f"  缺省视图: {CFG.default_view}", file=out)
    print(f"  全文索引: {_diag.fts_status()}", file=out)


def _run_check_config(path: Any = None, out: Any = None) -> Any:
    import json as _json
    out = out or sys.stdout
    if path is None:
        # 与 config.py 相同的锚定规则（这里不能 import config——配置
        # 损坏时 import 它即抛异常，校验器反而拿不到）。本文件在
        # pm_workbench/ 下，往上两级才是"根"（fields.json 在那儿）
        base = os.path.dirname(os.path.abspath(sys.executable)) \
            if getattr(sys, "frozen", False) \
            else os.path.dirname(os.path.dirname(
                os.path.abspath(__file__)))
        path = os.path.join(base, "fields.json")
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        print(f"配置校验未通过：读不到文件\n  {path}\n  {e}", file=out)
        return 1
    # v5.18.0：与启动路径同一口径——语法错与语义错都带"第 N 行"+怎么改。
    # lint_core 对 config 是延迟导入，配置坏了也不会死在 import 上。
    from pm_workbench.tools.quick_config import lint_core
    result = lint_core.check_text(text, path)
    if not result["ok"]:
        print(f"配置校验未通过：{len(result['issues'])} 处问题", file=out)
        lines = text.splitlines()
        for issue in result["issues"]:
            block = lint_core.format_issue(issue, lines)
            print("  - " + block.replace("\n", "\n    "), file=out)
        return 1
    print("配置校验通过：fields.json 无错误", file=out)
    if CFG is not None:
        _print_cfg_summary(out)
    return 0


def _show_icon_splash(ms: Any = 3000)-> None:
    from pm_workbench.ui.show_icon import gui_splash
    gui_splash(ms=ms)


# 自检：给客户/售后用的"一条命令看健康状态"，只读，不建库不启界面
def _run_selfcheck(out: Any = None) -> Any:
    from pm_workbench.core import diag
    out = out or sys.stdout
    if CFG is None:
        print("自检未通过：fields.json 读不出来", file=out)
        print(_CFG_ERR or "", file=out)
        return 1
    problems, notes = diag.selfcheck()
    print(f"自检：{CFG.product_name}", file=out)
    for line in notes:
        print(f"  · {line}", file=out)
    if problems:
        print("", file=out)
        print(f"发现 {len(problems)} 个问题：", file=out)
        for line in problems:
            print(f"  ! {line}", file=out)
        print("", file=out)
        print("把上面这段（或 logs/ 里的错误日志）发给作者可加速定位。",
              file=out)
        return 1
    print("", file=out)
    print("自检通过：没有发现问题。", file=out)
    return 0


# --doctor：把诊断信息打包成 zip，打印路径（客户发一个文件就够）
def _run_doctor(out: Any = None) -> Any:
    from pm_workbench.core import diag
    path = diag.write_doctor_bundle(out)
    if path is None:
        print("诊断包生成失败：日志目录不可写", file=sys.stderr)
        return 1
    print("诊断包已生成：")
    print(f"  {path}")
    print(f"（里面有自检、最近 3 个错误日志、配置摘要、库结构；"
          f"只含计数与结构，不含业务行内容）")
    return 0


# 单 exe 分发（v6.15.0）：打包后只有一个可执行文件，靠第一个参数选工具。
#   pm_workbench.exe            → 主窗口（等同 gui）
#   pm_workbench.exe gui        → 主窗口
#   pm_workbench.exe db_copy …  → 该工具的命令行（“gui” 作为它自己的子参数照旧可用）
# 打包时快捷方式就指向 "pm_workbench.exe <工具> gui"。
TOOLS = {
    "db_copy": "pm_workbench.tools.db_copy.__main__",
    "db_append": "pm_workbench.tools.db_append.__main__",
    "db_split": "pm_workbench.tools.db_split.__main__",
    "db_assign": "pm_workbench.tools.db_assign.__main__",
    "db_recycled": "pm_workbench.tools.db_recycled.__main__",
    "db_merge": "pm_workbench.tools.db_merge.__main__",
    "db_analysis": "pm_workbench.tools.db_analysis.__main__",
    "weekreport_clean": "pm_workbench.tools.weekreport_clean.__main__",
    "quick_config": "pm_workbench.tools.quick_config.__main__",
    "db_migrate": "pm_workbench.core.db_migrate.__main__",
    "mail": "pm_workbench.tools.mail.__main__",
    "ui": "pm_workbench.ui.__main__",
}


def _dispatch(argv: list) -> "int | None":
    if not argv or argv[0] in ("gui", "--gui"):
        return None                      # 交给下面的主窗口流程
    name, rest = argv[0], argv[1:]
    mod = TOOLS.get(name)
    if mod is None:
        return None                      # 不认识的参数交给主程序自己解析
    import importlib
    from pm_workbench.core import errors
    fn = importlib.import_module(mod).main
    return errors.run_main(fn, rest)


def main(argv: Any = None)-> None:
    console_io.enable_utf8()   # Windows 的 Git Bash 里让中文别乱码
    raw = list(sys.argv[1:] if argv is None else argv)
    rc = _dispatch(raw)
    if rc is not None:
        raise SystemExit(rc)
    if raw and raw[0] in ("gui", "--gui"):
        raw = raw[1:]                    # 去掉 gui 再按主程序参数解析
    argv = raw
    import argparse
    parser = argparse.ArgumentParser(
        prog="main.py",
        description="日历表格聚合项目跟进工作台")
    parser.add_argument(
        "--view", choices=VIEWS, default=None,
        help="启动视图：aggregate(聚合,默认) / calendar(仅日历) / "
             "table(仅表格)；缺省读 fields.json 的 ui.default_view")
    parser.add_argument(
        "--show-icon", dest="show_icon", action="store_true",
        help="GUI：启动前在屏幕中央显示品牌图标 3 秒（闪屏，透明底）；"
             "CLI（如 --check-config）：先打印终端图标（不停顿）再执行"
             "命令；强制开，覆盖 ui.show_icon")
    parser.add_argument(
        "--no-show-icon", dest="no_show_icon", action="store_true",
        help="强制关闭品牌闪屏（覆盖 fields.json 的 ui.show_icon）")
    parser.add_argument(
        "--check-config", action="store_true",
        help="只校验 fields.json，不建库、不启动 GUI；"
             "退出码 0=通过 1=有错误（警告打印不计）")
    parser.add_argument(
        "--doctor", action="store_true",
        help="把自检、日志、配置摘要、库结构打成一个 zip（发给作者最省事）；"
             "不建库、不启动 GUI；退出码 0=已生成 1=生成失败")
    parser.add_argument(
        "--out", default=None, metavar="ZIP",
        help="配合 --doctor：指定输出 zip 路径（缺省 logs/doctor-<时间>.zip）")
    parser.add_argument(
        "--selfcheck", action="store_true",
        help="自检：目录可写 / 日志目录 / 数据库版本 / 可选依赖，"
             "不建库、不启动 GUI；退出码 0=没发现问题 1=有问题")
    args = parser.parse_args(argv)
    if args.check_config:
        # v3.7.2：CLI 命令同样接图标开关——终端图标先播（行流输出、
        # 不停顿），随后立即执行原命令。fields.json 损坏时 config
        # 导入即抛错，开关无裁决意义，跳过图标走下方错误清单。
        try:
            from pm_workbench.ui.show_icon import tty_if_wanted
            tty_if_wanted(args.show_icon, args.no_show_icon)
        except ValueError:
            pass
        raise SystemExit(_run_check_config())
    if args.doctor:
        raise SystemExit(_run_doctor(args.out))
    if args.selfcheck:
        raise SystemExit(_run_selfcheck())
    if CFG is None:
        # fields.json 损坏：与校验器同源的错误清单，不弹窗、不建库
        print(_CFG_ERR, file=sys.stderr)
        raise SystemExit(1)
    from pm_workbench.ui import theme
    theme.bootstrap()                 # 闪屏也是 Tk 窗口：DPI 感知要在它之前声明
    from pm_workbench.ui.show_icon import gui_splash, resolve_show_icon
    if resolve_show_icon(args.show_icon, args.no_show_icon,
                         CFG.show_icon):
        gui_splash()
    from pm_workbench.ui.app import run as run_app
    run_app(view=_resolve_view(args.view))


if __name__ == "__main__":
    main()
