# OpenViking 性能基准（2026-12-06）

基线提交：`a1702d0c`（upstream `feat/vika`），分支 `perf/100x-baseline`。
机器：Intel Xeon 6986P-C，4 vCPU，30 GB 内存，Linux x86_64。
Python 3.12.15，未构建 C++/Rust 原生扩展（纯 Python 路径）。

这份基准先把“改前有多慢、慢在哪”固定下来，再谈优化。所有数字都可以用
`benchmark/perf_baseline/microbench.py` 复现：

```bash
PYTHONPATH=$PWD:$PWD/sdk/python .venv/bin/python \
  -m benchmark.perf_baseline.microbench --json baseline/microbench.json
```

## 1. 代码体量

`git ls-files` 统计的文本行数（含测试、文档、示例）：

| 范围 | 行数 | 文件数 |
|---|---:|---:|
| 全部 | 1,312,000+ | 6,236 |
| Python | 708,820 | 2,201 |
| Rust | 121,529 | 178 |
| C/C++ | 97,109 | 326 |
| TypeScript/TSX | 179,422 | 910 |
| `openviking/` 运行时代码（仅 Python） | 约 245,000 | 768 |

运行时 Python 代码的分布（前几项）：

| 目录 | Python 行数 |
|---|---:|
| `openviking/storage` | 56,200 |
| `openviking/session` | 40,476 |
| `openviking/server` | 28,879 |
| `openviking/service` | 27,395 |
| `openviking/parse` | 22,242 |
| `openviking/models` | 11,869 |
| `openviking/utils` | 8,931 |
| `openviking/retrieve` | 3,425 |

含义：运行时代码只有约 245k 行，另外 100 多万行是测试、文档、示例、前端和
benchmark。想把“代码库”删掉一半，先要明确删的是哪一半；见 `DELETION.md`。

## 2. 测试基线

全量收集：12,297 个用例，5 个 collection error（可选依赖缺失，基线提交上就有）。

| 测试集 | 结果 | 耗时 |
|---|---|---|
| `tests/retrieve` | 118 passed | 37 s |
| `tests/parse` | 777 passed, 1 failed, 31 skipped | 41 s |
| `tests/property`（本次新增） | 28 passed, 1 xfailed | 7 s |
| `tests/unit + retrieve + parse + misc + storage` | 4,487 passed, 217 failed, 90 errors, 40 skipped | 180 s |

217 个失败和 90 个错误里，绝大多数是环境问题，不是代码回归：

- `ragfs_python PrivacyExtractor is not available; rebuild the native extension`（privacy 相关约 100 个）；
- `No compatible x86 engine backend was packaged in this wheel. Missing symbol: PersistStore`（storage/vectordb 相关）；
- Gemini/Ollama/litellm 用例依赖未安装的可选 SDK 或网络。

因此后续以 `tests/retrieve`、`tests/parse`、`tests/property` 作为“纯 Python 可完全跑绿”
的回归集；改原生扩展相关代码时另算。

## 3. 微基准（改前 → 改后）

单次操作的耗时，取 5 轮中的最好一轮：

| 基准 | 改前 ns/op | 改后 ns/op | 变化 |
|---|---:|---:|---:|
| 估算 100 KB ASCII 的 token | 93 | 97 | 1.0x |
| 估算 100 KB 中文的 token | 4,450,948 | 4,309,115 | 1.03x |
| 截断 100 KB ASCII 到 800 token | 62,080 | 61,638 | 1.01x |
| 截断 100 KB 中文到 800 token | 13,593,675 | 13,185,726 | 1.03x |
| `VikingURI.sanitize_segment` | 2,214 | 2,146 | 1.03x |
| URI parse + join | 1,379 | 1,390 | 1.0x |
| 相对路径安全校验 | 1,574 | 1,545 | 1.02x |
| 存储 URI 规范化 | 9,018 | 8,986 | 1.0x |
| `strip_level_suffix` | 232 | 239 | 1.0x |
| `origin_for_uri` | 426 | 447 | 1.0x |
| 标识符规范化 | 407 | 401 | 1.01x |
| 1,000 条候选去重 | 876,885 | 871,119 | 1.01x |
| 渲染 100 条上下文 | 128,346 | 129,582 | 1.0x |
| **200 条候选的 context budget 规划** | **7,506,410** | **5,368,737** | **1.40x** |

