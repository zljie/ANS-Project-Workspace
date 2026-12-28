# AWP 1.5 版本记录

日期：2026-12-28。按 Owner 要求将已验证的 1.5 工程候选固化至正式仓库。main 只维护设计、决策与版本说明；实现和构建仍属于发布分支。

## 固定版本

| 项目 | 版本与状态 |
|---|---|
| 设计基线 | `main@aabceac65f4ce2abb8c614974599cacb29ab532d` |
| 工程基线 | `release/v1.0@5143c120b42a0cb6f894deebce26e7ddf5751841` |
| 1.5 发布分支 | [release/v1.5](https://github.com/zljie/ANS-Project-Workspace/tree/release/v1.5) |
| 已验证工程提交 | [`26543b0e5f84bf906feae4bf92312464b101c4cc`](https://github.com/zljie/ANS-Project-Workspace/tree/26543b0e5f84bf906feae4bf92312464b101c4cc) |
| Git tree | `9cc041f6fdb089d7a8265c8741f8ea8f5c255db2` |
| 构建产物 SHA-256 | `1d700ef109d078bbe15f09ca62ccb2d6813d17e41e5d2dee3b914cb0610a1eca` |
| 状态 | 工程候选已推送；未创建正式发行标签，项目试用与业务验收单独记账。 |

## 1.5 相对 1.0 的迭代重点

1. 批量规划和外部源码登记：先预检再写入，保持单项目工作空间身份与引用完整性。
2. 可恢复升级：1.0 → 1.5 预览、确认和撤回，保留定制、历史及 ANS 版本锁。
3. 协作接手：显式记录持有者、交接、等待、超时和恢复，不自动抢占正在运行的任务。
4. 可信验收：任务与目标条件绑定，执行具名正反例及适用的真实浏览器检查；拒绝重复计分、过期证据及仅手填状态的通过结论。
5. 文件投影：状态、继续工作入口和看板从现有项目资产重建，不新增独立状态数据库；证据校验不替代 Owner 决策。

## 已核实的工程验证

以下是 2026-12-27 固定提交验证结果，2026-12-28 重新核对实际构建文件及两套原始证据清单，不将历史测试冒充本日新运行。

| 验证入口 | 测试 | CLI 调用 | 非预期退出 | 质量门验证 |
|---|---:|---:|---:|---|
| 源码入口 | 70/70 | 521 | 0 | 9 个通过，10 个预期拒绝 |
| 打包 CLI | 70/70 | 521 | 0 | 9 个通过，10 个预期拒绝 |

两次独立证据各含 235 个文件摘要，本次 SHA-256 复核均无差异。浏览器实际使用 Chromium 140.0.7339.16 和 Playwright 1.55.0，在本机两个视口验证；合成样例、受控复验与项目级真实验收不可混同。返回版本为 `AWP 1.5 (local candidate)`。

复验入口：[CLI 指南](https://github.com/zljie/ANS-Project-Workspace/blob/26543b0e5f84bf906feae4bf92312464b101c4cc/docs/CLI.md)；[候选范围](https://github.com/zljie/ANS-Project-Workspace/blob/26543b0e5f84bf906feae4bf92312464b101c4cc/docs/release-v1.5/SCOPE.md)；[验证契约](https://github.com/zljie/ANS-Project-Workspace/blob/26543b0e5f84bf906feae4bf92312464b101c4cc/docs/release-v1.5/VERIFICATION.md)。

从固定提交可执行 `./ans-workspace --version`，按指南运行 `python3 -B tools/build.py` 构建本地 CLI。

## 使用边界

建议按项目渐进采用 1.5，保留现有项目资产及回滚路径。1.5 的自动证据门控不是产品质量或业务验收的替代品。正式发行、对其他项目进行升级、业务接受均按各自授权和验收流程处理。
