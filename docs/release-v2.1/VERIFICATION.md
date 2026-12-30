# AWP 2.1 验收方法与基线

## 已发布基线

本地从 `8ac73c864f4bab9f4ec7b0c1529e6946b1a7bef1` 精确归档 2.0，构建的 zipapp SHA-256 为 `aa3b64d8077db50a4d8326cf61434b80ea9b1e9456167e37bec3ba764f55b9e3`。原版源码与 zipapp 分别跑原提交的 116 项历史回归，每入口记录 1,202 次 CLI 调用。无跳过、无意外退出。历史测试全名排序后以换行拼接，SHA-256 为 `55b5e317d742e523e12532b2679f5faab803898a90430a9f03f4e2325838a8c3`。

2.1 的[资格脚本](../../tools/qualify.py)额外核验完整测试 ID、四种规则判定、四个语义检查点、投影、契约、冻结及回执关联。运行时 `delivery` 从原件重算结果。[包装核验](../../tools/semantic_evidence.py)复核摘要、关联和结论汇总，不持有本地密钥，不独立验证外部审批者的身份。

## 复验命令

按[本地环境说明](../CLI.md#从提交复验)准备 `ANS`、`OKF`、`PW`、`CACHE`、`V`，再运行两次 `tools/qualify.py` 与 `tools/package.py`。用 [1.5 提交](https://github.com/zljie/ANS-Project-Workspace/commit/26543b0e5f84bf906feae4bf92312464b101c4cc)和 2.0 提交各自的 `tools/build.py` 从独立归档重建 `OLD15`、`OLD20`。升级试验会核验两个可执行文件的摘要，1.5 应为 `1d700ef109d078bbe15f09ca62ccb2d6813d17e41e5d2dee3b914cb0610a1eca`。

~~~sh
for ENTRY in source zip
do
  python3 -B tools/semantic_trial.py --entry "$ENTRY" --ans-source "$ANS" --baseline "$OLD20" --matrix
  python3 -B tools/migration20_trial.py --entry "$ENTRY" --ans-source "$ANS" --baseline "$OLD20"
  python3 -B tools/migration_trial.py --entry "$ENTRY" --ans-source "$ANS" \
    --baseline "$OLD15" --playwright-source "$PW" --browser-cache "$CACHE"
  python3 -B tools/demo.py --entry "$ENTRY" --ans-source "$ANS" \
    --playwright-source "$PW" --browser-cache "$CACHE"
done
~~~

索引器与宿主的额外复验按[工具命令](REFERENCES.md)进行。只在授权的独立合成项目使用。完整调用日志、私有绑定和测试原件保留在本机 `dist` 下。发行包仅包含工具、示例、文档和已筛选的摘要。

## 验收口径

- 用相同代码、测试与独立观察对照两套已核对规则。发布、错版、缺读回与未启用另作独立样本。预期阻止的负例必须保留原始观测和确切结论。
- 对每个测试项目人工指定实现、调用者和测试位置，按实际声明行及文件检查符号 ID。相同小样本的反复测量不等于在不同代码库上的准确率。
- 离线对照每次执行三次新查询。2.0 读取通用上下文、周报页并对三个已知名称显式运行 `git grep`。2.1 读取任务投影。报告紧凑 JSON UTF-8 字节、附加读取和检索数、任务包大小、首次索引与查询墙钟时间。脚本规定的搜索次数不代表真实 Agent 自主搜索，也不承诺减少模型 token 或加速。
- 实际独立进程、Git、浏览器、SCIP 与原生提示钩子分别计数。未做真实模型 A/B、外部 MCP、业务审批人身份验证、上线或跨项目部署。
