# -*- coding: utf-8 -*-
# 职责：兼容壳——真正的实现在 pm_workbench/core/config_rules.py（v5.24.0 起）。
# 对外入口：与实现完全同名，老的 `import config_rules` / `from config_rules import X` 照旧可用。
# 依赖：pm_workbench.core.config_rules。
# 约束：只做转发，不写逻辑；S4 把调用方全改成 pm_workbench.* 之后本文件删除。

# 运行时把 sys.modules 里的名字直接指到实现模块：这样 `import config_rules` 得到的
# 就是真模块对象，测试里 monkeypatch `config_rules.CFG` 这类模块级状态才打得进去
# （下面那几行 import 只为让 mypy 看到名字，运行时用不到）。
import sys as _sys

from pm_workbench.core import config_rules as _impl

_sys.modules[__name__] = _impl

from pm_workbench.core.config_rules import *   # 公开名全量转发
