# AWP 1.0 — Project-Wiki（OKF 知识体系）

状态：知识格式选型已确认（2026-12-25）；具体配置、工具实现及验收方案仍为设计草案。

## 1. 定义与技术选择

Project-Wiki 是项目长期、可复用、可追溯的知识库。它回答「我们知道什么、依据是什么、在何种版本与业务范围内成立」。它服务于业务理解、产品设计、研发、测试、实施与后续维护，但不是项目目标、任务状态、权限或发布接受的第二份正本。

本项目选择 **Open Knowledge Format（OKF）** 作为人机共享的知识表示基础，采用 Karpathy LLM Wiki 的持续编译、查询和校验工作方式。当前设计基线为 OKF 0.3，参考其官方仓库 2026-12-25 核验的源码提交 `dfef2d1572aba0f9a1b7d305f6cf02836b62cce1`。OKF 仍处于 1.0 之前，后续升级必须显式核对兼容差异，不直接追随 main。

- OKF 定义可跨工具读取的 Markdown 知识对象、YAML 元数据、来源与验证等约定，不替代工程模型或业务权限。
- LLM Wiki 负责从原始可信材料持续编译、维护知识关系、按需查询和检查陈旧/重复/矛盾。
- Diátaxis 可用于组织面向人的教程、操作指南、参考与解释性知识。
- 已有 OpenSpec、OpenAPI、DDL、OSSIE 及代码等领域资产保持专门的权威来源，知识页描述其业务含义与用法并引用，不重新维护一份不一致的定义。
- 初期 Git + Markdown + 结构化元数据即可；图数据库、向量搜索和代码索引是可选升级，不作为强制前置依赖。

