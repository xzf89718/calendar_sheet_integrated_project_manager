# mail —— 待跟进摘要邮件

把"逾期 / 今天 / 本周"三档待跟进发到邮箱。配置是**独立一份 `mail.json`**
（与 `fields.json` 同目录，已 gitignore，含凭据不外传）。

```bash
mail init                  # 生成 mail.json 模板
mail config --protocol imap --host imap.qq.com \
     --user me@qq.com --password "第三方授权码" --to me@qq.com
mail check [--connect]     # 体检配置；--connect 顺带试连一次（不发信）
mail test                  # 先发一封测试邮件，确认配置与网络通
mail preview               # 只打印要发的正文（`mail send --dry-run` 等价）
mail send                  # 发一次
mail serve --at 09:00      # 常驻：每天 09:00 发一次（Ctrl+C 退出）
mail schedule install --at 09:00   # 挂进系统计划任务（Windows schtasks）
mail schedule status                # 看状态（未注册会告诉你怎么装）
mail config --any-day              # 周末也发（默认为只在工作日）
mail schedule pause / resume        # 暂停 / 恢复（只想跳过今天：今天 pause、明天 resume）
mail schedule uninstall             # 卸掉
```

**不带子命令只打印用法**（退出码 2）——v6.19.3 起这样，此前默认当 `send`，
setup 完顺手敲一个 `mail` 就会真发一封。要发信请显式写 `mail send`。

- `protocol` 支持 `imap`（默认 993）/ `pop3`（995）/ `smtp`（465），发信一律走 SMTP；
  `smtp_host` 不填就把 `host` 里的 `imap.`/`pop.` 换成 `smtp.`
- `password` 填**邮箱第三方授权码**（QQ/163 在网页端"设置-账户"生成），不是登录密码
- 每次发送都记一笔到 `logs/run-YYYYMMDD.log`；失败转成「问题 + 怎么办」，
  并写 `logs/error-*-expected.log`

## 事后怎么改

```bash
mail config --subject-prefix "[周跟进]"   # 只改某一项，其余保持
mail init --force                        # 推倒重来（会覆盖凭据）
mail check --connect                     # 改完先体检，再等下一次定时发送
```

## 只在工作日推送（默认）

`mail.json` 里 `"weekdays_only": true`（模板默认开）：周六周日 `mail send` / `mail serve`
直接跳过并记一笔 `run-*.log`；`mail schedule install` 注册的是
**每周一~周五**的任务（schtasks `WEEKLY /D MON..FRI`，cron `* * 1-5`），周末根本不会启动。

想周末也发：`mail config --any-day`（会改成 DAILY / `* * *`）。手工 `mail send` 不受限制。

## 计划任务

`mail schedule install --at 09:00` 在 Windows 上注册名为 `pm_workbench_mail` 的每日任务，
跑的是 `"<当前解释器>" -m pm_workbench.tools.mail send`（不依赖 PATH 上的短命令）。
macOS/Linux 不擅自改 crontab，`mail schedule status` 会把该加的那行打出来，自己 `crontab -e` 粘进去。

事后调整：改时间就重跑一次 `install --at 18:30`（同名覆盖）；临时不想发用 `pause`，
第二天 `resume`；彻底不要用 `uninstall`。

## 日报内容：只出计数（v6.21.0）

每日/每周摘要邮件**不含任何项目信息**——没有项目标题、客户名、产品名、项目 id。
邮件正文对邮箱服务商和收件箱长期可见，日报不值得带业务明细；要看具体项目请开电脑。

五个区块，`mail.json` 的 `digest.sections` 里增删哪项，正文就少哪段：

```json
"digest": {
  "sections": ["due", "health", "stats", "funnel", "trend"],
  "max_lines_per_section": 8,
  "trend_months": 3
}
```

| 区块 | 内容 | 数据来源 |
|---|---|---|
| `due` | 逾期 / 今天 / 本周 / 未排期 四个计数 | `db.due_projects()` |
| `health` | 距上次跟进天数分档计数 + 停滞条数 | `algo_health.compute()`，分档取自 `fields.json` 的 `analysis.health.buckets` |
| `stats` | 本周 vs 上周：新增 / 跟进 / 关闭 及增减 | `algo_stats.compute()` |
| `funnel` | 各阶段数量与转化率（阶段名是配置里的类型） | `algo_funnel.stages()` |
| `trend` | 近 N 个月新增 / 跟进 / 关闭 | `algo_trend.compute()` |

```bash
mail preview     # 先看渲染结果（不需要凭据填全）
```

> 期望：输出里 grep 不到任何项目标题 / 客户名 / 项目 id；`digest.sections` 改完再 preview，
> 对应段落消失或出现。

## 流水账：`mail log`（v6.20.0）

每次发信、预览、体检、常驻启动、跳过周末都会往 `logs/mail-YYYYMMDD.log` **追加一行纯文本**
（保留 30 天）。格式和 `logs/run-*.log` 一样，`grep` 直接看：

