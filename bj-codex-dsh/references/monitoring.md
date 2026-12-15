# 监控与调整

优先回答三个问题。哪类工作占用最多 Codex 调用，哪些委派一次通过，哪些任务在等待和返工上花费过多。保留未经验证的样本，不把它们算进通过率。

## 记一次工作

沿用 [委派与验收](delegation.md) 的 `BJ` 变量。`ID` 取自 `run` 或 `local` 输出的 `task`。每项工作用一个编号，首次执行和所有续做共用该编号。关闭期间不登记任何任务。将来启用后，账本只记录被登记的任务，无法代表账号的全部活动。

```bash
python3 -B "$BJ" local myapp test baseline --size 3:cases
python3 -B "$BJ" close "$ID" accepted --seconds 186
python3 -B "$BJ" detail "$ID"
```

- `local` 仅给由 Codex 直接完成的工作登记对照记录，不重复登记已经委派的同一任务。参数依次为项目代号、用途及原因。尽量填入与委派样本口径一致的 `--size`。原因可选 `baseline` 对照、`tiny` 小改、`risk` 风险、`unclear` 需求不清、`blocked` 外部能力不可用、`user` 用户指定。
- `close` 每项工作只执行一次。`accepted` 原样通过，`fixed` 经修正后通过，`takeover` 改由 Codex 重做，`rejected` 舍弃，`unverified` 尚无法验证。返工后通过使用 `fixed`。除原样通过外，加 `--issue` 指明 `scope`、`requirements`、`quality`、`environment`、`cost`、`timeout` 或 `other`。`--seconds` 选填实际端到端耗时，包含派发、等待和主控复验，无法测量则省略。
- `detail` 显示单项任务每次运行的模型、强度、执行状态、耗时、工具调用与失败数、各步输入、缓存、输出、时段和估算费用。`step_start` 是 DSH 推理步骤，单步可能包含多次请求尝试。不要将它等同于供应商的 HTTP 请求次数。工具次数也要单独看。
- 运行成功、验收通过、采纳部分意见是不同概念。评审按整项工作能否直接使用来结案。若需要处置未通过的候选，保留其记录。

## 对齐 Codex 用量

仅处理用户允许统计的个人日志。Windows 桌面和 WSL 的会话目录可能不同。每个已完成的主轮次只关联一个已结任务。同一任务可重复使用 `attach`，每次关联一个不同的主轮次。一次会话包含多轮；不要用会话编号替代主轮次编号。

```bash
python3 -B "$BJ" attach "$ID" "$ROOT_TURN_ID" "$ROLLOUT"
```

可在末尾追加同一轮次的子任务日志。`ROOT_TURN_ID` 来自 `token_usage_record.payload.root_turn_id`，缺失时才用 `turn_id`。`ROLLOUT` 是对应的本地文件。只按该标识读取用量，按 `response_id` 去重，剔除识别到的 `codex-auto-review`。普通 JSONL 使用 Python 3.10 以上，压缩的 `.jsonl.zst` 和 `.jsonl.zstd` 需要带 `compression.zstd` 的 Python 3.14 以上。若无法确认对应关系、同一轮混合多项工作或记录尚未结束，保留未知，不强行分摊。

`input` 为未缓存输入，`cache` 为已缓存输入，`output` 含推理，`reasoning` 仅作细分。没有日志的任务不会填零。缺少关联轮次或子任务日志会低估实际消耗。复盘时按 `logged_turns` 核对关联轮次，不能把部分记录当完整成本。Plus 的 5 小时与周额度看账号用量页，模型、上下文、推理和缓存都会影响消耗，不能按调用次数或 Token 比例直接推算。参见 [OpenAI 官方用量规则](https://learn.chatgpt.com/docs/pricing)。

## 费用与异常

`~/.local/state/bj-codex-dsh/ledger.sqlite` 是本技能的本机账本，`proposals/` 存放临时候选结果。默认价格依据 [DeepSeek 官方定价](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)，估算时按北京时间每步完成时刻区分高峰与闲时。法定节假日可在 `off_peak_dates` 中按 `YYYY-MM-DD` 列出，默认未填写，节日可能高估。价格是快照，最终金额看服务商账单。

- 初始试用参数见 [policy.json](../policy.json)。按自然月汇总本技能发起的运行，跨月按开始时间计。先检查[任务总预算和进度规则](delegation.md)，派发前为当次运行预留检查点所需金额或剩余任务预算中的较小值。同一账本最多一项在跑。续做跨月时仍计算同一任务的全部已知费用。月预算不涵盖其他来源的消费。
- 缺用量、超时或异常退出时不猜金额。未知费用会阻止后续派发。`python3 -B "$BJ" report --details` 可以找到未结编号。对照真实账单核实后，用 `python3 -B "$BJ" settle "$ID" "$N" "$AMOUNT"` 登记该次运行序号和人民币金额。若记录仍为 `running`，仅在已核实进程完全停止后追加 `--confirmed-stopped`。不要用零元清除未知状态。无法核实时，Codex 继续可独立完成的工作。
- 委派统计和用户的其他 DeepSeek 消费分开。脚本不查询平台余额，不上传日志，不读取账号凭据。账本不保存任务正文、模型回复和工具参数。

## 按需复盘

```bash
python3 -B "$BJ" report
python3 -B "$BJ" report --since "$DAY" --project myapp --size 3:cases --json
python3 -B "$BJ" report --details
```

`DAY` 用北京时间的起始日期。`budget_months_all_projects` 按每次开始执行的自然月列全局预算支出，跨月返工归到实际运行月份，不受任务筛选影响。下方任务分析按建单日期筛选，按项目、用途和路线统计，同项返工归到原任务。`--size` 可精确筛选相同规模。`--json` 展开用途、分工原因、强度、已知费用、重试、工具错误、接管原因及可用的 Codex 样本。`--details` 另含逐任务数据，仅在需要排查时用。

1. 先看记录覆盖率。若费用或验收结果缺失，先说明缺口。首过率为首次原样通过数除以已判定任务数，未结和无法验证不进入分母。修正率 `fixed_rate` 为修正后通过数除以可用数（原样通过与修正后通过之和）。重新派发次数、人工修正、接管与舍弃分别列示。P90 只包含提供总耗时的任务。
2. 选相近规模、同用途、相同验收标准的历史对照。比较每件合格交付的 Codex 调用和未缓存输入、端到端耗时、DSH 成本。`usable_codex_mean` 仅覆盖有记录的可用任务，必须同时看 `usable_codex_samples` 和 `usable`。`codex_observed` 包括被舍弃和接管的已关联调用。`all_dsh_cny_per_usable` 把所有尝试的已知费用除以可用数，有未结、未验证或费用未知时留空。返工和接管的代价计入原任务。没有同类样本时只列观察值。
3. 额度不足时，调用多且能独立验证的工作才值得优先尝试委派。经常接管，先看失败原因。范围不清就收窄任务，等待过久就合并碎片任务，质量问题反复出现就改由 Codex 完成。每轮只调整一个因素。涉及用户体验、数据正确性或安全的回归优先处理。不要只追求委派次数，不为测试重复跑真实付费任务。
