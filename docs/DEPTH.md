# 公共单车锁桩故障代号检索的数据处理

- 领域 AI/ML / 搜索与推荐

## 功能模块

| 模块 | 操作 | 对外入口 | 核心文件 | 测试 |
|---|---|---|---|---|
| M1 词典与上下文 | 输入“咬锁报警”，查找当前有效叫法“锁舌故障”并保留位置。 | lexicon | `src/bikedock/dock_codes/contracts.py` `src/bikedock/dock_codes/phrases.py` `src/bikedock/dock_codes/service.py` | `tests/test_dock_codes.py` |
| M2 目录增量与签发 | 巡检资料员隔离坏行，签发或恢复公共单车锁桩报修报码相关名册。 | stage、publish、restore | `src/bikedock/alarm_manuals/contracts.py` `src/bikedock/alarm_manuals/changes.py` `src/bikedock/alarm_manuals/service.py` | `tests/test_alarm_manuals.py` |
| M3 准入和限制 | 控制器代次只能由经核验的向下兼容条目扩展。窗口与限制版本按请求时刻读取。 | restrictions | `src/bikedock/station_scope/contracts.py` `src/bikedock/station_scope/eligibility.py` `src/bikedock/station_scope/service.py` | `tests/test_station_scope.py` |
| M4 候选发现 | 在可见条目上构建倒排表，结合当前业务的第二个候选来源。 | maintenance | `src/bikedock/fault_lookup/contracts.py` `src/bikedock/fault_lookup/matching.py` `src/bikedock/fault_lookup/service.py` | `tests/test_fault_lookup.py` |
| M5 特征兼容 | 按采样和到达双时点读取开锁延时，并提供明确的目录兜底。 | observations | `src/bikedock/alarm_latency/contracts.py` `src/bikedock/alarm_latency/history.py` `src/bikedock/alarm_latency/service.py` | `tests/test_alarm_latency.py` |
| M6 业务裁决 | 按照目录、匹配证据和实测信号编排带代号与设备型式的巡检条目。 | maintenance | `src/bikedock/inspection_priority/contracts.py` `src/bikedock/inspection_priority/selection.py` `src/bikedock/inspection_priority/service.py` | `tests/test_inspection_priority.py` |
| M7 签发和回读 | 生成带代号与设备型式的巡检条目的可追溯摘要，根据实时生效版本校验反馈与回读。 | receipt、feedback | `src/bikedock/inspection_card/contracts.py` `src/bikedock/inspection_card/audit.py` `src/bikedock/inspection_card/service.py` | `tests/test_inspection_card.py` |
| M8 派修卡与当班名额 | 把检索结果编成当班派修卡：测量冲正撤回读数但保留原记录与缘由；缺实测套默认延时不得判低危；仲裁临过期网关低读数与手持仪新测高读数相撞，系统决定是否占用当班名额并在卡上写明采信依据；已发卡原样回读。 | dispatch-card、reversals、demo --shift | `src/bikedock/dispatch_board/contracts.py` `src/bikedock/dispatch_board/arbitration.py` `src/bikedock/dispatch_board/service.py` `src/bikedock/alarm_latency/reversals.py` `src/bikedock/dispatch_card.py` | `tests/test_dispatch_board.py` |

## 边界与回归验证

