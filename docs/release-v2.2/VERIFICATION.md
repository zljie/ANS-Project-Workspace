# AWP 2.2 验收记录

## 检查对象与口径

以 `release/v2.1@d7cc139c05b5f7bfccc74715f3af0ede46c23ca1` 为对照。沿用旧版 145 项，包括 2.0 的 116 项。测试名称指纹按完整 unittest ID 排序计算。旧测试只调整目标版本和包内目录断言，补充证据保存范围。每次用 Git 对象在新目录重建和执行，验收依据是两个入口对应实际提交的 `result.json`、原始回执、浏览器观察和业务读回。工作记录仅用于说明过程。

| 检查 | 放行所需结果 |
|---|---|
| 候选绑定 | 工作树、Git 索引、提交、任务、环境和数据版本与当前选择相符。受保护输入和审批变化需要重审 |
| 消息及调度 | 同事件同结果，错角色、旧修订、旧候选、过期、撤销及越权拒绝。准备和实施可并行，QA 与专家结果在任一顺序下不得相互覆盖 |
| 真实业务验收 | 自测可通过但保存不全时独立读回必须失败。补片后产生新候选，旧用例结果不计入当前覆盖 |
| 宿主 | 区分角色目录、项目 Skill 发现、实际模型执行、宿主事件、QA 结论和 Owner 决策。无真实观察不报告成功 |
| 迁移与回退 | 旧管理根预演不变，开放租约时禁止升级。升级后旧证据过期，回退逐文件核对，产生新依赖后拒绝回退 |

## 复验命令

`ANS`、`PW`、`CACHE`、`OKF` 为既有本地依赖。`OLD15`、`OLD20`、`OLD21` 为相应精确提交重建的 zipapp 绝对路径。`PY` 为可运行 PyYAML 和 jsonschema 的验证解释器。基础 CLI 使用 PATH 上的 Python。以下命令逐条串行执行，`ENTRY` 依次选择 `source` 和 `zip`。

~~~sh
"$PY" -B tools/qualify.py --entry "$ENTRY" --ans-source "$ANS" --okf-source "$OKF" \
  --playwright-source "$PW" --browser-cache "$CACHE"
# 两入口都通过后，按当前提交制包
"$PY" -B tools/package.py
~~~

在解压后的同一便携包根执行以下合成项目演练。每组产生新目录，互不借用可变状态。

~~~sh
"$PY" -B tools/orchestration_trial.py --entry "$ENTRY" --ans-source "$ANS" --baseline "$OLD21"
"$PY" -B tools/migration_trial.py --entry "$ENTRY" --baseline "$OLD15" --ans-source "$ANS" \
  --playwright-source "$PW" --browser-cache "$CACHE"
"$PY" -B tools/migration20_trial.py --entry "$ENTRY" --baseline "$OLD20" --ans-source "$ANS"
"$PY" -B tools/migration20_trial.py --entry "$ENTRY" --baseline "$OLD21" --ans-source "$ANS"
"$PY" -B tools/semantic_trial.py --entry "$ENTRY" --matrix --baseline "$OLD20" --ans-source "$ANS"
"$PY" -B tools/guard_trial.py --entry "$ENTRY" --bus --ans-source "$ANS"
"$PY" -B tools/demo.py --entry "$ENTRY" --ans-source "$ANS" --playwright-source "$PW" --browser-cache "$CACHE"
~~~

可选主机检查需已有对应工具。`tools/discovery_trial.py --entry "$ENTRY"` 运行一次本机项目发现，不申请模型回合。SCIP 参数与本地工具锁见 [2.1 来源](../release-v2.1/REFERENCES.md) 及 [SCIP-TOOLS.json](../release-v2.1/SCIP-TOOLS.json)。真实模型演练不在资格测试或默认脚本内，只有获得相应授权才可运行。

### 数据口径

- 配置和时间轴两例的 2.1 与 2.2 各使用相同应用代码、初始与修复提交、同一测试和业务回答，另核对每步输入和结果。前者走原接力，后者启用总线、分批检查，并在配置例加入专家。结果对照涵盖新增工作，不能当作单项微基准。
- 墙钟含项目初始化、安装项目 Skill、工程检查、独立验收和查证。CPU 是子进程的 user 与 system 增量。RSS 是同一试验程序中累计子进程峰值，不按样例求和。队列时间是 AWP 实际可领取时刻到签收前领取时刻，旧版缺此字段，不估为零。
- 预设两个首轮失败样例。误放指首次错误结果获准，误拒指修复正确且证据齐全后仍被拒绝。分批中途未完成属于应有阻断。脚本没有真实人工传话，统计 `loop prepare` 交换文件与同基线重复工程检查作为可复测的操作量。不能据此估计人工工时或通用提速。
- 模型 token 只取真实宿主完成事件的 usage，输出已经包含其中的推理 token。离线不推算 token。任务状态、角色数量、HTTP 200、消息已读和自测全绿均不能单独计入业务通过率。
