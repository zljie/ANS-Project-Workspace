# 在 AWP 2.1 核对一个业务概念

## 先看同一个草稿的两种结论

在仓库根或解压后的 `awp-2.1` 目录执行。`ANS` 是[本地固定版本的 ANS](../CLI.md)。本例只用 Git、Python、ANS 和合成项目，无需浏览器、索引服务、模型或远端业务系统。对索引、冻结、回执的后续查询使用与创建时相同的 Python 主次版本。

~~~sh
python3 -B tools/build.py
AWP="$PWD/dist/ans-workspace"
"$AWP" --version
python3 -B tools/semantic_trial.py --entry zip --ans-source "$ANS" --matrix
~~~

把第一行输出的 `dist/semantic/run-…` 填进 `RUN`。每次在新目录运行。`--entry source` 走源码入口。加 `--baseline /绝对路径/2.0/dist/ans-workspace` 可一起运行原版对照。脚本先查 2.0 可执行文件 SHA-256，详见[验收记录](VERIFICATION.md)。

~~~sh
RUN=dist/semantic/run-本轮编号
WS="$PWD/$RUN/download/manager"
"$AWP" -C "$WS" skill context --mode review --task TASK-1 --json
"$AWP" -C "$WS" semantic context --task TASK-1 --json
"$AWP" -C "$WS" semantic trace BIZ-WeeklyReport --json
"$AWP" -C "$WS" semantic trace test_report.py --json
"$AWP" -C "$WS" delivery --check
"$AWP" -C "$PWD/$RUN/strict/manager" delivery --check
~~~

最后一条预期退出 1。`download` 与 `strict` 的代码、测试、输入动作和观察相同。查看 `result.json` 里的 `commit`、`tree` 和 `facts_sha256`。下载策略会把五条发布相关条件列为 `N/A`。发布策略拒绝草稿。`approved`、`mismatch`、`missing`、`disabled` 依次演练发布版通过、审批版本不符、缺独立读回、读回规则未启用。

在 `semantic trace` 的 `paths` 中查看 `concept`、`requirement`、`mapping`、`symbols`、`dependencies`、`baseline`、`test_execution`、`observations` 和 `checks`。复制 `engineering.Evidence.independent` 或 `symbols[].id`，改用 `semantic trace 摘要` 反查。`execution=null` 表示尚无当前独立观察。`qualified` 只表示可提交评审，不赋予业务审批权。

## 给已有 Goal 增加语义复核

沿用[原有登记、计划、对齐与接力](../CLI.md)。先核实管理根、工程授权和已提交的测试环境，再处理下列步骤。示例中 `WS` 指向管理根，`INTENT` 指向对齐意图文件，`PAGE` 是相对 Wiki 内容根的路径。演练脚本已替合成项目完成这些步骤，不要在刚通过的项目直接重复起草。

1. 用 `cite` 建立来源草稿或选择有版本依据的 OKF 页面。确认项目、来源仓与路径、完整提交、文件 SHA-256、术语、边界和产品 Decision。经实际复核的概念用 `type=Concept`、`status=stable`、`x-awp-review=approved`、`x-awp-reviewed-by` 及 `x-awp-concept` 标明。可参考[样例生成器](../../tools/report_fixture.py)和[概念字段](../../examples/reports/concept.json)。不能把样例的 Owner、授权或审批移到真实项目。
2. `semantic index` 默认只读。`--save` 才在管理根 `.awp-local/code-index` 写可重建投影及本地校验材料。只分析该任务声明的输入和测试。下例逐条读取上一步结果填入变量。

~~~sh
PAGE=business/weekly.md
"$AWP" -C "$WS" semantic index --task TASK-1 --save --json
# INDEX 取上一条的 index
"$AWP" -C "$WS" semantic propose --file "$INTENT" --task TASK-1 \
  --page "$PAGE" --index "$INDEX" --json
"$AWP" schema concept
"$AWP" schema semantics
~~~

