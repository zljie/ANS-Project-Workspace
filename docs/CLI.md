# AWP 2.2 快速上手

需要按角色交接、核对同一候选的分批验收或查看业务 AC 时，先跑[智能体协作总线（Agent Collaboration Bus）样例](release-v2.2/CLI.md)。只有显式配置 `bus` 的契约使用角色收件流程。

从[经营周报语义演练](release-v2.1/CLI.md)可以测试下载与发布的区别。下面的画布示例保留 2.0 的完整工作流，无需语义规则。

## 先跑通一个隔离项目

在源码根运行 `python3 -B tools/build.py` 得到单文件 `dist/ans-workspace`。完整发行包解压后进入 `awp-2.2`，可直接用其中的单文件。CLI 使用 PATH 中的 Python 3.9+、标准库、POSIX 文件锁与 Git，不会自动安装依赖。实际运行测试须信任本地源码、测试及依赖。

画布演示还需 Node 22、已准备的本地资源。将以下环境变量指向绝对路径。

| 变量 | 内容 |
|---|---|
| `ANS` | AI-Native-Scrum 的 Git 根，含对象 `b275e31047344843c6d75ce40ab542b775cd4eaa`。仅从本地 Git 对象读取 |
| `PW` | 已安装的 `playwright-core` 包目录。验证用 1.55.0 |
| `CACHE` | 配套 Chromium 安装缓存根目录。验证用 140.0.7339.16 |

~~~sh
AWP="$PWD/dist/ans-workspace"
"$AWP" --version
git -C "$ANS" cat-file -t b275e31047344843c6d75ce40ab542b775cd4eaa
python3 -B tools/demo.py --entry zip --ans-source "$ANS" \
  --playwright-source "$PW" --browser-cache "$CACHE"
~~~

演示首行给出本轮 `dist/demo/run-…`，每次新建管理根和代码仓。在源码根将 `--entry zip` 改为 `--entry source` 可复跑源码入口。演示用授权限于本轮新建的离线合成数据。它模拟用户确认和宿主选取候选的动作，真实运行 Git、ANS、Node 与两个视口的 Chromium，不发起模型调用。

把刚输出的相对路径填入 `RUN`。任意位置都可用 `-C` 指定实际管理根。输入文件路径相对当前命令所在目录。

~~~sh
RUN=dist/demo/run-替换为本轮编号
WS="$PWD/$RUN/manager"
"$AWP" -C "$WS" status
"$AWP" -C "$WS" loop status
"$AWP" -C "$WS" delivery --check
"$AWP" -C "$WS" board --check
~~~

核对 `preview.json`、`failed.json`、`delivery.json` 和 `result.json`。第一轮技术检查通过，保存后实际读不到数据，独立测试返回 `FAIL`。重发相同检查没有启动第二次验证。修复后独立检查两个场景，`CASE-1` 核对重新读取、刷新、关闭原标签页并新开后读回，`CASE-2` 禁止保存空白画布。两者都在桌面 1440×900 和触控 390×844 运行。`calls.jsonl` 按顺序给出用户可调用的命令、退出码和结果。

## 安装自然语言入口

先确认管理根和授权，已有 1.5、2.0 或 2.1 工作空间先按[迁移指南](release-v2.2/RELEASE.md)处理。可以在刚完成的临时项目练习。每个项目单独安装一次。用户家目录、独立业务仓和其他工作空间都不需要改。

~~~sh
"$AWP" -C "$WS" skill status
"$AWP" -C "$WS" skill install --dry-run --json
# 确认唯一目标和摘要，将 transaction 填入 TX
"$AWP" -C "$WS" skill install --confirm "$TX"
"$AWP" -C "$WS" skill status
"$AWP" -C "$WS" skill context --mode review --goal GOAL-1 --json
~~~

`INSTALLED` 表示本项目 `.agents/skills/awp-goal/SKILL.md` 和包内文件逐字节一致。遇到相同名称、定制内容或软链接会保留原文件。`host_activation=UNVERIFIED` 提醒使用者分别验证宿主发现能力。撤销安装按同一事务的 `rollback` 预览和确认，改动过的文件不会被覆盖。

让可信的 `ans-workspace` 在宿主 PATH 上可用，或告诉它程序绝对路径。支持项目级 Skills 的宿主在管理根重新载入项目，检查能否发现 `awp-goal`。可显式选用 `$awp-goal`，也可直接描述项目目标。宿主不支持自动发现时，显式引用已安装的 [SKILL.md](../skills/awp-goal/SKILL.md) 或按下文使用 CLI。名称不能保证每个宿主都能自动路由。

| 直接说 | 期望路径 |
|---|---|
| “给编辑员做本地草稿，重开页面还能接着改。” | 新功能。复述价值、场景和保存边界，形成可执行条件 |
| “刷新后连线消失了，帮我复现并修好。” | 修复。先保留失败，再限范围改动并独立复测 |
| “现有草稿加载后显示版本号，原来保存格式别动。” | 迭代。查功能地图和兼容约束，符合条件时走快速路径 |
| “用当前版本真实验收空白画布和保存重载，给我看差异。” | 验收。依据现有授权和测试环境运行或查证，缺原件就说明阻塞，不顺带修复 |
| “接着做上次没完成的 Goal，别重复派工。” | 续接。查当期契约、租约和最近回执，等待条件未解除就保留现场 |
| “只评审本地草稿改成多人共享的方案，先不开发。” | 只读评审。解释影响与风险，不落地代码 |

