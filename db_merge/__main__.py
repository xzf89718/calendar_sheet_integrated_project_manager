# -*- coding: utf-8 -*-
"""跨库合并命令行入口。

用法：
    python -m db_merge plan    --target A.db --source B.db [--out plan.json]
    python -m db_merge review  <plan.json>
    python -m db_merge approve <plan.json> --all | --only A01,A02 | --skip A03
    python -m db_merge apply   <plan.json>
    python -m db_merge gui     [--target A.db]

规则（务必先读）：
    target 为权威方；source 的最新快照若更新会先写入 target 一条，随后 target
    的整段历史覆盖 source。**source 独有的历史会丢失、source 里的删除会被撤销**。
    forking 可以合并，但会丢失历史，谨慎使用。执行前自动备份两边。

退出码：0 成功 / 1 业务错误 / 2 参数错误。
"""

import argparse
import os
import sys
import tempfile

import db as _db
import db_migrate
from db_merge import merge_core as core

RULE = """\
!! 合并规则（务必先读）
  1. target 为权威方：source 的最新快照若更新，会先写入 target 一条；
  2. 随后 target 的整段历史会覆盖 source——source 独有的历史会被丢弃；
  3. source 里的删除会被撤销（target 还存活的项目会复活）；
  4. 删除相关动作一律列为"冲突"，必须逐条审批；
  5. 执行前自动备份 target 与 source（<库>.backup_YYYYMMDD_HHMMSS.db）。
  forking 可以合并，但会丢失历史，谨慎使用。
"""


def _open(path: str) -> "_db.Database":
    """打开库并返回连接（不存在直接报错，不自动建库）。

    :param path: 库文件路径。
    :type path: str
    :return: 数据库连接。
    :rtype: Database
    :raises core.MergeError: 文件不存在。
    """
    if not os.path.exists(path):
        raise core.MergeError(f"库文件不存在：{path}")
    return _db.Database(path)


def _open_both(args: argparse.Namespace) -> tuple:
    """打开 target 与 source。

    :param args: 命令行参数（需有 target / source）。
    :type args: argparse.Namespace
    :return: (target 连接, source 连接)。
    :rtype: tuple
    """
    return _open(args.target), _open(args.source)


def cmd_plan(args: argparse.Namespace) -> int:
    """生成合并计划（只读）。

    :param args: 命令行参数。
    :type args: argparse.Namespace
    :return: 退出码。
    :rtype: int
    """
    print(RULE)
    t_db, s_db = _open_both(args)
    try:
        plan = core.build_plan(t_db, s_db, target_path=args.target,
                               source_path=args.source)
    finally:
        t_db.close()
        s_db.close()
    out = args.out or core.plan_path_for(args.target)
    json_path, md_path = core.write_plan(plan, out)
    print(f"已生成合并计划：\n  {json_path}\n  {md_path}\n")
    print(core.render_review(plan))
    print(f"\n下一步：python -m db_merge approve {json_path} --all"
          f"（或 --only/--skip 逐条审批）")
    return 0


def cmd_review(args: argparse.Namespace) -> int:
    """打印计划的 Markdown 版本。

    :param args: 命令行参数。
    :type args: argparse.Namespace
    :return: 退出码。
    :rtype: int
    """
    plan = core.load_plan(args.plan)
    print(core.render_review(plan))
    return 0


def cmd_approve(args: argparse.Namespace) -> int:
    """写入审批结果（只改 approve 字段）。

    :param args: 命令行参数。
    :type args: argparse.Namespace
    :return: 退出码。
    :rtype: int
    """
    plan = core.load_plan(args.plan)
    only = [x for x in (args.only or "").split(",") if x]
    skip = [x for x in (args.skip or "").split(",") if x]
    core.approve_plan(plan, all_ok=args.all, only=only, skip=skip)
    core.save_plan(plan, args.plan)
    n_ok = sum(1 for a in plan["actions"] if a["approve"])
    n_no = sum(1 for a in plan["actions"] if a["approve"] is False)
    n_none = sum(1 for a in plan["actions"] if a["approve"] is None)
    print(f"已更新审批：同意 {n_ok}、跳过 {n_no}、未审 {n_none}")
    if n_none:
        print("还有未审动作，apply 会被拒绝。")
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    """按计划执行合并（校验 -> 备份 -> 执行 -> 写结果）。

    :param args: 命令行参数。
    :type args: argparse.Namespace
    :return: 退出码。
    :rtype: int
    """
    plan = core.load_plan(args.plan)
    t_db = _open(plan["target"]["path"])
    s_db = _open(plan["source"]["path"])
    try:
        result = core.apply_plan(plan, t_db, s_db)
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
    """启动图形界面。

    :param args: 命令行参数。
    :type args: argparse.Namespace
    :return: 退出码。
    :rtype: int
    """
    from db_merge import merge_gui
    return merge_gui.run_gui(args.target)


def _build_parser() -> argparse.ArgumentParser:
    """构造命令行解析器。

    :return: ArgumentParser。
    :rtype: argparse.ArgumentParser
    """
    ap = argparse.ArgumentParser(
        prog="db_merge", description="跨库合并（target 权威，source 被覆盖）",
        epilog=RULE, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("plan", help="比对两个库，生成可审批的合并计划（只读）")
    p.add_argument("--target", required=True, help="权威方库路径")
    p.add_argument("--source", required=True, help="被覆盖方库路径")
    p.add_argument("--out", help="计划文件路径（默认放 target 同目录）")
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("review", help="打印计划的 Markdown 版本")
    p.add_argument("plan", help="计划文件")
    p.set_defaults(func=cmd_review)

    p = sub.add_parser("approve", help="写入审批结果（全部/逐条）")
    p.add_argument("plan", help="计划文件")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--all", action="store_true", help="全部同意")
    g.add_argument("--only", help="只同意这些动作 id（逗号分隔）")
    g.add_argument("--skip", help="跳过这些动作 id（逗号分隔）")
    p.set_defaults(func=cmd_approve)

    p = sub.add_parser("apply", help="按计划执行合并")
    p.add_argument("plan", help="计划文件")
    p.set_defaults(func=cmd_apply)

    p = sub.add_parser("gui", help="图形界面")
    p.add_argument("--target", help="默认 target 库路径")
    p.set_defaults(func=cmd_gui)
    return ap


def main(argv: list[str] | None = None) -> int:
    """CLI 入口。

    :param argv: 参数列表（None = sys.argv[1:]）。
    :type argv: list 或 None
    :return: 退出码。
    :rtype: int
    """
    args = _build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (core.MergeError, db_migrate.MigrationError) as e:
        print(f"合并失败：{e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except db_migrate.MigrationError as e:
        print(f"数据库升级失败：{e}", file=sys.stderr)
        sys.exit(1)
