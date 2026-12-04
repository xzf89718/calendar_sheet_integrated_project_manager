# -*- coding: utf-8 -*-
# 批量赋值器命令行入口。
#
# 用法：
# python -m pm_workbench.tools.db_assign <xxx.db> --field <列> --value <值> [--yes]
# python -m pm_workbench.tools.db_assign gui [--show-icon|--no-show-icon]   图形界面（品牌图标开关覆盖 ui.show_icon）
#
# 作用域 = 库内全部项目（与 GUI 一致，刻意不做子集选择）。
# 默认只预览不写库；加 --yes 才真正执行。
#
# 铁律：不直接改数据。每个项目生成一条新快照（走跟进方法），
# 赋值动作全程可追溯、可对比、可回溯。

import argparse
from typing import Any
import sys

import pm_workbench.core.db_migrate as db_migrate
from pm_workbench.core.db import Database
import pm_workbench.tools.db_assign.assign_core as core
import pm_workbench.core.console_io as console_io
def _resolve_field(name_or_label: str) -> Any:
    from pm_workbench.core.config import CFG
    cols = [c for c, _h in CFG.display_cols if c != "id"]
    if name_or_label in cols:
        return name_or_label
    for c in cols:
        if CFG.labels.get(c, c) == name_or_label:
            return c
    return None


def main(argv: list[str] | None = None) -> int:
    console_io.enable_utf8()   # Windows 的 Git Bash 里让中文别乱码
    ap = argparse.ArgumentParser(
        prog="db_assign", description="对整个库统一给一列赋值（走快照可回溯）")
    ap.add_argument("db", nargs="?", help="数据库路径")
    ap.add_argument("--field", help="赋值列（字段名或显示名，如 city / 城市）")
    ap.add_argument("--value", default="", help="新值（默认空=清空该列）")
    ap.add_argument("--yes", action="store_true", help="确认执行（默认只预览）")
    argv = list(argv) if argv is not None else sys.argv[1:]
    if argv and argv[0] == "gui":
        from pm_workbench.ui.show_icon import gui_icon_flags, splash_if_wanted
        _on, _off = gui_icon_flags(argv[1:])
        splash_if_wanted(_on, _off)
        import pm_workbench.tools.db_assign.assign_gui as gui
        return gui.run_gui()
    from pm_workbench.ui.show_icon import add_icon_flags, tty_if_wanted
    add_icon_flags(ap)
    args = ap.parse_args(argv)
    tty_if_wanted(args.show_icon, args.no_show_icon)
    if not args.db or not args.field:
        ap.error("需要提供数据库和 --field（或用 gui）")
    field = _resolve_field(args.field)
    if field is None:
        print(f"错误：库里没有「{args.field}」这一列", file=sys.stderr)
        return 1

    db = Database(args.db)
    try:
        pids = core.all_project_ids(db)
        shown = args.value or "(清空)"
        if not args.yes:
            print(f"预览：将对全部 {len(pids)} 个项目赋值："
                  f"{args.field} = {shown}")
            print("不写库。确认无误后加 --yes 执行。")
            return 0
        ok, fails = core.assign_value(db, pids, field, args.value)
    finally:
        db.close()
    msg = f"已赋值 {ok} / {len(pids)} 个项目"
    if fails:
        msg += f"，失败 {len(fails)}：{fails[:3]}"
    print(msg)
    return 0 if not fails else 1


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
