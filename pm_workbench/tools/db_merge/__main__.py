# -*- coding: utf-8 -*-
"""跨库合并命令行入口（v5.12.0：三方合并）。

用法：
    python -m pm_workbench.tools.db_merge check   --target A.db --source B.db [--fields fields.json]
    python -m pm_workbench.tools.db_merge plan    --target A.db --source B.db [--out plan.json]
    python -m pm_workbench.tools.db_merge review  <plan.json>
    python -m pm_workbench.tools.db_merge approve <plan.json> [--all]
                                        [--only DEL-01,DEL-02] [--skip DEL-01]
                                        [--take-target FLD-01] [--take-source FLD-02]
                                        [--set FLD-03=135 ...]
    python -m pm_workbench.tools.db_merge apply   <plan.json>
    python -m pm_workbench.tools.db_merge gui     [--target A.db]

规则（务必先读）：
    先按快照的父子关系判断：一边落后就快进；两边都改过就生成**合并快照**
    （两个父：target 原 HEAD + source 原 HEAD），随后两个库同步成一致。
    **历史不会丢**：source 独有的进展作为合并快照的第二父保留下来。
    删除一律算冲突，必须逐条裁决；执行前自动备份两个库。

退出码：0 成功 / 1 业务错误 / 2 参数错误。
"""

import argparse
import os
import sys
import tempfile
from typing import Any

import pm_workbench.core.db as _db
import pm_workbench.core.db_migrate as db_migrate
from pm_workbench.tools.db_merge import merge_core as core
import pm_workbench.core.console_io as console_io
RULE = """\
!! 合并规则（务必先读）
  1. 先看快照的父子关系：一边落后就"快进"，不产生合并快照；
  2. 两边都改过（分叉）时生成合并快照，它有两个父：
     第一父 = target 原 HEAD，第二父 = source 原 HEAD；
  3. 随后两个库同步成一致——source 独有的进展作为第二父保留，历史不会丢；
  4. 删除一律算冲突，必须逐条裁决（数据安全第一）；
  5. 字段冲突逐字段裁决：取 target / 取 source / 手工填第三值；
  6. 执行前自动备份 target 与 source（<库>.backup_YYYYMMDD_HHMMSS.db）。
"""


# 开库：plan/review 一律只读（mode=ro，不补列、不写 user_version），
# 只有真正执行的 apply 才用读写模式
def _open(path: str, readonly: bool = False) -> "_db.Database":
    if not os.path.exists(path):
        raise core.MergeError(f"库文件不存在：{path}")
    return _db.Database(path, readonly=readonly)


def _open_both(args: argparse.Namespace, readonly: bool = False) -> tuple:
    return (_open(args.target, readonly),
            _open(args.source, readonly))


def _load_cfg(path: "str | None") -> Any:
    if not path:
        return None
    from pm_workbench.core.config import Config
    try:
        return Config(path=path)
    except ValueError as e:
        raise core.MergeError(
            f"这份 fields.json 用不了（{path}）：{e}") from e


# 能不能合，先看列：两个库文件里有没有 fields.json 要求的列（名字与类型）。
# 必须**在开库之前**做——Database 开库会按配置补列，补完就查不出缺列了。
# --fields 给一次 = 两边共用一份；给两次 = target 一份、source 一份。
def _schema_problems(args: argparse.Namespace) -> list:
    cfgs = [_load_cfg(x) for x in (args.fields or [])]
    if len(cfgs) > 2:
        raise core.MergeError(
            "--fields 最多给两次：一次（两边共用）或两次（各一份）")
    cfg_t = cfgs[0] if cfgs else None
    cfg_s = cfgs[1] if len(cfgs) > 1 else None
    return core.check_pair(args.target, args.source, cfg_t, cfg_s)


def cmd_check(args: argparse.Namespace) -> int:
    problems = _schema_problems(args)
    if problems:
        print("不能合并：库结构与 fields.json 对不上", file=sys.stderr)
        for line in problems:
            print(f"  - {line}", file=sys.stderr)
        print("处理办法：换成建库时那两份 fields.json（--fields 依次给 "
              "target、source 各一份）；确实要合并，先把两边对齐。",
              file=sys.stderr)
        return 1
    print(f"可以合并：{os.path.basename(args.target)} 与 "
          f"{os.path.basename(args.source)} 都有 fields.json 要求的列")
    return 0


def cmd_plan(args: argparse.Namespace) -> int:
    problems = _schema_problems(args)
    if problems:
        raise core.MergeError(
            "两个库的结构与 fields.json 对不上，不能合并：\n  - "
            + "\n  - ".join(problems))
    print(RULE)
    t_db, s_db = _open_both(args, readonly=True)
    try:
        plan = core.build_plan_3way(t_db, s_db, target_path=args.target,
                                    source_path=args.source)
    finally:
        t_db.close()
        s_db.close()
    out = args.out or core.plan_path_for(args.target)
    json_path, md_path = core.write_plan(plan, out)
    print(f"已生成合并计划：\n  {json_path}\n  {md_path}\n")
    print(core.render_review(plan))
    left = core.unresolved_actions(plan)
    if left:
        print(f"\n还有 {len(left)} 条需要裁决：{'、'.join(left)}")
        print(f"看完 md 后：python -m pm_workbench.tools.db_merge approve {json_path} ...")
    else:
        print(f"\n没有冲突，可以直接执行：python -m pm_workbench.tools.db_merge apply {json_path}")
    return 0


