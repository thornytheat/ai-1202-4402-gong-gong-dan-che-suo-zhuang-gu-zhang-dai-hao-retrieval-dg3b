# 值班操作

巡检资料员可在终端用 `PYTHONPATH=src python3 -m bikedock demo --dirty` 复核登记册变更。

1. 查看 `initial` 下的业务结果及其版本。`changes.feed.rejected` 列出应退回的数据行。
2. 使用 `current.binding` 核对新目录、词典、限制和观测世代。`signals.reason` 告知某个建议所用的兜底来源。
3. 使用新的请求编号重试被版本变化拦下的回读。若需要恢复目录内容，先通过 `versions` 取当前世代，再用 `load restore` 提交恢复请求。

`sample_data/working_register.json` 是值班开始时的登记。`sample_data/operational_changes.json` 给出来源重发、冲突条目、过期时段及迟到的观测。运行目录 `state/` 存放 SQLite 持久化数据。启用多进程查询时只共享数据库卷，避免运行中复制 WAL 文件。

## 当班派修卡与测量冲正

完整情景可用 `PYTHONPATH=src python3 -m bikedock demo --shift` 复核，数据在 `sample_data/shift_dispatch.json`：

1. 当班查询的响应里 `dispatch_card.lines` 就是可据此派修的卡：`quota_seated` 行占用 `shift.quota` 个当班名额并带 `quota_position`；`provisional_quota_pending`/`quota_excluded_by_policy` 行仍给出代号、站点和标题，但不占名额。每行 `acceptance_basis` 说明采信了哪一路读数。
2. 已确认卡死（目录带 `out_of_service`）的桩恒为 `confirmed_stuck` 且名额最先；缺实测只套默认延时的桩风险为 `default_fallback`，不会被标成低危。
3. 网关临过期低读数与手持仪新测高读数相撞时，卡面 `collision` 记录两路读数与采信理由；碰撞桩是否占名额由 `configs/policy.json` 的 `contested_unverified_quota`（`residual`/`always`/`never`）和 `dispatch_quota` 决定，也可在请求里带 `quota`、`handover_at` 临时覆盖。
4. 测量冲正用 `python3 -m bikedock load reversals reversal.json`（或 `POST /api/admin/reversals`，需操作员密钥）提交；行级拒绝看 `rejected`。冲正后用**新请求编号**查询，新卡不再含撤回读数；原观测行与冲正缘由在 `observations`/`reversals` 版本中保留。
5. 已发卡用 `python3 -m bikedock card <request_id>` 或 `GET /api/maintenance/dispatch-card?request_id=…` 原样回读，不受后续换版、迟到观测或冲正影响；这与 `/api/maintenance/receipt` 的 `edition_changed` 版本校验是两条路径。
