# ANS Project Workspace 1.0

AWP 是一个项目的管理工作空间。项目身份、仓库和环境只登记在 `project.yaml`。人和 Agent 通过工作空间文件交接，随时可以重新生成项目状态和证据视图。

这是 `release/v1.0` 的**本地开发候选**，设计基线为 `main@aabceac65f4ce2abb8c614974599cacb29ab532d`。[本轮目标和边界](docs/release-v1.0/GOAL-AWP-1.md) · [迭代计划](docs/release-v1.0/SPRINT-AWP-1.md) · [分支规则](docs/Branch-Policy.md)。尚未发布，未作真实业务验收。

## 先看一个空项目

在仓库根执行。需要 POSIX 环境、Python 3.9+ 和 Git。CLI 只用 Python 标准库，支持直接执行和单文件构建。

~~~sh
./ans-workspace --help
python3 -B tools/build.py
AWP="$PWD/dist/ans-workspace"
"$AWP" --version

LAB="$(mktemp -d)"
WS="$LAB/manager"
"$AWP" init "$WS" --id orbit --name "加法验证" --owner fixture-owner
"$AWP" -C "$WS" status
"$AWP" -C "$WS" doctor
~~~

最后一条**预期退出 1**。控制台列出未确认目标、未接入仓库、未配置环境和实例。此时已经可以维护项目文档。初始化仅在空目录创建独立管理 Git 仓库，无自动提交、服务启动、远端写入或部署。`dist/ans-workspace` 可以单独放到 PATH，需要目标机器有 Python 和 Git。

[从这里继续完成一个隔离示例](docs/CLI.md#一次可重复的隔离验证)，包括接入、实例化、执行测试、证据复核和升级预览。[机器契约与恢复说明](docs/Records.md) 解释如何在新进程或另一台机器上接手。

## 日常入口

`-C <目录>` 或 `--root <目录>` 指定工作空间，省略时使用当前目录。`--json` 输出可机读视图。`--help` 查看每条命令的参数。

| 命令 | 效果与写入边界 |
| --- | --- |
| `init [目录]` | 生成根入口、五域骨架和非活动模板。重试沿用原身份，遇到非空冲突即停。 |
| `adopt [目录] --dry-run` | 只读识别根和一级 Git 仓库、在途记录、既有 ANS、Wiki 与权威路径冲突。 |
| `attach ./code` 或 `attach --external /绝对路径 --id code` | 只登记代码仓库。外部路径留在本机忽略区，根清单保存稳定绑定名。 |
| `instantiate --ans-source 路径 --ans-commit 完整提交` | 隔离执行明确选择的可信 ANS 初始化器。按需指定 `--role`、`--standard` 和 `--require`。 |
| `upgrade --dry-run` | 核查锁和定制。有明确目标时在临时副本运行 ANS 原生升级分析，始终保留旧锁。 |
| `doctor` | 只读核对身份、引用、工作树、实例资产、能力和研发前提。就绪仅指本地前提。 |
| `status` | 只读投影职责、风险、交接、候选、条件覆盖和证据时效。无独立状态数据库。 |
| `schema 名称` | 输出 JSON Schema Draft 2020-12。机器文档使用严格 JSON，包含扩展名为 `.yaml` 的文件。 |
| `cite 仓库ID 文件 --title 标题` | 为已提交来源新增 OKF 草稿引用，记录修订和摘要，同版重复登记不增殖。 |
| `verify TASK-1 --runner unittest` 或 `--runner node` | 显式执行可信合成项目，复用 ANS Context Pack 和 post-dev verify，追加回执。 |

正常操作退出 0。阻断、冲突、损坏、研发前提不足的 `doctor` 和未通过的 `verify` 退出 1。命令行参数错误退出 2。`status` 可成功展示未就绪项目、历史失败和未运行条件，需读取结果字段。测试工具自己的退出码保存在回执中。

## 范围与职责

| 正本 | 负责内容 |
| --- | --- |
| [Workspace](docs/Project-Workspace.md) | 单项目身份、多仓库、环境与职责域定位 |
| [Control](docs/Project-Control.md) | 目标、条件、授权引用、决策、风险和承诺 |
| [Scrum](docs/Project-Scrum.md) | Story、Sprint、Task、阻塞与下一步 |
| [Wiki](docs/Project-Wiki.md) | OKF 0.3 知识、来源及适用版本 |
| [ANS](docs/Project-ANS.md) | 独立框架的精确版本锁、项目覆盖、角色与执行绑定 |
| [Evidence](docs/Project-Evidence.md) | 工件、运行、条件核验、发布和接受回执 |

[原始设计](docs/AWP-1.0-Design.md) 保留锁定时的历史措辞。这里的 CLI 文档对应当前实现。范围、重大权限调整和业务接受由有权责任人决定。AWP 不代签、调度 Agent、应用升级或迁移已有项目。

## 验证

~~~sh
python3 -B -m unittest discover -s tests -v
~~~

未指定本地 ANS 与 OKF 源时，依赖它们的用例会明确跳过。完整候选检查使用 [锁定来源和隔离验证环境](docs/CLI.md#从提交复验)，包含两种技术栈、干净克隆交接、原生升级分析、外部 OKF 校验器和直接重测。[本地核验记录](docs/release-v1.0/VERIFICATION.md) 提供测试提交、命令、退出码、复测链和未验证项。合成结果只支持本地工程结论。
