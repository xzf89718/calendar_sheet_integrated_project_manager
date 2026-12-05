# -*- coding: utf-8 -*-
# 职责：打包收尾——把版本、构建时间、自检结果写进 dist/README.txt（UTF-8 中文）。
#   与 build_exe.ps1 配套：PowerShell 脚本保持纯 ASCII，中文文案放这里。
# 对外入口：main()（`python scripts/build_note.py <自检输出文件>`）。
# 依赖：标准库。
# 约束：只写 dist/README.txt；版本从 pyproject.toml 读。
import os
import re
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def version() -> str:
    with open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8") as f:
        m = re.search(r'^version = "([0-9.]+)"', f.read(), re.M)
    return m.group(1) if m else "unknown"


def main(argv: "list | None" = None) -> int:
    args = list(argv) if argv is not None else sys.argv[1:]
    check = ""
    if args and os.path.exists(args[0]):
        with open(args[0], encoding="utf-8", errors="replace") as f:
            check = f.read().strip()
    lines = [f"pm_workbench v{version()}",
             f"构建时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}",
             "", "自检结果：", check or "（未采集）", "",
             "把整个文件夹拷走即可使用；fields.json 与 .db 放同一目录。"]
    out = os.path.join(ROOT, "dist", "README.txt")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\r\n") as f:
        f.write("\n".join(lines) + "\n")
    print(f"written {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
