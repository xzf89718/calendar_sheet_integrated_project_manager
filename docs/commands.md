# 命令速查：装一次 setup，之后打一个字就能用

这个工作台不是一个窗口程序就完了——**13 个命令**（Windows 另有 `build_exe`）覆盖"整理数据、出报告、出文档、升级库"
这些窗口里不太好做的事。装好依赖后跑一次 setup，它们就变成一字命令，在任何目录下都能敲。

```powershell
# Windows（PowerShell）
powershell -ExecutionPolicy ByPass -File scripts/setup.ps1
```

```bash
# macOS / Linux（bash）
bash scripts/setup.sh
```

跑完会把命令写进仓库的 `bin/` 并加进 PATH（Windows 是 `bin\*.cmd`，Linux/macOS 另在
`~/.local/bin` 建软链）。**重开一个终端**就能用；以后换了 Python 环境或挪了文件夹，
再跑一次 setup 即可。

不想跑 setup 也行——每条命令都有等价的完整写法：
`db_copy --help` ≡ `uv run python -m pm_workbench.tools.db_copy --help`。

## 一、每天都用（先记这三条）

| 命令 | 干什么 | 例子 |
|---|---|---|
| `workbench_ui` | 打开主界面（等同 `uv run python main.py`） | `workbench_ui` |
| `workbench_ui due` | 一眼看"今天/本周/逾期该跟进谁" | `workbench_ui due`、`workbench_ui due --json` |
| `db_migrate` | 库结构升级（新版打开旧库会提示该跑它）；`reindex` 按配置重建全文索引 | `db_migrate status`、`db_migrate upgrade sales_pm.db`、`db_migrate reindex sales_pm.db` |

`due` 是每天开工最快的一眼：逾期 → 今天 → 本周 → 未排期，四档按日期算，不用翻日历。
要喂给别的脚本或手机端就加 `--json`。

`db_migrate` 是**唯一会改库结构的入口**——主程序、各工具发现旧库只会提示"去哪儿迁移"，
不会偷着改。它先备份再动，失败自动回滚。

`reindex` 不改结构、不碰快照数据，两种情况用：① 改了 `fields.json` 的
`search.fts_fields`（FTS5 索引表的列在建表那刻固定，`upgrade` 帮不上忙）；
② 索引缺行（v6.19.2 起 `db_copy` / `db_append` / 回收站恢复会自动补，
但更早的库要手动跑一次）。`db_migrate status`、`--doctor` 与
`quick_config check --db` 发现列不一致或缺行时会提示它。

## 二、整理数据（窗口里做起来麻烦的那几种）

| 命令 | 干什么 | 例子 |
|---|---|---|
| `db_copy` | 把源库的项目（含全部历史）复制/追加进目标库 | `db_copy sales_pm.db 客户A.db --all`<br>`db_copy src.db dst.db <项目id>...` |
| `db_append` | 多个源库依次全部追加进目标库 | `db_append main.db 一月.db 二月.db` |
| `db_split` | 按某列取值把库拆成多个文件（按人、按区、按年归档） | `db_split sales_pm.db --key city`<br>`db_split sales_pm.db --key city --preview`（只看不写） |
| `db_assign` | 给整库的某一列统一赋值（走快照，可回溯） | `db_assign sales_pm.db --field city --value 北京 --yes`<br>不加 `--yes` 只预览 |
| `db_recycled` | 看回收站、恢复、彻底删 | `db_recycled sales_pm.db`<br>`db_recycled sales_pm.db --restore <id>` |
| `db_merge` | **跨库三方合并**：先出中间文件给人审，批准后才动库 | 见下面四条 |

`db_merge` 是这批里唯一"必须人过一遍"的，四步走：

```bash
db_merge check  --target A.db --source B.db    # 能不能合（列与 fields.json 对不对得上）
db_merge plan   --target A.db --source B.db    # 产出 *.json + *.md 两个中间文件（只读）
db_merge approve A.merge.json ...              # 在 md 里逐条裁决后写进 json
db_merge apply  A.merge.json                   # 真正写库
```

