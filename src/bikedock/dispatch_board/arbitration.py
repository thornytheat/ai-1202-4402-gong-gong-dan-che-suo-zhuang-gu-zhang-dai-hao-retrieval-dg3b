"""Deterministic shift quota arbitration for repair dispatch cards.

The engine is pure except for settings: it never touches the ledger.  The
safety ordering is:

1. catalog-confirmed stuck piles (the ``out_of_service`` operational flag,
   protected even when the latency feature expired to a default) are seated
   first and can never be crowded out by a fresh unverified reading;
2. corroborated high-delay measurements;
3. piles running on the catalog default delay (never labelled low risk);
4. other measured signals;
5. the gateway-low / handheld-high collision class, whose quota occupancy is
   decided by ``contested_unverified_quota`` (residual / always / never).

Every decision carries machine codes and a Chinese acceptance rationale that
is printed on the card.
"""
from dataclasses import dataclass

from ..alarm_latency.history import normalized
from .contracts import (CLAIM_CONTESTED, CLAIM_DEFAULT, CONTESTED_ALWAYS, CONTESTED_NEVER,
                        DispatchEvidence, Collision, RISK_DEFAULT, RISK_LABELS, RISK_LOW,
                        STATUS_EXCLUDED, STATUS_PROVISIONAL, STATUS_SEATED, SignalReading)


@dataclass(frozen=True)
class Allocation:
    status: str
    occupies_quota: bool
    quota_position: int | None
    evidence: DispatchEvidence
    hold_reason: str | None = None


def freshness_for(row, at, ttl, half_ratio):
    age = at - row.sampled
    if row.sampled <= at - ttl:
        return 'expired', age
    if age * 2 >= ttl:
        # Inside the TTL but already in its older half: effectively expiring.
        return 'near_expiry', age
    return 'fresh', age


def classify_risk(value, baseline, policy):
    if baseline:
        return RISK_DEFAULT
    if value >= policy.risk_high_ms:
        return 'high'
    if value >= policy.risk_low_ms:
        return 'watch'
    return RISK_LOW


def signal_readings(history, at, raw_settings, policy, reversal_index):
    ttl = int(raw_settings.get('feature_ttl', 500))
    readings = []
    for row in history or ():
        if row.received > at or row.sampled > at:
            continue
        measure = normalized(row, raw_settings)
        if measure is None:
            continue
        freshness, age = freshness_for(row, at, ttl, policy.ttl_half_ratio)
        reversal = reversal_index.get(row.unique_key)
        readings.append(SignalReading(row.origin, row.sampled, measure, age, freshness,
                                      reversal is not None, reversal.reason if reversal else None))
    return tuple(sorted(readings, key=lambda item: (item.sampled, item.origin)))


def detect_collision(identifier, readings, policy):
    live = [reading for reading in readings if not reading.reversed]
    low_side = [r for r in live if r.value <= policy.collision_low_ms
                and r.freshness in ('near_expiry', 'expired')
                and policy.observer_authority.get(r.origin, 1) <= 2]
    high_side = [r for r in live if r.value >= policy.collision_high_ms
                 and r.freshness == 'fresh'
                 and policy.observer_authority.get(r.origin, 1) <= 2]
    pair = None
    for low in low_side:
        for high in high_side:
            if low.origin == high.origin:
                continue
            candidate = (high.sampled, low.sampled, low, high)
            if pair is None or candidate[:2] > pair[:2]:
                pair = candidate
    if pair is None:
        return None
    _, _, low, high = pair
    codes = ['signal_collision', 'gateway_low_near_expiry', 'handheld_high_fresh',
             'accept_fresh_high_as_current', 'expiring_low_discounted', 'high_unverified']
    rationale = (f"同一桩号出现冲突读数：{low.origin} 网关低读数 {low.value:g}ms（采样于 {low.sampled}，"
                 f"已临 TTL，{low.freshness}）与 {high.origin} 新测高读数 {high.value:g}ms"
                 f"（采样于 {high.sampled}，{high.freshness}）相撞；采信更新鲜的手持高读数作为当前延时，"
                 f"临过期网关低读数不再代表当前状态。高读数尚无登记来源或第二来源证实。")
    return Collision(identifier, low.describe(), high.describe(), high.origin, high.value, rationale, tuple(codes))


