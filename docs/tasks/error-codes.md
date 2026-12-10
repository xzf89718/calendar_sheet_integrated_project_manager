# 任务：错误码表（v6.29.0 起）

> 为什么要有：客户报障时只贴一段中文，日志按时间翻很费劲；有了稳定错误码，
> 一句「MAIL-REQUIRED」就能定位到规则。码不进用户界面主文案，只在 `问题：`
> 行尾用 `[CODE]` 标出，并写进 `logs/error-*.log` 的 context。

## 约定

- 格式：`模块-含义`，全大写、连字符分隔，**一旦发布不再改**（含义变了就换新码）
- **每一条 `raise UserError(...)` 都必须带 `code=`**，由
  `tests/test_error_codes.py` 扫源码强制；新增码必须同步这张表（测试会对账）
- 普通警告、`ValueError`（内部调用方错误）不编
- `errors.render()` 在问题行尾追加 `  [CODE]`；`errors.run_main()` 写日志时
  用 context 的"错误码"字段带出来

## 现有错误码

| 码 | 含义 | 出现在 |
|---|---|---|
| `DB-MIGRATE` | 库结构版本旧，需要 `db_migrate upgrade`（数据没动） | `core/errors.translate` |
| `DB-SETUP` | 库缺字段列，需要先补结构 | `core/errors.translate` |
| `IO-NOTFOUND` | 找不到文件（路径写错 / 文件被移走） | `core/errors.translate` |
| `IO-DENIED` | 没有权限读写（文件被占用 / 目录只读） | `core/errors.translate` |
| `IO-DISK` | 磁盘满 | `core/errors.translate` |
| `IO-ISDIR` | 把目录当成文件 | `core/errors.translate` |
| `DB-FIELD` | 写库前字段校验失败（类型/选项/日期/范围） | `core/db.strict_fields` / `add_snapshot` |
| `MAIL-CONFIG` | `mail.json` 缺失 / 读不了 / 校验不过 / 凭据取不到 / 名字非法 | `mail_core` / `inbox_core` |
| `MAIL-AUTH` | 授权码不对、登录被拒 | `mail_core` |
| `MAIL-CONN` | 连不上 IMAP / SMTP（网络、端口、TLS 不匹配） | `mail_core` / `inbox_core` |
| `MAIL-SEND` | 发信失败（非认证类） | `mail_core` |
| `MAIL-PLAINTEXT` | 拒绝明文连接/发信（`tls: none` 且非本机） | `mail_core` / `inbox_core` |
| `MAIL-FOLDER` | 选不了邮件夹（`remote.folder` 写错） | `inbox_core` |
| `MAIL-REQUIRED` | 远程 NEW 缺必填字段（默认"开始日期"） | `mail/remote_core` |
| `MAIL-FIELD` | 远程 NEW/FOLLOW 字段值不对 / 不允许远程写 / 认不出跟进列 | `mail/remote_core` |
| `MAIL-EMPTY` | 邮件没有可处理的内容 | `mail/remote_core` |
| `MAIL-NOTARGET` | 找项目失败：没写、匹配多个、找不到 | `mail/remote_core` |
| `MAIL-SCHEDULE` | `mail schedule` 装/停/恢复计划任务失败 | `mail/schedule_core` |

## 改动流程

1. 加码：`raise UserError(..., code="XXX-YYY")`
2. 在**上表**加一行（含义 + 出现在哪个模块）
3. 跑 `pytest tests/test_error_codes.py -q`（会核对源码、表格、格式三件事）
