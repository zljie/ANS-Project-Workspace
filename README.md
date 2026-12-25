# ANS-Project-Workspace

A repository-agnostic project workspace specification for human–AI collaboration, project governance, and ANS instantiation.

**ANS Project Workspace 1.0 — 设计草案。**

## 为什么建设

一个企业项目往往跨越需求、业务知识、设计、代码仓库、测试与交付。Monorepo 或 Multi-repo 解决代码组织问题，却不天然解决人与 AI 的协作、决策延续和交付状态管理。ANS Project Workspace（AWP）旨在提供统一的项目工作空间契约，让人和 Agent 基于同一份项目权威记录开展工作。

- 人负责产品目标、业务决策和最终接受。
- 主 Agent 负责项目治理、计划、执行监督、证据核查与反馈。
- AI-Native-Scrum（ANS）负责组织专业 Agent 及研发执行闭环。
- AWP 不限定代码仓库拓扑，也不替代 ANS。

## 规范

一个 Workspace 只管理一个项目，兼容一个或多个属于该项目的代码仓库。默认独立管理仓库，渐进式初始化，正式研发须确认目标及验收并具备必要项目实例与环境。

- [Project Workspace 根规范与初始化原则](docs/Project-Workspace.md)

- [AWP 1.0 设计理念与初始结构](docs/AWP-1.0-Design.md)
- [Project-Control：项目治理与交付承诺](docs/Project-Control.md)
- [Project-Scrum：迭代执行与交付管理](docs/Project-Scrum.md)
- [Project-ANS：框架与项目实例化契约](docs/Project-ANS.md)
- [Project-Wiki：基于 OKF 的项目知识体系](docs/Project-Wiki.md)
- [Project-Evidence：事实记录与证据校验](docs/Project-Evidence.md)

## 分支治理

\`main\` 默认仅维护讨论与设计。正式版本的开发、构建及回归使用独立发布分支，详见 [分支治理规范](docs/Branch-Policy.md)。

## 当前状态

本仓库记录规范和设计，尚未实现 CLI、自动初始化、迁移或真实项目验收。先确认契约，再逐步实现。
