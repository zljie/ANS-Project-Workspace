# AWP 1.0 操作指南

[返回入口](../README.md) · [文件与恢复契约](Records.md)

## 一次可重复的隔离验证

从 README 的空项目示例继续，沿用 `AWP`、`LAB` 和 `WS`。以下文件和授权引用只为本地合成测试创建。代码、测试和框架均会执行，须使用可信内容。临时检出与过滤环境变量不能替代操作系统沙箱。

### 1. 在管理仓库外建一个合成代码仓库

~~~sh
CODE="$LAB/code"
git init -q --template= --initial-branch=fixture "$CODE"
printf '%s\n' '[project]' 'name = "adder"' 'version = "0.0.1"' > "$CODE/pyproject.toml"
printf '%s\n' 'def add(a, b):' '    return a + b' > "$CODE/calc.py"
cat > "$CODE/test_calc.py" <<'PY'
import unittest
from calc import add

class Addition(unittest.TestCase):
    def test_negative(self):
        self.assertEqual(add(4, -2), 2)
PY
git -C "$CODE" add pyproject.toml calc.py test_calc.py
git -C "$CODE" -c core.hooksPath=/dev/null -c user.name="AWP fixture" \
  -c user.email=fixture@example.invalid commit -qm "isolated adder"

"$AWP" adopt "$CODE" --dry-run
"$AWP" -C "$WS" attach "$CODE" --external --id code
"$AWP" -C "$WS" cite code calc.py --title "加法定义"
~~~

`adopt` 不改写文件或 Git 索引，不将扫描发现的任务或旧证据自动导入。先检查 `mappings`、`conflicts`、`in_flight`、`review`、`missing` 和仓库脏状态。在已有项目上，应先确认授权、备份与唯一权威来源。有在途工作时保留原路径和原记录，完成复核再继续。多套冲突正本不能直接绑定。

默认推荐独立管理仓库。若已有代码仓库位于管理根下，使用 `attach ./code --id code`。不要对已有非空业务目录运行 `init`。内部路径相对 `-C` 解析，拒绝绝对路径、穿越及符号链接。外部仓库必须使用 `--external` 和操作者给出的绝对路径。该绑定以本地文件保存。

### 2. 从锁定 Git 对象建立 ANS 实例

把环境变量 `AWP_TEST_ANS` 设为包含下列对象的、获准使用的本地 AI-Native-Scrum Git 根目录。脚本仅读取明确的 Git 对象，无需切换分支、清理或更新源仓库。这里的测试角色来自本次 ANS 注册表，可按实际项目选择。

~~~sh
ANS_REV=b275e31047344843c6d75ce40ab542b775cd4eaa
git -C "$AWP_TEST_ANS" cat-file -t "$ANS_REV"
"$AWP" -C "$WS" instantiate --ans-source "$AWP_TEST_ANS" \
  --ans-commit "$ANS_REV" --ans-version 1.3 \
  --role test_agent --standard knowledge/provenance.md
"$AWP" -C "$WS" upgrade --dry-run \
  --ans-source "$AWP_TEST_ANS" --ans-commit "$ANS_REV"
~~~

这里复验的来源为 `github.com/zljie/AI-Native-Scrum` 的本地对象。版本字符串只是附加断言。缓存旧基线 `8af8fd2cd0b8973316d75efffe1440aa65b8ac61` 也写着 1.3，只用于同版本差异反例。若缺少精确对象，保留未绑定状态，不切换到公共 main。另选可信提交时需重新审查兼容性。

实际初始化需要 Bash、Git、python3 和框架所需的本地工具。`initdir.sh` 和 `00_AI_WARMUP.md` 取自选定提交，在临时目录运行原生初始化和 `check_framework.py --json`。项目没有 ANS 源码副本入库，实际安装保存在本机忽略区。`--role`、`--standard` 和 `--require` 可重复。新增代码仓库后，先 `attach` 再 `instantiate --extend`。显式追加角色可使用 `instantiate --extend --role developer_agent`。原角色契约、项目定制和版本锁保持不变。

### 3. 编辑唯一正本

以下片段在刚才创建的空项目内填写合成目标、条件、任务和环境。它没有真实业务效力。正常项目应依据获准的目标与授权记录，由相应责任人维护文件。运行前确保没有同 ID 的活动记录。示例只需执行一次。

~~~sh
python3 - "$WS" <<'PY'
import json, pathlib, sys
root = pathlib.Path(sys.argv[1])

def read(p):
    return json.loads(p.read_text(encoding="utf-8"))

