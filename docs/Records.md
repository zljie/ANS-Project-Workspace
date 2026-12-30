# 文件契约、证据与恢复

## 2.2 增量

[智能体协作总线（Agent Collaboration Bus）](release-v2.2/DESIGN.md) 复用冻结契约和 Scrum 接力记录。角色、资源与工件清单进契约，岗位任务、租约和宿主观察随原事件落盘。Evidence 中的 `candidates/<摘要>.json` 只保存精确候选引用。验收记录仍在 `independent/` 和 `raw/`，签收记录仍在 `loops/`。看板每次从本地正本重建。

遇到宿主响应不确定，先查 `loop receipt` 和原宿主的唯一会话。不要依据群聊空闲、投递成功、模型回复或一次工程检查替代独立验收。原件缺失恢复原文件，同一检查不得重复占用。如需改候选或切环境，按[操作指南](release-v2.2/CLI.md)重新绑定。升级和回退先看[迁移步骤](release-v2.2/RELEASE.md)。

## 2.1 增量

可选的 [项目本体与语义检查](release-v2.1/DESIGN.md) 沿用下表中的权威记录。未启用语义的项目可沿用原流程。

| 保存位置 | 核对内容 |
|---|---|
| Wiki 中的 OKF 概念页 | 业务 ID、修订号、来源定位、边界、关系与复核标记。草稿保留为候选 |
| Control 契约与冻结记录 | Owner 确认的规则、端点、版本与内容摘要。工程授权按原规则核对 |
| `.awp-local/code-index/摘要.json` | 绑定本机、检出、Git 版本和任务输入的可重建静态索引。旧索引保留，变化后先查影响，再按当前检出重建 |
| Scrum 接力事件与 Evidence 回执 | 检查时机、实际端点和判定。独立回读另有原件，交付时重新核对 |

使用 [任务上下文与双向追溯](release-v2.1/CLI.md) 查看所需记录，升级和回退先看[迁移步骤](release-v2.1/RELEASE.md)。`board --engineering --check` 只判断工程条件。

## 2.0 增量

沿用下表的五域和原记录 ID。新增文件只在实际使用时创建。当前管理根的默认交付判断见 [操作指南](CLI.md)，字段、版本和恢复边界见[对齐与接力协议](release-v2.0/PROTOCOL.md)。

| 权责 | 新位置 | 核验方式 |
|---|---|---|
| Control | `contracts/序号-版本.json`、同名 `.freeze.json` | 规范化内容摘要、前版、选择、授权引用、当前上下文与保护项。只有最新版本可激活 |
| Scrum | `loops/版本/序号-摘要.json` | 请求、前一条摘要、状态、回执和本机校验证明。重放审查全链，事件 ID 在该版本内去重 |
| Wiki | `wiki/business/intent-摘要.md` | OKF 术语、边界与功能地图，承载知识草稿 |
| ANS | 既有锁、绑定和执行期 Context Pack | 对应 Goal 的 requirements 携带同一版 `delivery.json`。上游模板和角色保持原样 |
| Evidence | `independent/摘要.json`、`raw/摘要.json`、`raw/摘要.png` | 关联检查请求、独立会话、尝试、技术回执、基线和原件。只能记录可核对事实 |

`.awp-local/contract-head.json` 与 `.awp-local/loop-heads/` 保存本机见过的最高版本和修订，辅助识别截断。工人副本在 `.awp-local/workers/租约/code`。这些文件、凭据与原始观察不进入仓库。仅有便携历史不能在新机器上恢复授权。可选入口安装到管理根 `.agents/skills/awp-goal/SKILL.md`，只对该项目生效。2.0 的 `board --engineering --check` 保留原工程检查口径。

## 1.5 增量

Control 的 `quality.json` 解释具名正反例、安全和浏览器路径。Scrum 的 `handoffs/TASK-*/序号-摘要.json` 记录合作状态。Evidence 的 `checks/序号-摘要.json` 引用核验原件和截图。三者均服从根清单中的模块路径。临时锁、原件密钥和事务恢复点位于本机，不能作为正式状态或授权正本。原有 Task 校验口径保留，完整工程判断看 `board --check`，具体边界见 [1.5 指南](CLI-1.5.md)。

## 兼容记录

以下约定本地 1.0 候选的可执行子集。参见 [操作示例](CLI.md) 与 [锁定设计](AWP-1.0-Design.md)。静态模板没有治理效力。运行时从文件建立引用，不依赖原聊天、常驻服务或插件数据库。

## 一项事实放在哪里

