# 任务：文档与 docstring

> 最后核对：2026-12-03（v4.0.0）
> 验证方式：`uv run python scripts/check_docs.py`（期望末行 `all NN files clean`）
> 用途：改 docstring、动 Sphinx 配置、加 `docs/*.rst`、改版本号前必读。
> 只改面向用户的用法说明时去对应包的 `README.md`。
> 相关红线：AGENTS.md ①-6（docstring 硬要求）、①-4（版本三处同步）

## 适用 / 不适用

- 适用：写 / 改 docstring，新增被文档化的模块，动 `docs/conf.py`、
  `scripts/check_docs.py`、`scripts/build_docs.ps1`。
- 不适用：改 `CHANGELOG.md` 条目内容与发版流程（去 [task_release.md](task_release.md)）。

## 变量

- 〔模块名〕：被 `docs/<module>.rst` 的 `.. automodule::` 收录的模块。

## 步骤

1. docstring 用 **Sphinx 原生 reST 风格**（不用 Napoleon / Google 风格）：
   `中文摘要 + 说明 + :param: / :type: / :return: / :rtype:`，`:raises:` 按需。
2. `scripts/check_docs.py` 扫描仓库 `.py`（跳过 tests / docs / build / dist /
   exports / backups / bin / `__pycache__` / `.venv`），报三件事：缺 docstring；
   doc 声明 `:return:` 但函数体没有返回值；函数体有返回值但 doc 没 `:return:`。
3. 新增被文档化模块：写 `docs/<module>.rst`（`.. automodule::`）并登记到
   `docs/index.rst` 的 toctree。
4. 改完跑体检：

```bash
uv run python scripts/check_docs.py
```

> 期望：末行 `all NN files clean`，退出码 `0`；有问题的文件会逐行打印
> `L行号 函数名: 问题描述`。

5. 需要出 HTML 时：

```powershell
pwsh scripts/build_docs.ps1
```

> 期望：先打印 `all NN files clean`，再打印 `done: docs/build/html/index.html`，
> 并自动打开页面（产物在 `docs/build/`，已被 gitignore）。

6. 版本号三处同步：`README.md` 标题、`docs/conf.py` 的 `release`、
   `pyproject.toml` 的 `version`。改完用
   `git diff --stat README.md docs/conf.py pyproject.toml` 确认三处都动了。

## 验收

- [ ] `check_docs` 全绿。
- [ ] 新增模块已在 `docs/index.rst` 登记，`build_docs.ps1` 能构建通过。
- [ ] 若改了版本，三处一致（人工核对 `git diff --stat`）。

## 失败与例外

- `check_docs` 报 `.venv` 里的文件：说明 `SKIP_DIRS` 丢了 `.venv`，补回即可。
- 构建报 `ModuleNotFoundError`：先 `uv sync --group docs`（Sphinx 在 docs 组，
  默认 `uv sync` 不装）。
