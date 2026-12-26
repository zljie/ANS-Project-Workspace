# AWP 1.0 本地工程核验

2026-12-26 UTC · Goal Status **ON_TRACK** · 本轮仅覆盖 [GOAL-AWP-1](GOAL-AWP-1.md) 授权的隔离合成项目。主 Agent 完成工程核验。业务签收和正式发布均为 `NOT_RUN`。

| 基线 | 实测值 |
| --- | --- |
| 工作分支与设计提交 | `release/v1.0`，从 `main@aabceac65f4ce2abb8c614974599cacb29ab532d` 开始 |
| 本页绑定的实现提交 | `9b212b68f70dff443baa8119b07c61fe289fdc93` |
| Git tree | `e4219192126bf6b715968f62026716ef35f720e4` |
| 单文件程序 SHA-256 | `28f2609b44492631773e32d97999d7bcfbfcf3cc6d54d18f79bd96600bd90bc2` |
| ANS 本地 Git 对象 | `github.com/zljie/AI-Native-Scrum@b275e31047344843c6d75ce40ab542b775cd4eaa`，框架标称 1.3 |
| OKF 独立校验源 | `dfef2d1572aba0f9a1b7d305f6cf02836b62cce1`，0.3 严格模式 |
| 运行环境 | macOS 27.2.1 arm64、Git 2.54.0、Node 22.23.5。验证进程使用 Python 3.13.18、PyYAML 6.0.5、jsonschema 4.26.0 |

本页和回归摘录在实测后单独提交。任何后续提交均需按自己的 SHA 查找证据。工作树私有目录 `dist/evidence/<完整提交>/<入口-运行ID>/` 保存各次 `result.json`、`suite.log`、`cli.jsonl` 和 `receipts/`。本页的[索引摘要、命令、退出码与失败复测链](checks/candidate.json)只对应上表的实现提交。

## 实测

在 [操作指南](../CLI.md#从提交复验) 的验证环境中，使用下面两条命令。`V` 为隔离验证环境的 `bin`，两个源路径均指本机已核对的 Git 根。两次均从提交的 Git 归档解包，在不同临时目录中分别执行 `python -B tools/build.py` 和 `python -B -m unittest discover -s tests -v`。

~~~sh
PATH="/usr/bin:$PATH" "$V/python" -B tools/qualify.py --entry source \
  --ans-source "$AWP_TEST_ANS" --okf-source "$AWP_TEST_OKF"
PATH="$V:$PATH" "$V/python" -B tools/qualify.py --entry zip \
  --ans-source "$AWP_TEST_ANS" --okf-source "$AWP_TEST_OKF"
~~~

| 入口 | CLI Python | 构建 / 套件退出码 | 测试 | CLI 调用 | 跳过 / 非预期退出 |
| --- | --- | --- | --- | --- | --- |
| [源码入口](checks/source.log) | 3.9.6 | 0 / 0 | PASS 41/41 | 278 | 0 / 0 |
| [单文件入口](checks/zip.log) | 3.13.18 | 0 / 0 | PASS 41/41 | 278 | 0 / 0 |

两组运行相同的 41 个场景。每组退出 0、1、2 的次数依次为 201、75、2，均与用例预期一致。每组 24 份实际验证回执包括 19 个 PASS、1 个预期断言 FAIL、4 个预期 BLOCKED。另有 7 次在测试启动前被阻断，没有生成虚构 Run。已重算每组 95 个文件的摘要，核对原生回执、候选、Context Pack、实际执行身份、命令、退出码和证据引用。

**一个可追溯的失败与复测。** 源码入口的 Python 合成项目固定 `api@7d83c2a97e72f2dc72f9d81144ea728f3bf649a0`。`python3 -B -m unittest -v test_calc.py` 在 `code@75a82ae56be446b15197a8effca530e8561273c8` 真实断言失败，退出 1。未提交修正时验证被阻断。提交修复 `82356046b18092aef35715a354de642116750aba` 后同命令退出 0，复测的 `previous` 指向原失败 ID。再变更辅助仓时当前测试恢复为 `NOT_RUN`，旧回执保留为 `STALE`。

## 对照验收条件

| 条件 | 实测结论与证据入口 |
| --- | --- |
| GSC-01 | PASS。空目录生成根清单和五域，首次 doctor 退出 1，补齐目标、环境和实例后退出 0。重入、中断和非空冲突见 [根目录](../../tests/test_project.py) 及 [恢复](../../tests/test_documents.py)。 |
| GSC-02 | PASS。新建 Python 和既有 Node 项目使用独立 Git 夹具。扫描、接入与预览比较源文件、权限、时间和 Git 索引。遍历、符号链接、同仓重复登记、隐藏的索引项和在途记录均有反例。 |
| GSC-03 | PASS。两个实例复用同一原生 `initdir.sh` 和角色注册表。核对 126 条原生清单及全部 139 个安装文件。`check_framework.py` 无错误和警告。标称同版的缓存对象 `8af8fd2cd0b8973316d75efffe1440aa65b8ac61` 只用于[升级差异反例](../../tests/test_ans.py)。未切换锁。 |
| GSC-04 | PASS。全新进程和干净克隆只从文件恢复任务、风险、下一步和历史证据。缺本机绑定时标明缺口，逐仓恢复并重新实测。OKF 参考工具校验 4 个文件，0 错误、0 警告。外部 Draft 2020-12 校验器检查 17 个定义和其中 15 类实例。 |
| GSC-05 | PASS。[验证链](../../tests/test_evidence.py) 与 [完整性反例](../../tests/test_integrity.py) 覆盖换版、混用、旧证据、零测试、运行中改写、私密输出、缺失和损坏。两种栈均另由 [独立测试进程](../../tests/test_interop.py) 绕过 AWP 直接运行原命令并比对退出码。 |
| GSC-06 | PASS。`status` 只读生成基线、交接、条件覆盖、运行及五类事实。手填完成状态不产生测试通过。真实外部签认能力未验证，合成发布与接受样本只检验结构和拒绝误报。 |
| GSC-07 | PASS。两入口审计见上表。另按 README 示例逐段运行，并复制单文件程序到隔离 PATH，通过 `env -i` 读回变更后的 `STALE` 和 `tested=NOT_RUN`。早期失败与改进见 [Sprint 复盘](SPRINT-AWP-1.md)。 |

## 未经验证的边界

- `tokenx doctor` 退出 127。本次无法独立确认请求的 GPT-6.3-Astra 路由。执行主体为主会话及本机工具进程。独立人员、其他模型、真实跨宿主调度与签名验证均未运行。
- 采用 Python 标准库、Git、POSIX 文件锁和单文件 zipapp。机器文件限严格 JSON。受信合成代码由显式 `verify` 启动，临时检出不提供操作系统安全沙箱。本机回执校验不能替代外部身份签认。
- `adopt` 和 `upgrade` 只做预览。既有在途记录、冲突正本和授权由原责任人处理。真实项目、JLCASE、GOAL-008、生产数据、部署和业务接受均未触及。无远端写入、正式标签、插件退役或 main 变更。
- 本机没有已配置的提交身份。各提交使用单次 Git 参数 `Codex (AWP local) <codex@localhost.invalid>`，没有修改 Git 配置或代用 Owner 身份。
