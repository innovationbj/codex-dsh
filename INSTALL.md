# 个人电脑安装与使用

> 请按 https://github.com/innovationbj/codex-dsh 的 INSTALL.md 在这台个人电脑上安装配置，并做离线验收。

本页写给接手安装的本地 Codex。用户无需复述历史对话。目标是优先使用已有的 Codex 额度，额度紧张时才考虑付费委派。面板只在本机读数据，默认不开机自启。

**完成标准**　新对话可找到 `$bj-codex-dsh`，个人电脑有可直接使用的面板入口，两个工具共用一份配置，离线验证通过。另行报告付费委派是否就绪。未获项目授权或没有密钥时仍完成其余安装，保持委派关闭。

## 1. 找到本机环境和工具目录

- 在用户实际开发的个人电脑上执行。远程代码审查或云端临时工作区无法替本机安装。仅读取本仓库不代表要求安装。
- 优先复用已有的 `innovationbj/codex-dsh` 干净副本。没有时，在用户可写的个人工具目录执行 `git clone https://github.com/innovationbj/codex-dsh.git`。不要克隆进业务项目、覆盖同名目录或改动全局 Git 配置。下文称仓库根目录为 `REPO`。
- 确认 Codex 实际运行在 Windows、WSL 还是 Linux。Windows 通过 `wsl.exe --list --verbose` 找到个人开发所用的发行版。Python、dsh、个人项目和账本需要在同一个 Linux 用户环境中可用。没有 WSL 时先说明所需系统变更与可能重启的影响。macOS 或纯 Windows 下不要宣称 Linux 委派已验证。
- 在目标环境检查 `python3 --version`。最低 Python 3.10，压缩会话推荐 Python 3.14 以上，并用 `python3 -c "from compression import zstd"` 核实。面板只用标准库。缺少压缩支持仍可使用普通日志与账本。
- 先读 [Skill 规则](bj-codex-dsh/SKILL.md)、[委派说明](bj-codex-dsh/references/delegation.md) 和 [面板数据源](bj-ai-monitor/README.md)。确认仓库模板保持关闭，个人路径和授权只写入库外副本。

## 2. 安装一份个人 Skill

