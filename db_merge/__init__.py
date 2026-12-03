# -*- coding: utf-8 -*-
"""跨库合并（v5.4.0 起；v5.9.0 加三方合并判定内核）。

- 纯逻辑：`merge_core`（plan / review / approve / apply，target 权威 + 回写同步）
- 判定内核：`judge_core`（共同祖先 / 快进与分叉判定 / 字段级三方比较，纯函数）
- 图形界面：`merge_gui`（python -m db_merge gui）
- 命令行：`python -m db_merge plan|review|approve|apply`
"""

from . import judge_core
from .merge_core import (MergeError, apply_plan, approve_plan, build_plan,
                         load_plan, render_review, save_plan, write_plan)

__all__ = ["MergeError", "apply_plan", "approve_plan", "build_plan",
           "judge_core", "load_plan", "render_review", "save_plan",
           "write_plan"]
