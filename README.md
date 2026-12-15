# codex-dsh

个人开发用的 Codex 与 DeepSeek Harness（dsh）协作工具。先使用 Codex 订阅额度，预计不够用时，才考虑把适合的工作交给 DeepSeek。监控页面独立运行，采集和统计都不需要调用模型。

**默认关闭委派，授权项目与日志目录均为空。** 下载仓库、跑测试或查看面板均不会开启付费委派。

## 让个人 Codex 安装

在要使用的个人电脑上打开本地 Codex，把这一句发给它即可。

> 请按 https://github.com/innovationbj/codex-dsh 的 INSTALL.md 在这台个人电脑上安装配置，并做离线验收。

[安装指南](INSTALL.md)包含 Windows 与 WSL、Linux、重复安装、离线验收和日常用法。Codex 会先装好能离线使用的部分。准备使用付费委派时，只需明确允许外发的个人项目，并在本机安全配置个人密钥。不要把密钥粘贴到聊天里。

[日常指令示例](INSTALL.md#日常使用) · [更新与停用](INSTALL.md#更新与停用)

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

打开个人 Codex 创建的“BJ Monitor”入口。首次没有账本时显示空状态。按[面板说明](bj-ai-monitor/README.md)单独指定个人日志目录。查看费用不要求启用委派。

下面是 Linux 或 WSL 的命令示例。若使用 Windows 原生 Codex，把 `SKILL` 换成安装时记录的 Linux 映射路径。

```bash
SKILL="$HOME/.agents/skills/bj-codex-dsh"
python3 -B bj-ai-monitor/server.py --local --summary --policy "$SKILL/policy.json"
python3 -B "$SKILL/scripts/bj.py" status
```

## 使用 Skill 前

1. 先核对[委派与验收](bj-codex-dsh/references/delegation.md)和[本地账本](bj-codex-dsh/references/monitoring.md)。这份 Skill 的执行脚本面向 Linux 或 WSL。请在个人环境验证本机 dsh 的事件格式和[价格配置](bj-codex-dsh/policy.json)。
2. 决定接入时，把整个 `bj-codex-dsh` 文件夹作为个人 Skill 复制到版本库外。在个人副本中登记项目和个人日志目录。单独在当前环境配置 `BJ_DSH_PERSONAL_KEY`。密钥、项目路径、候选源码和账本都留在本机。
3. 只有在确认允许向 DeepSeek 发送所选个人材料后，才在个人副本内打开 `enabled`。只读委派同样会外发所选文件。运行环境使用临时目录，不能替代系统隔离。
4. 默认 `auto` 在快照不足时优先 Codex。`codex-only` 禁止委派。明确要求节省额度时可临时使用 `eco`，这可能产生费用。金额按步骤结束时的用量估算，已发出的调用可能超出阈值。

## Windows 与 WSL 配合

Codex 可以在 Windows 上发现 Skill，Python、dsh 和账本在同一个 WSL 发行版中运行。请按[安装指南](INSTALL.md)生成使用同一份个人配置的启动入口。使用自定义路径时，直接双击仓库内的通用 `start.bat` 可能会读到默认配置。

## 验证

```bash
python3 -B -m unittest discover -s bj-codex-dsh/tests -v
python3 -B -m unittest discover -s bj-ai-monitor/tests -v
```

测试使用临时账本、虚构日志和模拟的 dsh 进程。浏览器检查步骤见[面板说明](bj-ai-monitor/README.md)。真实付费调用、账号余额及具体 dsh 版本仍需在个人环境核对。

[第三方说明与许可](bj-codex-dsh/references/THIRD_PARTY_NOTICES.md)
