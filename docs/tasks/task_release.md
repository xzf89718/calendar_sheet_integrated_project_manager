# 任务：发版本与打包

> 最后核对：2026-12-05（v6.3.3）
> 验证方式：人工核对两处版本号 + `uv run python -m pytest tests/ -q` 基线
> 用途：发版、写 CHANGELOG、打包 exe 前必读。
> 写注释 / 改版本号时去 [task_docs.md](task_docs.md)。
> 相关红线：AGENTS.md ①-4（版本两处同步）、②-5（PR 而非直推 master）

## 适用 / 不适用

- 适用：定版本号、写 `CHANGELOG.md`、打包 `dist/`、发布说明。
- 不适用：日常功能提交（不需要动版本号时）。

## 变量

- 〔X.Y.Z〕：新版本号。
- 〔测试结果〕：形如 `546 passed / 2 skipped`（以实际全量为准，差异要在 PR 里解释）。

## 步骤

1. 定版本号，规则：**修复动第三位，功能动第二位，结构动第一位**
   （结构 = 工程结构 / 数据模型 / 工具链，例：测试基建 v3.0.0、uv 迁移 v4.0.0）。
2. 写 `CHANGELOG.md` 条目（放在文件头部，紧跟版本规则说明）：

```text
- **vX.Y.Z**（YYYY-MM-DD，一句话主题）
  - 改了什么 + 为什么（能对应到具体文件 / 行为）
  - 测试结果：NN 测试通过 / M skipped
```

> 期望：条目里有"为什么"和测试结果，不是纯功能罗列。

3. 两处版本同步：

```bash
grep -n "vX.Y.Z" README.md | head -1
grep -n '^version = "X.Y.Z"' pyproject.toml
```

> 期望：两条命令各命中一行，版本号一致；再跑 `uv lock` 让 `uv.lock` 里的
> `pm-workbench` 版本跟上。

4. 验证（交付前全量）：

```bash
uv run python -m pytest tests/ -q
uv run python main.py --check-config
```

> 期望：pytest 末行 `546 passed / 2 skipped`；`--check-config` 退出码 `0`。

5. 打包（可选）：

```powershell
uv sync --group exe
pwsh ./scripts/build_exe.ps1
```

> 期望：打印 `=== Done ===`，`dist/` 下有 `pm_workbench.exe`（GUI 用 `pm_workbench.exe <工具> gui`）、`README.txt`、
> `db_append.exe`、`weekreport_clean.exe`、`db_assign.exe`、`db_split.exe`
> 与 `fields.json` 共 7 个文件。

6. 发布流程：`feature/*` 或 `vX.Y.Z` 分支 → PR → 人审核合并（不直推 `master`）。

## 验收

- [ ] `CHANGELOG.md` 条目含原因与测试结果。
- [ ] 三处版本号一致。
- [ ] 交付验证三条命令全部通过。
- [ ] `dist/` 内容与上面 7 个文件一致（打了包才需要）。

## 失败与例外

- 打包报 `ModuleNotFoundError: windows_toasts`：`uv sync --group exe` 后再打包。
- 打包报权限 / 被杀软拦截：把 `dist/` 加入白名单后重跑（`scripts/build_exe.ps1` 尾部有提示）。
- 版本只改了一处：README 头与 pyproject 两处必须同步（AGENTS.md ①-4）。
