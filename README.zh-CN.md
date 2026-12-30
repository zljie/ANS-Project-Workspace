# ANS Project Workspace (AWP)

[English](README.md) | **简体中文**

**面向人与 AI Agent 协作的项目交付编排框架 · Project Delivery Orchestration**

**当前正式版本：[AWP 2.2](https://github.com/zljie/ANS-Project-Workspace/tree/release/v2.2)** ｜ [快速开始](#quickstart--交给-agent-一句话) ｜ [使用文档](https://github.com/zljie/ANS-Project-Workspace/blob/release/v2.2/docs/CLI.md) ｜ [验证记录](https://github.com/zljie/ANS-Project-Workspace/blob/release/v2.2/docs/release-v2.2/VERIFICATION.md)

AWP 将需求、项目知识、工程规范、智能体协作和交付证据组织成一个持续演进的项目工作空间。人只需重点管理目标、关键选择和最终验收，项目负责人 Agent 负责协调专业 Agent，将已确认的需求推进到可验证的交付候选。

AWP is a repository-agnostic framework for human–AI project collaboration. It connects project knowledge, intent, engineering execution and independent acceptance through versioned records, without imposing a monorepo or a particular model.

## Quickstart — 交给 Agent 一句话

复制下面这段话，发送给能够操作本地文件和终端的 Codex、Claude Code 或其他开发 Agent：

> 请使用 AWP 2.2（https://github.com/zljie/ANS-Project-Workspace/tree/release/v2.2 ，正式提交 48540f3ba3baab96416adb5ffb6759089a1448b3）为当前项目初始化 ANS Project Workspace：先识别项目及现有仓库，在独立目录获取并核对该版本，阅读官方快速开始和 awp-goal Skill，构建 CLI、预演接入并按我的授权初始化或迁移唯一的项目管理根，保留已有 ANS 锁定版本；如新实例尚无已批准来源，提出公开引导版本 https://github.com/zljie/AI-Native-Scrum/commit/8af8fd2cd0b8973316d75efffe1440aa65b8ac61（核对精确提交及来源可信性后再绑定），选择适用角色、安装项目级 awp-goal，执行 status、doctor、skill status 检查并独立验证宿主能否发现 Skill；若宿主不能发现 awp-goal，显式读取项目内已安装的 .agents/skills/awp-goal/SKILL.md，继续使用已核验的 AWP CLI，原生发现状态标记为 UNVERIFIED；保留原有代码、未提交修改和历史记录，有冲突或缺失依赖时据实说明，不强制迁移、不伪造验收，最后告诉我工作空间的位置、检查结果、如何开始第一个 Goal 以及仅需要我确认的关键选择。

如果你还没有项目，Agent 可以先在新的空目录创建管理根；如果已有项目，它应该先做只读接入预演，而不是重新生成或覆盖你的工程。之后在该管理根内直接提出业务需求，例如：

> 使用 awp-goal，帮我为订单列表增加可保存和重新打开的筛选方案。你负责规划、实现和独立验收；只有业务取舍需要我决定，先不要发布到生产。

**基础要求：** POSIX 环境（如 macOS、Linux）、Git、Python 3.9+。基础 CLI 不需要在线模型、常驻服务或数据库；专业角色的实际执行依赖你已拥有并授权的开发 Agent 宿主。高级浏览器测试、代码索引以及 ANS 实例化需要对应的可信本地依赖。

<details>
<summary>手动初始化（可选）</summary>

在不覆盖现有目录的位置获取正式版本：

```sh
git clone --branch release/v2.2 --single-branch https://github.com/zljie/ANS-Project-Workspace.git awp-2.2
cd awp-2.2
git checkout --detach 48540f3ba3baab96416adb5ffb6759089a1448b3
python3 -B tools/build.py
AWP="$PWD/dist/ans-workspace"
"$AWP" --version
# 仅用于新的独立管理目录；将名称、ID、Owner 替换为你自己的项目资料
WS="$PWD/../my-project-workspace"
"$AWP" init "$WS" --id my-project --name "My Project" --owner my-owner
"$AWP" -C "$WS" skill install --dry-run --json
# 核对预演后，将 TX 设置为本次返回的 transaction
"$AWP" -C "$WS" skill install --confirm "$TX"
"$AWP" -C "$WS" skill status
"$AWP" -C "$WS" status
"$AWP" -C "$WS" doctor
```

初始化后若尚未绑定代码仓、ANS、授权环境和已确认的 Goal，`doctor` 会如实显示 BLOCKED / UNVERIFIED，这是预期行为，不表示安装失败。继续按[完整 CLI 指南](https://github.com/zljie/ANS-Project-Workspace/blob/release/v2.2/docs/CLI.md)和[迁移指南](https://github.com/zljie/ANS-Project-Workspace/blob/release/v2.2/docs/release-v2.2/RELEASE.md)完成项目接入。已有工作空间先使用 `adopt --dry-run` 或 `migrate --dry-run`（按实际版本选择）。项目级 Skill 安装成功与宿主真正发现该 Skill 是两项不同检查。

**新实例的公开 ANS 引导版本：** [AI-Native-Scrum 1.3，`8af8fd2`](https://github.com/zljie/AI-Native-Scrum/commit/8af8fd2cd0b8973316d75efffe1440aa65b8ac61) 已通过普通公开克隆和 AWP 2.2 隔离初始化冒烟测试：本地 Git 绑定、`developer_agent` 与 `test_agent` 角色、框架检查零错误零警告、Skill 安装及 Goal 只读上下文均通过。在接入已授权的代码仓后，新实例可执行：

```sh
git clone https://github.com/zljie/AI-Native-Scrum.git "$PWD/../ans-bootstrap"
ANS="$PWD/../ans-bootstrap"
git -C "$ANS" cat-file -t 8af8fd2cd0b8973316d75efffe1440aa65b8ac61
# 确认来源可信并选定角色后执行
"$AWP" -C "$WS" instantiate --ans-source "$ANS" \
  --ans-commit 8af8fd2cd0b8973316d75efffe1440aa65b8ac61 \
  --role developer_agent --role test_agent
```

此版本是**通过引导冒烟测试的公开版本**，并非 AWP 2.2 全量发布验证使用的 ANS 版本。验证指南中的 `b275e31047344843c6d75ce40ab542b775cd4eaa` 在本次普通公开克隆中不存在。不要静默替换现有 ANS 锁或直接跟随最新 `main`。该公开引导版本的宿主发现、实际角色执行和全量发布验证尚未核实。若无法获取已批准的精确来源，保持 ANS 待绑定并明确报告阻塞。

</details>

## 为什么需要 AWP？

Monorepo 与 Multi-repo 解决代码组织问题，却不天然解决多人、多 Agent 跨会话协作中的目标漂移、重复沟通、知识丢失及验收不一致。AWP 管理的是项目的交付过程及权威记录，而不是限定代码仓库拓扑。

- **以目标而非聊天为中心：** Goal、验收条件、决策、任务与证据均有明确归属，可跨会话接续。
- **以业务语义而非文件搜索为中心：** Wiki、项目本体、代码符号、测试与证据建立可追溯关联。
- **以结果而非 Agent 自述为中心：** 开发自测与独立验收分离；候选、环境或数据变更后重新核对证据。
- **以授权和边界为中心：** 负责人可在已有授权内自主推进，重大业务选择和正式接受仍由 Owner 决定。

## AWP 2.2：1 + 3 + N 协作机制

```mermaid
flowchart TD
    O["Owner · 业务目标 / 关键选择 / 最终接受"]
    L["Lead · 项目负责人"]
    B["智能体协作总线 · Agent Collaboration Bus"]
    P["产品设计 · 场景 / 验收契约"]
    D["研发配置 · 代码 / 配置 / 自测"]
    Q["独立测试 · 业务路径 / 实际结果"]
    R["按需专家 N · 架构 / 审查 / UIUX / 运维"]
    K["项目知识 · Wiki / 本体 / 代码索引"]
    E["Evidence · 候选 / 独立证据 / 交付看板"]
    O <--> L
    L <--> B
    B <--> P
    B <--> D
    B <--> Q
    B <--> R
    K <--> B
    B --> E
    E --> L
```

- **1 个负责人（Lead）：** 对齐目标、编排工作、管理依赖及资源、集成候选、处理异常、汇总决策。
- **3 个核心专业角色：** 产品设计明确场景和验收；研发配置负责实施和工程自测；独立测试针对同一候选验证实际用户路径。
- **N 个按需专家：** 根据风险和任务类型引入架构、代码审查、数据、前端体验或运维等角色，不为小任务强制增加沟通层级。

智能体协作总线以结构化工作包、修订、租约与回执传递工作，而不是要求人反复转述不同会话的内容。角色身份和群聊不能代替项目授权，外部宿主是执行载体，AWP 是项目治理与交付控制面。

## 从一个想法到可验证的交付

| 阶段 | 核心能力 | 记录与结果 |
| --- | --- | --- |
| 01 意图对齐 | 澄清业务价值、术语、场景、边界与关键选择 | Goal、Story、验收条件、冻结契约 |
| 02 项目理解 | OKF LLM Wiki、项目本体、代码索引、影响追踪 | 来源、语义映射、代码和测试引用 |
| 03 工作编排 | 角色路由、依赖、资源互斥、并行与接力 | 任务、协作总线、租约、回执 |
| 04 工程实施 | 隔离工作、版本管理、可逆变更、工程自测 | 提交、配置、操作记录、候选 |
| 05 独立验收 | 同候选实测、正反例、风险审查、证据验证 | PASS / FAIL / UNKNOWN / NOT_RUN / STALE |
| 06 交付复盘 | 对照验收契约、修复、核对剩余条件 | 交付看板、复盘、Owner 接受及发布状态 |

用 `awp-goal` 自然语言入口提出新需求、迭代、缺陷修复、验收、续接或只读评审。不同任务走适合的路径。完成工程检查不等于业务验收通过；通过独立验收仍不等于正式发布。

## 一个 Workspace，一个项目

```text
Project-Workspace/
├── project.yaml       # 项目身份、仓库、环境及五域入口
├── Project-Control/   # 目标、治理、决策、风险、交付契约
├── Project-Scrum/     # Story、Sprint、Task、接力及复盘
├── Project-Wiki/      # 基于 OKF 的 LLM Wiki、术语和功能地图
├── Project-ANS/       # ANS 精确版本锁、项目扩展、角色与上下文
└── Project-Evidence/  # 测试、实际观察、工件、回执和证据校验
```

支持绑定一个或多个独立 Git 代码仓，也支持单仓项目。Evidence 记录并校验证据，本身不做业务决策。通用 ANS 框架与项目级实例化分离，避免把某个业务项目的规则写进通用框架。

## 版本演进

| 版本 | 主题 | 主要新增 |
| --- | --- | --- |
| [1.0](docs/AWP-1.0-Design.md) | Project Workspace | 单项目、五域权威记录与初始化 |
| [1.5](https://github.com/zljie/ANS-Project-Workspace/tree/release/v1.5) | 工程化落地 | CLI、迁移、质量契约、任务接续 |
| [2.0](https://github.com/zljie/ANS-Project-Workspace/tree/release/v2.0) | Intent & Execution Loop | 意图对齐、自主循环、质量反馈及 awp-goal |
| [2.1](https://github.com/zljie/ANS-Project-Workspace/tree/release/v2.1) | Project Ontology & Semantic Hooks | 项目本体、代码智能、语义映射与失效检查 |
| **[2.2](https://github.com/zljie/ANS-Project-Workspace/tree/release/v2.2)** | **Project Delivery Orchestration** | **智能体协作总线、1+3+N、冻结候选与独立交付看板** |

### 2.2 实测与边界

- 源码入口和打包 CLI 各通过 **192/192** 项回归，各执行 2,722 次 CLI 调用，零跳过、零意外退出。
- 在合成配置及时间轴样例中，同基线交换文件从 7 份降至 1 份，重复工程检查从 2 次减至 0 次；没有观察到可泛化的耗时提速。
- 独立验收能识别“保存成功但实际读取错误”的情况，并要求修复后的候选重新提供证据。
- 基础编排可离线执行；CodexHost 等宿主的完整原生群聊交接、真实模型路由及自动激活应按具体环境验证，不能用合成测试代替。

完整测试方法、数据与限制见[2.2 验收记录](https://github.com/zljie/ANS-Project-Workspace/blob/release/v2.2/docs/release-v2.2/VERIFICATION.md)。

## 文档导航

- [根规范与初始化原则](docs/Project-Workspace.md) · [Project-Control](docs/Project-Control.md) · [Project-Scrum](docs/Project-Scrum.md)
- [Project-Wiki](docs/Project-Wiki.md) · [Project-ANS](docs/Project-ANS.md) · [Project-Evidence](docs/Project-Evidence.md)
- [2.2 自然语言 Skill](https://github.com/zljie/ANS-Project-Workspace/blob/release/v2.2/skills/awp-goal/SKILL.md)
- [智能体协作总线与看板操作](https://github.com/zljie/ANS-Project-Workspace/blob/release/v2.2/docs/release-v2.2/CLI.md)
- [2.2 设计与边界](https://github.com/zljie/ANS-Project-Workspace/blob/release/v2.2/docs/release-v2.2/DESIGN.md)
- [2.2 发布与迁移](https://github.com/zljie/ANS-Project-Workspace/blob/release/v2.2/docs/release-v2.2/RELEASE.md)
- [分支治理规范](docs/Branch-Policy.md)

`main` 是项目介绍、讨论与规范入口；正式工程实现、构建和回归在独立发布分支维护。当前已验证的发布提交为 [48540f3](https://github.com/zljie/ANS-Project-Workspace/commit/48540f3ba3baab96416adb5ffb6759089a1448b3)。使用框架请检出正式发布分支，而不是从 main 运行工程命令。
