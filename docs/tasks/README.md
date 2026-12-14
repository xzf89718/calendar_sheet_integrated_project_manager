# 任务文件（docs/tasks）索引与写法

> 最后核对：2026-12-14（v6.30.0）
> 验证方式：本文件为索引类，验收"不适用"；文件与 `AGENTS.md` ④ 的索引双向一致
> 用途：放 `AGENTS.md` 之外的一切——实现机制、脚本参数、测试名、命令序列、
> 某个任务的完整步骤。不适用时回 [AGENTS.md](../../AGENTS.md)。

## 文件清单

| 文件 | 覆盖范围 |
|------|----------|
| [task_data_model.md](task_data_model.md) | 表结构、快照语义、零值 / 空串 / None 红线、回收站、库路径锚定 |
| [task_db_migrations.md](task_db_migrations.md) | 库结构版本账本、加迁移步骤的规矩、golden 库 |
| [task_fields_config.md](task_fields_config.md) | `fields.json` 结构、`CFG` 派生视图、import 时冻结绑定、配置校验 |
| [task_cli.md](task_cli.md) | 各子命令集、参数约定、退出码、字段名、uuid 前缀、图标开关 |
| [task_testing.md](task_testing.md) | 测试分层、`conftest` 打桩、GUI 用例规矩、双平台、已知失败 |
| [task_docs.md](task_docs.md) | 注释三层（文件 / class / 函数）、版本两处 |
| [task_config.md](task_config.md) | 配置体系：两类内容、quick_config 分工、configcheck |
| [task_pr_discipline.md](task_pr_discipline.md) | PR 纪律：分支形态、自检清单、返工记录 |
| [task_docs_maintenance.md](task_docs_maintenance.md) | AGENTS 与 task 的维护规矩（本目录怎么长） |
| [task_release.md](task_release.md) | 版本规则、CHANGELOG 写法、打包与部署 |
| [task_mail.md](task_mail.md) | 邮件模块：发信 / 收信 / 远程两命令 / 日报零项目信息 / 流水账 |
| [task_gui_theme.md](task_gui_theme.md) | GUI 现代化：主题层、DPI、控件构造器、分批范围与结构红线 |
| [task_pitfalls.md](task_pitfalls.md) | 历史 BUG、踩过的坑、排查顺序 |
| [error-codes.md](error-codes.md) | 错误码表：`UserError(code=...)`、`[CODE]` 显示约定、现有码与待补码 |

## 骨架（每个文件统一）

```text
# 任务：<名字>
> 最后核对：YYYY-MM-DD（版本）
> 验证方式：<自动测试用例 / 只读命令 + 期望 / 人工核对物>
> 用途：一句话；并写明"不适用"时该去哪个文件
> 相关红线：AGENTS.md ①-N / ②-某行

## 适用 / 不适用
## 变量（〔方括号〕区，执行前替换）
## 步骤（每个命令后跟 `> 期望：…`）
## 验收（可勾选；索引类写"不适用"也要保留这一节）
## 失败与例外（走哪条红线、找谁裁决）
```

## 三条硬规矩

1. **单一真相**：同一句话只写在一处。细节归 task 文件，`AGENTS.md` 只引用；
   两个文件都写 = 将来必然口径漂移。
2. **命令必须带期望**：没有 `> 期望：…` 的命令块等于无法判断成败，不许出现。
3. **文案可判真假**：禁用"适当 / 必要时 / 合理 / 尽量 / 酌情 / 按需"，
   换成明确条件与阈值。

## 验收

- 不适用（索引类）。
- 自查：新增 / 改名 task 文件后，`AGENTS.md` ④ 的表格与本节文件清单都已更新。
