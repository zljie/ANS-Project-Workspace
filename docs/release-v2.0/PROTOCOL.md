# 对齐与接力协议

本协议把判断留给具体角色，把能确定的条件交给 CLI。每个管理根只登记一个项目。宿主可采用对话、值班人员、定时任务或本地事件队列。所有入口最终提交相同 JSON，CLI 从不解析任意执行命令。

## 从意图找到证据

以[本机画布计划](../../examples/canvas-plan.json)和[对齐输入](../../examples/canvas-intent.json)为例。计划复用 Control 的 Goal、Decision、Risk 与质量策略，以及 Scrum 的 Story、Sprint、Task。先查看已有记录，`plan` 只用于新增，不能覆盖已存在的工作项。修改已有正本按[文件契约](../Records.md)审阅和更新。

| 用户要看到的结果 | 对应位置 | 可复验的观察 |
|---|---|---|
| 同一浏览器恢复本地草稿，共享超出范围 | GOAL-1 / GSC-1、DEC-1、术语“草稿” | 确认保存边界和版本，未选定的关键问题阻止冻结 |
| 添加“登记 → 复核”并保存 | STORY-1 / AC-1、TASK-1、flow.js、app.js | 原生断言和 `browser.json` 验证逻辑及配置，质量策略保留正反例 |
| 重新读取、刷新并重开标签页后仍有两个节点与连线 | CASE-1、`acceptance.json#readback` | 新检出、独立浏览器上下文、双视口文字和前后截图 |
| 空白画布不能保存 | CASE-2、`acceptance.json#blank` | 点击保存后出现“请先添加流程” |

功能地图从同一版案例和 Task 引用派生，包含入口、操作、预期、相关文件、测试及正反例。`skill context --mode review` 展示这份映射。Wiki 的 `wiki/business/intent-摘要.md` 按 OKF 0.3 保存术语、边界、功能地图和来源摘要。知识页仍是草稿，修改须复核。运行状态从 Scrum 读取，不能根据 Wiki 标记签收。

### 哪些问题需要 Owner

- 一项、一文件、无新产品选择的可逆改动可选 `fast`。术语、问题和分镜传空数组。保留完整验收、授权、任务映射和预算。已有同一目标的上一版时，它必须仍为全局当前版并已有合格候选、上下文和验收无变化，角色不变，路径、资源和额度不扩大。
- 多文件或产品变化使用 `full`。给出目标价值、术语边界和三到六格分镜。每格写使用者、触发、界面或输出、操作、前后状态和 `case`，可用 `also` 引用同场景的其他案例。全体案例须有分镜和验收条件对应。
- 问题引用同一目标的有效 DEC，提供两到三个选项、各自后果、推荐和实际选择。优先解决最能改变用户结果的问题。`product` 与 `irreversible` 必须有 Owner 的实际决定。例行 `engineering` 由协调者依原 Goal 授权选择。重回早先目标时仍核对该目标最近的契约。产品决定须继续引用或用同一目标的后继 DEC 正式替代。引用是操作人提供的索引，宿主负责核实身份、授权及实际确认内容。
- 所有路径都绑定已确认 Goal、授权的单一离线 fixture、ANS 角色和质量契约。一个契约覆盖该 Goal 的全部 Task、每组 Task / AC 和每项 GSC。工程检查仍检查整个项目。缺少实际环境、版本、授权或客观检查时停在缺口处。

### 什么会使旧结果失效

`align preview` 全程只读。`align draft` 重算版本，只有摘要相同才能写入 Control。最新草案立即取代上一版的交付资格。`align freeze` 再核固定输入、已回答问题、保护项、参与者与授权。**确认意图和接受交付是两次不同的判断。**

版本是规范化契约字节的 SHA-256，包含前版引用、范围、角色、额度、目标上下文、初始代码提交和分支、受保护的测试与浏览器计划摘要。`impact` 与 `superseded` 列出受影响的旧任务、重要决定和已知证据，按目标保守失效，不猜测业务影响。快速路径带着既有产品决定继续。已合格的同一 Goal 再做全量工程复验时，若意图、角色、分工、验收、上下文及保护项未变且预算不增加，`basis` 会保留前次决定的版本和确认摘要。无需重复提问，独立验证仍需重跑。控制文件、章程、项目指南、授权、风险、ANS、质量条件、词汇或保护项发生漂移时先检查 `align status`。运行中先隔离旧工作，再由协调者停下旧循环。新版本从预览重新开始。

开发在获准的实现文件上产生新提交时，契约版本保持不变，候选基线随提交变化。仅能在有效租约内通过 `submit` 选入符合范围且与独立检出一致的已提交结果。分支切换、工作区脏改动、无关仓变化或新证据取代旧检查都会阻止旧候选放行。

## 一次受控交接

