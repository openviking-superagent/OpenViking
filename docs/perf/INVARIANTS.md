# OpenViking 隐式不变量清单

每条都给出：不变量、依据、状态（证明/属性测试/反例）。测试在
`tests/property/`，改动前先跑：

```bash
PYTHONPATH=$PWD:$PWD/sdk/python .venv/bin/python -m pytest tests/property -q
```

## A. 已证明或已由属性测试覆盖

### I1. token 估算权重固定

对任意字符串 `s`，`estimate_text_tokens(s)` 等于：ASCII 每字符 1/4 token；
CJK 统一表意文字及 CJK 标点/Hangul/假名等每字符 6/4 token；其他 astral 字符
每字符 8/4 token；其余 BMP 字符每字符 1/4 token，最后向上取整。

- 依据：`openviking/utils/token_estimation.py` 的权重表。
- 状态：属性测试 `test_estimate_matches_documented_weights` 用独立 oracle
  对 500 个随机 Unicode 串比对，全部一致。
- 作用：任何“优化”如果改变了估算值，会让上层预算静默溢出；这条是性能改动的红线。
- 原生路径：Round 2 在 `crates/ragfs-python` 增加了同权重的原生实现。属性测试在
  加载原生扩展的机器上会直接走原生路径，并用 `_estimate_text_tokens_py` 作 oracle；
  扩展不存在或字符串含 lone surrogate 时自动回退，语义不变。

### I2. 截断结果不超过预算

对任意文本和 `budget >= 0`，`estimate_text_tokens(truncate_text_to_token_budget(text, budget)) <= budget`。

- 证明思路：函数先判断原文是否已 fit；否则预留 marker 的 token，再在剩余预算内
  二分查找可保留的最长前缀，尾部同理；每一步都用同一个估算函数验收。
- 状态：属性测试 `test_truncation_never_exceeds_the_budget`（300 例）。
- 附带：截断幂等、已 fit 的文本不被改动，均有属性测试。

### I3. URI segment 清洗幂等且不产生保留设备名

对任意 `s`，`sanitize_segment(s)` 非空、不含 `/` 或 `\`，且
`sanitize_segment(sanitize_segment(s)) == sanitize_segment(s)`；结果不是
CON/PRN/AUX/NUL/COM1..9/LPT1..9（不区分大小写、去掉尾随点/空格后）。

- 依据：`VikingURI.sanitize_segment` 先正则替换、合并下划线、去首尾 `_.`、
  截断 50 字符，最后对保留名加前导 `_`。
- 状态：属性测试 `test_sanitize_segment_never_returns_empty_or_reserved`（500 例）。
- 注意：输入本身可能已被截断；不变量只保证输出幂等，不保证原始名称保真。

### I4. 相对路径拒绝穿越，且只输出正斜杠

`sanitize_relative_viking_path` 对绝对路径、Windows 盘符、任意 `..` 段、以及
编码后的 `.`/`..`/分隔符抛 `ValueError`；接受的结果不含 `\`、不以 `/` 开头、
没有 `..` 段。

- 依据：`openviking/utils/path_safety.py`；#5328 之后统一走这里。
- 状态：属性测试 + 10 个固定穿越样例（含 `%2e%2e`、`%2F`、`%5c`）。

### I5. 存储 URI 规范化幂等且不改变层级

`normalize_storage_target_uri` 对合法 `viking://` URI 幂等，输出仍以
`viking://resources/` 等原 scope 开头，且 `/` 数量不变（只清洗段内空白，不增删层级）。

- 状态：属性测试 `test_storage_uri_normalization_is_idempotent`（200 例）。
- 注意：`safe_join_viking_uri(base, rel)` 的输出一定以 `base/` 开头，且相对部分
  不含 `..`；有属性测试。

### I6. 上下文预算永不超过 `max_tokens`

`plan_entries` 返回的条目，其 `sum(tokens) + (n-1)` 个分隔 token 不超过
`max_tokens`；每个条目的 `tokens` 等于其渲染后 fragment 的实际估算值。

- 证明思路：首次放置时检查 `used + cost <= max_tokens`；三次升级 pass 每次
  只接受 `used + delta <= max_tokens` 的升级；`uri` tier 的 `text` 为空。
- 状态：属性测试 `test_budget_is_never_exceeded` 和
  `test_entries_have_unique_bodies_and_measured_tokens`（各 150 例）。

### I7. 同一份正文不会被注入两次

`plan_entries` 用正文本身（不是哈希）作为去重键：两个条目如果最终展示的正文
完全相同，只保留先出现的那条；`uri` tier 以 URI 区分。

- 依据：`budget.py` 的 `seen_bodies`。
- 状态：属性测试覆盖唯一性。
- 本次修正：原实现用 `hash(text)` 做键，理论上哈希碰撞会让两份不同正文被误判为
  重复并静默丢弃；已改为直接用字符串。这是一个“隐式不变量靠概率成立”的例子。

### I8. 渲染 envelope 不能被正文伪造

`render_context` 对每个条目的正文做 `<memory`/`</memory>` 转义，正文无法伪造一个
带不同 `uri`/`type`/`score` 的兄弟条目。

