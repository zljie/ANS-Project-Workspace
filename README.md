# ANS-Project-Workspace

A repository-agnostic project workspace specification for human–AI collaboration, project governance, and ANS instantiation.

**ANS Project Workspace 1.5 — 已固化工程候选；main 保留设计规范。**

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
- [AWP 1.5 版本记录、工程入口与验收摘要](docs/AWP-1.5-Version.md)
- [Project-Control：项目治理与交付承诺](docs/Project-Control.md)
- [Project-Scrum：迭代执行与交付管理](docs/Project-Scrum.md)
- [Project-ANS：框架与项目实例化契约](docs/Project-ANS.md)
- [Project-Wiki：基于 OKF 的项目知识体系](docs/Project-Wiki.md)
- [Project-Evidence：事实记录与证据校验](docs/Project-Evidence.md)

## 分支治理

\`main\` 默认仅维护讨论与设计。正式版本的开发、构建及回归使用独立发布分支，详见 [分支治理规范](docs/Branch-Policy.md)。

## 当前状态

main 继续维护规范和设计；工程实现不合并到 main。AWP 1.5 CLI、初始化、迁移、计划、接手及证据核验已在独立发布分支完成工程验证，并开始项目级试用。

- 1.5 工程分支：[release/v1.5](https://github.com/zljie/ANS-Project-Workspace/tree/release/v1.5)
- 已验证的固定提交：[26543b0](https://github.com/zljie/ANS-Project-Workspace/tree/26543b0e5f84bf906feae4bf92312464b101c4cc)
- 当前状态：工程候选已提交；不等同于正式发行标签、全部项目迁移完成或 Owner 业务验收。
