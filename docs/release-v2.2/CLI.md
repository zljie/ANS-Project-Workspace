# 智能体协作总线（Agent Collaboration Bus）与交付看板

从一句话开始。例如“配置返回了成功，请核对九条规则、正文版本和输出格式是否都已落盘。先给我看失败时会怎么处理。” [awp-goal](../../skills/awp-goal/SKILL.md) 先读当前目标和已有决定。只要求讨论或复核时保持只读。接下来由已获授权的项目负责人组织交接，Owner 只需处理真正的产品选择、权限缺口与正式接受。

## 一次完整的本地演练

在源码或便携包根运行。`ANS` 是含固定提交 `b275e31047344843c6d75ce40ab542b775cd4eaa` 的本地 AI-Native-Scrum Git 根。环境要求见[快速上手](../CLI.md)。不需要安装任何宿主、网络服务或模型。

~~~sh
python3 -B tools/build.py
AWP="$PWD/dist/ans-workspace"
"$AWP" --version
python3 -B tools/orchestration_trial.py --entry zip --ans-source "$ANS"
~~~

也可以选择 `--entry source`，或只运行 `--case configuration`、`--case timeline`。每次在 `dist/orchestration/run-…` 下新建合成仓、管理根和日志。测试程序只向这些隔离项目写入。参数 `--baseline /absolute/path/to/2.1/dist/ans-workspace` 打开固定摘要的旧版对照。两版使用同一 Git 提交、相同操作和业务期望，程序逐步比较实际回答。不要把真实项目路径传作演练目标。

从输出的一个 **2.2** 目录继续，令 `RUN` 为这个目录的绝对路径。示例所用的管理根是 `manager`。

~~~sh
WS="$RUN/manager"
"$AWP" -C "$WS" skill status --json
"$AWP" -C "$WS" skill context --mode accept --goal GOAL-1 --json
"$AWP" -C "$WS" bus inbox --actor lead --json
"$AWP" -C "$WS" bus trace AC-1 --json
"$AWP" -C "$WS" board --check
"$AWP" -C "$WS" delivery --check --json
~~~

`result.json` 记录每个候选的工程检查、实际读回、工件、阶段、等待毫秒和资源口径。`calls.jsonl` 逐条保留参数、退出码和返回。只在本机查原件，避免照搬含工作目录的日志。配置案例还可用 `bus trace schema.json` 和 `bus trace rules.json`。时间轴用 `bus trace timeline.json`。命中多个候选时先看 `currency`，再按 SHA、证据摘要或候选 ID 缩小范围。

## 如何读业务进度

| 时刻 | 配置案例的可见结果 | 允许的下一步 |
|---|---|---|
| 设计待选 | `DECISION_NEEDED` 或 `FREEZE_NEEDED` | 查决定来源，解决实质问题，核实审批 |
| 初次选定集成提交 | 工程通过，候选有独立 ID，尚无业务读回 | QA 和风险专家分别领取 |
| 返回 200，独立进程读到 8/9 | `saved=PASS`、`readback=FAIL`，该 AC 失败 | 按差异修复。旧候选通过的其他用例标为历史 |
| 修复后先跑 CASE-2 | 新候选 `PARTIAL`，CASE-2 为 `valid`，CASE-1 为 `not_run`，AC 为 0/1 | 下一份 QA 包只含 CASE-1 |
| 全部有效且必要审查通过 | `candidate=READY`，业务 AC 为 1/1 | 交给 Owner 评审。接受、发布仍分别显示未执行 |

`board --json` 中的 `delivery_board` 还给出每个 Story、AC、用例的环境和数据版本，当前与退回的候选、证据、决定来源、待领取消息、依赖、资源占用、租约和宿主状态。`assignments[].wait_ms` 从首次可领取到实际领取，`lease_ms` 为领取至结束或读取时的经过时间。`acknowledged_ms` 为签收到结束的时间，可能包含等待。实际脚本时长看 `independent_observations[].duration_ms`。这些时长不能推断模型执行时间。

`valid` 只表示该范围的当前证据有效。即使 AC 达到 1/1，仍可能欠缺风险审查。`fail` 有明确反例，`unknown` 缺可靠观察，`not_run` 尚无对应检查，`stale` 关联已失效。看 `delivery --check` 和 `board --check` 的退出码、`qualified` 与详情。`board --engineering --check` 沿用工程口径。

## 对接已获准的项目

1. 用 `skill context --mode review`、`status` 和 `align status` 先读真实登记。角色是稳定岗位，替换具体执行会话时使用新租约。按现有权限检查 Goal、仓、环境、ANS 锁、测试、产品决定及其依据。需要升级时先读[发布与迁移](RELEASE.md)。
2. 用 `schema intent`、`schema bus`、`schema event`、`schema seat`、`schema delivery-candidate` 查看结构。可参考[高风险配置](../../examples/orchestration/configuration/intent.json)或[普通时间轴](../../examples/orchestration/timeline/intent.json)。每个 Goal 的完整契约明确正反例、只允许修改的文件、依赖、运行预算、工件和独立读回位置。所有示例授权仅用于合成演练。
3. `align preview --file INTENT` 预演，展示场景和待决选项。`align draft --file INTENT --confirm VERSION --actor ID` 由 full 的产品设计或 fast 的负责人提交。`align freeze --confirm VERSION --actor ID --authority REF` 按 `approval` 核对真实授权引用。`owner` 由登记的 Owner 决定。`goal` 使用已有 Goal 的授权且 actor 必须为 lead。启用语义时另传 `--confirm-semantics`，沿用 [2.1 的映射复核](../release-v2.1/CLI.md)。
4. 继续用原 `loop prepare start --mode delegated --actor lead --session control --json` 产生 JSON 事件，保存后 `loop send --file EVENT.json`。需要等待批准、既定日期或外部事件时沿用 `interactive`、`scheduled`、`event`。到时不会自动启动宿主。下文示例的 `lead`、`control` 按实际登记替换。没有 `bus` 的契约继续用[原交接协议](../release-v2.0/PROTOCOL.md)。