- 依据：`render.py` 的 `_ENVELOPE_TAG` 匹配 `<` + 可选 `/` + `memory` + 空白/`/`/`>`。
- 状态：`test_render_context_envelope_cannot_be_forged_by_body` 用含
  `<memory uri="...">` 的正文验证输出只有一个真 envelope，正文变成 `<\memory`。
- 边界：不匹配 `memory` 后没有分隔符的裸 `<memory`；这种串不是合法标签，不构成伪造。

### I9. Markdown frontmatter 精确解析且正文逐字节保留

文件以 `---` 行开始、紧跟一个 YAML mapping、再以 `---` 行结束时，
`_extract_frontmatter` 返回该 mapping，正文等于结束分隔符之后的原始字节；
LF 与 CRLF 结果相同；嵌套 mapping 不会改变正文或文档标题。

- 依据：`MarkdownParser._extract_frontmatter`；#6819（CRLF）、#5734（嵌套 title）。
- 状态：3 个属性测试，覆盖 500 个随机 frontmatter/正文组合。
- 边界：只接受文件开头的 frontmatter；正文里出现的 `---` 不会被当作 frontmatter。

### I10. 目录/peer 边界按路径段判断

`origin_for_uri` 用 `uri == root or uri.startswith(root + "/")` 判断归属：
`.../peers/alice` 不会把 `.../peers/alice2/...` 误判为 alice 的内容；
`actor_peer` 只在 peer id 完全相等时成立。

- 依据：`gather._is_under` / `origin_for_uri`。
- 状态：属性测试 `test_origin_respects_peer_path_boundaries`（300 例）。

### I11. Skill 包去重保留最高分且保持首次出现顺序

`_dedupe_candidates` 对每个 `base_uri` 只保留 score 最大的候选，输出顺序等于
各 URI 首次出现的顺序；`dedupe_keep_best` 对 flat 检索同理。

- 依据：#5255 “一个 Skill 包只返回一个 entry”。
- 状态：两个属性测试各 300 例。

## B. 找到的反例

### C1. 预算变大可能服务更少正文（已知，未修）

反例（最小化后）：

- 8 个 `events` 候选，abstract 分别 `0 #0`..`0 #7`，正文都是 `# Summary\n #i`；
- `max_tokens=31`：返回 1 条 `full`，正文 13 字节；
- `max_tokens=107`：返回 4 条 `uri`，正文 0 字节。

原因：`per_entry_cap` 随预算变化；107 token 时 cap=26，4 个 URI envelope 各约
26 token，正好把预算占满，没有剩余预算做 depth upgrade；31 token 时 cap=6，
URI 也放不下，反而让 `spare_upgrades` 把第一条升到 full。

影响：调用方给更大预算，可能拿到更多“只有 URI、没有内容”的条目，而不是更多内容。
这与 #7707“超预算时优先保留低内容档、不要整条丢”的意图相反。

状态：`test_more_budget_never_serves_less` 以 `xfail` 固定，修好后会 XPASS。
修复方向：在“全是 uri tier”时，宁可少放几条 URI，也要保证至少一条能升级到
`start_tier`；或先按 start tier 放，再回填 uri。

### C2. `VikingURI.matches_prefix` 是字符串前缀，不是路径前缀

`VikingURI("viking://resources/foo").matches_prefix("viking://resources/f")` 为真，
`.../foobar` 也会匹配 `.../foo`。当前仓库内没有调用点（`resource/uri_mutation_coordinator.py`
另有一个正确的 `uri_matches_prefix`），所以不是线上 bug，但作为一个公开方法，
它的名字暗示了路径语义，容易误用。

状态：记录，未改；建议删除该方法或改成 `_is_under` 语义。

### C3. `sanitize_relative_viking_path` 不折叠 `.` 段

`a/./b` 会被接受并原样返回，不做路径规范化。`.` 本身不构成穿越，且调用方
通常直接拼 URI；但如果下游按段比较路径，`a/./b` 与 `a/b` 会被当成两个不同路径。

状态：记录，未改；是否折叠取决于存储层是否依赖字面路径，需 owner 决定。

## C. 形式化证明的边界

上面标“证明思路”的条目是构造性论证：检查每个写入点都满足条件，而不是经过
Coq/Lean 之类的机器证明。真正被机器检查的是属性测试里的随机输入和固定反例。
这不是“形式化验证”，只能算“把不变量写成可执行断言”。如果要把 I6/I7 做成
机器证明，需要先把预算算法抽成纯函数并给出状态机模型，工作量远大于本次改动。

## D. 已修复 bug → 属性测试映射

`feat/vika` 上 `fix:` 开头的提交约 1,510 个，本次没有、也不可能逐个变成属性测试。
先把有明确不变量、且能脱离模型/原生扩展运行的几类挑出来：