先检查已有的同名 Skill、用户自定义目录和配置。沿用可用的安装位置，避免同名重复。新安装按 [Codex 官方技能目录](https://developers.openai.com/codex/skills/)选择运行 Codex 的用户目录，完整复制 `bj-codex-dsh/`，让 `SKILL.md` 位于目标的第一层。不要链接到会随 Git 更新的公开配置。

| Codex 的运行位置 | 新安装目标 | 委派与面板读取的位置 |
| --- | --- | --- |
| Windows 原生桌面端或 PowerShell | `$HOME\.agents\skills\bj-codex-dsh` | 同一份 Windows 目录经 WSL 转换的绝对路径 |
| WSL 内或 Linux | `$HOME/.agents/skills/bj-codex-dsh` | 当前 Linux 用户的同一路径 |

Windows 下用 `wsl.exe -d <发行版> --exec wslpath -u <Windows绝对路径>` 转换路径，带空格的路径作为单个参数传入。转换后检查实际文件是否可读。不要把 Windows 的用户目录与 WSL 的 `$HOME` 混用。

下文的 Shell 示例使用 Bash。由安装者把 `REPO` 和 `SKILL` 设为目标 Linux 环境中可读的实际绝对路径。所有命令都使用同一发行版和用户。

```bash
BJ="$SKILL/scripts/bj.py"
POLICY="$SKILL/policy.json"
PANEL="$REPO/bj-ai-monitor/server.py"
test -f "$SKILL/SKILL.md" && test -f "$POLICY" && test -f "$PANEL"
```

**创建个人入口。** 在仓库外创建可直接打开的“BJ Monitor”快捷方式或启动脚本，填入检查过的绝对路径，运行 `python3 -B "$PANEL" --local --open --policy "$POLICY"`。Windows 入口可用下列格式，替换全部占位符。只把路径写入启动器。

```bat
@echo off
wsl.exe -d "<发行版>" --exec python3 -B "<面板脚本的Linux路径>" --local --open --policy "<个人policy.json的Linux路径>"
if errorlevel 1 pause
```

面板会优先读取显式传入的 `--policy`。省略时它可能回退到 `~/.codex/skills` 或仓库模板。Windows 的通用 `start.bat` 也不会自动知道个人副本的位置。

**让新对话也找得到。** 在个人 Skill 副本的 `references/local.md` 记下仓库、面板入口、所用发行版和按项目执行 `bj.py` 的准确命令。在个人副本的 `SKILL.md` 中加一条相对链接，提醒使用前读取这份说明。只保存路径与调用方式，不保存密钥、聊天记录或项目源码。不要改公开仓库或全局 AGENTS.md。实际委派必须从已登记的个人项目根目录运行，不能从工具仓库运行。

## 3. 配置日志和授权

从当前环境确认个人账号和日志所在位置。只检查所需文件是否存在及其类型，不打印会话正文或凭据。个人 Codex 的会话可能在 Windows 的 `%USERPROFILE%\.codex\sessions`、Linux 的 `~/.codex/sessions`，或自定义 `CODEX_HOME` 下。归档目录为 `archived_sessions`。

在个人 `policy.json` 中只更新必要字段，保留其余价格与预算项。

| 字段 | 配置方式 |
| --- | --- |
| `enabled` | 新安装先设为 `false`。这不影响只读面板。 |
| `mode` | 默认 `auto`。用户要求永不委派时用 `codex-only`。 |
| `codex_roots` | 同一位个人用户现有的会话目录列表，使用 Linux 可读路径。混有其他账号或归属不明时留空。 |
| `independent_dsh_roots` | 仅当用户也独立使用 dsh 且希望统计时，加入存在的个人会话目录，例如 `~/.dsh/sessions`。仅用 Skill 时保留 `[]`。 |
| `projects` | 只加入用户明确允许向 DeepSeek 发送所选文件的个人项目，例如 `{"myapp":"/home/alex/dev/myapp"}`。用真实项目根目录的规范绝对路径。没有授权就保留 `{}`。 |

已给出的信息不要重复询问。若还没有授权范围，集中问一次“哪些个人项目允许在 Codex 额度紧张时把选定文件发送给 DeepSeek 并产生费用？也可以先只看面板。”不要自动把当前仓库、整个主目录或所有项目加入清单。

## 4. 接入付费委派

只在用户需要付费委派时执行这一节。若仅要看费用，跳到离线验收。

1. 在实际运行脚本的同一个终端环境检查 `command -v dsh`、`dsh --version`、`node --version`。以 [DeepSeek Harness CLI](https://github.com/deepseek-ai/deepseek-harness/blob/dsh-v0.2.1-rc.5/apps/cli/README.md) 的 headless 接口为准。适配参考版本是 `@deepseek-ai/dsh@0.2.1-rc.5`。不要覆盖用户现有版本。若缺失，可先检查该版本可用性及依赖，再按需安装到独立用户目录。
2. 例如在 Linux 中使用以下命令。若使用独立目录，确保之后每次调用 `bj.py` 的环境都有相同的 PATH。Windows 中也要从实际的 WSL 启动方式复查，不能只验证交互式终端。

```bash
RUNTIME="$HOME/.local/share/bj-codex-dsh/runtime"
npm view @deepseek-ai/dsh@0.2.1-rc.5 version engines
npm install --prefix "$RUNTIME" @deepseek-ai/dsh@0.2.1-rc.5
export PATH="$RUNTIME/node_modules/.bin:$PATH"
dsh --version
```

3. 个人密钥只通过委派进程环境变量 `BJ_DSH_PERSONAL_KEY` 提供。优先使用用户已有的本机密钥管理方式。没有时，引导用户在本机私密终端中设置，勿要求把密钥发给 Codex。不要把值写入仓库、配置、命令参数、启动器或日志。仅用 `test -n "${BJ_DSH_PERSONAL_KEY:-}"` 检查是否存在。新终端或桌面进程可能不会继承另一个终端的变量。若使用密钥管理器，请在个人启动入口中按需注入，并在 `references/local.md` 记录入口位置。

   仅需要在同一个 Bash 终端临时使用时，由用户在自己的私密终端运行 `read -r -s -p 'DeepSeek API Key ' BJ_DSH_PERSONAL_KEY`，输入后回车，再执行 `export BJ_DSH_PERSONAL_KEY`。这个设置只对子进程有效，不能证明另一个窗口的桌面 Codex 已取得密钥。
4. 对照[价格表](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)和本地版本核对计费与事件格式。默认委派预算每月 50 元，同一任务累计 2 元，1 元时检查进度，最多 4 次尝试。步骤结束时才检查金额，已发出的请求可能超额。保留默认值，除非用户提出调整。
5. 只有项目外发及付费已获授权、运行环境可用且个人密钥可用时，才在个人副本开启 `enabled`。若用户只要求离线体验或明确暂不启用，保持关闭。若其中一项缺失，报告尚缺的条件。安装验收不需要真实调用。

## 5. 离线验收与交付

在仓库根目录运行测试。测试只使用临时数据和模拟进程。用个人副本的 `BJ` 做状态检查和预览，面板也传同一份 `POLICY`。

```bash
cd "$REPO"
python3 -B -m unittest discover -s bj-codex-dsh/tests -v
python3 -B -m unittest discover -s bj-ai-monitor/tests -v
python3 -B "$BJ" status --mode codex-only
python3 -B "$BJ" preview --mode codex-only <<'JSON'
{
  "project": "demo",
  "purpose": "test",
  "reason": "batch",
  "goal": "补两条边界测试",
  "checks": "验证空输入与重复值",
  "read": ["src/parser.py"],
  "write": ["tests/test_parser.py"]
}
JSON
python3 -B "$PANEL" --demo --summary
python3 -B "$PANEL" --local --summary --policy "$POLICY"
```

- 检查测试结果和因环境跳过的项目。`status` 应返回 `allow: false`，`preview` 应返回 `sent: false`。不要为了验证执行 `run`，也不要用真实项目试发。
- 用创建好的个人入口打开面板，确认能访问本机地址、页面没有“演示数据”标签、数据源与配置正确。首次没有消费、没有快照时允许显示空状态。首次被拒绝或有读取报错时排查路径和权限，不要扩大项目授权。
- 在 Codex 的技能列表确认 `bj-codex-dsh`。若当前会话看不到，提示新开对话或重启 Codex 再核对，不重复复制。
- 交付时用几行中文说明安装位置、打开面板的方法、Skill 是否可见、付费委派是否启用、授权的项目代号、测试结果及尚待确认项。没有实测的项目标记为未验证。

## 日常使用

安装后，在已授权的个人项目中直接用自然语言沟通。明确指定时可在句首加 `$bj-codex-dsh`。

| 你可以这样说 | Codex 应怎样处理 |
| --- | --- |
| 今天只用 Codex，别花 API 费用。 | 本次不派发，使用 `codex-only`。 |
| 今晚还要做两小时，按额度自动分工。 | `auto` 配合 `--minutes 120`，额度够用或信息不可靠时优先 Codex。 |
| 这批测试可以花 DeepSeek 的钱，帮我省点额度。 | 可临时使用 `eco`，即使没有快照也可能付费。仍核对项目和预算。 |
| 这个月 DeepSeek 花了多少？ | 先运行 `python3 -B "$PANEL" --local --summary --policy "$POLICY"`，分开报告估算、已核对和待核。 |
| 哪几项反复花钱还没通过？ | 先看[账本汇总](bj-codex-dsh/references/monitoring.md)，只展开相关任务。 |

## 更新与停用

- **更新**　先检查仓库变更和个人副本。备份个人配置与本机说明，只在干净分支使用 `git pull --ff-only`。对比后更新 Skill 脚本和说明，合并新增配置字段。保留本机路径、预算、已有授权、启用状态和账本。重复离线验收，不重复安装同名 Skill。
- **暂停付费**　将个人副本的 `enabled` 改为 `false`，检查 `status`。这会阻止新委派，已发出的请求仍要核对。只读面板可继续使用。
- **关闭面板**　在对应终端按 Ctrl+C。需要移除工具时，只处理确认过的个人安装目录和入口，默认保留 `~/.local/state/bj-codex-dsh/` 下的账本与候选成果。
