# ANS Project Workspace 2.0

在一个 AWP 工作空间里协作交付一个项目。代码可以分布在独立的 Git 仓库。用日常语言提出需要，先看用户将看到的结果，再让开发与独立验收接手同一版本。项目文件保存决定和事实，换会话后仍能核对进度。没有常驻服务，基础 CLI 不依赖 IDE 或模型。

> 给空白画布加本地草稿。保存后刷新还能看到刚才的节点和连线。不要发布或共享。

在已安装 [awp-goal](skills/awp-goal/SKILL.md) 的项目根里可以直接这样说。Agent 会先查 Goal、约束和现有实现。需要产品决定时展示场景和选项。如果只想讨论，可以说“只评审方案，先别写代码”。技能本身不赋予写入、派工或发布权限。

[快速上手与六种提法](docs/CLI.md) · [发布说明与迁移](docs/release-v2.0/RELEASE.md) · [交接协议](docs/release-v2.0/PROTOCOL.md) · [核验记录](docs/release-v2.0/VERIFICATION.md) · [Sprint 复盘](docs/release-v2.0/SPRINT.md)

## 跑一次本机示例

~~~sh
python3 -B tools/build.py
./dist/ans-workspace --version
python3 -B tools/demo.py --entry zip --ans-source "$ANS" \
  --playwright-source "$PW" --browser-cache "$CACHE"
~~~

基础命令需要 POSIX、Python 3.9+ 与 Git。示例还用到本机已锁定的 AI-Native-Scrum 仓库 `ANS`、Node 22、Playwright Core 包目录 `PW` 与配套 Chromium 缓存 `CACHE`。详见[环境和命令](docs/CLI.md)。在 `dist/demo/` 新建合成项目。无需真实业务仓或模型调用。

演示先让“保存成功”的提示出现却不写入草稿。技术检查能通过，独立测试会读出“尚未配置”。重送检查事件只返回原回执。修复后在新检出中重跑两个视口，关闭原标签页再开，核对仍能读回，并保留前后两份报告。`CANDIDATE` 仅表示可以提交集成评审，人工签收和部署由已有治理流程决定。

## 操作与判断

| 目的 | 命令 | 可核对的结果 |
|---|---|---|
| 登记项目与方法 | `init`、`adopt --dry-run`、`attach`、`instantiate`、`cite` | 唯一管理根、外部仓绑定、ANS 锁和知识草稿 |
| 接入与准备 | `migrate`、`skill install`、`plan`、`rollback` | 预览和确认分离，可在依赖未变化时撤回 |
| 查清需求 | `skill context`、`align preview`、`align draft`、`align freeze` | 术语、关键问题、分镜、约束、受影响项和版本 |
| 交接与续接 | `loop status`、`loop prepare`、`loop send`、`loop receipt`、`loop packet` | 条件满足才提供任务，租约、期限、工作副本和结果都有据可查 |
| 保留已有工作流 | `work`、`resume`、`doctor`、`status`、`schema`、`upgrade --dry-run` | 旧交接、现场前提、可导出的契约、ANS 差异预演 |
| 技术质量 | `verify`、`assure`、`board --engineering --check` | 单项测试、具名正反例和工程层检查 |
| 交付核对 | `delivery --check`、`board --check` | 当前版本、候选提交、独立业务路径、差异、证据及未做事项 |

## 文件职责

| 权威入口 | 内容 |
|---|---|
| [Workspace](docs/Project-Workspace.md) | `project.yaml` 中的单项目身份、仓库、环境与五域路径 |
| [Control](docs/Project-Control.md) | 目标、条件、质量契约、授权引用、决定、风险和冻结的交付契约 |
| [Scrum](docs/Project-Scrum.md) | Story、Sprint、Task、接力与复盘 |
| [Wiki](docs/Project-Wiki.md) | 基于 OKF 0.3 的 LLM Wiki，保存有来源和版本的术语及功能地图 |
| [ANS](docs/Project-ANS.md) | 框架精确版本锁、项目覆盖、角色、执行绑定和上下文 |
| [Evidence](docs/Project-Evidence.md) | 工件、命令、观察、条件核验与已经发生的外部回执。业务决定归 Control 与 Owner |

本轮位于 `release/v2.0`，基于已发布的 [1.5 提交](https://github.com/zljie/ANS-Project-Workspace/commit/26543b0e5f84bf906feae4bf92312464b101c4cc)，绑定讨论基线 `main@d7f19312aa042a07a8472980d52209a68d337e33` 和本轮已确认的增量。主分支保留设计。

[文件与恢复](docs/Records.md) · [分支约定](docs/Branch-Policy.md) · [设计来源](docs/release-v2.0/REFERENCES.md) · [1.5 指南](docs/CLI-1.5.md) · [1.0 指南](docs/CLI-1.0.md)
