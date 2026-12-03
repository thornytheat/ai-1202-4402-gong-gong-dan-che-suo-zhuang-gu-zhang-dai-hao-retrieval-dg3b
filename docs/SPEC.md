# 公共单车锁桩故障代号检索接口约定

## 查询

请求使用 JSON 对象。`request_id` 在同一读者下唯一，完全相同的重试读取已签发回执。`subject` 关联同一次业务，`text` 是原始查询。`district`、`category` 可限制地区与锁桩型式，`controller_rev` 描述请求规格。`amount` 与 `limit` 为正整数。`from_request` 关联本读者同一业务的前序回执。

`at` 是 UTC Unix 秒，可省略。目录、词典和观测取当时版本。历史请求仍需通过现在的授权和禁令。目录条目、关闭令和有效期均使用 `[opens, closes)`。

## 目录与限制

一个目录条目由 `identifier`、`title`、`detail`、`source`、`district`、`category`、`tags`、`audience`、`opens`、`closes`、`capacity`、`controller_rev`、`quality`、`fallback`、`flags` 和 `partner` 给出。`sequence` 为来源端单调游标，`upsert` 替换条目，`withdraw` 保留游标并移出当前目录。`fallback` 的单位为 ms，在没有可用观测时使用。控制器代次只能由经核验的向下兼容条目扩展。

`POST /api/admin/stage` 使用 `draft, expected_generation, changes` 准备增量，`publish` 使用 `draft, effective_at` 签发，`restore` 使用 `target_generation, expected_generation, effective_at` 恢复旧内容并保留当前游标。相同编号和版本的相同操作可重试，提交到旧世代会得到 409。`restrictions` 用 `rules` 全量替换现行限制，包含 `kind, selector, subject, opens, closes, reason`。授权的 `subject` 为 `principal:role`，角色须出现在条目 `audience`。

## 检索与在线特征

主通道采用TF-IDF 余弦，只统计可见且通过准入的目录。第二候选来源为 `title_neighborhood`。系统以 `weight / (rrf_floor + rank)` 合并两个通道，原始分数不跨通道直接比较。名次和平分按标识稳定打破。

`observations` 用 `rows` 追加 `unlock_delay`，包含 `identifier, field, sampled, received, schema, unit, value, origin`。`lexicon` 用 `entries` 提交 `source, target, priority, scope`。两者均带 `expected_generation` 与 `effective_at`。第 2 版使用 ms，第 1 版的 s 按 `legacy_factor` 转换。采样与交付两时刻都不晚于查询时才可用，并受 `feature_ttl` 约束。优先采用登记来源的新鲜快照，次选其他可转换来源。

## 签发与反馈

`work_items` 是最终列表，`selection` 是给车桩巡检员的业务摘要。`rejected` 给出过滤原因汇总，未授权条目不参与候选统计。`binding` 记录目录、词典、限制和观测版本。上游换版后旧回执返回 `edition_changed`，客户端以新请求编号重新查询。反馈字段为 `request_id, action_id, kind, item_id, note`，同一 `action_id` 可安全重试。

## 当班派修卡与测量冲正（M8）

查询可另带 `quota`（当班派修名额，0–100，缺省取 `policy.json` 的 `dispatch_quota`）与 `handover_at`（交班截止 Unix 秒，缺省为 `at + shift_handover_seconds`，不得早于 `at`）。检索响应在原有字段之外增加 `dispatch_card`（同义短键 `card`）：卡含 `card_id`（`DC-<request_id>`）、`shift.quota/occupied/rule/handover_at/seconds_to_handover`、`lines`（与 `work_items` 同序，逐条给出 `risk`、`claim`、`dispatch_status`、`occupies_quota`、`quota_position`、`collision`、`basis_codes` 与中文 `acceptance_basis`）、`seated_identifiers`、`held_lines`、`reversals_applied`、`policy` 与 `binding`。

风险分级：实测延时按 `risk_low_ms`/`risk_high_ms` 分为 `low/watch/high`；凡 `source='baseline'` 或带兜底原因（缺观测、过期、 schema 不兼容、被冲正）的特征一律为 `default_fallback`，不得当作低危。`out_of_service` 目录标记是值班确认卡死依据，其 `claim` 恒为 `confirmed_stuck`，名额排序最前且不受信号过期影响。相撞检测要求同一桩号存在临过期（TTL 后半段或已过期）的低读数（≤ `collision_low_ms`，网关类来源）与新鲜高读数（≥ `collision_high_ms`，手持仪类来源）；卡上采信新鲜高读数为当前信号并标注 `high_unverified`。碰撞类 `claim=contested_unverified` 的名额占用由 `contested_unverified_quota` 决定：`residual`（默认，仅在更高采信等级占完后用余位）、`always`（提前到确认桩之后参与排序）、`never`（只发卡留观、不占名额）。

`POST /api/admin/reversals` 用 `expected_generation, effective_at, rows` 全量追加冲正登记；每行定位一条既有观测，字段为 `identifier, sampled, received, schema, unit, origin, reason`，可选 `reversed_at, actor, value`（原值快照）。目标观测不存在返回行级 `observation_not_found`，同一目标给出不同缘由返回 `conflicting_reversal`；重复相同冲正幂等。冲正只新增 `reversals` 版本，不删除 `observations` 原行；按查询时刻生效的冲正键会在特征选择中跳过（计数 `reversed_observation`），新卡不再使用撤回读数，卡内 `reversals_applied` 与 `basis_codes`（`withdrawn_reading_excluded`、`reversal_reason_recorded`）交代缘由。

`GET /api/maintenance/dispatch-card?request_id=…`（或 `?card_id=DC-…`，别名路由 `/api/maintenance/card`）按读者作用域返回签发时冻结的派修卡原文，不做上游版本校验；上游换版、晚到观测或冲正之后仍与当次检索响应中的 `dispatch_card` 逐字相等。不存在或跨读者返回 `dispatch_card_missing`（404）。该端点与 `/receipt` 的 `edition_changed` 校验互不影响：需要判断版本有效性走回执，需要当班派修凭据走派修卡。

本地演示：`python3 -m bikedock demo --shift` 跑通“发卡 → 冲正网关低读数并追加晚到实测 → 新卡排除撤回读数 → 旧卡原样回读”的完整路径，场景数据在 `sample_data/shift_dispatch.json`；`python3 -m bikedock card <request_id>` 回读卡片，`python3 -m bikedock load reversals <doc.json>` 提交冲正。

