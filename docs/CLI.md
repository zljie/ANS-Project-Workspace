# AWP 1.5 本地操作指南

单项目、单管理根，代码可在多个独立 Git 仓库。工作空间的版本由 `project.yaml` 决定，原生 ANS 由 `Project-ANS/ans.lock.yaml` 单独锁定。以下授权只覆盖随附的合成示例。对真实项目按已批准范围登记，禁止填造身份、权限、证据或验收。

## 一次可重复的隔离验证

从本候选的仓库根或随附示例的单文件发行目录起步。准备 POSIX、Git、Python 3.9+、Node 22、已安装的 Playwright Core 与配套 Chromium。`ANS`、`PW`、`CACHE` 分别指可信的本机 AI-Native-Scrum 仓库、`playwright-core` 包目录、Playwright 浏览器缓存目录，均用绝对路径。例子使用 ANS 的固定 Git 对象，不会拉取远端。源码仓可先运行 `python3 -B tools/build.py`，单文件包可直接运行。

~~~sh
ROOT="$PWD"
AWP="$ROOT/dist/ans-workspace"
ANS_REV=b275e31047344843c6d75ce40ab542b775cd4eaa
"$AWP" --version
git -C "$ANS" cat-file -t "$ANS_REV"
LAB="$(mktemp -d)"
WS="$LAB/manager"
CODE="$LAB/counter"
cp -R "$ROOT/examples/counter" "$CODE"
git -C "$CODE" init -q --template= --initial-branch=fixture
git -C "$CODE" add .
git -C "$CODE" -c core.hooksPath=/dev/null -c user.name="AWP fixture" \
  -c user.email=fixture@example.invalid commit -qm "isolated counter"
"$AWP" init "$WS" --id counter --name "计数器" --owner fixture-owner
"$AWP" adopt "$CODE" --dry-run
"$AWP" -C "$WS" attach "$CODE" --external --id code
"$AWP" -C "$WS" instantiate --ans-source "$ANS" --ans-commit "$ANS_REV" --role test_agent
"$AWP" -C "$WS" plan --file "$ROOT/examples/plan.json" --dry-run --json > "$LAB/preview.json"
cat "$LAB/preview.json"
~~~

核对项目、作者、写入清单和批次原文。每项 changes 均列出原状和新状态的 SHA-256 与权限，空值表示文件不存在。符合授权后用本轮的 `transaction` 确认。参数是本地操作指纹，不赋予业务权限。任何候选变动都应重新检查预览。

~~~sh
TX="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["transaction"])' "$LAB/preview.json")"
"$AWP" -C "$WS" plan --file "$ROOT/examples/plan.json" --confirm "$TX"
"$AWP" -C "$WS" cite code counter.js --title "计数器实现"
"$AWP" -C "$WS" doctor
"$AWP" -C "$WS" upgrade --dry-run
"$AWP" -C "$WS" work claim TASK-1 --actor qa --session run1 --expect 0
"$AWP" -C "$WS" verify TASK-1 --runner node
"$AWP" -C "$WS" work pause TASK-1 --actor qa --session run1 --expect 1 --reason "换进程" --next "重放"
"$AWP" -C "$WS" resume TASK-1
"$AWP" -C "$WS" work resume TASK-1 --actor qa --session run2 --expect 2
"$AWP" -C "$WS" assure --playwright "$PW" --browser-cache "$CACHE"
"$AWP" -C "$WS" work release TASK-1 --actor qa --session run2 --expect 3
"$AWP" -C "$WS" board --check
"$AWP" -C "$WS" status --json
~~~

在未改动的可信示例上，应看到一个条件获得支持，五类工程检查通过，业务接受和部署仍为 `NOT_RUN`。审阅 `git -C "$WS" status --short` 后按项目约定提交管理记录，私有原件和本机绑定不入库。一次 `verify` 只复核指定 Task 的 fixture。普通测试通过与得到完整工程条件之间仍有核验步骤。后续单独复测会替换最新 Task 回执，需再运行 `assure`。

## 从空白项目开始