裁决时三选一：取 target / 取 source / 手填第三值。**删除一律算冲突**，不会自动生效。

## 三、出报告

| 命令 | 干什么 | 例子 |
|---|---|---|
| `db_analysis` | 分布饼图 / 项目时间线 / 卡方检验（全部只读） | `db_analysis pie --field 阶段`<br>`db_analysis timeline --split`<br>`db_analysis health`（跟进健康度）<br>`db_analysis stats`（周期统计）<br>`db_analysis funnel`（阶段漏斗）<br>`db_analysis trend`（趋势与环比）<br>`db_analysis chi2 --row city --col status` |
| `weekreport_clean` | 周报 xlsx 清洗（去掉非真实当日跟进的行） | `weekreport_clean preview 本周.xlsx`（只看）<br>`weekreport_clean clean 本周.xlsx` |
| `runmyanalysis` | **一键跑批**：四张任务清单（导出/周报/饼图/时间线）写在脚本头部，改完直接跑 | `runmyanalysis` |
| `mail` | 待跟进摘要邮件（独立模块）：`init` 生成 `mail.json`、`config` 直接写、`dry-run` 只看正文、`serve` 常驻每天发 | `mail init`　`mail test`　`mail send`　`mail schedule install` |

`runmyanalysis` 是给"每周固定要出那几张表"准备的：参数写在
`scripts/runmyanalysis.py` 的头部参数区，一行一个任务，支持 `@today` / `@today-1m`
这类日期令牌。产物目录用环境变量 `PW_ANA_OUTPUT` 指定（不存在会问你是否创建）。

## 四、出文档

| 命令 | 干什么 | 例子 |
|---|---|---|
| `build_manual` | 把仓库里所有 README / 手册汇编成**一本 PDF** | `build_manual`（产出 `docs/manual.pdf`） |

清单在 `scripts/manual_pdf.json`：`documents` 按顺序各成一章，页面尺寸、字号、目录、
封面、页码、图片都在同一份 JSON 里调。改完清单再跑一次就行。

- `build_manual --check`：只校验清单与源文件在不在，不生成
- `build_manual --list`：按顺序打印章节
- `build_manual --out 别处.pdf`：换个输出路径

生成的 PDF 是**生成物，不入库**（`docs/manual.pdf` 已在 `.gitignore`）；
想发给别人直接拷这个文件。

## 五、改配置

| 命令 | 干什么 | 例子 |
|---|---|---|
| `quick_config` | `fields.json` 的检查器与图形编辑器 | `quick_config check`<br>`quick_config gui`<br>`quick_config init`<br>`quick_config explain city`<br>`quick_config upgrade`（老配置补全） |

它做的四件事：`check` 体检（带行号，指出哪个键坏了，还能顺带预检库列）、
`explain` 解释某个字段或顶层键、`gui` 图形化改字段（多行、必填、列宽这些属性都能改，
保存前校验并备份）、`init` 生成一份 `template_fields.json` 模板。

注意：**新增字段不会自动补列**。启动时会提示缺哪几列，按提示跑一次
`db_migrate upgrade` 补上（会先备份）。

## 六、打包（只有 Windows）

| 命令 | 干什么 | 例子 |
|---|---|---|
| `build_exe` | PyInstaller 打出 `dist/` 里那套 exe | 先 `uv sync --group exe`，再 `build_exe` |

打包脚本本体是 `scripts/build_exe.ps1`（PowerShell），`build_exe` 只是转调它。

## 完整参数与细节

每条命令都带 `--help`，写清了每个开关。文档里的细节：

- 界面、日历/列表手势、CLI 全功能：`pm_workbench/ui/README.md`
- 每个工具的来龙去脉：`pm_workbench/tools/<模块>/README.md`
- 脚本本身（setup 怎么装、清单怎么写）：`scripts/README.md`
- `fields.json` 逐条配置：`FIELDS-CONFIG.md`
