# -*- coding: utf-8 -*-
# 多库追加器命令行入口。
#
# 用法：
# python -m pm_workbench.tools.db_append <target.db> <src.db> [src2.db...]   依次全部追加
# python -m pm_workbench.tools.db_append gui [--show-icon|--no-show-icon]                   图形界面
#
# 只新增：目标库已有数据不会被修改或删除；快照时间/内容原样保留，
# 当前状态指向时间最新的一条。重复执行会产生重复项目（追加语义）。
# 前提：所有库使用同一份 fields.json（团队统一格式）。

import argparse
import os
import sys

import pm_workbench.core.db_migrate as db_migrate
from pm_workbench.core.db import Database
import pm_workbench.tools.db_append.append_core as core
import pm_workbench.core.console_io as console_io
def main(argv: list[str] | None = None) -> int:
    console_io.enable_utf8()   # Windows 的 Git Bash 里让中文别乱码
    ap = argparse.ArgumentParser(
        prog="db_append", description="多个源库依次全部追加进目标库")
    ap.add_argument("target", nargs="?", help="目标库路径（合并进这里）")
    ap.add_argument("sources", nargs="*", help="源库路径（可多个）")
    argv = list(argv) if argv is not None else sys.argv[1:]
    if argv and argv[0] == "gui":
        from pm_workbench.ui.show_icon import gui_icon_flags, splash_if_wanted
        _on, _off = gui_icon_flags(argv[1:])
        splash_if_wanted(_on, _off)
        import pm_workbench.tools.db_append.append_gui as gui
        return gui.run_gui()
    from pm_workbench.ui.show_icon import add_icon_flags, tty_if_wanted
    add_icon_flags(ap)
    args = ap.parse_args(argv)
    tty_if_wanted(args.show_icon, args.no_show_icon)
    if not args.target or not args.sources:
        ap.error("需要提供目标库和至少一个源库（或用 gui）")

    abs_target = os.path.abspath(args.target)
    t = Database(args.target)
    dbs = []
    try:
        for p in args.sources:
            if os.path.abspath(p) == abs_target:
                print(f"错误：源库与目标库是同一个文件：{p}", file=sys.stderr)
                return 1
            d = Database(p)
            ok, msg = core.check_compatible(d, t)
            if not ok:
                print(f"配置不一致：{p}\n{msg}", file=sys.stderr)
                return 1
            dbs.append(d)
        n_p, n_s, details = core.append_sources(t, dbs)
    except Exception as e:
        print(f"追加失败：{e}", file=sys.stderr)
        return 1
    finally:
        for d in dbs:
            d.close()
        t.close()
    for name, p, s in details:
        print(f"  {name}：+{p} 项目 / +{s} 快照")
    print(f"合计追加 {n_p} 个项目、{n_s} 条快照。")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except db_migrate.NeedMigration as e:
        # v5.20.0：本模块只提示、不迁移——告诉用户去哪儿升级，库一个字节不动
        print(db_migrate.hint(e), file=sys.stderr)
        sys.exit(1)
    except db_migrate.MigrationError as e:
        print(f"数据库升级失败：{e}", file=sys.stderr)
        sys.exit(1)