def build_evidence(*, queue_position, candidate, feature, history, at, policy, raw_settings, reversal_index):
    entry = candidate.entry
    readings = signal_readings(history, at, raw_settings, policy, reversal_index)
    baseline = feature.source == 'baseline' or feature.reason is not None
    risk = classify_risk(feature.value, baseline, policy)
    winner_origin = feature.observations[0][0] if feature.observations else None
    authority_rank = policy.observer_authority.get(winner_origin, 1) if winner_origin else 0
    live_origins = {reading.origin for reading in readings if not reading.reversed}
    corroborated = any(policy.observer_authority.get(origin, 1) >= 3 for origin in live_origins) or \
        any(reading.origin == 'registered' for reading in readings if not reading.reversed)
    # The out_of_service catalog flag is the shift's operational confirmation;
    # it protects the pile even when its latency feature expired to a default.
    confirmed_stuck = 'out_of_service' in entry.controller_rules
    collision = detect_collision(entry.fault_code, readings, policy)

    codes = []
    if baseline:
        codes.append('default_delay_without_measurement')
    else:
        codes.append('measured_unlock_delay')
    if feature.reason:
        codes.append(f'feature_{feature.reason}')
    codes.append(f'risk_{risk}')
    if confirmed_stuck:
        codes.extend(['catalog_out_of_service', 'confirmed_stuck'])
        if not baseline and feature.value >= policy.stuck_delay_ms:
            codes.append('high_delay_corroborates_stuck')
    if winner_origin:
        codes.append(f'origin_{winner_origin}')
    if corroborated:
        codes.append('source_corroborated')
    else:
        codes.append('single_uncorroborated_source')
    if collision is not None:
        codes.extend(collision.codes)
    for reading in readings:
        if reading.reversed:
            codes.append('withdrawn_reading_excluded')
            if reading.reversal_reason:
                codes.append('reversal_reason_recorded')

    if confirmed_stuck:
        claim = 'confirmed_stuck'
        if baseline:
            basis = (f"已确认卡死：目录条目带 out_of_service 关停标记（{entry.source}），确认依据为值班关停状态；"
                     f"当前无有效实测（{feature.reason or '缺观测'}），延时暂套默认 {feature.value:g}ms，"
                     f"不得按低危处理，当班名额优先保护。")
        else:
            basis = (f"已确认卡死：目录条目带 out_of_service 关停标记（{entry.source}），"
                     f"当前实测开锁延时 {feature.value:g}ms，按确认故障优先派修。")
    elif collision is not None:
        claim = CLAIM_CONTESTED
        basis = collision.rationale
    elif baseline:
        claim = CLAIM_DEFAULT
        basis = (f"缺少可用实测，采用目录默认延时 {feature.value:g}ms（兜底来源：{feature.reason or 'catalog_fallback'}）；"
                 f"默认值不代表低危，风险按“{RISK_LABELS[RISK_DEFAULT]}”处理，需现场实测复核。")
    elif risk == 'high' and (corroborated or authority_rank >= 3):
        claim = 'verified_high'
        basis = (f"高延时 {feature.value:g}ms（{RISK_LABELS[risk]}）来自可采信来源 {winner_origin or feature.source}，"
                 f"且有登记/多来源印证，按高优先派修。")
    else:
        claim = 'measured_signal'
        if risk == RISK_LOW:
            basis = (f"实测延时 {feature.value:g}ms 处于低区间（{winner_origin or feature.source}），"
                     f"仍随故障码卡派发现场核查，名额排序靠后。")
        else:
            basis = (f"实测延时 {feature.value:g}ms（{RISK_LABELS[risk]}，来源 {winner_origin or feature.source}），"
                     f"按常规实测信号安排派修。")

    freshness = 'baseline' if baseline else (readings[-1].freshness if readings else 'unknown')
    return DispatchEvidence(
        identifier=entry.fault_code, latency_ms=feature.value, unit='ms', source=feature.source,
        origin=winner_origin, authority_rank=authority_rank, age=feature.age, freshness=freshness,
        risk=risk, risk_label=RISK_LABELS[risk], measured=not baseline, baseline=baseline,
        confirmed_stuck=confirmed_stuck, corroborated=corroborated, collision=collision,
        claim=claim, basis_codes=tuple(dict.fromkeys(codes)), basis_text=basis)