- `init [目录] --id ID --name 名称 --owner ID` 新建单项目 Git 管理根。`adopt [目录] --dry-run` 只读扫描已有仓库和权威路径。`attach ./code` 绑定内部 Git 根，`attach /绝对路径 --external --id code` 绑定独立仓库。代码必须先有提交。在途工作或多套正本须先核对。需要带撤回的接入用下文 `migrate --source`。
- `instantiate --ans-source 路径 --ans-commit 完整对象 --role test_agent --role developer_agent` 只从指定可信本机对象实例化。可重复 `--standard knowledge/provenance.md` 绑定 Wiki 内标准。`--require` 表示必需的宿主能力，未探明会阻止验证。增加代码仓、角色或标准用 `instantiate --extend`，保留原锁、政策和扩展。
- [示例批次](../examples/plan.json) 包含环境、目标、决定、风险、故事、迭代、任务和质量契约。输入为严格 JSON。顶层 `project` 必须与管理根一致，`author` 为稳定 ID，`at` 带时区。记录沿用 `schema goal|story|task|...` 字段，省略 `project/author/revision/updated_at`，由工具统一填入。`records` 的键用单数，工具解析 `stories` 和 `decisions` 等存放位置。`DEC-1` 是合法决定号。批次只新增，无重复覆盖。可以只有 `quality`，也可以在所有任务确定后补充质量契约。
- 已有记录由各职责域的正本维护。需要修订时核对修订号和授权，保留 Git 改动与原因，决定替代使用新 ID 和 `supersedes`。质量映射改变会使候选变化。`cite 仓库ID 文件 --title 标题` 在 Wiki 内登记已提交来源的 OKF 草稿。登记本身不表示知识已复核。
- `doctor` 退出 0 表示本地研发前提齐备，`status` 可查看未就绪状态和历史记录。`board` 按当前文档和本机证据计算，`board --check` 对不具备工程交付条件、未消除等待、暂停、未接收让渡或过期资源返回 1。命令用法错误返回 2。可在子命令前后用 `--json`，`-C 根目录` 默认为当前目录。


## 接手、冲突与中断

`resume TASK-1` 从文件重建只读交接包，含 Goal、Story、任务、角色、候选、证据、条件、风险、占用、冲突、下一步、上次修订和 `recovery` 指纹。`work resume` 会写入新的续作事件。每次变更须带 `--actor ID --session ID --expect 上轮修订号`。首次为 0。记录只追加到 Scrum 的 `handoffs/任务ID/`。

| 动作 | 合同和恢复 |
|---|---|
| `work claim TASK-1` | 默认占用任务仓库。可重复传 `--resource path:code/src`、`--resource port:8080`、`--resource db:fixture`。未指定仓内范围时自动包含 `repo:code`。目录祖先与子路径重叠，端口同号、数据库标签忽略大小写冲突。建议同一资产只用一种规范名称。 |
| `work wait TASK-2 --reason 原因 --next 下一步` | 等待者不会获得写入权。冲突消失后按当前修订重新 `claim`。同一任务已有持有人时，先用 `resume` 查持有人并协商让渡。 |
| `work pause TASK-1 --reason 原因 --next 下一步` | 中断时保留资源。原参与者可在新会话用 `work resume` 续作。 |
| `work handoff TASK-1 --to 目标ID --reason 原因 --next 下一步` | 仅指名接手者用另一会话 `work take` 接收。变更、分支漂移或中断时有未提交修改，先隔离或提交，重读 `resume` 并显式 `--accept 当前recovery指纹`。 |
| `work release TASK-1` | 由持有该修订和会话的参与者释放。`--ttl` 以秒计，默认 3600，范围 1–604800。过期不会自动释放，须原持有人释放，或核对真实进程和占用后用 `work recover --reason 原因 --accept 当前recovery指纹` 加任务 ID 和公共参数。 |

同一 POSIX 管理根内使用短时文件锁和修订保护。它不会锁外部进程、终止作业、验证实名、派发 Agent 或协调其他克隆。不同会话需真正读取文件，命令中不得写凭据。

## 质量契约与证据

[示例映射](../examples/plan.json) 中的 `quality` 存为 Control 的 `quality.json`。每条 `probe` 绑定 Task 和 AC，填精确、互异的正例名和反例名。反例验证错误路径被正确拒绝，测试本身应当通过。同一仓库内测试文件有重叠时，一对用例不能换序或重复绑定至不同 AC。每个绑定仓库至少有一个具名安全检查。浏览器步骤存放在同一代码仓并提交。旧版项目也可经 `plan --file` 单独新增 `quality`。无映射、无原件或无受支持的执行步骤都不能获得完整进度。

