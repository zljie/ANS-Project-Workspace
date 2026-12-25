# ANS Project Workspace 1.0：设计理念与初始结构

状态：设计草案（2026-12-25）

## 1. 核心目标

在单个项目持续迭代的情况下，人与主 Agent 共享项目目标、业务认知、决策、任务、质量标准与实际交付证据。一个 Workspace 仅对应一个项目，不承担项目组合管理。Agent 更换模型、宿主、会话或电脑时，不必重新收集已确定的项目上下文。聊天是沟通入口，不是项目管理的唯一权威记录。

## 2. 项目级工作空间

目录是逻辑职责划分；不强制每个目录独立 Git 仓库，也不强制已有代码迁移。一个独立项目管理仓库可引用多个代码仓库的精确版本。

```text
<project-workspace>/
  PROJECT.md              # 人类可读：项目入口
  project.yaml            # 机器可读：身份、资产与仓库映射
  AGENTS.md               # Agent 入口与协作规则
  .gitignore              # 保护不应入 Git 的文件
  Project-Control/        # 章程、Goal、里程碑、决策
  Project-Wiki/           # 业务知识、PRD、SDD、设计与规范
  Project-Scrum/          # Backlog、Story、Sprint、Task、复盘
  Project-ANS/            # 项目级 ANS 实例
  Project-Evidence/       # 测试、发布、交付与验收证据
  git-code-1/             # 实际代码仓库，可另行维护
  git-code-2/
```

| 职责域 | 权威记录 | 主要回答 |
|---|---|---|
| Project-Control | Goal、Milestone、Decision | 为什么做、做到哪里？ |
| Project-Wiki | 业务资料、需求及设计规范 | 已经知道、确认了什么？ |
| Project-Scrum | Story、Sprint、Task、Review、Retrospective | 这轮做什么？ |
| Project-ANS | 版本锁、角色实例、规则及绑定 | Agent 如何开展工作？ |
| Project-Evidence | 测试、源版本、发布、验收回执 | 凭什么证明做完？ |

根规范：[Project Workspace](Project-Workspace.md)。

职责域详细说明：[Project-Control](Project-Control.md) · [Project-Wiki](Project-Wiki.md) · [Project-Scrum](Project-Scrum.md) · [Project-ANS](Project-ANS.md) · [Project-Evidence](Project-Evidence.md)。

## 3. ANS 的三层实例化

AWP 和 AI-Native-Scrum 是互补的独立项目。

1. **通用框架**：AI-Native-Scrum 独立仓库维护角色契约、工作流、通用 Skill、工具及模板，不硬编码业务项目的技术栈、数据库或业务规则。
2. **项目实例**：每个项目显式锁定 ANS 版本与提交，基于工程规范、实际代码、技术栈及授权边界实例化专业角色。项目专属能力留在项目，不复制形成永久分叉。
3. **任务运行上下文**：根据 Goal、Story、Task、专业角色、项目配置、实际源码与规范版本生成任务级 Context Pack。运行回执关联精确版本、真实执行者与证据；配置变化导致失效时重新核对，不依赖模型声称已读取。

```text
Project-ANS/
  ans.lock.yaml     # 框架版本及源提交
  instance.yaml     # 项目身份引用、运行模式、已登记仓库的执行绑定
  profiles/        # 项目专业角色实例
  policies/        # 项目特有约束、授权及门禁
  skills/          # 项目专有扩展
  bindings/        # 规范、代码、测试环境引用
  runtime/         # 可重建的生成上下文／缓存／证据引用（正式回执由 Evidence 维护）
```

项目规范优先于通用设计建议，但不得降低安全边界、绕过授权或验收门禁。扩展应声明来源、适用范围、版本与兼容性。框架升级先做差异分析，保留项目定制，处理冲突并验证后再更新锁。

## 4. 人机协作与证据链

- 产品负责人确认目标、价值、关键产品决策和接受范围；重要变更形成决策记录。
- 主 Agent 在授权范围内规划、协调、监控、处理工程问题并汇报实际证据；明确需要人的决策，而非把普通技术步骤反复交给用户。
- ANS 组织专业 Agent 完成规划、执行、独立 Review 和 Retrospective。
- 每个对象由稳定 ID 连接：Goal → Requirement/Decision → Story → Task → Commit → Test Evidence → Release → Acceptance。
- Evidence 记录并校验证据，不替代决策。证据可以约束决策，但不能替代决策。
- 对已编码、已提交、已测试、已部署、业务已验收分别记录；测试证据必须绑定精确目标版本及环境。未执行标记 NOT_RUN，不能以模拟或接口存在代替真实验收。
- 决策与任务状态有版本、作者、时间、证据及有效范围；生成的驾驶舱和列表是权威记录的投影，不建立另一套手工状态正本。

## 5. 新建、接入与升级

未来拟议 CLI 名称：`ans-workspace`。以下描述接口方向，尚非实际可执行命令。

```bash
ans-workspace init JLCASE
ans-workspace attach ./backend
ans-workspace instantiate --ans-version 1.3
ans-workspace doctor
ans-workspace status
ans-workspace adopt --dry-run
ans-workspace upgrade --dry-run
```

- init：生成项目控制、知识、Scrum、ANS 实例和证据目录。
- attach：登记代码仓库及分支/提交，不复制源代码。
- instantiate：绑定当前项目真实技术及工程规范，生成专业角色实例。
- doctor：验证项目身份、目录、引用、版本、角色与实际宿主能力。
- status：从项目记录与测试证据生成状态视图，不将等待或未经验证判为完成。
- adopt：只读扫描已有项目，提出兼容映射，明确权威路径及冲突；在确认前不搬动源码。
- upgrade：分析框架升级差异，保留本地定制，完成兼容验证后再更新锁定版本。

## 6. 现有框架衔接及首个试点

现有 ANS 已具备 `initdir.sh`、`.ai/framework-version`、项目级角色绑定、专业 Skill、Context Pack、工作项及安全升级机制。AWP 1.0 应复用这些资产，不重写既有执行引擎。JLCASE 当前既有 `.ai/`、`schema/`、`wiki/` 等路径应先建立兼容映射，待目标、状态、证据与授权关联验证后再考虑目录迁移。

建议以 JLCASE 经营沙盘实际迭代为试点；按 2026-12-25 Owner 确认的顺序，先收尾 GOAL-008，再进行非破坏性接入，检验 Goal、决策、任务、版本、测试与发布是否能从同一工作空间恢复。当前未经实际迁移或 AWP 发布验收。

## 7. 未来需要明确的接口

- project.yaml 与 ans.lock.yaml 的机器可验证 Schema；
- 项目实例与既有 ANS 初始化器的兼容映射、升级及回滚；
- 多仓库提交组合、依赖和交付基线；
- 项目视图如何从该项目权威记录生成；
- Evidence 机器 Schema、采集/校验器及任务恢复的实际验收用例（设计见 [Project-Evidence](Project-Evidence.md)）。

以上均须在后续正式规范中明确，不以当前设计草案冒充已实现能力。
