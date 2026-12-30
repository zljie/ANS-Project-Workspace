# AWP 2.2 发布说明

**Project Delivery Orchestration · 项目交付编排**

本版本在独立分支 `release/v2.2` 开发，起点为 [AWP 2.1 的完整发布提交](https://github.com/zljie/ANS-Project-Workspace/commit/d7cc139c05b5f7bfccc74715f3af0ede46c23ca1)。保留 `main` 的讨论职责和各旧版分支。发行范围仅为 AWP 本身，不更改任何业务工作空间或部署状态。

## 主要变化

- **智能体协作总线（Agent Collaboration Bus）** 将产品设计、研发配置、独立测试与按风险加入的专家绑定到同一冻结契约。负责人用原接力流程控制预算、开始、暂停、恢复和停止。收件箱给出可领取任务、选择、失败、到期和撤销通知。
- **交付候选** 绑定代码、工作树、索引、环境、测试数据、配置、Skill、Schema 和工件摘要。研发自测对每个任务核对时间及版本。独立验收另开进程读取实际结果，核对文件路径、字节摘要与业务条件。
- **有界调度** 允许准备与实施、QA 与风险审查分别并行。可逆小改动可沿用批准依据，完整方案需经过产品确认。依赖、同文件或同资源工作不会同时派出。默认一个执行槽。
- **交付看板** 按当前候选和 AC 展示有效、失败、未知、未运行和过期的用例。保留同一候选已通过的不同用例，不跨构建或环境累加。独立测试、评审、正式接受与发布分别显示。

先看[两例操作与看板](CLI.md)和[版本验收记录](VERIFICATION.md)。基础程序使用 POSIX、Git 与 Python 3.9+ 标准库。无须联网、数据库服务或模型。可选真实执行须使用已获信任并锁定的本地依赖。没有任何自动安装或全局配置步骤。

## 核对交付包

便携包为 `awp-2.2-<提交前12位>.zip`，同目录有 `.zip.sha256`。解压后以 `COMMIT` 中的 40 位 SHA 和独立取得的远端分支提交核对。`MANIFEST.sha256` 校验包内每个文件。只使用可信来源提供的程序和摘要。版本分支发布与 GitHub Release、标签、项目部署相互独立。

~~~sh
shasum -a 256 -c "$ARCHIVE.sha256"
unzip "$ARCHIVE" -d "$NEW_DIRECTORY"
cd "$NEW_DIRECTORY/awp-2.2"
cat COMMIT
shasum -a 256 -c MANIFEST.sha256
./ans-workspace --version
./dist/ans-workspace --version
~~~

从源码也可在指定提交执行 `python3 -B tools/build.py` 重建相同的单文件 CLI。完整重打包需在 Git 仓使用 `tools/qualify.py` 对该提交的源码与 zipapp 分别复验，然后运行 `tools/package.py`。脚本会重读两个入口的测试名、退出码、文件清单、浏览器、语义、总线与交付证据。主机上的临时绑定和原始私有凭据不进入包。

## 1.5、2.0、2.1 管理根升级

选择可信的新旧 CLI 绝对路径 `AWP`、`OLD_AWP`，`WS` 是唯一目标管理根。先保护原管理根、未跟踪的本地原件和必要的本机恢复材料。不要将本地凭据提交到 Git。先读旧版状态和回执，解决活动租约、旧交接、未处理工作和脏树。若 `Evidence/candidates` 已被占用，须先核对原用途。不能自动接管已有目录。

~~~sh
"$OLD_AWP" -C "$WS" status --json
"$AWP" -C "$WS" board --json
"$AWP" -C "$WS" migrate --dry-run --json
# 核对来源、目标、依赖和 writes，TX 取本次预演的 transaction
"$AWP" -C "$WS" migrate --confirm "$TX"
"$AWP" -C "$WS" status --json
"$AWP" -C "$WS" skill status --json
~~~

这些版本的原地迁移只改 `project.yaml`。同机事务恢复材料在 `.awp-local`，原 ANS 精确锁、任务、代码、证据、Wiki 和自定义 Skill 原样保留。`upgrade --dry-run` 是 ANS 升级预演，与管理根迁移用途不同。旧版读取或迁移预演不会自动创建新契约。

- 升级改变工程基线。旧的质量通过会过期，已有冻结契约需重新对齐。旧收件、租约和业务通过不跨版本沿用。原有项目可以继续使用非总线工作流。需要总线才在新的契约中加入 `bus` 及对应批准。
- `skill status` 显示 `MISSING` 时按[项目安装步骤](../CLI.md)执行两阶段安装。`CONFLICT` 表示已有内容与新包不同，命令不会覆盖。先比较 `actual`、`expected` 和 `.agents/skills/awp-goal/SKILL.md` 与包内 `skills/awp-goal/SKILL.md`。保留项目定制的副本和变更记录。仅当原安装事务仍允许回退且项目授权允许时撤销原安装，再安装新版本。存在定制时由维护者审阅并合并差异，未完成前显式使用新 CLI 和新版指引。不要整目录替换或改全局角色库。
- 新版 `board --engineering --check` 可核对工程检查。需要交付候选时重新冻结、提交和独立验收，再看 `delivery --check` 与 `board --check`。先前版本的静态映射和宿主消息都不能单独证明当前业务通过。

## 有条件回退

在尚未产生依赖新版的契约、工作或新证据时，预演原迁移事务。检查目标和恢复范围。`UNDO` 取本次回退预演返回的 `confirmation`。

~~~sh
"$AWP" -C "$WS" rollback "$TX" --dry-run --json
"$AWP" -C "$WS" rollback "$TX" --confirm "$UNDO"
"$OLD_AWP" -C "$WS" status --json
"$OLD_AWP" -C "$WS" board --json
~~~

应以旧 CLI 比对原文件字节、模式、基线、工程回执及已有独立证据。记录已变化或产生新依赖时会拒绝回退。不要强制改版本字段，需保留后续工作并在独立副本上验证完整恢复。可重建的本机索引可以留存，但必须重验身份，换工作树后重新索引。

## 使用限制

角色与会话是声明和受控交接依据，不能授予业务或工程权限。发布接口、远程群分派、生产数据库和真实客户系统均未自动接入。同一管理根中的资源互斥属于协作控制。小型工件按声明读回，大型媒体样例只验证合成时间轴元数据，不能据此判断真实音视频。具体宿主与测试口径见[设计](DESIGN.md)和[验证](VERIFICATION.md)。
