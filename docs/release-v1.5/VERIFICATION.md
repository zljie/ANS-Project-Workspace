# 1.5 本地候选的验证契约

核验以 `git rev-parse HEAD` 指向的具体提交和 `tools/qualify.py` 导出的 `result.json` 为准。分支名、计划、单次测试成功、修改中的工作树都不能替代候选的双入口证据。执行命令与外部依赖见 [复验入口](../CLI.md#从提交复验)。本轮仅本机试验，不代表发布、跨宿主信任或 Owner 验收。

| 范围 | 覆盖与反例 | 原始入口 |
|---|---|---|
| 1.0 兼容 | 保留六个原始测试模块及公共夹具。初始化、外部登记、ANS 锁、原生工具、OKF、证据完整性和重测 | `tests/test_ans.py`、`test_documents.py`、`test_evidence.py`、`test_integrity.py`、`test_interop.py`、`test_project.py` |
| 事务 | 外部根接入、批次引用、保留路径冲突、预览后漂移、权限、部分写入、备份污染、回滚再入 | [事务测试](../../tests/test_transactions.py) |
| 协作 | 实际进程竞争、父子路径与端口、过期、身份修订、暂停和让渡、漂移、无效链 | [接手测试](../../tests/test_coordination.py) |
| 质量 | 具名空测试、无覆盖条件、失败回归、普通回执替代、原件缺失、手改、无计划网页、失效按钮、小触控目标、合成凭据、官方模式核验 | [质量与生命周期测试](../../tests/test_quality.py) |
| 完整示例 | 一次批量规划、原生执行、双视口与可信本机重放。新克隆只能从未验证开始，再实测 | [公开输入](../../examples/plan.json) |

`dist/evidence/<提交>/source-*/` 和 `zip-*/` 各自包含完整记录。核对两份 `candidate`、`tree` 与 `zip_sha256` 完全相同。`cli_sha256` 对应所选择入口文件。源入口只是启动脚本，复核其提交树同样重要。`suite.log` 与 `cli.jsonl` 可区分预期阻断和非预期退出。`quality/observations.jsonl` 每条指向合成回执及实测截图，失败结果也保留。`result.json.files` 为该轮所有证据（清单本身除外）的 SHA-256。

记录解释有三条边界。浏览器在同一台机器重放两种视口，不等于两台设备。独立进程和临时克隆只能验证接手协议。真实工程迁移、独立开发效率及主观体验应由对应项目保留原始记录，单独审阅。
