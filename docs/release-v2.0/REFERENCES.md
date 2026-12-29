# 设计来源与取舍

核对时间为 2026-12-29 UTC。只借鉴方法，工程实现沿用 AWP 1.5 的公开命令、文件和本机测试。没有从第三方下载、安装或复制 Skill 实现。

| 参考 | 采用的原则 | 在 AWP 中的落点 |
|---|---|---|
| [Matt Pocock 访谈](https://www.youtube.com/watch?v=mU8WKII1gpk)、[访谈的第三方分段摘要](https://youtube-transcript.ai/docs/how-to-actually-code-with-ai-ft-matt-pocock-1)、[作者的 Skills 仓库](https://github.com/mattpocock/skills) | 让工程师和领域专家先讲清术语与边界，把关键选择和理由记入 ADR，让测试尽早暴露理解偏差 | 对齐预演先展示场景，优先提出一项会改变结果的问题，关联 Control 决定与 Wiki 词条。任务携带同一版验收案例 |
| [IBM 视频入口](https://www.youtube.com/watch?v=GRYZR2R20FI)、[IBM 的代码质量文章](https://www.ibm.com/think/topics/code-quality) | 关注可维护性、影响范围、可读性、审查与回退能力 | 对照用户价值与观察结果，把原生测试、技术检查、独立验收、架构评审和签收分开记录 |
| [IBM 的四类循环视频](https://www.youtube.com/watch?v=4LINhsEZEDI)、[视频要点的二手整理](https://www.aitoken.com.tw/post/ai-agent-loops-interactive-delegated-scheduled-event-driven-human-review)、[IBM 的 Loop Engineering 文章](https://www.ibm.com/think/topics/loop-engineering) | 目标、行动、观察、调整。定义触发、反馈、隔离与停止条件，区分执行者和验证者 | 四种入口共享同一有界状态机。定时由宿主唤醒，事件重复只读回执，验证失败附可执行定位，成功止于候选 |
| [Lauren Tan 在 AI Engineer 的官方演讲及图文](https://ai.engineer/talks/O_zcc6Xl12g-all-code-is-slop-except-mine)、[视频](https://www.youtube.com/watch?v=O_zcc6Xl12g) | 纠错后优先建立能再次执行的约束和检查。功能地图说明用户如何抵达功能、在那里验证什么 | 从案例派生入口和验证映射，用独立运行观察实际效果。复盘先考虑接口、确定性回归、业务重放与有据可查的知识 |
| [Codex 项目技能文档](https://learn.chatgpt.com/docs/build-skills) | 小而明确的入口、清晰的选择条件、显式和自然语言调用分别检查 | 项目级安装，独立核验技能文件、上下文读取、阻塞与成功。其他宿主可消费相同 JSON |
| 项目可用的业务场景导演 Skill `direct-business-prd` 与其导演协议 | 从场景和用户价值开始，未明确的重大问题一次聚焦一项，变更后只展示有用的差异 | 采用分镜、选项后果、来源与影响预演。已答问题不反复询问，保持 AWP 的既有记录格式 |
| 本机 AI-Native-Scrum 对象 `b275e31047344843c6d75ce40ab542b775cd4eaa` 的 `initdir.sh` 所生成的 product-director、tdd-director、review-director | 有产品取舍的场景用三至六格描述使用者、操作和对象状态，明确可证伪的错误实现，从验收侧回看目的 | 用已有 Goal、Decision、Story、Task、ANS Context Pack 和质量契约，不引入并行 PRD 正本。小改走可逆路径 |

可直接核对的材料包括作者仓库 README、IBM 的两篇文章、Lauren Tan 官方图文、Codex 文档和本机锁定版 ANS 模板。视频采用题名、可访问索引或上表二手整理定位主题，未取得三段完整原始字幕。两条 IBM 视频的直接页面本次无法读取。质量原则据 IBM 文章，循环分类结合用户指定范围、文章及可访问的二手整理。分支策略、接口字段、阈值和判定算法属于本项目的工程选择，均未归为视频原话。
