# codex-dsh

个人开发用的 Codex 与 DeepSeek Harness（dsh）协作工具。目标是先用好 Codex 的订阅额度，在额度可能不足、任务边界清楚时再考虑付费委派。

**当前是默认关闭的 Skill 草稿。** 下载仓库不会安装 Skill、启动后台服务或调用 DeepSeek。

| 入口 | 当前进度 |
| --- | --- |
| [bj-codex-dsh](bj-codex-dsh/SKILL.md) | 已有任务预览、委派脚本、候选改动检查和离线测试。默认没有授权项目。 |
| [用量与费用账本](bj-codex-dsh/references/monitoring.md) | 已有本地 SQLite 记录、费用估算、验收记录和命令行报表。 |
| [bj-ai-monitor](bj-ai-monitor/README.md) | 单页面板的设计稿。自动判断订阅额度、按进度调整重试和图形界面尚未实现。 |

## 在新电脑上离线验证

使用 Linux 或 Windows 的 WSL，在个人目录中运行。测试只需要 Python 3.10 或更新版本和标准库，无需安装 dsh 或提供 API 密钥。压缩日志测试需要 Python 3.14 及其 `compression.zstd` 模块。

```bash
git clone https://github.com/innovationbj/codex-dsh.git
cd codex-dsh
python3 -B -m unittest discover -s bj-codex-dsh/tests -v
```

可用下面的示例检查任务格式。预览不读取项目文件、不写账本，输出中的 `sent` 应为 `false`。

```bash
python3 -B bj-codex-dsh/scripts/bj.py preview <<'JSON'
{
  "project": "demo",
  "purpose": "test",
  "reason": "batch",
  "goal": "补充空输入和重复值两条测试",
  "checks": "覆盖两种边界情况，保留现有断言",
  "read": ["src/parser.py"],
  "write": ["tests/test_parser.py"]
}
JSON
```

## 使用前须知

- [默认配置](bj-codex-dsh/policy.json) 保持 `enabled: false` 和空项目表。准备启用时，先阅读[委派与验收](bj-codex-dsh/references/delegation.md)，将 Skill 复制到版本库外的个人目录，在副本中配置。密钥只通过本机环境变量 `BJ_DSH_PERSONAL_KEY` 提供。
- 即使是只读委派，也会发送所选文件的内容。仅对允许外发的个人材料使用。候选改动留在本机，需独立验收。
- 现有脚本在每个步骤结束时检查本次运行的累计费用，实际费用可能超出阈值。同一任务最多额外尝试一次。价格来自配置快照，启用前请核对。费用未知时需先对账。
- 个人账本和候选文件保存在 `~/.local/state/bj-codex-dsh/`。换电脑可以从空账本开始，无需同步账号、聊天记录或项目数据。
