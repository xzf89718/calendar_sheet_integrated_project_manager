# -*- coding: utf-8 -*-
"""提交前大文件体检：列出将要入库的、超过阈值的文件。

默认只看**暂存区**（`git diff --cached`），即"这次 commit 会进仓库的东西"；
`--all` 改看整个工作树里被 git 跟踪的文件。

用法：:

    uv run python scripts/check_big_files.py              # 暂存区，阈值 1 MiB
    uv run python scripts/check_big_files.py --all         # 已跟踪文件
    uv run python scripts/check_big_files.py --limit 2     # 阈值 2 MiB

阈值单位是 MiB（1048576 字节）。只读检查，从不改文件、从不删文件。

退出码：0 = 没有超限文件；1 = 有超限文件（需人工审核后再决定是否提交）；
2 = 参数错误。
"""
import argparse
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_LIMIT_MIB = 1.0


def git_lines(*args):
    """跑一条 git 命令，按行返回输出。

    :param args: 传给 git 的参数（不含 "git" 本身）。
    :type args: str
    :return: 去空行后的输出行列表；命令失败时返回空列表。
    :rtype: list
    """
    try:
        out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True,
                             text=True, check=False)
    except OSError:
        return []
    if out.returncode != 0:
        return []
    return [ln for ln in out.stdout.splitlines() if ln.strip()]


def target_files(scan_all):
    """列出待检查的相对路径（仓库根为基准）。

    :param scan_all: True = 所有被 git 跟踪的文件；False = 仅暂存区新增/修改的文件。
    :type scan_all: bool
    :return: 相对路径列表。
    :rtype: list
    """
    if scan_all:
        return git_lines("ls-files")
    listed = git_lines("diff", "--cached", "--name-only", "--diff-filter=ACMR")
    return [p for p in listed if os.path.isfile(os.path.join(ROOT, p))]


def oversized(paths, limit_bytes):
    """挑出超过阈值的文件。

    :param paths: 相对仓库根的路径列表。
    :type paths: list
    :param limit_bytes: 阈值（字节）。
    :type limit_bytes: int
    :return: [(相对路径, 字节数), ...]，按字节数降序。
    :rtype: list
    """
    hits = []
    for rel in paths:
        full = os.path.join(ROOT, rel)
        try:
            size = os.path.getsize(full)
        except OSError:
            continue
        if size > limit_bytes:
            hits.append((rel, size))
    hits.sort(key=lambda x: x[1], reverse=True)
    return hits


def main():
    """CLI 入口：打印超限文件清单，0 = 干净，1 = 有超限。

    :return: 0 = 没有超限文件；1 = 有超限文件需要人工审核。
    :rtype: int
    """
    ap = argparse.ArgumentParser(description="提交前大文件体检（只读）")
    ap.add_argument("--all", action="store_true",
                    help="检查所有被 git 跟踪的文件（默认只查暂存区）")
    ap.add_argument("--limit", type=float, default=DEFAULT_LIMIT_MIB,
                    metavar="MIB", help="阈值，单位 MiB，默认 1")
    args = ap.parse_args()
    if args.limit <= 0:
        print("--limit 必须大于 0", file=sys.stderr)
        return 2

    limit_bytes = int(args.limit * 1024 * 1024)
    scan_all = args.all
    files = target_files(scan_all)
    hits = oversized(files, limit_bytes)
    scope = "已跟踪文件" if scan_all else "暂存区"
    print(f"检查范围：{scope}，共 {len(files)} 个文件，阈值 "
          f"{args.limit:g} MiB")
    if not hits:
        print("通过：没有超限文件")
        return 0
    print(f"发现 {len(hits)} 个超限文件（停下，交用户审核，不要直接 commit / push）：")
    for rel, size in hits:
        print(f"  {size / 1048576:6.2f} MiB  {rel}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