def claim_rank(evidence, policy):
    rank = {'confirmed_stuck': 0, 'verified_high': 1, 'default_fallback': 2,
            'measured_signal': 3, CLAIM_CONTESTED: 4}[evidence.claim]
    if evidence.claim == CLAIM_CONTESTED and policy.contested_policy == CONTESTED_ALWAYS:
        rank = 1
    return rank


def allocate(evidence_by_queue, policy):
    """Allocate shift quota.

    ``evidence_by_queue`` is a sequence of ``(queue_position, evidence)`` in
    M6 queue order.  Returns ``(allocations, seated_ids, held_summaries)`` where
    ``allocations`` maps identifier to an :class:`Allocation` carrying the
    quota-annotated evidence.
    """
    ranked = sorted(evidence_by_queue,
                    key=lambda item: (claim_rank(item[1], policy), item[0], item[1].identifier))
    allocations = {}
    seated = []
    held = []
    used = 0
    for queue_position, evidence in ranked:
        if evidence.claim == CLAIM_CONTESTED and policy.contested_policy == CONTESTED_NEVER:
            annotated = _annotate(evidence, 'contested_policy_never',
                                  '策略规定未经证实的碰撞高读数不占用当班名额，仅发卡留观并等待印证。',
                                  extra_codes=('contested_policy_never',))
            allocations[evidence.identifier] = Allocation(STATUS_EXCLUDED, False, None, annotated,
                                                          'contested_policy_never')
            held.append(_hold(queue_position, annotated, 'contested_policy_never'))
            continue
        if used < policy.quota:
            used += 1
            annotated = _annotate(evidence, None,
                                  f"占用当班派修名额第 {used} 位（当班名额 {policy.quota}）。",
                                  extra_codes=('quota_seated',))
            allocations[evidence.identifier] = Allocation(STATUS_SEATED, True, used, annotated)
            seated.append(evidence.identifier)
        else:
            reason = 'quota_full' if evidence.claim != CLAIM_CONTESTED else 'residual_quota_after_higher_claims'
            note = (f"当班名额 {policy.quota} 已被更高采信等级的桩占用，本卡仍签发为临时派修条目，"
                    f"值班须赶在交班前按 {policy.contested_policy} 规则复核并决定是否追加名额。")
            annotated = _annotate(evidence, reason, note, extra_codes=('quota_pending',))
            allocations[evidence.identifier] = Allocation(STATUS_PROVISIONAL, False, None, annotated, reason)
            held.append(_hold(queue_position, annotated, reason))
    return allocations, tuple(seated), tuple(held)


def _annotate(evidence, hold_reason, suffix, extra_codes=()):
    from dataclasses import replace

    codes = tuple(dict.fromkeys((*evidence.basis_codes, *extra_codes)))
    return replace(evidence, basis_text=evidence.basis_text + suffix, basis_codes=codes)


def _hold(queue_position, evidence, reason):
    return {'identifier': evidence.identifier, 'queue_position': queue_position, 'claim': evidence.claim,
            'reason': reason, 'risk': evidence.risk, 'acceptance_basis': evidence.basis_text,
            'basis_codes': list(evidence.basis_codes)}