| 记录 | 唯一位置 | 主键与校验 |
| --- | --- | --- |
| 项目和静态登记 | `project.yaml` | `project.id`、五个不重叠的相对模块路径、唯一 repo ID 和 env ID |
| 目标、决定和风险 | Control 的 `goals/decisions/risks` 各自目录 | `GOAL-*/DEC-*/RISK-*`。条件 ID 在 Goal 内唯一。决定替代用新 ID 和 `supersedes`，必须同 Goal 且无环 |
| 故事、迭代和任务 | Scrum 的 `stories/sprints/tasks` 各自目录 | `STORY-*/SPRINT-*/TASK-*`。Story 把 AC 映射到 GSC，Task 绑定 Story 及 AC、repo、环境、角色、输入、测试、阻塞和下一步 |
| 知识 | Wiki 的 `wiki/` | OKF 0.3 bundle。`raw/`、`schema/` 与业务工作项位于 bundle 外 |
| 框架和实例 | ANS 的 `ans.lock.yaml`、`instance.yaml`、`profiles/`、`bindings/`、`policies/`、`skills/` | 通用角色与 Skill 由精确版本的 ANS 注册表引用。项目只扩展本地绑定与边界 |
| 事实回执 | Evidence 的 `artifacts/`、`runs/`、`verifications/`、`releases/`、`acceptance/`、`raw/` | 文件名是该记录字节的 SHA-256，按摘要引用前置记录，追加及关联纠正 |

`Control` 等名称代表 `project.yaml.modules` 中声明的路径。已支持自定义相对目录，移动时须同步维护导航、忽略规则和有效引用。兼容扫描只提出映射。既有 ANS 的 Markdown 工作项不被自动改写成 AWP JSON。两套在途正本须先解决归属。里程碑、章程、积压、缺陷和复盘保留文档入口，CLI 不替人排期或改变这些状态。

## 编辑与校验

在工作空间以外也可以运行 `ans-workspace schema <名称>`。可选对象为 `project environment goal decision risk story sprint task lock instance profile binding artifact run verification release acceptance`。命令输出内置的 Draft 2020-12 Schema。程序还核对跨文件 ID、引用、Git 对象、摘要和实际权限边界。不会加载项目提供的远程 Schema。

- 新记录从各模块 `templates/` 起草，移入对应目录时使用 `<ID>.json`，填写项目 ID、修订、作者、带时区时间和范围。更新时比较已有修订，在管理仓库保留变更历史。已确认的决定和证据须保留原件。
- `project.yaml` 等机器文件仅接受 UTF-8 严格 JSON，拒绝重复键和未登记字段。文档 ID 使用 ASCII 字母、数字、点、下划线或连字符，展示名和正文可使用中文。版本锁与回执由工具产生，勿手工修订以消除报错。
- `project.id` 在创建时固定。`repositories[].commit` 保存首次登记的精确提交。`status.candidate.commits` 读取当下各仓库 HEAD。分支仅用于定位。对 assume-unchanged 或 skip-worktree 路径显示未核实，使用完整检出后再验证。未提交修改会阻断验证，命令不会自动提交、还原、移动源文件或更新分支。
- 环境声明包含 `id/kind/scope/data_version/authorization/credential_ref`。引用不能代替身份核验。凭据只可用 `env:名称`、`vault:位置` 或 `keychain:名称` 指向受控位置。不要在命令、清单、来源标题或原始输出中填写秘密。测试入口只运行无凭据的 `fixture`。
- `doctor` 的 READY 仅指当前支持的本地准备条件。缺失真实授权仍须由有权责任人处理。可只做获准的探索。doctor 实测本机的 Python 和 Git。浏览器、模型、子 Agent、恢复、部署和凭据默认 `UNVERIFIED`，声明为必需时阻断。没有派工、生产写入、升级应用、签收或发布命令。

## 证据如何成立