def text(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"

manifest = root / "project.yaml"
data = read(manifest)
assert data["project"]["id"] == "orbit" and data["environments"] == []
env = read(root / "Project-ANS/templates/environment.json")
env["authorization"] = "fixture:isolated-only"
data["environments"].append(env)
for module, kind, folder, fields in [
    ("Control", "goal", "goals", dict(title="负数加法", value="正确处理带符号数",
        status="confirmed", authorization="fixture:synthetic-scope",
        criteria=[dict(id="GSC-1", expected="4 + (-2) 得到 2")])),
    ("Scrum", "story", "stories", dict(title="加一个负数", scope="整数加法",
        criteria=[dict(id="AC-1", gsc="GSC-1", expected="结果等于 2")])),
    ("Scrum", "task", "tasks", dict(title="回归加法", role="test_agent", repo="code",
        env="lab", inputs=["calc.py"], tests=["test_calc.py"], next_step="核对负数用例")),
]:
    base = root / ("Project-" + module)
    item = read(base / "templates" / (kind + ".json"))
    item.update(fields, author="fixture-author")
    with (base / folder / (item["id"] + ".json")).open("x", encoding="utf-8") as fh:
        fh.write(text(item))
manifest.write_text(text(data), encoding="utf-8")
PY
"$AWP" -C "$WS" doctor
"$AWP" -C "$WS" verify TASK-1 --runner unittest
"$AWP" -C "$WS" status
"$AWP" -C "$WS" status --json
~~~

预期 `doctor` 和 `verify` 都退出 0。`TASK-1` 的输入文件存在、内容与提交一致，`GSC-1` 在该合成候选上测试通过。`deployed` 和 `business_acceptance` 仍为 `NOT_RUN`。`status` 从文件重新读取。手工改任务状态、编辑 Wiki 或缺少真实回执，都不能单独产生通过结论。

`verify` 只接受可信、干净、有提交、无凭据的 `fixture`。它为指定代码仓库创建临时检出，使用锁定的 ANS `project_context.py build/check` 和 `evidence.py run --phase verify`。原生 RED/GREEN、任务调度和独立评审仍由 ANS 及宿主负责。当前支持的测试命令为 `python3 -B -m unittest -v <测试文件...>` 和 `node --test --test-reporter=tap <测试文件...>`。选择 `--runner node` 时使用 Node 22 和对应的 .js、.mjs 或 .cjs 测试。不会执行清单中的任意 shell 文本。测试本身可运行代码，只能针对受控夹具。

### 4. 查看漂移和恢复

~~~sh
printf '\n# fixture drift\n' >> "$CODE/calc.py"
"$AWP" -C "$WS" status
"$AWP" -C "$WS" upgrade --dry-run
~~~

变更留在刚才的临时仓库。旧验证仍有历史结果，`currency` 变成 `STALE`，当前测试不再通过。无目标提交的升级预览只列出当前完整性与应保留项，兼容性保持 `UNVERIFIED`。对指定目标的预览使用隔离镜像运行 ANS 原生 `--upgrade`，报告 `NEW/UPDATE/MERGE/REVIEW/LOCAL/OBSOLETE/CURRENT`，不写入原项目。是否采用目标版本、修复冲突和实际回滚由项目另行安排。

## 从提交复验

普通用例直接运行 `python3 -B -m unittest discover -s tests -v`。全量回归需在授权的 release worktree，使用可信的本地 ANS 仓库和 **OKF 独立参考仓库**。后者的 checkout 须为 `dfef2d1572aba0f9a1b7d305f6cf02836b62cce1`，并含原始 `skills/okf-generate/scripts/validate.py`。验证环境需 Python 3.11+、PyYAML 与 jsonschema，CLI 本身无此依赖。以下两个环境变量均指本地路径，不要求联网拉取框架或修改源仓库。

~~~sh
python3.13 -m venv "$LAB/check"
"$LAB/check/bin/python" -m pip install PyYAML==6.0.5 jsonschema==4.26.0
"$LAB/check/bin/python" -B tools/qualify.py --entry source \
  --ans-source "$AWP_TEST_ANS" --okf-source "$AWP_TEST_OKF"
"$LAB/check/bin/python" -B tools/qualify.py --entry zip \
  --ans-source "$AWP_TEST_ANS" --okf-source "$AWP_TEST_OKF"
~~~

`qualify.py` 从当前 HEAD 的 Git 归档在临时目录重建并运行，不采用未提交源码。CLI 的 shebang 选择 PATH 中的 python3。复验路径为 `dist/evidence/<完整提交>/<入口-运行ID>/`。`result.json` 保存提交、树、构建摘要、命令、退出码、计数及校验清单，`suite.log` 保存测试结果，`cli.jsonl` 逐次记录参数和退出码，`receipts/` 保留脱敏的合成记录，不复制密钥。任一跳过、漏跑或非预期退出都会令整套检查无法通过。测试路径用 `<fixture>`、`<cli>` 和 `<ans>` 代替。

真实项目接入、agent 调度、生产读写、正式发布与 Owner 签收均不在该回归范围内。
