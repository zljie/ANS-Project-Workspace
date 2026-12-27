# ANS Project Workspace 1.5

在一份管理工作空间里维护一个项目。代码放在独立 Git 仓库，管理根保留身份、目标、迭代、知识、绑定和证据。`status`、`resume` 与 `board` 每次都从文件重建，无服务进程和独立状态数据库。

这是 `release/v1.5` 上的本地候选。设计基线 `main@aabceac65f4ce2abb8c614974599cacb29ab532d`，工程起点 `release/v1.0@5143c120b42a0cb6f894deebce26e7ddf5751841`。尚未发布或获得业务验收。[本轮边界](docs/release-v1.5/SCOPE.md) · [分支约定](docs/Branch-Policy.md) · [验证与反例](docs/release-v1.5/VERIFICATION.md)

## 从这里开始

~~~sh
./ans-workspace --help
python3 -B tools/build.py
./dist/ans-workspace --version
~~~

基础命令需要 POSIX、Python 3.9+ 与 Git。网页实测额外使用本地 Node 22、Playwright Core 与 Chromium。按 [操作指南](docs/CLI.md) 在临时目录复现一个完整的[计数器示例](examples/counter/index.html)，或用 `ans-workspace -C 目录 status` 读取已有项目。

| 要做的事 | 命令 | 产生的事实 |
|---|---|---|
| 建立身份、核对旧项目 | `init`、`adopt --dry-run`、`attach` | 唯一管理根和仓库登记 |
| 固定方法、登记知识 | `instantiate`、`cite`、`upgrade --dry-run` | ANS 锁、项目级绑定、知识草稿或原生框架升级预览 |
| 规划、接入、撤回 | `plan`、`migrate`、`rollback` | 前置检查，核对预览指纹后可恢复地写入 |
| 协作与接手 | `work`、`resume` | 有修订的占用、等待、交接及继续工作所需上下文 |
| 检查与实测 | `schema`、`doctor`、`verify`、`assure` | 机器契约、本地前提、单任务回执、可复验工程检查 |
| 查看当前事实 | `status`、`board --check` | 候选、实际受支持的 Goal 条件、尚未消除的风险及交接阻断 |

`verify` 仍提供原有单任务 fixture 口径。`assure` 要求映射正反例、观测实际断言、锁定技能步骤、检查安全与回归，在适用时重放真实网页。自动检查不决定可用性、是否部署或是否接受。Owner 保留业务决定权。

## 文件职责

| 权威入口 | 内容 |
|---|---|
| [Workspace](docs/Project-Workspace.md) | `project.yaml` 中的单项目身份、仓库、环境与五域路径 |
| [Control](docs/Project-Control.md) | 目标、条件、质量契约、授权引用、决定和风险 |
| [Scrum](docs/Project-Scrum.md) | Story、Sprint、Task、交接与下一步 |
| [Wiki](docs/Project-Wiki.md) | OKF 0.3 知识及其来源、适用版本 |
| [ANS](docs/Project-ANS.md) | 框架精确版本锁、项目覆盖、角色和执行绑定 |
| [Evidence](docs/Project-Evidence.md) | 工件、命令、运行、条件核验与发生过的外部回执 |

[文件与恢复契约](docs/Records.md) · [原始设计](docs/AWP-1.0-Design.md) · [旧版操作记录](docs/CLI-1.0.md) · [1.0 冻结验证](docs/release-v1.0/VERIFICATION.md)。工程回归须在对应候选的独立归档中执行。[从提交复验](docs/CLI.md#从提交复验) 说明双入口验证和证据目录。
