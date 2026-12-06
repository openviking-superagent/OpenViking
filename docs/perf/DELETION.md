# 删掉一半代码库：这次删了什么，剩下的一半为什么不能硬删

## 1. 先对齐“代码库”的范围

`git ls-files` 的文本行数约 131 万：

| 范围 | 行数 | 占比 |
|---|---:|---:|
| 测试 `tests/` | 282,464 | 21.5% |
| 文档 `docs/` | 326,971 | 24.9% |
| 示例 `examples/` | 201,798 | 15.4% |
| 前端 `web-studio/` | 156,326 | 11.9% |
| 运行时 Python `openviking/` | 约 245,000 | 18.7% |
| Rust/C++ SDK、benchmark、bot 等 | 约 99,000 | 7.6% |

如果“删一半”指全仓文本行，删掉 `docs/` + `examples/` + 一半测试就够了，但这
不是“让产品更快”，而且会破坏文档和回归保护，不能算“什么都别弄坏”。

如果指运行时 Python 代码，要从 245k 删到 122k，等于删掉下面任意两块：

| 子系统 | Python 行数 | 删掉会失去什么 |
|---|---:|---|
| `openviking/storage` | 56,200 | 向量库适配、AGFS、事务、ovpack、队列 |
| `openviking/session` | 40,476 | 会话、记忆抽取、压缩、工作记忆 |
| `openviking/server` | 28,879 | HTTP API、MCP、认证、静态资源 |
| `openviking/service` | 27,395 | resource/fs/compile/reindex/task 服务 |
| `openviking/parse` | 22,242 | PDF/Office/代码/网页/飞书解析 |

这些不是“死代码”，是产品能力。没有 owner 明确“哪些能力可以不要”，无法在
“不弄坏”的前提下删掉一半。

## 2. 这次实际删掉的（976 行）

用静态引用扫描 + 全仓 grep（含 docs、tests、配置、动态 import 字符串）确认
以下模块没有任何引用，且不是 `python -m` 入口：

| 文件 | 行数 | 判定依据 |
|---|---:|---|
| `openviking/session/memory/graph_view.py` | 688 | 全仓无 `MemoryGraph` / `graph_view` 引用，无文档入口 |
| `openviking/observability/log_trace_bridge.py` | 215 | 无 import、无 `log_and_add_event` 调用 |
| `openviking/parse/resource_detector/detect_info.py` | 47 | 只有定义，无 import |
| `openviking/storage/vectordb/utils/api_utils.py` | 15 | 无 import |
| `openviking/storage/vectordb/utils/file_utils.py` | 11 | 无 import |

验证：

- `pytest tests --collect-only`：12,297 个用例，5 个 collection error 与删除前完全一致
  （都是可选依赖缺失），没有新增 import 错误；
- `tests/retrieve` 118 passed；`tests/property` 28 passed/1 xfailed；
- `tests/parse` 777 passed/1 环境失败（Big5 编码用例，与删除无关）。

风险：`graph_view.py` 可能被外部脚本按路径直接 import。仓库内没有，但仓库外
无法证明。若有人用，恢复这一个文件即可，其他四个没有对外文档。

## 3. 为什么不再往下硬删

### 3.1 死代码扫描的结果就这么点

`vulture --min-confidence 90` 只报出十几个未使用变量/import，合计不到 20 行；
按模块名做全仓引用扫描，只有 13 个模块无引用，其中 8 个是动态加载或 `python -m`
入口：

- `task_store_mysql.py`：测试按名字 import，且 task backend 配置会动态选它；
- `rag_eval.py` / `play_recorder.py`：文档里的 `python -m` 入口；
- `http_project.py` / `volcengine_project.py` / `vikingdb_project.py`：VikingDB
  backend 工厂按名字加载；
- `server_fastapi.py`：独立服务脚本，README 有启动命令。

这些都不能按“没 import”删。

### 3.2 重复代码不多

全仓内容哈希去重只有 54 组重复文件，主要是各 host 插件共享的
`workspace-identity.mjs`、`retryable.mjs`、`setup-wizard.mjs` 等，合计几千行。
把它们抽成 workspace 包能减少重复，但会改动 4 个插件的打包方式，风险大于收益，
本次不做。

### 3.3 真正的“删一半”需要产品决策

可选的三条路，按风险从低到高：

1. **删示例插件的重复副本**（约 3–5k 行）：把 `examples/*/scripts/shared/` 收敛到
   一个共享包。收益小，改动打包链路。
2. **删旧 backend/adapter**：例如只保留 local + 一个远端 backend，删掉其余
   `vectordb_adapters/*` 和旧 project 封装。可删 10–20k 行，但会让“支持多种
   VectorDB”变成单一后端，是产品决策。
3. **删整个子系统**：`session` / `server` / `parse` 任选其一，才能接近 50%。
   这等于砍功能，必须 owner 拍板。

## 4. 建议的执行顺序

1. 先把 `tests/retrieve`、`tests/parse`、`tests/property` 作为门禁跑绿；
2. 选一个子系统，做 API 使用面统计（哪些路由/CLI/SDK 入口还在用）；
3. 在独立分支删，保留 `git revert` 点；
4. 每删一个模块跑一次 `pytest --collect-only` + 门禁测试；
5. 用 `benchmark/perf_baseline/microbench.py` 对比删除前后的性能，确认没有把
   热路径换成更慢的实现。

如果目标是“运行时快 100 倍”，删代码不是主要手段；`BASELINE.md` 第 4 节列了
真正的结构性瓶颈。删代码的主要收益是减少维护面和启动 import 成本，不是检索延迟。