3. 可重复 `--page`。逐一复核 `ambiguities` 和 `suggestions`，查看具体符号、路径、调用者和测试。将核对过的建议放入 `intent.semantics.bindings`，按任务填入 `indexes`。参考生成的 `$RUN/download/intent.json`、[下载规则](../../examples/reports/rules-download.json)和[发布规则](../../examples/reports/rules-published.json)。它们是不同项目的一版配置。**同一项目改规则要提高配置修订号和已改规则版本号。** 停用时保留 ID，改为 `enabled=false` 并升版。`semantics` 与 Goal、项目要相符。语义绑定使用完整对齐方式 `track=full`。
4. 在 `align preview` 同时核对原契约和 `semantic` 下的规则、映射、来源、版本与摘要。`VERSION` 取 `version`，`CONFIRMATION` 取 `semantic.confirmation`。先起草。只有已有明确 Owner 确认依据时，才使用真实的 `OWNER` 和 `AUTHORITY` 冻结。系统不会自动将建议写成事实。

~~~sh
"$AWP" -C "$WS" align preview --file "$INTENT" --json
"$AWP" -C "$WS" align draft --file "$INTENT" --confirm "$VERSION"
"$AWP" -C "$WS" align freeze --actor "$OWNER" --authority "$AUTHORITY" \
  --confirm "$VERSION" --confirm-semantics "$CONFIRMATION"
"$AWP" -C "$WS" align status
~~~

5. 通过既有[接力协议](../release-v2.0/PROTOCOL.md)启动、领取任务、检查租约和隔离副本。用 `loop packet TASK-1` 取任务知识。宿主按原授权选定候选提交，AWP 不合并分支。若提交改变，先对原索引检查影响，再对所登记的干净候选重建。`impact` 显示 `STALE` 时预期退出 1。切换分支、仓或工作树后不能沿用旧索引。

~~~sh
"$AWP" -C "$WS" semantic impact --index "$INDEX" --json
"$AWP" -C "$WS" semantic index --task TASK-1 --previous "$INDEX" --save --json
# NEW_INDEX 取新的 index。COMMIT、LEASE、SESSION、ACTOR 来自当前候选和租约
"$AWP" -C "$WS" loop prepare submit --task TASK-1 --lease "$LEASE" \
  --actor "$ACTOR" --session "$SESSION" --commit "$COMMIT" \
  --index "TASK-1=$NEW_INDEX" --json
~~~

6. 同一仓有多个受影响任务时可重复 `--index TASK-ID=摘要`。若未换提交且索引未变，直接沿用原提交步骤。只换快照可重新核对原端点，改了语义来源、接口身份、约定测试、规则或工作树需要重新评审。保存事件原文，用 `loop send --file …` 投递，重试时复用同一事件，先用 `loop receipt EVENT-ID` 查收。独立验收者读取 `loop packet review`，按原流程发 `check`。以 `delivery --check` 和 `board --check` 的当前结果为准。`board --engineering --check` 仅检验工程条件。

## 可选 SCIP 与宿主

[工具版本、许可与命令](REFERENCES.md)列出需自行审核的本地文件。下例替换现有索引命令即可。缺少依赖时不会静默切换适配器或安装软件。

~~~sh
"$AWP" -C "$WS" semantic index --task TASK-1 --adapter scip-python \
  --scip "$SCIP" --indexer "$SCIP_PY" --save
python3 -B tools/scip_trial.py --entry zip --ans-source "$ANS" \
  --scip "$SCIP" --python "$SCIP_PY" --typescript "$SCIP_TS" --java "$SCIP_JAVA"
python3 -B tools/guard_trial.py --entry zip --ans-source "$ANS"
~~~

`--adapter` 也接受 `scip-typescript` 和 `scip-java`，分别使用 `SCIP_TS` 与 `SCIP_JAVA`。试验脚本只跑提供路径的索引器。根 `tsconfig.json` 及继承链要显式纳入任务输入。只改别名也必须重建。SCIP 图由声明的文件完整重算。语言、配置与运行证据边界见[设计](DESIGN.md)。

最后一条仅在新合成检出运行真实 Git pre-commit。另给 `--codex /已审核的绝对路径/codex` 才会做临时 Codex CLI 试验。先审阅[试验代码](../../tools/guard_trial.py)和[宿主限制](REFERENCES.md)，尤其是一次性信任选项。程序不会为用户安装 Hook。托管方在租约内从检出根调用 `semantic guard --host git-pre-commit|codex-prompt --task … --version … --lease … --actor … --session …`，传入真实会话参数，Codex 还须在标准输入发送实际事件。不得把手写事件或普通命令调用记录当宿主拦截。