def cmd_review(args: argparse.Namespace) -> int:
    plan = core.load_plan(args.plan)
    print(core.render_review(plan))
    return 0


def cmd_approve(args: argparse.Namespace) -> int:
    plan = core.load_plan(args.plan)
    core.approve_plan_3way(
        plan, all_ok=args.all, only=args.only, skip=args.skip,
        take_target=args.take_target, take_source=args.take_source,
        sets=args.set)
    core.save_plan(plan, args.plan)
    left = core.unresolved_actions(plan)
    n_auto = sum(1 for a in plan["actions"] if a["auto"])
    print(f"已更新裁决：自动动作 {n_auto} 条（无需裁决）、"
          f"待裁决 {len(left)} 条")
    if left:
        print(f"还没裁决：{'、'.join(left)}")
    else:
        print("全部裁决完成，可以 apply。")
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    plan = core.load_plan(args.plan)
    t_db = _open(plan["target"]["path"])
    s_db = _open(plan["source"]["path"])
    try:
        result = core.apply_plan_3way(plan, t_db, s_db)
    finally:
        t_db.close()
        s_db.close()
    result_path = args.plan[:-5] + ".result.json" \
        if args.plan.endswith(".json") else args.plan + ".result.json"
    import json
    with open(result_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"合并完成：执行 {len(result['done'])} 项、跳过 "
          f"{len(result['skipped'])} 项")
    print(f"  target 备份：{result['backup_target']}")
    print(f"  source 备份：{result['backup_source']}")
    print(f"  结果文件：{result_path}")
    return 0


def cmd_gui(args: argparse.Namespace) -> int:
    from pm_workbench.tools.db_merge import merge_gui
    return merge_gui.run_gui(args.target)


def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="db_merge",
        description="跨库合并（三方合并：快进 / 合并快照 / 回写同步）",
        epilog=RULE, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("check", help="只校对两个库的列与 fields.json 是否对得上")
    p.add_argument("--target", required=True, help="主库路径")
    p.add_argument("--source", required=True, help="被合并进来的库路径")
    p.add_argument("--fields", action="append", metavar="JSON",
                   help="用这份 fields.json 校对；给两次 = target、source 各一份"
                        "（默认用本程序自己那份）")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("plan", help="比对两个库，生成可裁决的合并计划（只读）")
    p.add_argument("--target", required=True, help="主库路径")
    p.add_argument("--source", required=True, help="被合并进来的库路径")
    p.add_argument("--out", help="计划文件路径（默认放 target 同目录）")
    p.add_argument("--fields", action="append", metavar="JSON",
                   help="用这份 fields.json 校对列；给两次 = target、source 各一份"
                        "（默认用本程序自己那份）")
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("review", help="打印计划的 Markdown 版本")
    p.add_argument("plan", help="计划文件")
    p.set_defaults(func=cmd_review)

    p = sub.add_parser("approve", help="写裁决结果（可组合多个参数）")
    p.add_argument("plan", help="计划文件")
    p.add_argument("--all", action="store_true",
                   help="同意所有非字段冲突（字段冲突仍要单独裁决）")
    p.add_argument("--only", help="同意这些动作 id（逗号分隔）")
    p.add_argument("--skip", help="跳过这些动作 id（逗号分隔）")
    p.add_argument("--take-target", dest="take_target",
                   help="字段冲突取 target 的值（逗号分隔的 id）")
    p.add_argument("--take-source", dest="take_source",
                   help="字段冲突取 source 的值（逗号分隔的 id）")
    p.add_argument("--set", action="append", metavar="ID=值",
                   help="字段冲突手工填第三值，可重复：--set FLD-03=135")
    p.set_defaults(func=cmd_approve)

    p = sub.add_parser("apply", help="按计划执行合并")
    p.add_argument("plan", help="计划文件")
    p.set_defaults(func=cmd_apply)

    p = sub.add_parser("gui", help="图形界面")
    p.add_argument("--target", help="默认 target 库路径")
    p.set_defaults(func=cmd_gui)
    return ap


def main(argv: "list[str] | None" = None) -> int:
    console_io.enable_utf8()   # Windows 的 Git Bash 里让中文别乱码
    args = _build_parser().parse_args(argv)
    try:
        return args.func(args)
    except db_migrate.NeedMigration as e:
        print(db_migrate.hint(e), file=sys.stderr)
        return 1
    except (core.MergeError, db_migrate.MigrationError) as e:
        print(f"合并失败：{e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except db_migrate.NeedMigration as e:
        print(db_migrate.hint(e), file=sys.stderr)
        sys.exit(1)
    except db_migrate.MigrationError as e:
        print(f"数据库升级失败：{e}", file=sys.stderr)
        sys.exit(1)
