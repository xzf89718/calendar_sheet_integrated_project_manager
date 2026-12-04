# -*- coding: utf-8 -*-
# 职责：提交前的大文件体检——列出将要入库的、超过阈值的文件（只读，从不改/删文件）。
#   默认只看暂存区（git diff --cached，即"这次 commit 会进仓库的东西"），
#   --all 改看整个工作树里被 git 跟踪的文件；阈值单位 MiB。
# 对外入口：main()（退出码 0 = 干净，1 = 有超限需人工审核，2 = 参数错误）。
# 依赖：标准库 + git 命令（不在仓库里时 git_lines 返回空列表，不炸）。
# 约束：发现超限必须停下交用户审核，不许自动提交或自动删除。
import argparse
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_LIMIT_MIB = 1.0


# 跑一条 git 命令，按行返回输出；git 不存在或返回非零都给空列表（调用方按"没文件"处理）
def git_lines(*args):
    try:
        out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True,
                             text=True, check=False)
    except OSError:
        return []
    if out.returncode != 0:
        return []
    return [ln for ln in out.stdout.splitlines() if ln.strip()]


# 待检查的相对路径：scan_all=True 取所有被跟踪的文件，否则只取暂存区的新增/修改
def target_files(scan_all):
    if scan_all:
        return git_lines("ls-files")
    listed = git_lines("diff", "--cached", "--name-only", "--diff-filter=ACMR")
    return [p for p in listed if os.path.isfile(os.path.join(ROOT, p))]


# 挑出超过阈值的文件，按大小降序：[（相对路径, 字节数）, ...]
def oversized(paths, limit_bytes):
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