### 角色收件

先读 `bus inbox --actor ID --json`，选取 `outbox` 中已就绪的岗位。以下所有写操作都带 `--contract VERSION --revision REV --actor ID --session SESSION`。`VERSION` 是完整冻结摘要，`REV` 是当前修订号。会话只服务一个租约，领取后直到结束都用同一个 actor、session、lease 和对应候选。角色变更和扩大权限必须走原审批流程。

| 阶段 | 操作，省略公共参数 | 返回与注意事项 |
|---|---|---|
| 准备验收 | `bus receive --kind plan` | 查看 `packet.packet.positive_negative` 和 `binding`，确认冻结前定义的正反例覆盖 |
| 实施 | `bus receive --kind implementation --task TASK-1` | 仅在 `packet.packet.checkout` 的获准范围工作，保存 `ack.lease` 与 `ack.message` |
| 完成准备 | `bus complete --lease LEASE --binding HASH --result PASS --finding "具名正反例已核对"` | `binding` 来自准备包，未经检查不得签收通过 |
| 集成 | `assure`，再 `bus submit --task TASK-1 --lease LEASE --message HASH --commit SHA` | 由获准的宿主选择集成提交，全部任务完成才有 `candidate`。有语义变化时在提交中追加 `--index TASK-ID=HASH` |
| 质量验收 | `bus receive --kind qa --candidate C`，再 `bus check --lease LEASE --candidate C` | 选择全部剩余用例。普通 JSON 可用一个或多个 `--case CASE-ID`，浏览器或语义旅程必须完整执行。浏览器参数同旧版 `loop send` |
| 风险复核 | `bus receive --kind review --candidate C`，再 `bus complete --lease LEASE --candidate C --binding C --result PASS --finding "已核对工件、差异和兼容范围"` | 专家独立读取同一候选。可与 QA 并行。FAIL 或 UNKNOWN 另传 `--category`，保留实际发现和依据 |
| 查回执 | `loop receipt EVENT-ID`、`bus packet LEASE` | 分别读已接收事件和当前有效包。阶段和业务结果须单独核对 |

`bus receive` 合并一次本地领取、签收与读取，返回 `ack` 和 `packet`。每个写动作完成都读 **返回的修订号**，不可假设自动加一。`check` 有开始和完成两条记录，期间可能另有专家回执。建议为每个新动作提供稳定的 `--id`。省略时按参数生成 ID。相同请求重送返回原回执，重复收件的包为 null。内容不同的同 ID 或旧修订拒绝。并发冲突先查原事件，再重读收件箱，确认未执行且仍需执行才重新申请。

`complete` 的 `--finding` 为 8 至 400 字符，不接受链接或凭据。失败类别为 `design`、`implementation`、`review`、`evidence`、`environment`、`approval`。工程问题由原角色修复，设计和重大选择回到设计与 Owner，证据和环境异常先核实原件。签收事件返回 0 只说明事件已记录。`check` 后总要读取交付判断。

### 外部宿主的显式交接

- 对已授权、可唯一定位的执行席位，用 `bus take --message M` 单独领取。QA 或专家从领取起就传 `--candidate C`。`bus packet LEASE` 只读，不代表获准执行。`bus dispatch --lease LEASE` 先留唯一派工摘要 D。只有新预约可交给适配器。总线不会把任意文字变为命令、URL 或工具调用。
- 宿主按白名单执行后，用 `bus observe --lease LEASE --dispatch D --host-state STATE` 提供观测。已知席位同时传 `--host HOST --thread THREAD`，原生完成带 `--turn TURN --response SHA256`。带群席位时明确 `--room ROOM --member MEMBER`，只支持普通实施。一次性独立 Codex CLI 进程走 `--host codex-cli --invocation SHA256`。响应摘要只证明记录了该摘要，原件由适配器核对。
- `started`、`mailbox`、`needs_input`、`unknown` 均不能签收完成。群聊缺 Turn 即使报告 completed 也保留未知。确认唯一完成后才 `bus ack --lease LEASE`，再按原角色提交或检查。`failed` 仍需负责人处理。不要让结论不明的任务自动重发。
- 掉线先查 `loop receipt` 和实际席位。负责人用原会话 `bus revoke --lease LEASE --reason TEXT` 撤销可定位的任务。仅在确认旧工作已隔离且租约过期后，用原 `loop prepare recover --lease LEASE --reason TEXT` 并带负责人身份和会话，实施任务另加 `--task TASK-ID`，再 `loop send`。无法确认宿主结果时整轮阻断。运行中的 QA 需等结束、过期回收或显式停止。`stop` 撤销本轮调度资格，不能代替操作系统终止进程。

[宿主能力、证据界线与调度策略](DESIGN.md) · [命令实测范围](VERIFICATION.md)
