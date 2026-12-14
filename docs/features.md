# 功能总览：从零基础到熟练

本文是 [README](../README.md) 的展开版，讲"这软件具体长什么样、每天怎么用"。
安装与排障见 [user-guide.md](user-guide.md)，字段配置见
[FIELDS-CONFIG.md](../FIELDS-CONFIG.md)，命令行与界面手势细节见
[pm_workbench/ui/README.md](../pm_workbench/ui/README.md)。

## 主窗口：三块

<img src="../figure/main_window.png" alt="主窗口：上日历、中按钮行、下项目列表">

- **上半：日历**——跟进表模式显示开始/跟进/关闭等日期（默认绿/蓝/红），
  周报模式显示追加记录（紫）
- **中间：按钮行**——新建、导入导出、查看、显示已关闭、清除筛选、收藏夹、搜索
  ＋「索引搜正文」；刷新、备份、今日推送、周报模式、导出周报在顶部菜单栏
  （文件 / 视图 / 工具 / 帮助）
- **下半：项目列表**——列由配置决定，每列可排序可筛选，超页自动翻页

日历/列表的全部手势（表头左键排序、右键筛选、多选、翻页……）见
[pm_workbench/ui/README.md](../pm_workbench/ui/README.md) 的「界面总览」。

常用键盘操作（完整表按 `F1` 在软件里查看）：

| 键 | 作用 |
|----|------|
| `Ctrl+N` | 新建项目 |
| `Enter` / 双击 | 打开项目详情 |
| `Ctrl+F` | 搜索（聚焦输入框） |
| `Ctrl+L` | 清空筛选与搜索词 |
| `Ctrl+B` / `Ctrl+I` / `Ctrl+S` | 备份 / 导入 / 导出 |
| `Ctrl+T` / `F5` | 日历回今天 / 刷新 |
| `F2` / `F3` / `F4` | 切换视图：聚合（日历+列表）/ 仅日历 / 仅表格（v6.25.0） |
| `Ctrl+1..9` / `Ctrl+0` | 进静态收藏夹 / 退出收藏夹模式 |
| `Alt+1/2/3` | 进动态规则夹（逾期未跟进 / 今日待跟进 / 本周待跟进） |
| `F1` / `Esc` | 快捷键速查（`F1` 是开关键，再按一次关掉）/ 关闭当前弹窗 |

## 三个现成形态：换 JSON 即换软件

表单字段、列、状态全部由 `fields.json` 决定。同一份代码，换一份
JSON 就是另一个软件——三个现成形态的新建表单：

**销售项目管理（默认）**

<img src="../figure/editor_xiaoshou.png" alt="销售形态新建表单" width="380">

**求职投递**

<img src="../figure/editor_qiuzhi.png" alt="求职形态新建表单" width="380">

**实验记录本**

<img src="../figure/editor_shiyan.png" alt="实验形态新建表单" width="380">

切换方法三分钟搞定（复制 example 里的文件改名为 fields.json），
见 [example/README.md](../example/README.md)；想定义自己的形态见
[FIELDS-CONFIG.md](../FIELDS-CONFIG.md)。

## 新建与跟进

「新建项目」填表保存（项目名自动生成 = 配置字段按序拼接）。之后
每次有新进展：打开项目 →「编辑/添加跟进」→ 改字段、写跟进记录 →
保存 = 生成一条**完整快照**。改动说明留空会自动生成
（如"阶段: 制备 → 表征"）。

想用模板批量起项目：`quick_config init` 生成一份 `template_fields.json`，
填好后导入即可。配置工具的完整用法见
[quick_config/README.md](../pm_workbench/tools/quick_config/README.md)。

## 追溯（本软件的核心）

<img src="../figure/project_detail.png" alt="项目详情：当前状态 + 跟进历史 + 版本对比">

打开项目详情：**当前状态**显示所有字段最新值；跟进历史里选中一条
可查看旧版本整版快照；选中两条逐字段红色高亮对比，跟进记录全文
对照。每个项目还带一个 8 位的短 ID（UUID 前 8 位），CLI 里可以直接用
它定位项目或快照。

**删除项目**进回收站可恢复，见
[db_recycled/README.md](../pm_workbench/tools/db_recycled/README.md)。

## 周报模式与导入导出

点「周报模式」：日历与表格改显每天的追加记录（紫），「导出周报」
按两行日期区间合并导出一个 xlsx 的两个工作表（本周跟进 + 下周
计划）。「导入」选模板选文件（xlsx/csv，一行 = 一个项目）；「导出」
只导出列表筛出的，按后缀生成 xlsx 或 csv（utf-8-sig，Excel 双击
中文不乱码）。细节见 [pm_workbench/ui/README.md](../pm_workbench/ui/README.md)。

## 分析：分布饼图与时间线

```bash
# 跑过 scripts/setup.* 之后就是这样敲；没跑就换成 uv run python -m pm_workbench.tools.db_analysis
db_analysis pie --field 阶段        # 分布饼图（PNG + 数据 CSV）
db_analysis timeline --split        # 项目时间线（HTML，可缩放）
db_analysis chi2 --row city --col status   # 两分类变量卡方检验
```

全部命令（含复制/追加/分拆/赋值/合并/周报清洗/一键跑批/拼手册 PDF）见
[commands.md](commands.md)。

<img src="../figure/pie.png" alt="分布饼图" width="420">
<img src="../figure/timeline.png" alt="项目时间线图" width="700">

筛选、日期窗、多变量同图等完整用法见
[db_analysis/README.md](../pm_workbench/tools/db_analysis/README.md)。本地一键跑批：
`uv run python scripts/runmyanalysis.py`（用法见
[scripts/README.md](../scripts/README.md)）。

## 七个工具：同一个库的七种加工

| 工具 | 干什么 | 文档 |
|------|--------|------|
| `db_copy` | 整库/按条件复制 | [README](../pm_workbench/tools/db_copy/README.md) |
| `db_append` | 把 B 库的记录追加进 A 库 | [README](../pm_workbench/tools/db_append/README.md) |
| `db_split` | 按字段分拆成多个库 | [README](../pm_workbench/tools/db_split/README.md) |
| `db_assign` | 按规则批量赋值 | [README](../pm_workbench/tools/db_assign/README.md) |
| `db_merge` | 跨库三方合并（先出中间文件，人审再执行） | [README](../pm_workbench/tools/db_merge/README.md) |
| `weekreport_clean` | 周报 xlsx 清洗 | [README](../pm_workbench/tools/weekreport_clean/README.md) |
| `db_recycled` | 回收站查看与恢复 | [README](../pm_workbench/tools/db_recycled/README.md) |
