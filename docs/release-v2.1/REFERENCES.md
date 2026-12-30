# 依据、工具及实测边界

## 从公开资料到 AWP 设计

[AI Engineer 官方讲稿](https://ai.engineer/talks/438fSpJ-FjE-ontologies-as-guardrails-agents)约 9:20–12:06 讨论在不同阶段检查动作，约 13:27–24:05 引出词汇、类别、关系和来源，后段讨论用证据核实断言。这里把检查放在已有任务包、领取、提交、独立验收和交付回读中。项目规则和运行观察分开存放。只参考了 [Apache Ossie 本体表达](https://github.com/apache/ossie/blob/main/ontology/ontology.md)中概念与关系的组织方式，未引入其引擎，也未验证格式互通。

[SCIP 的协议定义](https://github.com/scip-code/scip/blob/v0.10.0/scip.proto)用于定位文档、出现位置、符号与引用。协议与每个索引器分别核对。运行时使用本机显式指定的工具。发行包不含外部工具、包缓存或索引数据库。外部组件的许可信息以相应版本的上游文件为准。

| 对象 | 版本、资料与选择 | 本轮覆盖 |
|---|---|---|
| [SCIP](https://github.com/scip-code/scip) | Apache-2.0，[v0.10.0](https://github.com/scip-code/scip/releases/tag/v0.10.0)，Darwin arm64 | 本机实际生成二进制后由官方 CLI 打印 JSON |
| [scip-python](https://github.com/sourcegraph/scip-python) | [0.6.8](https://registry.npmjs.org/@sourcegraph/scip-python/0.6.8)，包元数据 MIT | Python 实现、调用者、测试以及 AWP 独立读回 |
| [scip-typescript](https://github.com/sourcegraph/scip-typescript) | [0.6.2](https://registry.npmjs.org/@sourcegraph/scip-typescript/0.6.2)，Apache-2.0，TypeScript 6.0.3 | TS 与 JS 静态引用，根配置继承、路径别名改变、完整重建对照 |
| [scip-java](https://github.com/scip-code/scip-java) | [0.14.2 制品](https://github.com/scip-code/scip-java/releases/tag/v0.14.2)及[手动配置](https://github.com/scip-code/scip-java/blob/v0.14.2/docs/manual-configuration.md) | 本地 javac 插件和聚合，导航。生产者元数据实际为 `0.0.0-SNAPSHOT`，版本另用发布制品及内嵌插件摘要判定 |
| [Serena](https://github.com/oraios/serena) | 主体 GPL-3.0-or-later，SolidLSP 另列 MIT | 可在已获授权的宿主中另作实时导航。本轮没有安装、调用或打包 MCP，结果不能自动进入冻结或证据 |
| [GitNexus](https://github.com/abhigyanpatwari/GitNexus) | PolyForm Noncommercial 1.0.0 | 只阅读设计，未安装、复制或引入依赖 |
| [codebase-index](https://github.com/denfry/codebase-index) | [MIT](https://github.com/denfry/codebase-index/blob/main/LICENSE) | 只作轻量导航思路对照，未做本机覆盖测试 |

`paths` 会影响 TypeScript 查找模块的方式，不能单凭它推断运行时加载器。[TypeScript paths](https://www.typescriptlang.org/tsconfig/paths.html) 和 [extends](https://www.typescriptlang.org/tsconfig/extends.html) 说明路径与继承规则。本例取同目录配置，保留父文件和子文件，由实际编译器处理解析，不手算引用目标。

## 工具准备和命令

所有试验仅用新建合成仓。外部源码和工具都应先审核。[摘要清单](SCIP-TOOLS.json)含 GitHub 发布文件、内嵌插件、本次 npm 包完整性与隔离 TS 工具树的 25 个依赖版本。研究环境核对 GitHub Release 的摘要及同名 SHA 文件、npm 注册表的完整性记录。仅在独立研究目录校验过锁文件后，使用 `npm ci --ignore-scripts --no-audit --no-fund` 准备 TS 工具，未运行项目安装器或修改全局配置。CLI 不调用 npm 或包管理器。

`SCIP` 是已核验的可执行文件。`SCIP_PY` 指包内 `index.js`，`SCIP_TS` 指扁平依赖目录中的 `node_modules/@sourcegraph/scip-typescript/dist/src/main.js`，`SCIP_JAVA` 是发行文件 `scip-java-v0.14.2`。工具须位于经过审核的真实路径。PATH 需有 Node 和 Java 21 工具链。适配器锁定打印程序、索引器主要脚本或 Java 制品、TS 编译器摘要。完整外部运行环境仍由操作者核查。非本机架构需另行审核同版二进制，并用 `--scip-sha256` 明确传入摘要，其他平台未验证。

~~~sh
python3 -B tools/scip_trial.py --entry source --ans-source "$ANS" \
  --scip "$SCIP" --python "$SCIP_PY" --typescript "$SCIP_TS" --java "$SCIP_JAVA"
python3 -B tools/scip_trial.py --entry zip --ans-source "$ANS" \
  --scip "$SCIP" --python "$SCIP_PY" --typescript "$SCIP_TS" --java "$SCIP_JAVA"
~~~

试验日志位于 `dist/scip/run-…`，每个子目录有实际入口的 `calls.jsonl`。下列命令示意[适配器实际传参](../../awp/scip.py)。`SRC` 为一次性目录，仅拷贝选中输入。Python 环境清单为空数组。TS 临时配置及 Java 插件均在独立目录中。试验脚本负责生成和核验，勿对业务仓直接套用以下内部命令。

~~~sh
"$SCIP" --version
node --max-old-space-size=512 "$SCIP_PY" index --cwd "$SRC" --output "$OUT" \
  --project-name code --project-version local --environment "$TEMP/env.json" --quiet
node --max-old-space-size=512 "$SCIP_TS" index --cwd "$SRC" --output "$OUT" \
  --no-global-caches --no-progress-bar
javac -J-Duser.home="$TEMP" -J-XX:ActiveProcessorCount=2 -J-Xmx384m -proc:none \
  -classpath "$TEMP/scip-plugin.jar" "-Xplugin:scip -sourceroot:$SRC -targetroot:$SHARDS" \
  -d "$TEMP/classes" "$SRC/Report.java" "$SRC/ReportTest.java"
java -Duser.home="$TEMP" -XX:ActiveProcessorCount=2 -Xmx384m -jar "$SCIP_JAVA" \
  aggregate --no-parallel --output="$OUT" "$SHARDS"
"$SCIP" print --json "$OUT"
~~~

## 原生 Hook 与 AWP 检查点

- [Git pre-commit](https://git-scm.com/docs/githooks) 由真实 `git -c core.hooksPath=本次临时目录 commit` 调用。限定现有租约、主体、路径、工作树和暂存区。一个操作正常产生合成提交，另一操作越界、退出非零且 HEAD 不变。用户可跳过客户端 Hook，故原有 `submit` 检查仍独立执行。
- [Codex Hooks](https://developers.openai.com/codex/hooks/) 对照组和两个实验组都调用本机 `codex-cli 0.180.0`。用独立 HOME、CODEX_HOME、临时目录、只读沙箱和禁用联网搜索的临时进程。只在明确指定 `--codex` 后执行。试验脚本对已检查的临时命令用一次性 `--dangerously-bypass-hook-trust`，不修改持久信任或用户配置，不能照搬到不可信仓库。没有跳过沙箱或工程授权。宿主自身若跳过 Hook、处理器出错或未被信任，未保证一定拦截。
- `UserPromptSubmit` 使用宿主产生的真实输入，记录事件名、工作目录、轮次及提示摘要和返回决定。临时提供方只允许本机回环计数器，丢弃请求正文并返回 HTTP 400，不提供模型响应。无 Hook 对照和有效租约各有一次请求，只有后者包含概念及上下文标记。停止后收到 `block`，没有请求。不能单凭 CLI 返回 0、配置存在或脚本可执行判断原生阻止成功。
- 该 Codex 试验只覆盖提交提示时的上下文与拒绝行为。未测每一工具调用、其他宿主、跨机 Agent 身份、自动 Skill 发现或真实模型推理。`tools/skill_trial.py --live` 是历史可选模型试验，本轮未调用。

~~~sh
python3 -B tools/guard_trial.py --entry source --ans-source "$ANS" --codex "$CODEX"
python3 -B tools/guard_trial.py --entry zip --ans-source "$ANS" --codex "$CODEX"
~~~

查看 `dist/guard/run-…/result.json` 中的 `commits`、`active_task_context`、三个请求计数、决定、原始事件及日志摘要。宿主的临时配置及路径只留本机。
