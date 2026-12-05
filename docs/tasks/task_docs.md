# 任务：注释与版本号

> 最后核对：2026-12-05（v6.3.3）
> 验证方式：`uv run mypy .`（期望 `Success: no issues found`）+ 人工核对三层注释与两处版本号
> 用途：写注释、改版本号前必读。改 CLI 参数去 [task_cli.md](task_cli.md)，
> 发版打包去 [task_release.md](task_release.md)。
> 相关红线：AGENTS.md ①-6（注释三层）、①-4（版本两处同步）、①-10（不写废话注释）

## 适用 / 不适用

- 适用：新增文件、新增 class、动版本号。
- 不适用：改业务逻辑本身（去对应任务文件）；改 CHANGELOG 条目（去 task_release）。

## 变量

- 〔X.Y.Z〕：新版本号。
- 〔文件名〕：本次新增 / 改动的 `.py`。

## 步骤

1. **文件级注释**：每个 `.py` 在 `# -*- coding: utf-8 -*-` 之后、import 之前，
   写一段 `#` 注释，固定四段内容：
   - 职责：这个文件负责什么（一句话）；
   - 对外入口：别的模块从这里拿什么（函数 / class / 常量）；
   - 上下游依赖：依赖谁、被谁用；
   - 约束：不能违反的规则（如"不 import tkinter"、"绝不写库"）。
2. **class 级注释**：class 上方写 `#` 注释，写四件事：
   - 用途（一句话）；
   - 构造参数的含义与副作用；
   - 成员方法**分组概览**（如 "CRUD / 查询引擎 / 收藏夹 / 日历取数 / 校验"），
     **不逐方法列举**；
   - 一段典型用法（`with` / 生命周期 / 何时 close）。
3. **函数级**：不写 docstring。只在三种情况下写行内 `#`：
   用户决策与红线（带日期）、非显而易见的设计理由、坑与历史 BUG。
4. **例外只有一个**：**`tests/` 保留 docstring**（用例意图、钉的是哪条用户决策，
   `pytest -v` 会显示）。**`scripts/` 自 v6.0.1 起与源码同标准**——文件头写
   职责/入口/依赖/约束，函数不写 docstring（脚本的用法写进文件头，不是每个函数）。
5. **改版本号**：只改两处——

```bash
grep -n "vX.Y.Z" README.md | head -1
grep -n '^version = "X.Y.Z"' pyproject.toml
```

> 期望：两条命令各命中一行，版本号一致；`uv lock` 会同步 `uv.lock` 里的
> `pm-workbench` 版本（改完记得跑一遍并提交）。

6. **不许写 `# noqa`**（v5.6.0 起）：项目不启用 flake8 / ruff，也没有 lint CI，
   任何 lint 抑制标注都不会被读到，属纯噪音。老代码里残留的已全部删除；
   若将来引入 ruff，用 `ruff check --add-noqa` 重新生成，不要手写。
   `# type: ignore[...]` 不在此列——mypy 真的会读它，且 `warn_unused_ignores`
   会核对，写错就报错。
7. **段标题分隔线**（`# ---------- 项目 ----------`）保留：它是长文件里唯一的
   导航，属"必要注释"。
8. **类型注解**：每个 def 都要有参数注解和返回注解（返回 None 也要写 `-> None`）。
   目标是 **Python 3.10+**：`list[str]` / `str | None` 都可以直接用（项目没有
   `from __future__ import annotations`，所以 3.9 跑不起来——见 AGENTS ①-8）；
   不用 `match` 等 3.10 之后的新语法。注解只为让类型检查器看懂，**不为了注解去改
   实现**；写不干净的地方宁可留空，不写 `cast` 硬凑（项目没有 `mypy.overrides` 表）。

```bash
uv run mypy .
```

> 期望：末行 `Success: no issues found in NN source files`，退出码 0。

## 验收

- [ ] 新增 / 改动文件的文件级与 class 级注释齐备，四段内容都有。
- [ ] 函数体内没有新增 `"""`（`git diff` 自查）。
- [ ] 没有新增 `# noqa`（`grep -rn "noqa" --include=*.py .`，期望只在 `.venv/` 与 `scripts/` 命中）。
- [ ] 改了版本号时两处一致，`uv.lock` 已更新。
- [ ] `uv run mypy .` 全绿；豁免项都在 `[[tool.mypy.overrides]]` 里写明原因。

## 失败与例外

- 需要写"为什么这么绕"时，写行内 `#` + 日期 + 决策来源，别写进文件头（文件头
  只写结构信息）。
- 觉得某 class 需要逐方法说明时，先问是不是职责太杂：优先拆 class，而不是把
  成员清单写成注释。
