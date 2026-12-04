# -*- coding: utf-8 -*-
"""跨库合并（v5.4.0 起；v5.9.0 加三方合并判定内核；v5.23.0 删掉旧覆盖式）。

- 纯逻辑：`merge_core`（plan / review / approve / apply，三方合并 + 回写同步；
  `check_schema` / `check_pair` 在开库前校对两边的列与 fields.json 是否对得上）
- 判定内核：`judge_core`（共同祖先 / 快进与分叉判定 / 字段级三方比较，纯函数）
- 图形界面：`merge_gui`（python -m pm_workbench.tools.db_merge gui）
- 命令行：`python -m pm_workbench.tools.db_merge plan|review|approve|apply`
"""

from . import judge_core
from .merge_core import (MergeError, apply_plan_3way, approve_plan_3way,
                         build_plan_3way, check_pair, check_schema, load_plan,
                         render_review, save_plan, write_plan)

__all__ = ["MergeError", "apply_plan_3way", "approve_plan_3way",
           "build_plan_3way", "check_pair", "check_schema", "judge_core",
           "load_plan", "render_review", "save_plan", "write_plan"]
