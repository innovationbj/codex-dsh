# codex-dsh

个人开发用的 Codex 与 DeepSeek Harness（dsh）协作工具。先使用 Codex 订阅额度，预计不够用时，才考虑把适合的工作交给 DeepSeek。监控页面独立运行，采集和统计都不需要调用模型。

**默认关闭委派，授权项目与日志目录均为空。** 下载仓库、跑测试或查看面板均不会开启付费委派。

| 组件 | 功能 |
| --- | --- |
| [bj-codex-dsh](bj-codex-dsh/SKILL.md) | 根据额度和重置时间判断分工，限制任务累计费用，保留可续做的候选，独立验收。 |
| [bj-ai-monitor](bj-ai-monitor/README.md) | 本地单页面板，查看 DeepSeek 费用、Codex 额度快照、趋势、明细与待核记录。 |

![BJ Monitor 模拟数据界面](bj-ai-monitor/preview.png)

## 在个人电脑上体验

在 Linux 或 Windows 的 WSL 中运行。使用 Python 3.10 以上版本，推荐使用带 `compression.zstd` 的 Python 3.14 或更新版本来读取压缩会话。体验和测试都无需安装 dsh 或配置密钥。

```bash
git clone https://github.com/innovationbj/codex-dsh.git
cd codex-dsh
python3 -B bj-ai-monitor/server.py --demo
```

在浏览器打开 [127.0.0.1:18760](http://127.0.0.1:18760/)。模拟数据由程序生成。按 Ctrl+C 退出。

## 查看自己的用量

在个人电脑上运行 `python3 -B bj-ai-monitor/server.py --local`，或在装有 WSL 的 Windows 电脑上双击 `start.bat`。首次没有账本时显示空状态。按[面板说明](bj-ai-monitor/README.md)单独指定个人日志目录。查看费用不要求启用委派。

```bash
# 只打印本月和累计汇总，方便按需复盘
python3 -B bj-ai-monitor/server.py --local --summary
# 检查仓库内的默认配置
python3 -B bj-codex-dsh/scripts/bj.py status
```

## 使用 Skill 前

1. 先核对[委派与验收](bj-codex-dsh/references/delegation.md)和[本地账本](bj-codex-dsh/references/monitoring.md)。这份 Skill 的执行脚本面向 Linux 或 WSL。请在个人环境验证本机 dsh 的事件格式和[价格配置](bj-codex-dsh/policy.json)。
2. 决定接入时，把整个 `bj-codex-dsh` 文件夹作为个人 Skill 复制到版本库外。在个人副本中登记项目和个人日志目录。单独在当前环境配置 `BJ_DSH_PERSONAL_KEY`。密钥、项目路径、候选源码和账本都留在本机。
3. 只有在确认允许向 DeepSeek 发送所选个人材料后，才在个人副本内打开 `enabled`。只读委派同样会外发所选文件。运行环境使用临时目录，不能替代系统隔离。
4. 默认 `auto` 在快照不足时优先 Codex。`codex-only` 禁止委派。明确要求节省额度时可临时使用 `eco`，这可能产生费用。金额按步骤结束时的用量估算，已发出的调用可能超出阈值。

## Windows 与 WSL 配合

如果 Codex 桌面端运行在 Windows，而 dsh 在 WSL，面板、账本和委派脚本都在同一个 WSL 发行版中运行。面板可读取 WSL 的 `~/.codex/skills/bj-codex-dsh/policy.json`。若使用 Windows 目录里的 Skill，请将那份 `policy.json` 的 `/mnt/c/...` 路径传给面板的 `--policy` 参数。项目目录也要使用 WSL 能识别的绝对路径。只维护一份生效的个人配置。

## 验证

```bash
python3 -B -m unittest discover -s bj-codex-dsh/tests -v
python3 -B -m unittest discover -s bj-ai-monitor/tests -v
```

测试使用临时账本、虚构日志和模拟的 dsh 进程。浏览器检查步骤见[面板说明](bj-ai-monitor/README.md)。真实付费调用、账号余额及具体 dsh 版本仍需在个人环境核对。

[第三方说明与许可](bj-codex-dsh/references/THIRD_PARTY_NOTICES.md)