用户只问“现在支持什么”时用 `consult`，只推演方案时用 `explore`。八种分类由宿主依据用户意图选择。`skill context --mode …` 始终只读，可直接检查返回的 `goal`、`constraints`、`feature_map`、`route`、`blockers` 和 `lessons`。多个目标无法确定时先澄清范围。缺管理根也可讨论。只有明确获准时才创建、迁移或执行。

## 从新项目走到冻结

先在独立的实验目录创建初始 Git 提交。以下命令只适用于另一次全新合成演练。若是在已有项目中使用，先读 `status`，按实际授权使用已有登记和 Goal，不套用示例授权。

~~~sh
ROOT="$PWD"
LAB="$(mktemp -d)"
WS="$LAB/manager"
CODE="$LAB/canvas"
cp -R examples/canvas "$CODE"
git -C "$CODE" init -q --template= --initial-branch=fixture
git -C "$CODE" add .
git -C "$CODE" -c core.hooksPath=/dev/null -c user.name="AWP fixture" \
  -c user.email=fixture@example.invalid commit -qm "canvas baseline"
"$AWP" init "$WS" --id canvas --owner fixture-owner
"$AWP" -C "$WS" attach "$CODE" --external --id code --authorization fixture:local-only
"$AWP" -C "$WS" instantiate --ans-source "$ANS" \
  --ans-commit b275e31047344843c6d75ce40ab542b775cd4eaa --role developer_agent --role test_agent
PLAN="$ROOT/examples/canvas-plan.json"
INTENT="$ROOT/examples/canvas-intent.json"
"$AWP" -C "$WS" plan --file "$PLAN" --dry-run
# 核对 plan 的 transaction 并填入 PLAN_TX
"$AWP" -C "$WS" plan --file "$PLAN" --confirm "$PLAN_TX"
"$AWP" -C "$WS" align preview --file "$INTENT"
"$AWP" -C "$WS" align preview --file "$INTENT" --json
# 核对 preview 的 version 并填入 VERSION
"$AWP" -C "$WS" align draft --file "$INTENT" --confirm "$VERSION"
"$AWP" -C "$WS" align status
"$AWP" -C "$WS" delivery --check
~~~

草案阶段最后一条应退出 1。预览在写入前列出价值、术语、边界、分镜、选择、可核对的预期和旧版影响。完整 JSON 还列出任务依赖、授权路径、代码提交、保护项、角色和预算。必须保存或传递同一版摘要。无法回答的关键选择可将 `selected` 留空，补齐后重新预览和起草。`approval=owner` 时由真正的 Owner 确认该版本的重要选择。`approval=goal` 时由已登记的协调者复用 Goal 的精确授权引用。

仅在全新合成演练中使用下列示例引用。

~~~sh
"$AWP" -C "$WS" align freeze --confirm "$VERSION" --actor fixture-owner \
  --authority fixture:synthetic-intent
"$AWP" -C "$WS" doctor
"$AWP" -C "$WS" loop status
~~~

在[交接协议](release-v2.0/PROTOCOL.md#一次受控交接)继续。`schema intent`、`schema event` 等逐个导出 Draft 2020-12 JSON Schema，跨文件语义也由命令校验。命令加 `--json` 返回单个 JSON 文档。操作成功通常为 0，阻塞或未达检查条件为 1，用法错误为 2。`loop send` 成功仅证明已接收事件，仍须读取 `phase` 和 `delivery --check`。

## 兼容命令

1.5 的工作项、质量策略、旧式任务占用及技术检查继续可用。具体字段和示例见 [1.5 指南](CLI-1.5.md)。2.0 至 2.2 管理根使用 `board --engineering --check` 查看旧工程口径。`board --check` 还要求当前冻结版本和独立验收。`work` 与 `loop` 不同时持有工作，不会把旧的 `work claim` 当作新租约。`upgrade --dry-run` 仍只预演 ANS 升级。管理根版本升级使用 `migrate`。

## 从提交复验

在具备 Git 历史的 AWP 源码根执行。`V` 指独立验证环境的 bin，含 Python 3.11+、PyYAML 6.0.5、jsonschema 4.26.0。`OKF` 是本地 Open Knowledge Format Git 根，含固定提交 `dfef2d1572aba0f9a1b7d305f6cf02836b62cce1`。CLI 解释器取 PATH 中的 python3。

~~~sh
python3 -B tools/build.py
"$V/python" -B tools/qualify.py --entry source --ans-source "$ANS" --okf-source "$OKF" \
  --playwright-source "$PW" --browser-cache "$CACHE"
PATH="$V:$PATH" "$V/python" -B tools/qualify.py --entry zip --ans-source "$ANS" --okf-source "$OKF" \
  --playwright-source "$PW" --browser-cache "$CACHE"
python3 -B tools/package.py
~~~

每次从准确的 HEAD 归档到新目录，双入口分别建包和测试。`dist/evidence/<完整提交>/<入口-运行ID>/` 下有 `result.json`、`suite.log`、`cli.jsonl`、`quality/` 和 `relay/`。跳过测试、意外退出、缺技术或独立验收正反例均阻塞完整验证。`package.py` 重验两个清单及原件摘要后才组装便携包。`dist/` 只留本机，仓库保存复验代码和筛选过的合成摘要。2.2 还核对历史测试 ID、四个语义检查点、四类规则结果、总线签收顺序、候选绑定、独立原件与工件落盘摘要。独立升级演练和宿主覆盖详见[复验记录](release-v2.2/VERIFICATION.md)。