| 编号 | 场景 | 常见错误 | 处理方式 | 实现 | 用例 |
|---|---|---|---|---|---|
| TRAP-19 | 同一短语有多个词条 | 解析顺序左右最终词 | 显式优先级和稳定平局规则 | `src/bikedock/dock_codes/service.py` | `tests/test_dock_codes.py::TestGlossary::test_competing_rules_have_deterministic_priority` |
| TRAP-23 | 相邻窗口共用边界 | 边界时刻重复放行 | 按半开区间读取有效窗口 | `src/bikedock/station_scope/eligibility.py` | `tests/test_station_scope.py::TestEligibility::test_adjacent_windows_are_half_open` |
| TRAP-26 | 两位审核员准备同一版增量 | 迟到签发覆盖新目录 | 发布时比较目录世代 | `src/bikedock/alarm_manuals/service.py` | `tests/test_alarm_manuals.py::TestEdition::test_concurrent_review_cannot_overwrite_newer_generation` |
| TRAP-35 | 准入条件过滤全部候选 | 空候选仍计算相关性或回退旧结果 | 掩码后无结果直接返回原因 | `src/bikedock/fault_lookup/service.py` | `tests/test_service_entry.py::TestBusinessEntry::test_rollback_must_not_resurrect_suspended_result` |
| TRAP-42 | 特征已采集但请求时尚未交付 | 事后看到的读数改变历史顺序 | 同时检查采样与接收时刻 | `src/bikedock/alarm_latency/history.py` | `tests/test_alarm_latency.py::TestSignal::test_future_and_late_arrival_never_enter_early_decision` |
| TRAP-43 | 可见目录为空或没有相关条目 | 空集上错误打分 | 为全过滤与无召回分别编码 | `src/bikedock/fault_lookup/service.py` | `tests/test_fault_lookup.py::TestRecall::test_empty_corpus_and_zero_relevant_terms_are_distinct` |
| TRAP-45 | 混用全角标识、组合重音与符号 | 替换时偏移落在相邻词 | 每个词保留原文位置范围 | `src/bikedock/dock_codes/phrases.py` | `tests/test_dock_codes.py::TestGlossary::test_original_offsets_with_fullwidth_and_combining_mark` |
| TRAP-50 | 两个通道原始分数尺度不同 | 原始分值较大的路线盖过其他候选 | 按名次融合并用固定输入对账 | `src/bikedock/fault_lookup/matching.py` | `tests/test_fault_lookup.py::TestRecall::test_reciprocal_rank_resists_raw_score_scale` |
| TRAP-53 | 无关的长查询和当前请求混跑 | 跨请求状态影响当前分数 | 每个查询用自己的词集合与上下文 | `src/bikedock/fault_lookup/service.py` | `tests/test_fault_lookup.py::TestRecall::test_prior_query_does_not_change_scores_for_current_request` |
| TRAP-54 | 更新词典、目录或权限后继续使用旧回执 | 新版本仍返回旧候选或旧证据 | 为索引键和回执绑定上游版本 | `src/bikedock/inspection_card/audit.py` | `tests/test_inspection_card.py::TestReceipt::test_stale_receipt_rejected_even_on_repeat` |
| TRAP-61 | 晚到观测只供以后查桩，已发卡必须原样回读 | 晚到数据改写旧卡，或旧卡回读被新版本拒绝 | 观测继续追加到新版本；派修卡单独冻结入 `dispatch_cards`，按请求/卡号原样回读，不走版本校验 | `src/bikedock/dispatch_board/service.py` `src/bikedock/storage.py` | `tests/test_dispatch_board.py::ShiftCardWalkthrough::test_card_reads_back_verbatim_after_late_feed_and_reversal` |
| TRAP-62 | 测量冲正后新卡仍用撤回读数，或删除原记录与缘由 | 冲正即覆盖/删除原观测，或新选择仍命中撤回键 | 冲正只追加 `reversals` 版本并记录缘由；选择时按唯一键跳过撤回读数，观测原行与冲正记录均保留 | `src/bikedock/alarm_latency/reversals.py` `src/bikedock/alarm_latency/history.py` | `tests/test_dispatch_board.py::ReversalLedger::test_reversed_key_is_skipped_in_later_feature` |
| TRAP-63 | 缺实测而套用较小默认延时的桩被当成低危 | 直接按延时数值阈值分级，默认值恰好落在低区间 | `source='baseline'`/兜底原因的特征一律标 `default_fallback`，风险不低于关注，卡面要求现场实测复核 | `src/bikedock/dispatch_board/arbitration.py` | `tests/test_dispatch_board.py::ShiftCardWalkthrough::test_default_delay_pile_is_never_low_risk` |
| TRAP-64 | 临过期网关低读数与手持仪新测高读数相撞，未证实高读数挤掉已确认卡死桩 | 按原始延时绝对值排序，最大读数先占名额 | 先按采信等级定序：`out_of_service` 确认桩受保护占先，碰撞高读数归 `contested_unverified` 末位裁决 | `src/bikedock/dispatch_board/arbitration.py` | `tests/test_dispatch_board.py::QuotaArbitration::test_tight_quota_protects_confirmed_stuck_from_unverified_high` |
| TRAP-65 | 碰撞桩是否占用当班名额必须由系统决定且卡上交代依据 | 名额分配黑箱，或只给结论不给采信来源 | 名额按 `residual/always/never` 策略确定性分配，每行给 `occupies_quota`、`quota_position`、`basis_codes` 与中文采信说明 | `src/bikedock/dispatch_board/contracts.py` `src/bikedock/dispatch_board/service.py` | `tests/test_dispatch_board.py::QuotaArbitration::test_never_policy_excludes_contested_from_quota_even_with_room` |
| TRAP-66 | 版本变化后旧检索回执与旧派修卡的回读要求不同 | 把两类回读混为一个端点，要么放行过期回执要么读不到旧卡 | `/receipt` 维持 `edition_changed` 校验；`/dispatch-card` 永远返回签发时冻结的卡 | `src/bikedock/server.py` `src/bikedock/desk.py` | `tests/test_dispatch_board.py::ShiftCardWalkthrough::test_stale_receipt_still_rejected_while_card_readback_is_verbatim` |

版本、金额和数量均以响应中的来源数据复核。单候选倒排分数与解析式对账，放大一路分数后名次融合结果须保持稳定。派修卡的名额与采信结论由固定策略和输入版本对账，放大单条读数后已确认卡死桩的席位不得被挤占。
