# 任务：PR 纪律（分支、合并、验证）

> 开 PR、合并、或"我说这个 PR 可以合了"之前，先读这页。AGENTS ⑩ 是这条的一句话版本。

## 1. 唯一合法形态

```
feat/* | fix/* | docs/* | chore/*  ──►  main
```

**任何"分支 → 分支"的 PR 都不要开**（堆叠 PR）。Gitee 的合并会把提交留在被堆叠的
分支上，不进 master，事后还得再开一个 PR 把落点补正。

## 2. 已经因此返工的记录（2026-12-06）

| PR | 错误 | 后果 |
|---|---|---|
| !61 | 我推完最后一个 commit 你才合，合的是旧头 | 4 个 commit 掉队，得开 !62 补 |
| !75 | base 写成 `feat/next-four`（堆叠） | 合并落在那条分支上，主分支没拿到 v6.16.0 |
| !77 | 同上，又犯一次 | PR 被关掉重开（!76/!83） |

结论：**每次开 PR 前确认 base 是 `master`，合并后用 `merge-base` 核一遍**。

## 3. 开 PR 前的自检清单

```bash
git fetch origin
git log --oneline origin/master..HEAD        # 领先几个 commit，内容对不对
git status --porcelain                     # 工作区必须干净
git merge-tree --write-tree origin/master HEAD >/dev/null && echo 无冲突
uv run mypy . && uv run python -m pytest tests/ -q
```

PR 描述里写清：**改了什么 / 为什么 / 验证方式和数字 / 没做什么**。
数字要能复现（命令贴出来），不要写"应该更快"。

## 4. 什么时候说"可合并"

只有同时满足才说：

1. `git rev-parse HEAD` = `git ls-remote origin <分支>`（本地=远程=PR head）
2. PR 的 `base` 是 `master`（API 查，不靠记忆）
3. `origin/master..HEAD` 的提交数与描述一致，没有掉队/夹带
4. 门禁在**当前 HEAD** 上真的跑过（不是"上一次跑过"）
5. 工作区干净

缺一条就说明缺哪条，不要说"可以合了"。

## 5. 合并之后

```bash
git fetch origin && git merge-base --is-ancestor <head> origin/master && echo "确实进 master 了"
```

没进就是落点错了（见 §2），别假设"应该会"。

## 6. 分支收尾

- 合完即删分支（本地 + 远端），长命分支上继续堆功能迟早出现两份打架的历史
- 需要多步的改动：**上一个合进 master 之后**再从最新 master 切下一个分支
