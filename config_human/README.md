# config_human —— 把 `fields.json` 读给人听

改配置不用改代码，但改错了要能看懂错在哪。这个子包只做两件事：**校验报错带
行号**、**字段/键能查说明**。配置格式没动——还是纯 JSON，`_` 开头的键照旧当注释。

## 两条命令

```bash
# ① 校验（默认校验程序目录下的 fields.json）
python -m config_human check
python -m config_human check --path 我的配置.json
python -m config_human check --db 我的库.db          # 顺带做库列预检

# ② 查某个字段 / 顶层键是干什么的
python -m config_human explain city
python -m config_human explain recycle_bin
python -m config_human explain ui.io
```

退出码：`0` 通过 / `1` 业务错误（校验没过、找不到键；原因进 stdout 或 stderr）/
`2` 参数错误。

## 校验长什么样

```
配置校验未通过：2 处问题
第 16 行：fields 里字段名重复：start_date
   ↑ 字段名必须唯一；改名，或删掉多余的那一项
  >>   16 | "name": "start_date",
第 375 行：calendar_dates 的 start 绑定的字段必须是 date 类型：start_date
   ↑ 日期类别只能绑定 type=date 的字段
  >>  375 | "field": "start_date",
```

- **语法错**（尾逗号、缺逗号、少冒号、字符串跨行、多一个 JSON、中文标点）也会带
  行号 + 三行上下文 + 怎么改；
- **段级问题**（缺 `status_closed`、根节点不是对象）没有行号，显示「（整个文件层面）」；
- 启动程序时看到的那份错误清单与这里**同一套规则、同一份文案**。

## 库列预检（`check --db`）

**只读**：不建库、不迁移、不改文件。把 `fields.json` 的字段与库里
`snapshots` 表的列对一遍：

```
库预检：库里的 snapshots 表缺 1 个字段对应的列：budget
库预检：  这些列会在下次启动时自动补上（旧数据保持原样，新列为空）
库预检：库里有 1 个列在 fields.json 里已不存在：qty
库预检：  SQLite 不支持删列：这些列会留着但不再被使用，不影响读写
```

## 文件

| 文件 | 职责 |
|---|---|
| `parse_core.py` | 位置扫描（键路径 → 行号）+ 语法错中文翻译 |
| `lint_core.py` | 规则带上行号 + 出错片段 + 修复建议（规则本体在 `config.py`） |
| `__main__.py` | `check` / `explain` 两条命令 |

## 为什么不是 JSONC

配置格式维持纯 JSON + `_` 键注释（用户 2026-12-03 定的口径）。JSONC 要自写解析器、
要容忍尾逗号，收益只是"注释能写成 `//`"；而客户真正踩的坑是**改错了不知道错在哪**，
所以只做行号级报错。方案见 [docs/human-config-plan.md](../docs/human-config-plan.md)。
