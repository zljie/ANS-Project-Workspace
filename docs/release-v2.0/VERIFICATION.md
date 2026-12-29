# AWP 2.0 验收与复验

完整结果以实际测试的提交、树、单文件摘要与两个 `result.json` 为准。分支名和手动填写的 PASS 不作为证据。所有业务样本均为临时创建的本地项目。演练的 Owner、授权引用、环境和 Git 提交仅用于这些样本。

## 先验基线

2026-12-29 UTC 在修改前对已发布的 `26543b0e5f84bf906feae4bf92312464b101c4cc` 单独归档、构建并执行 [1.5 验证方法](../CLI-1.5.md#从提交复验)。原单文件 SHA-256 为 `1d700ef109d078bbe15f09ca62ccb2d6813d17e41e5d2dee3b914cb0610a1eca`。

| 入口 | Python | 测试 | 记录的 CLI 调用 | 非预期退出 | 质量正例 / 总数 | 技术截图 | 本机清单 |
|---|---|---:|---:|---:|---:|---:|---|
| 1.5 source | 3.9.6 | 70/70 | 521 | 0 | 9/19 | 11 | `source-bfch0dn_/result.json` |
| 1.5 zip | 3.13.18 | 70/70 | 521 | 0 | 9/19 | 11 | `zip-5fn7hee5/result.json` |

每份清单逐一核过 235 个原件。其余 10 例为故意构造的质量反例。用 1.5 包运行首批新增用例时，4 例因没有 `align` 而未通过，保留 `dist/dev/RED-1.5.log`。这与旧版自身回归分开统计。

## 2.0 精确归档与基线比较

[实测工程提交](https://github.com/zljie/ANS-Project-Workspace/commit/03aa0b31df676792bf22c4101321020d62e1e3c7)为 `03aa0b31df676792bf22c4101321020d62e1e3c7`，树 `22f7cb32c12430ce90aed748095de357af96f7cb`。按[双入口命令](../CLI.md#从提交复验)从该提交分别归档、构建、复验。两次构建的可执行单文件 SHA-256 均为 `aa3b64d8077db50a4d8326cf61434b80ea9b1e9456167e37bec3ba764f55b9e3`。每个入口保留 70 条旧回归，新增 46 条。两个入口运行的是同一套用例，不能把两次运行相加当作不同用例。

| 入口 | Python | 测试 | 记录的 CLI 调用 | 跳过 / 非预期退出 | 质量正例 / 总数 | 重算摘要的文件数 | 本机清单 |
|---|---|---:|---:|---:|---:|---:|---|
| 2.0 source | 3.9.6 | 116/116 | 1202 | 0 / 0 | 9/19 | 369 | `source-qyautjuz/result.json` |
| 2.0 zip | 3.13.18 | 116/116 | 1202 | 0 / 0 | 9/19 | 368 | `zip-p46lb1yu/result.json` |

| 入口 | 接力观测行 | 不同独立回执 | 技术通过但独立失败 | 可评审的独立回执 | 不同截图摘要 | 原回执重读 |
|---|---:|---:|---:|---:|---:|---:|
| source | 424 | 7 | 4 | 2 | 6 | 8 |
| zip | 424 | 7 | 4 | 2 | 6 | 8 |

[四次分入口的清单摘要](evidence/regression.json)列出 Git 提交、起止时刻、原清单路径和文件摘要、实测环境及状态。CLI 次数只统计测试夹具写入 `cli.jsonl` 的调用。并发子进程、受控时钟注入和独立审查等不另行推算。质量正反例和独立业务验收分别统计。接力行包含读操作，按回执标识去重。独立回执总数包括原件中存留的历次检查。技术通过但独立失败和可评审回执只计实际读取过的交付报告。例如连续两次失败到达上限时归档两份回执，只读取最终那一份差异。不同测试场景、丢失原件演练和同一观察的重复查询不能折算成业务成功率。

源码比单文件多一份原件。逐目录对比定位到连续失败演练中技术路径 `configure` 的桌面截图，源码两次运行留有两个不同的图像摘要，单文件两次共用一个。两组的检查次数、独立场景、截图引用及判定一致。不同文件数不作为成功条件。

[工程提交的打包走查](evidence/archive.json)从上述归档生成两次相同的便携包，解压核对 107 份文件。用解压的单文件重跑画布并安装技能，再以解压的源码核对看板和 `skill context`，得到 `INTEGRATION CANDIDATE` 和 `READ_DELIVERY`。仅有单文件入口的合格清单时，工具拒绝打包。另在临时副本上逐一截断一张合成截图、增加虚假测试计数、拿走一份独立回执及换用错误的单文件摘要，四次均拒绝，恢复副本后验真通过。

为了让文档能引用已存在的确定提交，本节及统计摘要作为后续文档提交保存。发布包按其 `COMMIT` 对应的完整提交重新执行双入口复验，逐个检查文件清单与原件。最终包、`.zip.sha256`、`dist/evidence/<完整提交>/` 和解压走查均留在本机。检验 Git 副本时按指南中的复验命令重新生成，不依赖发布者的本地身份或密钥。

## 验收矩阵

| 要证明的能力 | 正向和否证路径 | 实测入口 |
|---|---|---|
| 1.5 治理与 1.0 兼容 | 单项目、原生 ANS 安装与上下文、OKF 严格校验、事务、工程质量和旧式协作。保留原有测试，切换项目版本和工程检查显式选项 | [1.5 测试清单](../release-v1.5/VERIFICATION.md)、[兼容命令](../CLI.md#兼容命令) |
| 可执行对齐 | 版本预览、有效 DEC、术语、分镜、案例和完整追踪。拒绝开放问题、错版确认、重复动作、漏项、越权、保护项写入或循环依赖 | [test_alignment.py](../../tests/test_alignment.py) |
| 交付准入 | 未冻结、伪报结果、过期版本、错误分支、丢失原件、其他候选均不能当作成功。检查输出预期、实际、差异和证据，复测不继承旧结论 | [test_delivery.py](../../tests/test_delivery.py)、[画布案例](../../examples/canvas-intent.json) |
| 触发与回执 | 四种触发、状态重建、精确修订、并发重复请求、原事件重试、不同载荷、过期事件、完整回执链与截断识别 | [test_loop.py](../../tests/test_loop.py) |
| 中断和资源 | 真实终止专用测试子进程后重读 begin，核对旧租约、到期和新会话。等待与暂停不重置预算。独立 Git 索引、路径和资源冲突、超时、尝试和派工上限 | [test_loop.py](../../tests/test_loop.py)、[test_delivery.py](../../tests/test_delivery.py) |
| 独立评审反例 | A → B → A 权限约束、丢本机检查点仍保留占用、写完成回执时精确到期、同基线质量回执交错和关闭页面后丢数据。时钟边界由测试进程定点注入，交错质量检查另起真实命令 | [test_boundaries.py](../../tests/test_boundaries.py) |
| 升级与回滚 | 旧版根只读、冲突保留、清单权限恢复、新依赖阻止撤回。另用已发布 1.5 包产生真实浏览器回执再跨版复核 | [test_upgrade20.py](../../tests/test_upgrade20.py)、[migration_trial.py](../../tools/migration_trial.py) |
| 通用技能入口 | 安装字节、同名保护、符号链接、只读模式、无授权、草案阻塞、续接和实际验收。自然语言选择与命令路由分开取证 | [test_entry.py](../../tests/test_entry.py)、[skill_trial.py](../../tools/skill_trial.py) |
| 发行包 | 嵌入与源码一致的 CLI、技能和浏览器适配器，重建逐字节一致、文件清单、执行权限、拒绝混入私有文件或仅填 PASS 的清单 | [test_distribution.py](../../tests/test_distribution.py) |
| 接力宿主 | 固定 JSON、每份新会话、配置枚举检查、独立检查提议、不同进程重放真实入口。明确区分手工角色、离线模拟和模型调用 | [experiment.py](../../tools/experiment.py)、[host_trial.py](../../tools/host_trial.py) |

## 重现方法和证据等级

基础依赖与双入口完整命令见[从提交复验](../CLI.md#从提交复验)。升级和撤回的命令见[发布说明](RELEASE.md#撤回与保留现场)。运行目录均在 `dist/` 下，存放原始测试输入、完整命令、退出码和结果。不要将本机证明密钥、个人目录、运行缓存或原始私有记录提交到项目。

| 层次 | 可证明 | 无法据此证明 |
|---|---|---|
| JSON 契约 | 结构、引用、字段、审批与预算规则可在 CLI 检查 | 对端具备会话能力或已实际派工 |
| 本机离线 | 真实 Git、原生 ANS、Node 或 Python、浏览器、隔离进程与回执。角色回复由确定性程序提供 | 有模型参与、其他宿主等效、真机移动端体验 |
| 原生会话 | 明确选择并调用当前已安装的宿主，核对不同线程摘要、操作摘要、观测和结果 | 服务端模型路由的独立证明、全部 IDE 一定能发现技能、人员真实身份 |
| 人工与生产 | 只能由授权方另行签认 | 本次未进行业务签收、生产部署、无条件合并或业务项目迁移 |

~~~sh
python3 -B tools/demo.py --entry source --ans-source "$ANS" --playwright-source "$PW" --browser-cache "$CACHE"
python3 -B tools/demo.py --entry zip --ans-source "$ANS" --playwright-source "$PW" --browser-cache "$CACHE"
python3 -B tools/experiment.py --entry zip --ans-source "$ANS" --workers compare
~~~

只有下列可选示范会请求模型，需已有相应授权、宿主和可用账户，可能消耗 token。固定请求 `gpt-6.3-astra` 和 `persistent`，临时、只读、关闭网络搜索、记忆读取和再委派。账户凭据由宿主自行管理。脚本不在默认回归中启动模型，不在不支持时降级参数。

~~~sh
python3 -B tools/skill_trial.py --live --entry zip --ans-source "$ANS" \
  --playwright-source "$PW" --browser-cache "$CACHE"
python3 -B tools/experiment.py --live --entry zip --ans-source "$ANS" --workers compare
~~~

## 实际入口与样本

小 M 的测试环境为 macOS 27.2.1 arm64、Git 2.54.0（Apple Git-157）、Node 22.23.5、playwright-core 1.55.0、Chromium 140.0.7339.16。复验程序使用 Python 3.13.18、PyYAML 6.0.5 和 jsonschema 4.26.0。两版锁定同一 ANS 和 OKF 对象。独立的原生会话演练使用 Codex CLI 0.180.0，显式指定 `gpt-6.3-astra` 与 `persistent`。本机只能记录请求值、独立线程、调用结果和用量，没有独立核实服务端路由。

[完整命令走查](evidence/guide.json)在新项目中按快速上手及接力协议运行。`preview`、草案、冻结、领取、工人包、独立检查包、检查回执和最终交付的版本均为 `e66ae5ef259ccd174bacf4ec3306b6f3db3f55f726c239f859849cdff144497b`。未冻结时阻塞，回读的两个回执和首发摘要分别一致。项目级技能安装后只读评审路由为 `READ_ONLY`。

| 演练 | 记录的 CLI 调用 | 结果与可核对原件 |
|---|---:|---|
| [画布源码](evidence/canvas.json) | 32 | `dist/demo/run-0q90yzg6/`，工程 PASS、读取失败，按修复包重交后两个场景均通过 |
| [画布单文件](evidence/canvas.json) | 32 | `dist/demo/run-cwv9qike/`，故障与修复同样复现。修复后的代码提交与源码演练相同 |
| [1.5 包到 2.0 源码再回滚](evidence/migration.json) | 23 | `dist/migration/run-ln36lwyp/`，原管理文件、权限和 1.5 工程回执恢复 |
| [1.5 包到 2.0 包再回滚](evidence/migration.json) | 23 | `dist/migration/run-1vr60xg1/`，同样恢复 72 份文件。两次再次升级后工程复测通过，交付仍为 UNFROZEN |
| [原生技能](evidence/skill.json) | 24 | `dist/skill-trial/run-u_bwrw5x/`，演练脚本的 CLI 次数单列，另有两次原生只读会话 |

[可逆小改](evidence/fast.json)在两个额外的合成项目重复了同一文件内的函数提取。每个入口 36 次 CLI 操作。从 `6f72da598290d9a77faa995681d07b2484fdea0a` 改至 `eefb6833fda4064a2bccaf67be7ce2aba21dfeb2`。原产品选择保留，新冻结版本独立状态为 NOT_RUN。只在新的技术回执、独立观察与候选代码匹配后才重新通过。完整操作见[快速路径示例](PROTOCOL.md#既有目标的一次单文件小改)。

画布演练使用相同的意图文件和代码提交 `253f2a50f486ee60af355f23dc4e2ffbadca12df`。不同项目的 `PROJECT.md` 含各自的导航生成时间，因此上下文和契约摘要有区别。每个项目内开发、失败、修复和复测都使用同一版意图。两种入口的读取步骤均先得到“尚未配置”，之后在两个视口重开时都能读回版本及连线。每轮按原件摘要逐一复核截图，失败时有 6 处截图引用，修复后 8 处，不按图片数量折算验收数。`failed.json` 和 `delivery.json` 给出预期、实际、差异及证据位置。

项目安装的 `SKILL.md` 与包内文件的 SHA-256 均为 `c9706914edf993d8de61daa66085032c2a0d52b5f266dba8e42a164e02af2be5`。两条不同会话均实际读取技能及带当前版本的 `skill context`。点名 `$awp-goal` 时准确识别草案被阻塞，独立状态为 NOT_RUN。冻结并实际重放成功后，用户只描述验收需要，另一会话自动找到技能，答复可提交候选评审并引用相同的完整版本。两次会话前后逐文件核对内容摘要，排除 Git 内部文件，均无变化。这两个样本验证了本机的只读验收入口，六种标准提法中的其余五类由 CLI 路由和隔离演练覆盖，未逐条进行原生模型激活测试。

独立审查另外使用只读上下文核对实现副本，把五个发现逐一转为可复现的回归。见[审查及修复记录](SPRINT.md#review)和[审查摘要](evidence/review.json)。该审查与技能会话均未计入并发实验。

### 外部读取契约

[逐份定义与样本摘要](evidence/schemas.json)记录了源码和包分别导出的 28 份 JSON Schema。两组字节逐份一致，均通过 Draft 2020-12 定义检查。每组另以带格式校验的验证器核对了快速上手的 16 份输入和输出，覆盖意图、契约、冻结、4 次事件、6 份回执和查询、工人包、独立检查包及独立回执。这里的 6 次只表示读取了 6 份 JSON，其中两份为重读，不会据此增加派工和验收次数。这次核对独立于回归套件的统计。

~~~sh
"$V/python" -B - <<'PY'
import hashlib, json, subprocess
from pathlib import Path
from jsonschema import Draft202012Validator

index = json.loads(Path("docs/release-v2.0/evidence/schemas.json").read_text())
for name, expected in index["definitions"].items():
    for cli in ("./ans-workspace", "./dist/ans-workspace"):
        raw = subprocess.check_output([cli, "schema", name, "--json"])
        Draft202012Validator.check_schema(json.loads(raw))
        assert hashlib.sha256(raw).hexdigest() == expected, (cli, name)
print(len(index["definitions"]), "definitions, both entries verified")
PY
~~~

每次新建项目时间、租约和观察值都会变化。重跑场景时，用当前入口导出的对应 Schema 核对本次 JSON 的结构和格式。原样本的字节摘要仅用于核对那一次走查。

## 对照实验口径

同一合成需求、初始 Git 对象、质量与验收输入。操作变量为并发度。每组分别新建工作空间，项目导航生成时间和并发配置都会影响契约版本。用初始提交及剔除并发参数后的需求摘要核对实验输入。按 1、2、4 顺序各做一次，每组四项工作和一项独立检查。工作会话只返回本地状态流转需要的三个枚举值，宿主限定输出范围，按独立租约写入配置并顺序选择提交。另一会话核对原始交接包并选择是否请求检查。实际判定来自原生测试和重新启动的应用进程。模型不能写入 PASS。单组最多五次模型调用，单次超时 150 秒，不自动重派。

- 耗时从 `start` 前到 `delivery --check` 返回后，含领取、会话、选择提交、独立验收及 CLI 开销，不含准备初始项目。另存每批工人调用墙钟时间和观测到的并发峰值。
- token 用宿主 `turn.completed` 的输入、缓存输入和输出计数。缓存输入是输入的子集。缺计数时记空值，离线模拟不折算为 token。
- 人工介入按启动后需批准、恢复或确认收回的操作计数。返工按超过首次的任务提交计数。独立验收率分子为实际通过的不同案例，分母为合同案例总数。缺少结果计未通过。
- 一轮观测无法消除顺序、缓存、主机负载和服务时延差异。后续对复杂任务应重复多轮并交错执行顺序，固定角色与模型、运行器、验收案例和资源上限。保留失败与中止，不按最快一次外推加速比。

### 实测数据

[六组摘要及会话指纹](evidence/workers.json)对应同一个初始 Git 对象 `4e193620a8e0514cbe2d5062bf374d1e9622e4cc` 和同一份需求摘要 `1e422d886ad4610a1c29556354de68147df46fe516ff0273f2bb8c9a8daead14`。各组 37 次 CLI 操作。离线工人按程序返回枚举值，原生组每组各有四个开发会话和一个独立检查会话，15 个线程指纹互不相同。每组独立重放四条状态路径，逐项核对回执、原件与候选。耗时包含宿主调用和 CLI 操作。

| 方式 | 工人 | 并发峰值 | 秒 | 输入 token | 其中缓存 | 输出 token | 人工介入 | 返工 | 独立通过 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 离线 | 1 | — | 23.590 | — | — | — | 0 | 0 | 4/4 |
| 离线 | 2 | — | 23.570 | — | — | — | 0 | 0 | 4/4 |
| 离线 | 4 | — | 23.744 | — | — | — | 0 | 0 | 4/4 |
| 原生 | 1 | 1 | 66.914 | 64100 | 0 | 327 | 0 | 0 | 4/4 |
| 原生 | 2 | 2 | 52.646 | 67202 | 0 | 354 | 0 | 0 | 4/4 |
| 原生 | 4 | 4 | 52.511 | 66158 | 0 | 338 | 0 | 0 | 4/4 |

[可执行实验](../../tools/experiment.py)使用新建的本机配置项目。离线和原生原件分别在 `dist/experiment/run-asau2v2f/result.json` 与 `dist/experiment/run-s7ekz1e7/result.json`，每组有 `host.json`、`calls.jsonl` 和 `delivery.json`。并发峰值按本地调用区间的重叠数计算，无法据此推断服务端实际并发。每组只观测一次。一项任务只写一份状态转换配置，演练程序按顺序选择提交，只有模型响应部分可并发。本表不估算生产提速、费用或复杂开发成功率。

本轮两个与四个工人的耗时相差 0.135 秒。三个原生组的独立通过数均为 4/4，人工介入和返工均为 0。该样本不足以支持继续增加并发能缩短用时的结论，默认值仍为 1。
