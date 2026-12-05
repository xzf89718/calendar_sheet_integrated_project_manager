# mail —— 待跟进摘要邮件

把"逾期 / 今天 / 本周"三档待跟进发到邮箱。配置是**独立一份 `mail.json`**
（与 `fields.json` 同目录，已 gitignore，含凭据不外传）。

```bash
mail init                  # 生成 mail.json 模板
mail config --protocol imap --host imap.qq.com \
     --user me@qq.com --password "第三方授权码" --to me@qq.com
mail test                  # 先发一封测试邮件，确认配置与网络通
mail dry-run               # 只打印要发的正文
mail send                  # 发一次
mail serve --at 09:00      # 常驻：每天 09:00 发一次（Ctrl+C 退出）
mail schedule install --at 09:00   # 挂进系统计划任务（Windows schtasks）
mail schedule status / uninstall   # 看状态 / 卸掉
```

- `protocol` 支持 `imap`（默认 993）/ `pop3`（995）/ `smtp`（465），发信一律走 SMTP；
  `smtp_host` 不填就把 `host` 里的 `imap.`/`pop.` 换成 `smtp.`
- `password` 填**邮箱第三方授权码**（QQ/163 在网页端"设置-账户"生成），不是登录密码
- 每次发送都记一笔到 `logs/run-YYYYMMDD.log`；失败转成「问题 + 怎么办」，
  并写 `logs/error-*-expected.log`

## 计划任务

`mail schedule install --at 09:00` 在 Windows 上注册名为 `pm_workbench_mail` 的每日任务，
跑的是 `"<当前解释器>" -m pm_workbench.tools.mail send`（不依赖 PATH 上的短命令）。
macOS/Linux 不擅自改 crontab，`mail schedule status` 会把该加的那行打出来，自己 `crontab -e` 粘进去。