接续[快速上手的全新合成项目](../CLI.md#从新项目走到冻结)。示例使用已有正确实现演示一次无代码变化的复验。`WS`、`AWP`、`CODE`、`PW`、`CACHE`、`LAB` 沿用上文。每次准备事件时读当前修订，随后只发送保存的那个文件。生产项目不得照抄示例中的授权和人员标识。

~~~sh
"$AWP" -C "$WS" loop prepare start --mode delegated --actor lead --session control \
  --id begin-1 --json > "$LAB/start.json"
"$AWP" -C "$WS" loop send --file "$LAB/start.json"
"$AWP" -C "$WS" loop status
"$AWP" -C "$WS" loop prepare claim --task TASK-1 --actor maker --session dev-1 \
  --id take-1 --json > "$LAB/claim.json"
"$AWP" -C "$WS" loop send --file "$LAB/claim.json"
"$AWP" -C "$WS" loop receipt take-1 --json > "$LAB/ack.json"
"$AWP" -C "$WS" loop packet TASK-1 --json > "$LAB/packet.json"
LEASE="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["lease"])' "$LAB/ack.json")"
COMMIT="$(git -C "$CODE" rev-parse HEAD)"
"$AWP" -C "$WS" loop prepare submit --task TASK-1 --actor maker --session dev-1 \
  --id submit-1 --lease "$LEASE" --commit "$COMMIT" --json > "$LAB/submit.json"
"$AWP" -C "$WS" loop send --file "$LAB/submit.json"
"$AWP" -C "$WS" loop packet review --json > "$LAB/review.json"
~~~

实际开发时只在包内 `checkout` 的授权文件操作，隔离仓有自己的 Git 索引。由有权选取候选的宿主或集成人员核对并选择提交，然后才准备 `submit`。接入源仓的读取引用本身不授权写源仓。CLI 比对两边基线、改动路径、文件模式和 Git blob，不替工作者迁移修改。带实际修改、失败和重试的完整样本见 [demo.py](../../tools/demo.py)。

`TEST_READY` 产生唯一的独立检查提议。宿主把 `review.json` 交给另一条获准会话。评审包只提供原目标、案例、版本、候选、授权与预算，不携带开发者自评。以下命令由独立检查者或其受信适配器执行。

~~~sh
"$AWP" -C "$WS" loop prepare check --actor checker --session qa-1 \
  --id check-1 --json > "$LAB/check.json"
"$AWP" -C "$WS" loop send --file "$LAB/check.json" --playwright "$PW" --browser-cache "$CACHE"
"$AWP" -C "$WS" loop receipt check-1
"$AWP" -C "$WS" delivery --check
"$AWP" -C "$WS" board --check
~~~

### 既有目标的一次单文件小改

假设上面的画布刚获得了合格候选。现在只把保存动作抽成同一文件内的具名函数，用户行为、产品选择和资源都不变。用下面的示例生成更窄的预览，先核对 `basis` 指向原来批准的版本、`impact.evidence` 包含原观察且 `approval` 为 `goal`。若预览要求新的产品确认，应按实际变化重新对齐。

~~~sh
python3 - "$INTENT" "$LAB/followup.json" <<'PY'
import json, sys
from pathlib import Path
intent = json.loads(Path(sys.argv[1]).read_text())
intent.update(track="fast", brief="把保存动作抽为同文件的具名函数，保持本地草稿契约和所有用户结果。",
              terms=[], questions=[], frames=[])
intent["slices"][0]["paths"] = ["app.js"]
with Path(sys.argv[2]).open("x") as f:
    json.dump(intent, f, ensure_ascii=False, indent=2)
PY
"$AWP" -C "$WS" align preview --file "$LAB/followup.json" --json
# 核实本次预览后将新 version 填入 NEXT_VERSION，引用只用于这个合成项目
"$AWP" -C "$WS" align draft --file "$LAB/followup.json" --confirm "$NEXT_VERSION"
"$AWP" -C "$WS" align freeze --actor lead --confirm "$NEXT_VERSION" --authority fixture:local-only
"$AWP" -C "$WS" delivery --check
~~~

此时最后一条必须退出 1，独立验收为 `NOT_RUN`。按本节的交接命令为新版本生成新事件、领取新的工作副本。只改 `app.js`，将保存按钮的匿名监听函数命名为 `saveDraft`。提交隔离副本，由获准的集成方选取对应改动。重读所选提交 SHA，提交任务，交给新检查会话复测两个视口。原决定仍适用，技术和独立回执都应更新。见[两种入口的实测摘要](evidence/fast.json)。

### 四种启动方式

| `start --mode` | 持久化状态 | 开始条件 |
|---|---|---|
| `interactive` | NEEDS_APPROVAL | 已冻结后，协调者以 `approve --reason …` 确认本次启动。不能代替产品确认 |
| `delegated` | READY | 按已有授权直接提供首批可领取任务 |
| `scheduled` | SCHEDULED | 随 start 提交带时区的 `--due`，须在本轮截止前。到点由宿主发送一次 `tick` |
| `event` | ARMED | 宿主核对外部来源后，由协调者发送 `trigger --reason …`。事件 ID 固定，重放只返回回执 |

四种方式都没有常驻计时器或网络监听。适配器只需读取状态、传递固定结构、启动已授权的本地会话和归档回执。宿主失联期间不会自行启动工作。事件没有任意命令、URL 或额外权限字段。

## 宿主适配契约

可用 `schema intent|contract|freeze|event|ack|packet|review-packet|independent` 逐项导出结构。每次只传一个名称。动作字段组合、引用、时钟、任务拓扑和版本等额外约束由 CLI 校验。

1. 读取 `loop status --json`。只分发 `outbox` 中的提议。提议会随前置任务、冲突资源、剩余额度和最新修订重算。观察提议不会建立租约。宿主不得按提议个数同时启动工人，先逐个领取并核对已获租约。
2. `prepare` 默认生成唯一 ID 和五分钟有效期，也接受固定 `--id`。事件绑定项目、版本、当前修订、参与者、会话、动作和过期时间。新事件最多提前一小时准备，超过 4096 字节、未知字段、过期、错误修订或版本均拒绝。相同 ID 不可换载荷。并发抢占失败先查状态，再为仍有效的操作另行准备。
3. 首次接收后，Scrum 追加带本地证明的顺序记录。回执含请求和记录摘要、修订、时间、阶段、租约、原因、下一步和已有证据引用。丢响应时以 `loop receipt EVENT-ID` 查询当前版本，或原样重送。`duplicate=true` 不产生新工人。检查先写 `begin`，再实际运行，结束时才写 `finish`。提交完成回执时再次核对租约、时钟和质量回执。超期或被并发复测取代的结果停在 BLOCKED。`begin` 和退出 0 都不能当作通过。
4. 一次领取对应一个新会话和独立 Git 检出。`packet` 包含目标、约束、Story、Task、授权、前置项、当前提交、可写路径、案例、剩余时间边界及修复信息。宿主把自己的真实会话标识与包内会话对应。提交必须匹配人、会话、任务和租约。`review-packet` 只交给不同的检查者。使用同一模型也要重新启动独立上下文，身份唯一性由可信宿主负责。
5. `check` 先重跑既有 `assure`，再由独立检出重放业务入口。浏览器场景使用独立计划、双视口、可见断言和原始 PNG，支持 `{"reload":"page"}` 刷新和 `{"reopen":"entry"}` 关闭原标签页后在同一浏览器上下文新开入口。只在原标签页保存的数据不能通过重开路径。仅改名或换断言的相同行为不能重复证明另一个案例。`python-json` 和 `node-json` 直接运行已授权的本地应用，每步一个新进程，stdin 和 stdout 是 JSON 字符串映射。只延续本案例的临时数据目录，最多 16 步。没有任意脚本字段。
6. 按 `delivery --check --json` 读取逐项预期、实际、差异和证据路径。原生测试、技术质量、独立端到端、人工评审、Owner 签收、部署各自独立。`REPAIR` 重新开放失败任务及其下游。若技术层失败则保守地重新提交整组任务。修复再次独立验证，禁止提交自填 `PASS`。`CANDIDATE` 只提供集成评审输入，最终由人决定后续动作。

## 等待、中断与停止

| 现场 | 恢复条件 |
|---|---|
| 业务信息缺失或主动暂停 | 协调者发 `wait` 或 `pause`，记录 `--reason` 和 `--next-step`。`resume --reason …` 恢复先前阶段，已占用资源与时钟不重置 |
| 开发者或检查者中断 | 查 `loop status`、`loop receipt` 和现场，确认原进程已停。过期后以 `recover --lease … --reason …` 确认，开发租约另带 `--task`。随后用新会话和新 ID，消耗原来的预算 |
| 进行中检查 | `VERIFYING` 不能被另一次检查覆盖。原进程完成或明确收回前不重发。协调者可以显式 `stop --reason …` 废止本次结果，但仍须确认外部进程确实停止 |
| 预算耗尽、环境不可用、记录冲突、漂移 | `STOPPED`、`BLOCKED` 或 `attention` 不提供继续派工的许可。先保留现场，处理冲突或人工重新确定目标与额度。旧授权无法自动延长 |
| 代理或机器更换 | 同机按原记录重建。换机器不复制本机密钥，不沿用未验证的旧回执。在可信克隆重新绑定和核对、起草新版本，再验证 |

默认并发 1、检查最多 2 次、总派工 8 次、总时间 1800 秒、每份租约 600 秒。范围分别为 1–4、1–4、2–64、1–86400 秒、1–3600 秒。租约不能超出总预算。工人与检查各计一次派工，检查开始即扣除次数，等待也消耗总时长。单版最多 256 条接力记录，预留结束空间。协调者主动停止不能用于跳过失败后重启同一版本。

本机锁、路径声明、端口和数据库标签只约束协作方。Git 检出隔离工作文件，不能防止不受信程序访问主机。只运行可信的无凭据合成项目，资源标签不会实际占端口或连数据库。CPU、内存、模型 token、费用、网络和进程树强制隔离须由宿主另行实施。实际宿主调用与离线演练的界限见[核验记录](VERIFICATION.md)。
