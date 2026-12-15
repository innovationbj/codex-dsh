# BJ Monitor

一个本地单页，显示 DeepSeek 人民币支出与 Codex 两个额度窗口。数据采集和绘图都在本机完成。面板不能派发任务、写入账本或开启 Skill。

## 在个人电脑运行

首次配置请先看[个人电脑安装指南](../INSTALL.md)。在仓库根目录执行。Linux 和 WSL 需要 Python 3.10 以上，读取 `.zst` / `.zstd` 日志建议使用带 `compression.zstd` 的 Python 3.14 或更新版本。无需安装前端依赖。

| 使用场景 | 命令 |
| --- | --- |
| 模拟页面，不读个人配置或日志 | `python3 -B bj-ai-monitor/server.py --demo` |
| 本地只读页面 | `python3 -B bj-ai-monitor/server.py --local` |
| 只打印本月及累计汇总，不启动网页 | `python3 -B bj-ai-monitor/server.py --local --summary` |

访问 [本机页面](http://127.0.0.1:18760/)。可加 `--open` 打开系统浏览器，或用 `--port 18761` 换端口。按 Ctrl+C 关闭。服务只监听本机回环地址，页面可见时每分钟刷新，可手动刷新。请勿把端口转发到公网。

Windows 安装 WSL 后，使用默认配置时可双击仓库根目录的 [start.bat](../start.bat) 打开本地只读页面。若 Skill 位于 `~/.agents/skills` 或 Windows 用户目录，请使用安装指南生成的入口，显式指定 `--policy`。使用非默认 WSL 发行版时，请在装有账本的发行版中运行上述命令。

## 接入个人数据

默认只读当前 Linux 用户的 `~/.local/state/bj-codex-dsh/ledger.sqlite`。首次使用没有账本时显示空状态。配置优先使用 `--policy` 指定的文件，其次是 WSL 或 Linux 的 `~/.codex/skills/bj-codex-dsh/policy.json`，最后回退到仓库的[默认配置](../bj-codex-dsh/policy.json)。

可以复制一份配置到版本库外，即使不启用 Skill，也可以单独查看额度或独立使用 dsh 的费用。只修改完整配置中的以下两个字段，示例路径请换成自己的。

```json
{
  "codex_roots": ["/mnt/c/Users/your-name/.codex/sessions", "~/.codex/archived_sessions"],
  "independent_dsh_roots": ["~/.dsh/sessions"]
}
```

只选择同一个个人账号的日志目录。不同账号共用的日志目录无法可靠拆账。不要指定公司目录。以下示例单独指定数据源，`--dsh-dir` 可重复并覆盖配置中的独立会话列表。不要把同一个账本在 Windows 和 WSL 各记一次。

```bash
python3 -B bj-ai-monitor/server.py --local \
  --policy "$HOME/.config/bj-monitor/policy.json" \
  --ledger-dir "$HOME/.local/state/bj-codex-dsh" \
  --dsh-dir "$HOME/.dsh/sessions"
```

## 金额如何理解

- 顶部支出是两个已接入来源的已知费用。预算进度只计算委派。右上角“数据源与配置”可查看累计估算、已核对金额和待核笔数。
- 委派以本机账本为准，每次尝试单独计费，失败和重试均保留。跨月按每次开始时间归属。点击记录可查看用量、推理步骤和工具调用。推理步骤数不等同于供应商的请求次数。
- 独立 dsh 会话按日志中的用量记录统计。合并同一会话、轮次、步骤和输入用量下的 chunk 与 message，优先保留更完整的输出。重复扫描只重新解析有变化的会话文件。已识别的委派会话不会重复计入。缺少身份信息、同一步发生相同输入的重试或会话被清理时，可能出现偏差。
- 按北京时间统计。支持按当前配置估算 Flash 和独立会话中的 V4 Pro 文本用量。独立历史日志按所选价格表重算，节假日需要在配置中列出。历史调价、额外的搜索等费用和其他客户端用量可能产生差异。最终金额以服务商账单为准。缺少价格或用量的记录显示待核。[价格来源](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)
- 未知、过期或不完整的额度不触发自动委派。面板显示日志快照及时间，不查询账号凭据。查看[额度判定与续做规则](../bj-codex-dsh/references/delegation.md)。
- 图表与明细可切换 7 天、30 天、本月。项目、用途和费用状态筛选只影响明细。累计金额覆盖仍可读取的历史。首次扫描大量压缩会话可能需要等待。

## 离线检查

```bash
python3 -B -m unittest discover -s bj-ai-monitor/tests -v
```

已安装 playwright-cli 的环境可以先启动模拟页面，再用另一个终端运行交互测试。

```bash
playwright-cli -s=bj-ai-monitor open http://127.0.0.1:18760/
playwright-cli -s=bj-ai-monitor run-code --filename=bj-ai-monitor/tests/browser.js
playwright-cli -s=bj-ai-monitor close
```

窗口和独立会话识别逻辑改编自 Token Watcher。见[第三方说明与许可](../bj-codex-dsh/references/THIRD_PARTY_NOTICES.md)。
