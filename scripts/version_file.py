# -*- coding: utf-8 -*-
# 职责：给 PyInstaller 生成 Windows 版本资源文件（exe 右键"属性"里能看到版本号）。
# 对外入口：main()（`python scripts/version_file.py <输出路径>`，版本从 pyproject 读）。
# 依赖：标准库。
# 约束：只写指定的那个文件；版本号只从 pyproject.toml 取，不写死。
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

TEMPLATE = """VSVersionInfo(
  ffi=FixedFileInfo(filevers=({v}), prodvers=({v}), mask=0x3f, flags=0x0,
                    OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('080404b0', [
      StringStruct('CompanyName', 'Ken'),
      StringStruct('FileDescription', 'pm_workbench'),
      StringStruct('FileVersion', '{version}'),
      StringStruct('InternalName', 'pm_workbench'),
      StringStruct('OriginalFilename', 'sales_pm.exe'),
      StringStruct('ProductName', '日历表格聚合项目跟进工作台'),
      StringStruct('ProductVersion', '{version}'),
      StringStruct('LegalCopyright', 'MIT (c) 2026 Ken')])]),
    VarFileInfo([VarStruct('Translation', [2052, 1200])])
  ]
)
"""


def read_version() -> str:
    with open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8") as f:
        m = re.search(r'^version = "([0-9.]+)"', f.read(), re.M)
    if not m:
        raise SystemExit("pyproject.toml 里找不到 version")
    return m.group(1)


def render(version: str) -> str:
    parts = (version.split(".") + ["0", "0", "0", "0"])[:4]
    v = ", ".join(parts)
    return TEMPLATE.replace("{v}", v).replace("{version}", version)


def main(argv: "list | None" = None) -> int:
    out = (list(argv) if argv is not None else sys.argv[1:])
    target = out[0] if out else os.path.join("build", "version_info.txt")
    version = read_version()
    os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
    with open(target, "w", encoding="utf-8", newline="\n") as f:
        f.write(render(version))
    print(f"已生成版本资源：{target}（v{version}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
