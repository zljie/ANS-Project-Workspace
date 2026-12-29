# AWP 2.0 验收与复验

完整结果以实际测试的提交、树、单文件摘要与两个 `result.json` 为准。分支名和手动填写的 PASS 不作为证据。所有业务样本均为临时创建的本地项目。演练的 Owner、授权引用、环境和 Git 提交仅用于这些样本。

## 先验基线

2026-12-29 UTC 在修改前对已发布的 `26543b0e5f84bf906feae4bf92312464b101c4cc` 单独归档、构建并执行 [1.5 验证方法](../CLI-1.5.md#从提交复验)。原单文件 SHA-256 为 `1d700ef109d078bbe15f09ca62ccb2d6813d17e41e5d2dee3b914cb0610a1eca`。

| 入口 | Python | 测试 | 记录的 CLI 调用 | 非预期退出 | 质量正例 / 总数 | 技术截图 | 本机清单 |
|---|---|---:|---:|---:|---:|---:|---|
| 1.5 source | 3.9.6 | 70/70 | 521 | 0 | 9/19 | 11 | `source-bfch0dn_/result.json` |
| 1.5 zip | 3.13.18 | 70/70 | 521 | 0 | 9/19 | 11 | `zip-5fn7hee5/result.json` |

每份清单逐一核过 235 个原件。其余 10 例为故意构造的质量反例。用 1.5 包运行首批新增用例时，4 例因没有 `align` 而未通过，保留 `dist/dev/RED-1.5.log`。这与旧版自身回归分开统计。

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

## 对照实验口径

同一合成需求、初始 Git 对象、质量与验收输入。操作变量为并发度。每组分别新建工作空间，项目导航生成时间和并发配置都会影响契约版本。用初始提交及剔除并发参数后的需求摘要核对实验输入。按 1、2、4 顺序各做一次，每组四项工作和一项独立检查。工作会话只返回本地状态流转需要的三个枚举值，宿主限定输出范围，按独立租约写入配置并顺序选择提交。另一会话核对原始交接包并选择是否请求检查。实际判定来自原生测试和重新启动的应用进程。模型不能写入 PASS。单组最多五次模型调用，单次超时 150 秒，不自动重派。

- 耗时从 `start` 前到 `delivery --check` 返回后，含领取、会话、选择提交、独立验收及 CLI 开销，不含准备初始项目。另存每批工人调用墙钟时间和观测到的并发峰值。
- token 用宿主 `turn.completed` 的输入、缓存输入和输出计数。缓存输入是输入的子集。缺计数时记空值，离线模拟不折算为 token。
- 人工介入按启动后需批准、恢复或确认收回的操作计数。返工按超过首次的任务提交计数。独立验收率分子为实际通过的不同案例，分母为合同案例总数。缺少结果计未通过。
- 一轮观测无法消除顺序、缓存、主机负载和服务时延差异。后续对复杂任务应重复多轮并交错执行顺序，固定角色与模型、运行器、验收案例和资源上限。保留失败与中止，不按最快一次外推加速比。