1. 运行前冻结整个仓库组合、环境、ANS 提交及配置摘要。摘要覆盖根清单、锁与实例、项目角色/规则/Skill/绑定、选择的知识规范、Goal、决策、Story 和任务验证范围。普通任务进展与下一步可变，不能单独制造通过或抹掉历史。
2. `verify` 以任务中的受控文件为输入，隔离检出对应仓库的精确提交，逐一比较当前文件与 Git 对象。原生 ANS Context Pack 编译并检查 Goal、适用决策、Story、Task、实例、候选、输入与测试。角色、仓库绑定、项目策略、选中的扩展及 Wiki 规范逐项留存路径和摘要。使用原生 `post_dev_verify` 采集执行，保留实际执行进程的有效 UID、主机名摘要、调用 ID、角色绑定、工具版本、适配器摘要、命令、时间和退出码。角色绑定不证明专业 Agent 实际启动。
3. 复核命令、输入哈希、原始输出、实际断言数和原生结果。断言不符记 `FAIL`。环境错误、无法识别的结果、零测试、跳过、输出受限或运行中版本变化记 `BLOCKED`。未执行记 `NOT_RUN`。仅完整条件下的实测成功记 `PASS`。前置校验失败且未启动测试时命令返回阻断原因，不生成虚构 Run。
4. 原始记录只写入忽略区。已跟踪私有原件、目标文件会被 Git 收录、历史测试记录摘要不符时停止追加。常见凭据模式或过大输出触发抑制，敏感内容检测并非完整的防泄漏方案。Evidence 用内容摘要连接工件、运行、核验及同一任务的前次验证。核验记录最后写入，未完成的 Run 不计通过。受控原始材料须按项目保留策略单独保管。
5. `status` 重算摘要、回执关系及当前适用性。`CURRENT` 表示仍适用，`STALE` 只支持旧基线，`UNVERIFIED` 表示原始回执或本机来源校验不足。最新有效核验按任务计入一次。缺项、不同环境或不同版本的结果不能合并为整体验收。`coded=PRESENT` 仅说明声明的实现文件存在且非空，`committed=MATCH` 表示其内容等于当前提交。两者都不证明功能正确。
6. `.awp-local/receipt.key` 是本机生成、仅当前用户可读写的随机密钥，用 HMAC 关联本机生成的 Run。它能发现误拼、移植或未配套的手填回执，不能防御同一账户下可改程序和密钥的写者。不可将其提交、分发给其他 Agent 或当成人员签名。跨宿主重新实测，涉及业务接受时仍需独立确认。

### 外部发布和接受回执

当前只检查外部已有 JSON 回执，不执行发布、批准或代签。使用 `schema release` 和 `schema acceptance` 确认字段。`raw` 及发布所需的 `readback` 是 `raw/<sha256>.json` 的字节摘要。原件需包含相符的 `project/goal/gsc/actor/outcome`、`kind`（release、acceptance 或 readback）、`issuer`、`receipt` 和 `candidate`。这里的 `candidate` 为冻结候选对象规范 JSON 字节的摘要。规范编码为 UTF-8、键排序、两空格缩进、保留非 ASCII 字符并在末尾追加一个换行。

外部结构化回执同样按文件字节摘要命名。Control 的 `decision` 指向对应 Goal 的授权依据。即使字段、摘要和读回齐全，当前 CLI 仍没有可信的外部签认适配器，只能展示 `reported` 和 `UNVERIFIED`。没有回执则保持 `NOT_RUN`。换机缺少原件时列出 `missing_originals`。已存在的原件损坏会阻断就绪、返回退出码 1，同时保留可独立核对的测试事实。产品内部发布、软件部署与业务接受分别取证。

## 恢复清单

| 现场 | 可执行处理 |
| --- | --- |
| 新会话或换目录 | 先读 `PROJECT.md`、`AGENTS.md` 与根清单，运行 `status --json` 查看来源、约束、下一步、候选和缺口，再运行 `doctor`。 |
| 初始化中断 | 保留 `.awp-init.json`。排除 Git、路径或权限问题，重复相同 `init`。只复用内容一致的已写文件。发现非空差异先人工核对并备份。 |
| 本机绑定缺失 | 从获准的管理仓库副本恢复。对相同 repo ID、用途及授权引用逐个重复 `attach --external`，仓库必须含首次登记提交。按 `pending_bindings` 核对剩余本机绑定，恢复后再登记新 ID。按原锁的源与提交重复 `instantiate`。不要从别人处复制本机密钥。 |
| 安装或版本漂移 | 保留现有副本与冲突。检查 `upgrade --dry-run` 和来源对象，在干净隔离副本以原提交重建。对照定制后重新验证。没有自动覆盖、回退或换锁。 |
| 单任务验证中断、过期或原始材料不可用 | 核实当前范围、授权与输入，保留原记录，在当前候选再次 `verify`。缺失的受控原件只能从可信归档恢复。摘要不符时先调查原件，不得重写摘要。 |
| 2.0 接力中断 | 先核对 `loop status`、`loop receipt EVENT-ID` 和实际工人。检查已预约时禁止另行派工。确认进程停止、租约过期后，按[回收步骤](release-v2.0/PROTOCOL.md#等待中断与停止)显式恢复。单独运行 `verify` 不能完成接力。 |
| 2.0 交付证据丢失或候选变动 | 用 `delivery --check` 定位差异。同机可信归档可恢复完全一致的原件。候选或契约已变化时保留历史，重新对齐并单独重测。 |
| Wiki 需要复核 | `cite` 只添加可定位来源，保留旧修订。人工核对引用与正文，按日期追加 log。内置检查支持本工具生成的单行 JSON 值 YAML 头及 JSON 对象头。更复杂 YAML 标记待复核，用固定版 OKF 校验器进一步检查。 |

CLI 使用本机 POSIX 目录短锁、排他新建和写前内容比对。同一管理根的协作写入串行，测试期间不持有项目锁。它不能约束绕开 CLI 的任意外部写者，也不提供跨设备分布式事务。