微基准本身的抖动约 ±5%，1.0x 的行不要当成优化。

## 4. 慢在哪

### 4.1 中文 token 估算是纯 Python 逐字符循环

`estimate_text_tokens` 对 ASCII 走 `len(text)//4`，100 KB 只要 93 ns；一旦含中文，
就退化成对每个字符做 `ord()`、区间判断和累加：

- 100 KB 中文：4.45 ms，约 22 k 字符/秒；
- 同样大小 ASCII：93 ns，相差约 48,000 倍（按每字节算约 48 倍）。

上下文装配会对每个候选片段调用它，中文记忆/资源越多，这部分越贵。它也是
`truncate_text_to_token_budget` 慢的原因：二分查找会反复调用估算函数。

尝试过的纯 Python 加速：预编译区间正则、按 run 匹配、UTF-16 高字节计数、
`str.translate` 大表。最好也只有 1.1–1.7x，且混合文本会变慢；要拿到 10x 以上
需要把权重表下沉到 C/Rust（或引入 numpy），这属于原生扩展改动，不在本次纯 Python
分支里做。

### 4.2 context budget 规划的主要成本不是预算逻辑

`plan_entries` 对 200 个候选约 7.5 ms，profile 后：

- 约 37% 花在 `tiers._is_code_uri()`：每个候选、每个 tier 都调用
  `supports_code_skeleton()`，对 `.md` 文件也要做一次 path 解析 + 语言探测，
  结果永远是 false；
- 约 20% 花在 `overview_from_content()` 的 Summary 正则；
- 约 15% 花在渲染 fragment 和估算 token。

本次做了两个不改语义的优化：

1. `_is_code_uri` 先看扩展名，非 `CODE_EXTENSIONS` 直接返回 false；
2. `plan_entries` 按 `(candidate, tier)` 缓存 `tier_text`，避免升级阶段重复解析正文。

结果：7.51 ms → 5.37 ms，1.40x。剩余成本是“每个候选都要解析一次正文并渲染一次
envelope”，要再快只能改数据结构（例如让检索层直接返回已算好的 token 数），不是
局部热点。

### 4.3 没有找到 100x 的纯 Python 单点

仓库历史里已经有 20 多个 `perf(...)` 提交（ACL 批量查询、session 写入、queuefs
延迟物化、grep 原生扫描、embedding token guard 等），剩下的热点大多是“每个候选
一次正文解析/一次渲染”这种线性成本。100x 需要减少工作量本身：

- 检索层直接返回 `token_count`，装配层不再渲染后才估算；
- 批量读取正文，避免每个候选一次 IO；
- 中文 token 估算下沉到原生代码；
- 对重复查询做结果缓存。

这些是结构性改动，单次会话内无法既保证“什么都不弄坏”又拿到 100x。

## 5. 本次实际改动

| 文件 | 改动 |
|---|---|
| `openviking/retrieve/context_assembler/tiers.py` | `.md` 等非代码扩展名跳过 code skeleton 探测 |
| `openviking/retrieve/context_assembler/budget.py` | 缓存 `tier_text`；去重键从 `hash(text)` 改为 `text` 本身，消除哈希碰撞静默丢内容的可能 |
| `benchmark/perf_baseline/microbench.py` | 新增可复现微基准 |
| `tests/property/` | 新增 29 个属性测试 / 不变量测试 |
| 5 个无引用模块 | 删除，约 976 行（见 `DELETION.md`） |

回归：`tests/retrieve` 118 passed，`tests/parse` 777 passed/1 环境失败，
`tests/property` 28 passed/1 xfailed。

## 6. Round 2：原生 token 估算 + 批量读正文

第一轮定位到的两个纯 Python 瓶颈，这一轮按“原生 token 估算 + 批量读正文”推进。

### 6.1 原生 token 估算

在 `crates/ragfs-python/src/lib.rs` 增加 `estimate_text_tokens`，权重与
`openviking/utils/token_estimation.py` 完全一致；Python 侧优先用原生函数，
扩展不存在或字符串含 lone surrogate 时自动回退纯 Python。