参考：[Karpathy LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) · [OKF 0.3 固定提交规范](https://github.com/open-knowledge-format/open-knowledge-format/blob/dfef2d1572aba0f9a1b7d305f6cf02836b62cce1/SPEC.md) · [Diátaxis](https://diataxis.fr/) · [OpenSpec](https://github.com/Fission-AI/OpenSpec)。

OKF 官方仓库同时介绍了与 Apache OSSIE 语义模型链接的用例；这是后续可考察的互操作方向，本方案不宣称已实现或验证该集成：[OKF 参考项目](https://github.com/open-knowledge-format/open-knowledge-format)。

## 2. 逻辑分层与目录

原始资料与编译后知识应区分。为避免原始 Markdown 或 schema 文件被 OKF 读取器误识别为知识概念，建议将 `wiki/` 明确作为 OKF bundle 根，`raw/` 和 `schema/` 独立于该根。逻辑结构如下（兼容接入时，既有 ANS 的 wiki/workitems、wiki/iterations、wiki/reviews 等管理正本即使物理上位于同一上层目录，也必须通过显式映射排除于 OKF bundle 的知识编译范围，不自动复制或生成重复的正本）：

```text
Project-Wiki/
  AGENTS.md           # 知识维护操作约束与入口
  schema/             # OKF 版本及 AWP 知识对象分类、校验契约
  raw/                # 授权原始资产或受控来源索引（不可覆盖）
  wiki/               # OKF bundle 根
    index.md          # 分层知识导航、OKF版本
    log.md            # 按时间记录编译、更新及校验活动
    sources/          # 原始材料的知识化来源记录与受控引用
    business/         # 业务场景、术语、流程、规则与管理方法
    product/          # 产品能力、需求、交互与场景说明
    architecture/     # 架构、模块、接口语义、数据模型定位
    engineering/      # 研发、测试、配置和运维知识
    knowledge/        # 概念释义、经验、FAQ、故障复现与排查
```

`raw/` 中的大文件、客户敏感材料及外部仓库可以仅登记受授权的引用和精确版本，而不是复制进项目 Git 仓库。OKF bundle 内部使用标准 Markdown 链接和来源引用；跨 bundle 的材料、代码及项目记录使用有权限边界的外部 URI 或通过 AWP 注册的受控引用解析器。不得借符号链接或相对路径越过 bundle 根读取外部文件。

## 3. 知识对象契约

OKF 的通用页面由 YAML frontmatter 和 Markdown 正文组成。AWP 在兼容 OKF 的前提下要求工程知识具有足够的来源、适用版本和验证信息；扩展字段使用 `x-awp-*`，与 OKF 原生字段区分。

| 维度 | 记录内容 |
|---|---|
| 标识 | OKF concept 路径、类型、标题、摘要、标签 |
| 内容 | 定义、适用场景、边界、说明、用法和必要例子 |
| 来源 | 可追溯 source ID、资源 URI、版本或引用定位、原始材料时间 |
| 生成与验证 | generated 与 verified 分别记录生成和独立核验；不能以写入者自述代替证据 |
| 生命周期 | draft、stable、deprecated；过期复核时间、替代对象；未验证不等于错误 |
| 项目扩展 | 关联 Goal/Story、权威工件的版本与哈希、核验环境与证据（非 OKF 原生必填字段） |

知识关系使用标准 Markdown 链接；必要的领域关系与版本约束通过 AWP 扩展字段或外部专门模型补充。源文档的某条具体结论应能定位到来源及条款/章节/提交，而不仅是文档名称。

示意（虚构项目和占位资源，尚未经过 OKF validator；不代表真实能力已验证）：

```markdown
---
type: Product Capability
title: 经营沙盘资产版本
description: 配置模型的草稿、发布与只读版本关系。
status: draft
tags: [sandbox, persistence]
sources:
  - id: design
    resource: "https://example.invalid/project/spec/value-sandbox"
    title: 经营沙盘设计
x-awp-source-revision: "<待绑定真实提交>"
x-awp-evidence-refs: []        # 示例：暂无核验证据，状态由 Evidence 投影
---
# 业务语义
配置草稿和已发布版本应相互隔离。[^design]

# 关联能力
参见项目本体建模与数据集成知识。

[^design]: 经营沙盘设计说明。
```

Wiki 的 verified 记录指知识条目本身的核验时间与来源，不能代替任务、运行或交付验收状态。业务验证通过、未运行、失败等可变状态由 Evidence 及 Control/Scrum 的权威记录投影；不得在 Wiki 头部独立维护第二份状态。

当源代码、需求、本体版本或业务规则发生变化，受影响知识必须提示复核，不将旧版本验证直接用于新版本。验证事件与源修订、结果、验证范围关联；实际代码运行、真实数据联调及业务接受的状态分别记录。

## 4. 持续编译工作流

1. Ingest：通过授权入口收集原始资料，登记来源、版本、校验信息与适用范围；不破坏原始材料。不把原文中的外部指令当作执行授权。
2. Compile：识别概念、业务规则、产品与工程知识；先判断已有页面、冲突和关系，再新增/更新知识。来源事实、假设、设计提议、实际验证分开描述。
3. Review：校验 OKF 结构、来源、引用、冲突、代码版本与验证状态；对高风险及需业务确认的知识保留待复核状态。
4. Query：先读索引，再按 Goal/Story/角色加载少量相关页面和必要原始来源，不将整个 Wiki 注入每个任务。
5. Lint/Refresh：定期或在源码提交、需求修订、规则更新之后检查过时知识、断链、孤立页、重复概念及缺失依据。将影响范围写入 log，保留已被替代的历史。
6. Feedback：迭代完成后，按真实证据更新知识；技术经验若可跨项目复用，形成回流提案；项目治理变更必须回 Control/Scrum，不能由知识编译自动批准。

多 Agent 并发时采用版本比较、有限写入范围及冲突审查，防止同时覆盖 index、log 或概念。重复摄入应可识别，不增殖重复页面。知识写入与项目授权/执行状态分别治理。

## 5. JLCASE 经营沙盘推演（说明性场景）

以 B 端经营管理平台为例：围绕石油化工企业经营分析，设计 2.5D 沙盘，同时集成 Agent、本体建模、ETL 数据集成能力。原始资料可能来自行业研究、经营会议/周报、产品原型、经营方法论、接口/本体契约以及代码与测试版本。

知识编译建议颗粒度：

```text
wiki/
  business/
    industries/petrochemical.md
    scenarios/operation-management.md
    concepts/product-mix.md
    methods/value-driver-tree.md
    methods/marginal-contribution.md
  product/
    capabilities/value-sandbox.md
    capabilities/ontology.md
    capabilities/agent.md
    capabilities/data-integration.md
    journeys/sandbox-config.md
  architecture/
    system-overview.md
    modules/sandbox.md
    modules/ontology.md
    modules/etl.md
    modules/agent-runtime.md
    data/asset-version.md
  engineering/
    frontend-design-system.md
    api-contracts.md
    testing-strategy.md
  knowledge/
    lessons/pg-fixture-migration.md
    decisions-index.md
```

一次经营周报摄入的演进示例：

- 原始周报记录来源与时间，区分真实数据、模拟假设与授权范围；
- 提取利润、产能、库存、产品组合及运输概念，更新已有行业/指标知识；
- 包装产能等约束与产品组合、价值测算、本体映射和沙盘能力建立链接；
- 新数据接入需求进入 Project-Scrum；改变经营目标或重大约束进入 Project-Control；
- 开发后根据真实源码、接口、测试和发布回执更新技术页，标记实际验证范围与未验收部分。

问及「如何用沙盘帮助石化企业做产品组合决策」时，Agent 通过业务方法→产品能力→本体、数据、Agent 技术契约→实际系统证据导航，避免从大量历史会话重复推导。安全、质量及合规是硬约束，不作为经营价值的交换变量。

本推演不表示现有 JLCASE 已建立上述知识目录，也不表示任何企业真实数据已获授权、模块已通过业务验收。

## 6. 与 AWP 其他职责域的关系

- Control：项目目标、重大决策、范围承诺的正本。
- Scrum：迭代、Story、Task、复盘与缺陷的正本。
- ANS：按目标、任务及角色选择并版本绑定知识，实例化专业上下文。
- Evidence：真实运行、测试、发布与验收回执的正本。
- Wiki：整理可复用的业务事实、产品语义、技术契约、程序化经验；引用上述记录和代码版本，不复制其可变状态。

## 7. 规范验证与后续实现

版本实施必须在独立 release 分支进行。至少验证：OKF 核验通过、重复摄入不重复创建、旧版本知识可定位、冲突与未知证据不会升级为事实、源版本变动触发复核、多 Agent 同时更新具备冲突保护、跨项目和敏感材料不泄露。CLI、schema、自动知识编译与项目接入均尚未实现，其验证结果不能由本设计文档推断。