`assure` 仅用于明确授权、无凭据的受信 fixture。同一候选的各 Task 使用同一个环境。命令依次运行任务和浏览器，不执行文档提供的任意外壳命令。临时目录、净化环境和离线浏览器无法替代操作系统沙箱，禁止运行不可信测试、代码、库、框架或安装器。

| 维度 | 实际检查 | 不能外推的内容 |
|---|---|---|
| Skill | 读取绑定角色、已审阅的模板摘要和锁定工具，真实生成 Context Pack、运行 ANS post-dev verify、再次执行 `evidence.py verify --task` 并核对 CURRENT 与同一日志。独立复跑观测断言，网页另执行浏览器步骤。 | 只覆盖 test_agent 的 quality-engineering、review-director，及 developer_agent 的 delivery-loop、按适用性执行的前端流程中的可自动部分。没有完整人审、独立角色或宿主调度证明。未知版本必须复核适配。前端方法只有在网页计划、真实动作、断言和两档截图有效时才计为执行。 |
| 业务 | 逐项追溯 Goal → GSC → Story / AC → Task。原生测试和断言复跑均须通过，名称唯一、观察到真实断言，Web 项目还要关联成功的路径。 | 名称与业务预期的语义、断言能否区分错误实现，仍需读测试和人工评审。 |
| 安全 | 检查受控源码常见凭据特征、HTML 外部脚本和部分内联事件，核验具名安全用例及浏览器异常访问。 | 有误报漏报，不能替代安全审计。 |
| 界面 | 自动识别 HTML、CSS、Vue、JSX 等入口，也可显式绑定。真实操作、前后截图、文字、移动点击目标、横向溢出和错误等共同决定。 | 文字可读性、美观、键盘全路径、动效和未声明分支另行评审。 |
| 回归 | 干净 Git 提交、跨仓版本、任务输入、测试清单、工具回执、同一候选下最新有效的全任务复测。 | 不扩展到其他环境、真实部署或业务接受。 |

Node 22 采用 `node --test --test-reporter=tap` 的顶层命名用例。使用 `node:assert/strict` 的 `equal`、`deepEqual`、`ok`、`throws` 等可观测方法。观察器按 Node 的 Test 异步资源归因，未观测到的断言不会计入。Python 使用 `unittest.TestCase.assert*` 和唯一方法名（如 `test_negative`）。单独的裸 `assert`、自定义框架、直接 `assert(value)`、嵌套同名、跳过及无法识别的输出均不保证可核验。测试需要可重复，观察器会再次独立启动测试进程。检测到疑似凭据或日志过大时停止采信。

### 浏览器计划

[示例计划](../examples/counter/browser.json) 采用 `awp-browser/1`。`entry` 是代码仓相对 HTML 路径，`journeys` 有 1–12 条路径，每条给唯一 `id`、`query`（字符串键值，可为空对象）和 3–600 个 `steps`。每条路径都以观察开始，含真实动作，动作后必须有可见文字断言且观察到状态变化。可用以下步骤。

~~~json
[
  {"expect":"#value","equals":"0"},
  {"click":"#inc"},
  {"expect":"#value","contains":"1"}
]
~~~

也支持 `{"key":"ArrowUp"}` 及 `{"expect":"#root","attribute":"data-state","equals":"ready"}`。仅限 CSS 选择器、受限键名和 `data-*` 属性。每个 Web 仓只绑定一份计划，每条关联 AC 在 `journeys` 中列出需验证的路径 ID。路径分别用 1440×900 和 390×844 重放，DPR 1、中文、UTC、无网络、减少动态效果。窄屏点击使用真实触控事件且目标至少 40×40 CSS 像素。一个浏览器实例逐条执行，长路径注意超时。界面无适用入口时显示 `NOT_APPLICABLE`。

### 如何理解条件进度

分母包含全部 Goal 条件，缺关联的条件留在分母内。相应正反例和适用路径都得到了支持、整体安全检查也通过，才计入该条。全局五维还须无阻断。`board --json` 输出未通过原因、逐项来源、真实方法回执 ID、两档截图摘要与版本。只改 `done` 无效。`facts.tested` 继续显示原 fixture 口径。`quality` 为 1.5 独立计算的工程条件。二者都不产生 `acceptance` 或 `release`。

