# -*- coding: utf-8 -*-
# 职责：runmyanalysis 流水线的公共件——调项目 CLI、展开 where 里的日期令牌、
#   过滤行开关、建输出目录、探测可选依赖。
# 对外入口：run() / expand_where() / with_on() / mkdir() / has_matplotlib()，
#   BASE_DIR（项目根）。
# 依赖：仅标准库；调用的 CLI 是 pm_workbench 的各子包（子进程方式）。
# 约束：子进程一律以项目根为 cwd、强制 UTF-8 管道；本文件不改任何业务数据。
import calendar
import os
import re
import subprocess
import sys
from datetime import date, timedelta
from importlib.util import find_spec
from pathlib import Path

# 项目根（fields.json / 数据库同目录）。顺序与 config.resolve_base_dir 一致：
# PW_HOME → 当前目录里若有 fields.json 就用它 → 否则脚本往上三级（仓库根）。
def _resolve_base() -> Path:
    env = os.environ.get("PW_HOME")
    if env:
        return Path(env).expanduser().resolve()
    cwd = Path.cwd()
    if (cwd / "fields.json").exists():
        return cwd
    return Path(__file__).resolve().parents[2]


BASE_DIR = _resolve_base()

_TOKEN = re.compile(r"^@today(-(\d+)([dm]))?$")


# @today / @today-30d / @today-1m → YYYY-MM-DD；其余原样。
# 日历月回推按同日钳制（如 3-31 一个月前 = 2-28），月底不会溢出到下个月
def _expand_token(tok):
    t = tok.strip()
    m = _TOKEN.match(t)
    if not m:
        return tok
    today = date.today()
    if not m.group(2):
        return today.isoformat()
    n = int(m.group(2))
    if m.group(3) == "d":
        return (today - timedelta(days=n)).isoformat()
    year, month = today.year, today.month - n
    while month <= 0:
        month += 12
        year -= 1
    day = min(today.day, calendar.monthrange(year, month)[1])
    return date(year, month, day).isoformat()


# 展开 where 值里的日期令牌，支持 起~止 区间两侧各自展开：
# "start_date=@today-1m~@today" → "start_date=2026-10-16~2026-11-16"
def expand_where(w):
    key, _, val = w.partition("=")
    if "~" in val:
        a, _, b = val.partition("~")
        val = f"{_expand_token(a)}~{_expand_token(b)}"
    else:
        val = _expand_token(val)
    return f"{key}={val}"


# 只留 on 不为 False 的配置行（on 缺省 = True）
def with_on(rows):
    return [r for r in rows if r.get("on", True)]


# 在 out_dir 下建子目录（连带父目录，幂等）
def mkdir(out_dir, name):
    p = Path(out_dir) / name
    p.mkdir(parents=True, exist_ok=True)
    return p


# Windows 管道默认编码随控制台代码页（GBK 常见），中文输出会乱码/解码炸；
# 强制子进程 stdout/stderr 走 UTF-8
def _env():
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    return env


# 调一次项目 CLI：args = ['pm_workbench.ui', 'export', ...]（python -m 之后的部分）。
# 以项目根为 cwd；check=True（默认）非零退出即 SystemExit 中止流水线，
# check=False 只警告继续（周报清洗这类"数据状态"型失败用后者）
def run(args, label=None, check=True):
    label = label or " ".join(str(a) for a in args[:2])
    cmd = [sys.executable, "-m"] + [str(a) for a in args]
    print(f"\n--- [{label}] {' '.join(cmd)}")
    p = subprocess.run(cmd, cwd=str(BASE_DIR), capture_output=True, env=_env())
    out = p.stdout.decode("utf-8", errors="replace").strip()
    err = p.stderr.decode("utf-8", errors="replace").strip()
    if out:
        print(out)
    if err:
        print(err, file=sys.stderr)
    if p.returncode != 0:
        if check:
            raise SystemExit(f"[{label}] 失败（退出码 {p.returncode}），流水线中止。")
        print(f"[{label}] 退出码 {p.returncode}（警告，流水线继续）")
    return p


# 饼图 PNG 的可选依赖探测：缺 matplotlib 时调用方降级为只出计数 CSV
def has_matplotlib():
    return find_spec("matplotlib") is not None