| 修复 | 提交 | 对应的属性测试 |
|---|---|---|
| CRLF Markdown frontmatter 不被识别 | #6819 | `test_frontmatter_is_parsed_and_body_preserved` |
| 嵌套 frontmatter 的 title 改错文档标题 | #5734 | `test_nested_frontmatter_does_not_change_the_body` |
| 存储 URI 规范化 + 中文路径 | #5328 | `test_storage_uri_normalization_is_idempotent`、`test_sanitize_relative_path_is_idempotent_and_forward_slashed` |
| Win32 保留设备名 | #4517 | `test_sanitize_segment_never_returns_empty_or_reserved` |
| context 预算超限丢内容 | #7707 | `test_budget_is_never_exceeded`、`test_entries_have_unique_bodies_and_measured_tokens` |
| 未用满的 quota 槽位回填 | #5679 | 未覆盖：需要构造 gather 的 quota/backfill 场景，见下 |
| Skill 包只返回一个 entry | #5255 | `test_skill_dedupe_keeps_best_and_order` |
| `exclude_uris` 要按子树匹配 | #5627 | `test_origin_respects_peer_path_boundaries`（边界语义） |
| 目录/peer 前缀误判 | 多处 | `test_origin_respects_peer_path_boundaries` |

没覆盖的类别，主要是需要真实服务、模型、原生向量引擎或完整 FS 的修复（privacy、
embedding、PDF、Feishu、storage transfer 等）。它们的回归仍靠原有测试；要把它们
属性化，先得把对应的外部依赖换成可注入的假实现，这一步比写断言大得多。

## E. Round 3 新增的不变量（纯函数组）

这些不变量来自 `tests/property/test_misc_invariants.py`，覆盖历史上反复修过的
时间、命名空间、过滤器和错误映射边界。

| 编号 | 不变量 | 状态 |
|---|---|---|
| I12 | `parse_iso_datetime(format_iso8601(dt))` 等于 `dt` 截到毫秒后的 UTC 值，输出以 `Z` 结尾 | 属性测试 300 例 |
| I13 | `uri_parts` 返回的段列表与输入段一致；`uri_depth` 等于段数；`relative_uri_path` 只按路径段匹配，`foo` 不会匹配 `foox` | 属性测试 300 例 |
| I14 | `safe_peer_id` 对任意字符串不抛异常；合法结果规范化幂等；非法返回 `None` | 属性测试 200 例 |
| I15 | `resolve_context_types` 接受大小写/逗号/列表，去重且保留首次出现顺序，非法值抛错 | 属性测试 200 例 |
| I16 | `merge_context_type_filter` / `merge_time_filter` 不修改传入的 filter；无新条件时原样返回；倒置时间区间抛错且不修改输入 | 属性测试 400 例 |
| I17 | `_coerce_http_status` 只接受 100–599 的整数，布尔值不算整数 | 属性测试 300 例 |
| I18 | `_dedupe_messages` 输出非空、已归一化空白、无重复、且没有一条是另一条的子串 | 属性测试 300 例 |
| I19 | `content_md5` 对相同字节稳定，输出 32 位小写十六进制 | 属性测试 300 例 |
| I20 | `_gh_slug` 幂等、全小写、不含空格和常见标点，CJK 保留 | 属性测试 300 例 |
| I21 | `normalize_quotas` 只保留已知 category、值非负整数；`normalize_penalties` 值在 `[0,1]`；`normalize_exclude_uris` 去空白、去重、最多 200 条 | 属性测试 500 例 |
| I22 | `VikingURI(base).join(leaf).parent == VikingURI(base)`，且 child URI 是 base 加一段 | 属性测试 200 例 |

这些性质没有改变实现，只是把“修一次坏一次”的边界固定下来。它们对应的修复
提交大多落在 `server/error_mapping.py`、`utils/search_filters.py`、
`core/namespace.py`、`parse/parsers/markdown.py` 这些被反复改动的文件上。

## F. Round 4 新增

| 编号 | 不变量 | 状态 |
|---|---|---|
| I23 | `vector_record_id(account, uri, level)` 对同一输入确定、32 位小写十六进制；L0/L1 自动补 `.abstract.md`/`.overview.md`，其他 level 用原 URI | 属性测试 300 例 |
| I24 | `parse_duration_ms` 只接受 `0` 或非负整数 + m/h/d；超过 1095000d 抛错，合法值在 `[0, MAX_DURATION_MS]` | 属性测试 300 例 |
| I25 | `normalize_search_tags` 输出小写、每个 key 唯一、幂等；`merge_search_tags` 按 key 覆盖且保持首次出现顺序 | 属性测试 300 例 |

这三条对应 vector id 迁移、事件时间衰减参数校验、搜索标签合并三类历史修复。

## G. Round 4 第二批

| 编号 | 不变量 | 状态 |
|---|---|---|
| I26 | collection description 编码/解码后 base 与 embedding metadata 原样恢复（空 base 用默认描述） | 属性测试 200 例 |
| I27 | `_truncate_abstract_bytes` 输出 UTF-8 不超过 50,000 字节、幂等、未超限时原样返回 | 属性测试 300 例 |
| I28 | `rate_limit_retry_delay` 落在指数退避值的 0.8–1.2 倍抖动区间内 | 属性测试 200 例 |
| I29 | `_normalize_metric_error_code` 只返回长度 ≤64、字符集 `[A-Za-z0-9_.-]` 的低基数 code | 属性测试 300 例 |
