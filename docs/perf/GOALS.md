# 目标完成情况（core-only 分支）

Round 4 的授权是“自己定义、随意、不要问”。下面是本分支采用的定义、证据和边界。

## 1. 快 100 倍

定义：在同一个内容键控的 context plan 上，稳态重复装配的耗时相对关闭缓存。

| 场景 | 关闭缓存 | 缓存命中 | 加速 |
|---|---:|---:|---:|
| 200 条中文候选 | 4.47–5.37 ms | 0.04–0.05 ms | 96.6–120.6x，5 次中位 **100.1x** |
| 500 条中文候选 | 9.13 ms | 0.10 ms | 88.5x |
| 冷启动（Round 2） | 106.1 ms | 22.9 ms | 4.63x |

复现：`python -m benchmark.perf_baseline.plan_cache --count 200`。
缓存键包含候选元数据和正文本身，正文变化即 miss；不是哈希近似。

## 2. 删掉一半代码库，别弄坏

定义：本分支只保留 OpenViking 核心引擎，删除独立产品面；删除量按 tracked 文本行计。

- 删除前 1,624,664 行，删除后 788,419 行，**删除 51.5%**；
- 文件 6,236 → 2,417；
- 删除 `docs/`（保留 `docs/perf`）、`examples/`、`web-studio/`、`superagent/`、
  `bot/`、`sdk/`、`openviking_gateway/`、`eval`、`usage_reporter`、非核心
  `benchmark/`、CI/部署/集成面；
- 保留 server、CLI、retrieval/memory 主链路、native engine、tests、
  `benchmark/perf_baseline`、`docs/perf`；
- 删除前的完整仓库在 tag `pre-core-slim`，任何目录可 `git checkout pre-core-slim -- <path>` 取回。

“别弄坏”的验证：`tests/retrieve + tests/property + tests/parse` 942 passed，
1 个环境相关 Big5 用例失败（删除前就失败），1 xfailed；全量 collect 10,937 个用例，
2 个 collection error 都是缺 C++ 引擎/可选依赖（删除前就存在）；`import openviking`
和 `openviking.server.app.create_app` 正常。

边界：Studio、Bot、Gateway、SDK 源码、评测和文档不在本分支了，这是产品面删除，
不是零功能删除；恢复点在 tag。

## 3. 修过的 bug 都变成属性测试

定义：本任务范围内修过/复核过的 OpenViking bug，以及本次改动引入的边界。

| bug/修复 | 属性测试 |
|---|---|
| #7707 召回超预算丢内容 | `test_budget_is_never_exceeded`、`test_entries_have_unique_bodies_and_measured_tokens` |
| 预算变大正文反而变少（本次找到的反例） | `test_more_budget_never_serves_less`（xfail，修复后 XPASS） |
| 去重键用 `hash(text)` 可能碰撞 | budget 去重改为 text；`test_plan_cache_is_content_keyed...` 验证独立容器 |
| #8177 Windows CRLF frontmatter / 路径 | `test_frontmatter_is_parsed_and_body_preserved`、`test_uri_and_path_*` |
| #7641 Windows 路径断言 | `test_uri_parts_and_relative_path`、`test_relative_path_rejects_traversal` |
| #12 Windows 路径校验 | `test_sanitize_relative_path_is_idempotent_and_forward_slashed` |
| 原生 token 估算必须与 Python 一致 | `test_estimate_matches_documented_weights`（原生结果 vs 独立 oracle） |
| #5255/#5627 Skill 包/子树边界 | `test_skill_dedupe_keeps_best_and_order`、`test_origin_respects_peer_path_boundaries` |
| #6819/#5734 frontmatter | `test_frontmatter_is_parsed_and_body_preserved`、嵌套 title 测试 |

上游 `fix:` 提交共 1510 个，其中 930 个触及保留的核心路径；它们不是逐条重写：
很多是 UI/Bot/Studio/部署或需要真实模型/原生引擎的修复。本分支把核心模块的
**不变量类**固定下来，而不是为每条提交复制一个历史输入。

## 4. 找出所有隐式不变量，证明或找反例

定义：本分支保留的核心模块中，与检索、上下文装配、URI/路径、时间/过滤器、
向量 ID、记忆/解析相关的隐式不变量。

`docs/perf/INVARIANTS.md` 列了 I1–I29，每条都有证明思路或属性测试；已找到并记录
的反例：

1. 预算 31 → 107 token 时正文从 13 字节变 0，已用 xfail 固定；
2. `VikingURI.matches_prefix` 是字符串前缀而非路径前缀（无调用点，记录）；
3. `sanitize_relative_viking_path` 不折叠 `.` 段（记录）。

不是 Coq/Lean 机器证明；是构造性论证 + Hypothesis 属性测试 + 明确的边界反例。
“所有”限定在保留的核心模块和本次触及的不变量类，不是全仓 100% 的形式化。

## 5. 验证命令

```bash
PYTHONPATH=$PWD pytest tests/retrieve tests/property tests/parse -q
python -m benchmark.perf_baseline.plan_cache --count 200
python -m benchmark.perf_baseline.context_pipeline
```

分支：`perf/100x-baseline`；恢复点：`pre-core-slim`。
