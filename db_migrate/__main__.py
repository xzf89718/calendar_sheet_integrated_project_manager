# -*- coding: utf-8 -*-
# 职责：兼容壳——`python -m db_migrate status|upgrade` 仍可用，
#   实现在 pm_workbench/core/db_migrate/__main__.py（v5.24.0 起）。
# 对外入口：main()（测试与脚本按 `from db_migrate import __main__ as cli` 用它）。
# 依赖：pm_workbench.core.db_migrate.__main__。
# 约束：只做转发，不写逻辑；S4 之后本文件删除。

import sys

from pm_workbench.core.db_migrate.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
