# AWP 2.1 发布说明

**Project Ontology + Code Intelligence + Semantic Hooks**

该版本沿用 `awp-goal`、OKF、对齐与冻结、接力事件、ANS 的 `post_dev_verify`、独立验收、交付与看板。项目可以选择加入 `intent.semantics`，无须新增数据库、服务、模型或包管理器。分支 `release/v2.1` 来自 [2.0 完整提交](https://github.com/zljie/ANS-Project-Workspace/commit/8ac73c864f4bab9f4ec7b0c1529e6946b1a7bef1)。主分支继续用于讨论。

## 何时使用

- 需要区分同一个词在不同项目中的交付条件时，将项目规则和概念来源一起送审。以[经营周报](CLI.md)为例，下载草稿与取得已发布报告可以有不同验收结论。
- 需要解释一次候选变更会影响什么时，用 `semantic impact` 指出原索引失效和反向依赖，用 `semantic trace` 回查实现、测试和独立观察。
- 需要交接给下一个开发者时，读取 `skill context --task … --mode …` 或 `loop packet`。在已有租约和审阅边界内做事，语义条件只能增加限制。
- 只需要原工作流时，不添加语义配置，继续使用[普通画布示例](../CLI.md)。本版本不把代码静态分析或模型判断当作人工签收、运行通过或上线记录。

## 安装与验证

发行包 `awp-2.1-提交前12位.zip` 旁有同名 `.sha256`。在其目录用 `shasum -a 256 -c 文件名.zip.sha256` 核对归档。解压至空目录，在 `awp-2.1` 运行以下只读检查。

~~~sh
cat COMMIT
shasum -a 256 -c MANIFEST.sha256
./ans-workspace --version
./dist/ans-workspace --version
./dist/ans-workspace semantic --help
~~~

包内[验收报告](VERIFICATION.md)和[工程摘要](EVIDENCE.json)记录已复核的工程提交。发行包旁的 `.verification.md`、`.verification.json` 和 `.SHA256SUMS` 记录含文档的最终提交及完整发行文件。先核对外部摘要中的提交与包内 `COMMIT`，再查对应入口的 `qualification` 和 `offline`。外部核验材料随本地包交付。

源码和可执行单文件要求 POSIX、Git、Python 3.9 或更新版本。运行 ANS、浏览器或外部索引器要先准备并核实相应资源。[工具边界](REFERENCES.md)列出核对过的版本和实际命令。本地代码与测试要可信，临时目录不等于完整安全隔离。本轮不修改全局配置、业务仓或用户家目录的 Skill。

## 从 1.5 或 2.0 升级

先保留原可执行文件及项目备份。请对已登记的管理根执行升级，附属业务仓保持原样。`upgrade --dry-run` 用于预演 ANS 差异。管理根用 `migrate`。先用原版本处理未完成工作，特别是 1.5 的占用、2.0 的活跃租约和独立检查。在 2.1 中可先只读检查现有 1.5 与 2.0 的状态、看板。对 2.0 还可以读 `align status`、`loop status`、`loop receipt EVENT-ID` 和 `delivery --check`。

~~~sh
AWP="$PWD/dist/ans-workspace"
"$AWP" -C "$WS" status --json
"$AWP" -C "$WS" migrate --dry-run --json
# 确认 from / to、仓库、锁、gaps 与 writes，TX 取本次的 transaction
"$AWP" -C "$WS" migrate --confirm "$TX"
"$AWP" -C "$WS" status --json
~~~

1.5 和 2.0 升级只改 `project.yaml`，恢复标记及校验材料留在 `.awp-local`。保留 ANS 锁与既有记录。版本变化会改变基线，旧工程结果失效，已有冻结需要复核。不要复用上一轮租约、事件或结果。重新对齐、冻结、执行、独立核对，再看 `delivery --check`。本地旧 Skill 同名冲突会被保留，先比较文件和原安装事务，不自动覆盖自定义内容。

## 回退

在尚无依赖新版本的工作时，用原升级事务预演，确认变更列表和恢复摘要。

~~~sh
"$AWP" -C "$WS" rollback "$TX" --dry-run --json
# UNDO 取上一步的 confirmation
"$AWP" -C "$WS" rollback "$TX" --confirm "$UNDO"
"$OLD_AWP" -C "$WS" board --check
~~~

回退核对文件摘要和模式，不删除用户后续工作。依赖文档或证据变化时拒绝覆盖。必要时从完整备份另建副本复核。可重建的本地索引可以留在原管理根，重新升级时只识别具有本地证明的投影。跨工作树需要重新建立索引及确认。

[语义操作](CLI.md) · [设计与限制](DESIGN.md) · [验收记录](VERIFICATION.md) · [过程记录](SPRINT.md)
