# -*- coding: utf-8 -*-
# 库复制器命令行入口。
#
# 用法：
# python -m pm_workbench.tools.db_copy <A.db> <B.db> <pid...>   把 A 库选中的项目复制到 B 库
# python -m pm_workbench.tools.db_copy <A.db> <B.db> --all      复制 A 库全部项目
# python -m pm_workbench.tools.db_copy gui [--show-icon|--no-show-icon]   图形界面（A/B 对照视图）
#
# 只新增：B 库已有数据不会被修改或删除；项目与快照在 B 库获得全新 id，
# 快照时间与内容原样保留（含完整历史）。

import argparse
import sys

import pm_workbench.core.db_migrate as db_migrate
from pm_workbench.core.db import Database
import pm_workbench.tools.db_copy.copy_core as core
import pm_workbench.core.console_io as console_io
def main(argv: list[str] | None = None) -> int:
    console_io.enable_utf8()   # Windows 的 Git Bash 里让中文别乱码
    ap = argparse.ArgumentParser(
        prog="db_copy", description="把源库项目（含全部历史）追加到目标库")
    ap.add_argument("src", nargs="?", help="源库 A 路径")
    ap.add_argument("dst", nargs="?", help="目标库 B 路径")
    ap.add_argument("pids", nargs="*", type=str, help="要复制的项目 id")
    ap.add_argument("--all", action="store_true", help="复制全部项目")
    argv = list(argv) if argv is not None else sys.argv[1:]
    if argv and argv[0] == "gui":
        from pm_workbench.ui.show_icon import gui_icon_flags, splash_if_wanted
        _on, _off = gui_icon_flags(argv[1:])
        splash_if_wanted(_on, _off)
        import pm_workbench.tools.db_copy.copy_gui as gui
        return gui.run_gui()
    from pm_workbench.ui.show_icon import add_icon_flags, tty_if_wanted
    add_icon_flags(ap)
    args = ap.parse_args(argv)
    tty_if_wanted(args.show_icon, args.no_show_icon)
    if not args.src or not args.dst:
        ap.error("需要提供源库和目标库（或用 gui）")
    if not args.all and not args.pids:
        ap.error("需要指定项目 id，或 --all 复制全部")

    db_a = Database(args.src)
    db_b = Database(args.dst)
    try:
        ok, msg = core.check_compatible(db_a, db_b)
        if not ok:
            print(f"配置不一致：{msg}", file=sys.stderr)
            return 1
        if args.all:
            pids = [r["id"] for r in core.list_projects(db_a)]
        else:
            # v6.3.3：项目 id 允许只写前几位（uuid 前 8 位就够定位）
            pids = [db_a.resolve_project_id(p) for p in args.pids]
        n_p, n_s = core.copy_projects(db_a, db_b, pids)
    except Exception as e:
        print(f"复制失败（已整体回滚）：{e}", file=sys.stderr)
        return 1
    finally:
        db_a.close()
        db_b.close()
    print(f"已复制 {n_p} 个项目、{n_s} 条快照到 {args.dst}"
          f"（B 库原有数据未动）。")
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
