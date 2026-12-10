# 任务：错误码表（v6.29.0 起）

> 为什么要有：客户报障时只贴一段中文，日志按时间翻很费劲；有了稳定错误码，
> 一句「MAIL-REQUIRED」就能定位到规则。码不进用户界面主文案，只在 `问题：`
> 行尾用 `[CODE]` 标出，并写进 `logs/error-*.log`。

## 约定

- 格式：`模块-含义`，全大写、用连字符，**一旦发布不再改**（改含义就换新码）
- 只在 `UserError(..., code="...")` 上标，普通警告不编
- `errors.render()` 会在问题行尾追加 `  [CODE]`；`errors.run_main` 写日志时
  也带着它（`diag` 的 context 里有"错误码"）
- 新加码必须同步这张表

## 现有错误码

| 码 | 含义 | 出现在 |
|---|---|---|
| `DB-MIGRATE` | 库结构版本旧，需要 `db_migrate upgrade`（数据没动） | `errors.translate` |
| `DB-SETUP` | 库缺字段列，需要先补结构 | `errors.translate` |
| `MAIL-REQUIRED` | 远程 NEW 缺必填字段（默认"开始日期"） | `tools/mail/remote_core` |
| `MAIL-FIELD` | 远程 NEW/FOLLOW 的字段值没通过校验（类型/选项/日期/范围） | `tools/mail/remote_core` |

## 待补（下次动到哪个模块就顺手加）

- `CFG-INVALID`：`fields.json` 校验失败（现在只有文案，没有码）
- `DB-LOCKED`：库被占用 / 只读
- `EXPORT-LOCKED`：目标 Excel 正开着
- `MAIL-CONN` / `MAIL-AUTH`：连不上 / 授权码不对