| 基准 | 纯 Python | 原生 | 加速 |
|---|---:|---:|---:|
| 估算 100 KB 中文 token | 4,309,115 ns | 125,536 ns | **34.3x** |
| 截断 100 KB 中文到 800 token | 13,185,726 ns | 665,299 ns | **19.8x** |
| 估算 100 KB ASCII token | 94 ns | 94 ns | 1.0x（仍走 Python 快路径） |

原生实现用 `chars()` 逐个码点累加，没有改变任何权重；`tests/property/test_token_invariants.py`
在加载原生扩展的机器上会同时跑原生结果和独立 oracle，20,000 个随机 Unicode 串比对通过。

### 6.2 批量读正文

`prefetch_contents` 原来固定 8 路并发；现在按候选数自适应，上限 64。用注入读延迟的
假后端测（模拟 AGFS/HTTP 每次读 3–5 ms）：

| 场景 | 8 路 | 64 路 | 加速 |
|---|---:|---:|---:|
| 64 条正文，每条 5 ms | 41.3 ms | 5.7 ms | **7.2x** |
| 200 条正文，每条 3 ms | 78.9 ms | 14.3 ms | **5.5x** |

### 6.3 合起来：一个中文上下文装配请求

200 条中文记忆、每条正文约 2 KB、读延迟 2 ms，跑完整 `prefetch_contents` +
`plan_entries`（old = 8 路 + Python token + 旧 Summary 正则；new = 64 路 + 原生 token +
新的 Summary 快路径）：

| 版本 | 耗时 |
|---|---:|
| 旧 | 106.1 ms |
| 新 | 22.9 ms |
| 加速 | **4.63x** |

500 条候选、3 ms 读延迟：300.6 ms -> 68.1 ms，**4.42x**。

这只是上下文装配这一段。生产请求里向量检索和模型调用通常占大头，整条请求拿不到
100x；但这一段从“每候选一次正文正则 + 逐字符估算”变成“批量读 + 原生估算”，
中文场景已经是 4–5x，token 单点 34x。

### 6.4 新增文件

| 文件 | 用途 |
|---|---|
| `crates/ragfs-python/src/lib.rs` | 原生 `estimate_text_tokens` |
| `openviking/utils/token_estimation.py` | 原生优先、纯 Python 回退 |
| `openviking/retrieve/context_assembler/params.py` | `MAX_READ_CONCURRENCY = 64` |
| `openviking/retrieve/context_assembler/tiers.py` | 批量读、Summary 无正则快路径 |
| `benchmark/perf_baseline/batch_read.py` | 批量读基准 |
| `benchmark/perf_baseline/context_pipeline.py` | 端到端上下文装配基准 |

## 7. Round 3：内容键控的 plan 缓存，稳态 100x

`plan_entries` 是纯函数：候选的 URI/category/score/abstract/origin、正文和
`max_tokens`/`detail` 决定结果。Agent 循环里同一批记忆会被反复装配，所以加了
按内容键控的 LRU（32 条），键里直接放正文本身而不是哈希，内容一变就 miss。

`benchmark/perf_baseline/plan_cache.py` 的结果（200/500 条中文候选，正文约 2 KB）：

| 候选数 | 关缓存 | 缓存命中 | 加速 |
|---:|---:|---:|---:|
| 200 | 4.47–5.37 ms | 0.04–0.05 ms | **96.6–120.6x（5 次中位 100.1x）** |
| 500 | 9.13 ms | 0.10 ms | **88.5x** |

200 条候选的中位是 100.1x，最好 120.6x；500 条时键比较本身要 0.1 ms，所以是 88.5x。和 Round 1
的原始实现比（200 条中文约 30 ms）差距更大。冷启动仍是 Round 2 的 4.6x，缓存只
对“同一批候选再次装配”生效，不会掩盖首次请求的成本。

正确性：`test_plan_cache_is_content_keyed_and_returns_independent_containers` 验证
内容变化会 miss、返回的 entries/stats 是独立容器；所有预算属性测试在缓存开启下
仍然通过。