`Project-Evidence/checks` 为顺序引用，`raw/<摘要>.json` 和 `raw/<摘要>.png` 保存私有原件。完整性校验包含运行参数、证据链、PNG 字节与尺寸、本机回执证明。证明仅用于本机来源核对，工作空间写者持有本地密钥，不能用作对外签名。删除原件、复制索引、改变输入或重新单独验证均可能要求重新执行。遇到摘要错误先保护现场并核对历史，勿覆盖或删掉失败记录。


## 接入、升级和回滚

真实项目先核对授权、备份和正本边界。旧管理根首次在新机器恢复时，先使用冻结的 1.0 CLI 重建原路径绑定与 ANS，核对原提交、定制和策略。1.5 对旧管理根提供只读视图和显式迁移。旧有的缺失本机原件维持未验证。先在单独克隆演练。

~~~sh
"$AWP" -C "$WS" migrate --dry-run
# 核对原版本、目标版本、ANS 锁、代码提交和写入路径后再执行
"$AWP" -C "$WS" migrate --confirm "$TRANSACTION"
"$AWP" -C "$WS" status
"$AWP" -C "$WS" rollback "$TRANSACTION" --dry-run
# 上一步单独返回 confirmation
"$AWP" -C "$WS" rollback "$TRANSACTION" --confirm "$CONFIRMATION"
~~~

- 管理升级只更新 `project.yaml` 的 AWP 版本字段，保留锁、个人定制、模块和回执。旧版若已使用 `Control/quality.json`、`Scrum/handoffs` 或 `Evidence/checks`，先停下审阅归属。新版本令验证候选变化，旧证据保留历史，不能转签。撤回会恢复原清单字节和权限。`upgrade --dry-run` 是另一条独立命令，仅预演 ANS 的升级差异，不应用新框架。
- 新版管理根可用 `migrate --source /绝对代码仓 --id code --authorization 授权引用 --dry-run`，复用同样的参数以 `--confirm 摘要` 替换 `--dry-run`。登记仅写管理清单和忽略的本机仓库绑定，不移动、改写、提交代码或导入旧系统数据。需要给现有实例追加绑定时，审阅后运行 `instantiate --extend`。
- `plan` 与 `migrate` 的预览无写入。确认时校验同一管理根、文档摘要和文件权限。备份、恢复标记在 `.awp-local/transactions`，不得提交、编辑或跨克隆复用。事务是短时协作锁下可恢复的多文件操作。中断后先读 `doctor`，用指定事务的 `rollback --dry-run` 审查，确认后再恢复。撤回适用于依赖尚未改动的窗口。已增加任务、改写定制、复测产生证据或并发修改时会停下，先保留现场，依据 Git 和备份人工合并。回滚不会删除后续证据，也不会清除本机审计历史。
- 新机接手使用各自的 Git 克隆和原授权重绑。`attach /新代码仓 --external --id 原ID` 传入原 purpose 和 authorization。用同一来源和精确 ANS 提交重新 `instantiate`。`doctor`、`status`、`resume`、`board` 依次读回，缺少本机材料就重跑。无需复制旧机器密钥。

## 从提交复验

源仓内运行下列命令。`V` 是独立验证环境的 bin，含 Python 3.11+、PyYAML 6.0.5、jsonschema 4.26.0。`OKF` 指 Open Knowledge Format 的本地 Git 根，提交锁定 `dfef2d1572aba0f9a1b7d305f6cf02836b62cce1`。CLI 自身使用 PATH 首个 python3。每次都从当前 HEAD 的 Git 归档重建，未提交改动不会进入候选。

~~~sh
python3 -B tools/build.py
"$V/python" -B tools/qualify.py --entry source --ans-source "$ANS" --okf-source "$OKF" \
  --playwright-source "$PW" --browser-cache "$CACHE"
PATH="$V:$PATH" "$V/python" -B tools/qualify.py --entry zip --ans-source "$ANS" --okf-source "$OKF" \
  --playwright-source "$PW" --browser-cache "$CACHE"
~~~

`dist/evidence/<完整提交>/<入口-运行ID>/` 保存 `result.json`、`suite.log`、`cli.jsonl`、合成回执及 `quality/observations.jsonl` 和原件。检查候选、树、构建摘要、退出码、计数和逐文件哈希。发生跳过、非预期退出、缺少浏览器证据均不得计为完整通过。普通测试发现命令 `python3 -B -m unittest discover -s tests -v` 在未提供外部验证源时会跳过依赖用例。