```text
2026-12-07 15:06:09 INFO  send  host=smtp.qq.com tls=ssl to_count=2 elapsed_ms=88 pid=36164
2026-12-07 15:06:09 ERROR send  reason=auth host=smtp.qq.com pid=36164
2026-12-07 15:06:10 INFO  skip  reason=weekend pid=36164
```

一行里能看出：**什么时间、哪个动作、成功还是失败（级别）、影响多少条、花了多久、哪个进程**。
`grep ERROR`、`grep remote`、`grep 2026-12-07` 都能直接用。

```bash
mail log                        # 今天的明细（新的在前）
mail log --days 7               # 最近 7 天
mail log --event send           # 只看发信：send / digest / preview / check /
                                #   serve_start / skip / schedule / remote
mail log --level ERROR          # 只看失败的
mail log --stats --days 7       # 按天汇总：总条数 / 正常 / 异常 / 各事件计数
mail log --prune                # 顺手删掉 30 天前的流水账
```

**只追加不覆盖**：按天分文件，永远往后写，不会回头改旧行；同一事件发生两次就是两行。

**隐私红线（写死在代码里）**：邮件正文、主题、字段值、附件名、口令 **一律不写**；
邮箱地址只留首字母 + 域名（`a***@example.com`）；Message-ID 只存 12 位哈希；
值里带空格或等号会自动加引号，单条超过 120 字截断。所以这份日志可以放心留在机器上、
也可以直接贴给作者排障。

写盘失败一律静默——日志坏了不能连累发信。

## 安全边界（传什么、谁看得见）## 安全边界（传什么、谁看得见）

**传输是加密的，内容是明文**——这是 SMTP 邮件的常态，不是本工具的疏漏。

- **传输层**：`tls` 决定这一段怎么走。程序用 `ssl.create_default_context()`
  （系统证书库校验、校验主机名、最低 TLS 1.2），具体算法由 OpenSSL 与服务器协商，
  不自己指定。它保护的是"你 → 邮件服务器"以及"服务器 → 对方服务器"这两段。
- **正文**：不加密、不签名，就是 `text/plain`。落到你服务商的存储、再落到对方邮箱里，
  都是明文。想要端到端加密得用 S/MIME 或 PGP，本工具**没做**（个人自用场景，
  收发双方都得配证书/密钥，成本不划算）。
- **结论**：摘要里有客户名、产品、跟进要点。**邮件服务商看得见这些内容**，
  对方邮箱也一样。需要保密的材料别指望这封邮件。
- **凭据**：`mail.json` 里 `password`（第三方授权码）是**明文**，保护手段只有
  "不进版本库"（已 gitignore）。别把它拷给别人、别提交、别放进共享盘。
  `mail config --password xxx` 会留在 shell 历史里，共享机器上注意。

### `tls` 三个值怎么选

| 值 | 做什么 | 该配的端口 | 说明 |
|---|---|---|---|
| `ssl`（默认） | 连上就是 TLS（`SMTP_SSL`），全程加密 | 465 | 首选。QQ/163/企业邮箱都用这个 |
| `starttls` | 先明文连，`STARTTLS` 升级成 TLS，**升级后**才登录 | 587 | 服务商明确要求 587 时用；登录发生在加密之后，密码不会裸奔 |
| `none` | 不加密 | 25 | 只允许**对本机**（`localhost` / `127.0.0.1`）的服务器使用。公网上等于把授权码明文交出去 |

`none` 有硬护栏（v6.19.4 起）：发信服务器不是本机时**直接拒绝发送**，报「拒绝用明文发信」
并说明怎么改。确实在机房内网自建服务器上要明文，得显式打开 `allow_plaintext`：

```bash
mail config --allow-plaintext      # 落进 mail.json，可审计；默认是关
mail config --no-allow-plaintext   # 收回许可
```

`mail check` 会核对端口与 `tls` 是否匹配（465 配 `ssl`、587 配 `starttls`），
`tls=none` 连公网会被当成配置错误直接报出来。

`mail check` 会核对端口与 `tls` 是否匹配（465 配 `ssl`、587 配 `starttls`），
配错了会直接指出来。

## 风险与边界（装之前先看一眼）

- **只在登录时跑**：默认是"当前用户登录才执行"，没人登录的那天不会发。
  要无人值守得用 `/RU` + `/RP` 存密码，本工具没做（存密码风险更高，等你需要再说）
- **任务跟着这台机器**：项目文件夹挪位置或换 Python 环境后，任务里的解释器路径就失效，
  不会报错、只是不再发信。换环境后重跑一次 `mail schedule install` 即可
- **失败是静默的**：计划任务不会弹窗。查 `logs/run-*.log`（有没有那天的"发邮件"）
  和 `logs/error-*-expected.log`
- **`install` 会覆盖同名任务**（schtasks `/F`）：只有 `pm_workbench_mail` 这一个名字，
  不会动别人的任务；`uninstall` 同理只删它
- **别同时开 `mail serve` 和计划任务**：两个都在跑就会一天发两封
- **凭据在 `mail.json`**：任务以你的身份运行，能读到它；`mail.json` 已 gitignore，
  POSIX 下 chmod 600，Windows 上靠用户目录权限
