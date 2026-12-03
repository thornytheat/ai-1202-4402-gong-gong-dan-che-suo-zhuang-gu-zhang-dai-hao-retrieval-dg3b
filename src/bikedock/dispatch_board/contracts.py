from dataclasses import dataclass


# Risk tiers for unlock delay.  A pile on the catalog default latency is its own
# tier and can never be reported as low risk without a real measurement.
RISK_HIGH = 'high'
RISK_WATCH = 'watch'
RISK_LOW = 'low'
RISK_DEFAULT = 'default_fallback'

RISK_RANK = {RISK_LOW: 0, RISK_WATCH: 1, RISK_DEFAULT: 1, RISK_HIGH: 2}
RISK_LABELS = {RISK_HIGH: '高延时', RISK_WATCH: '延时偏高', RISK_LOW: '延时正常',
               RISK_DEFAULT: '默认延时（缺实测）'}

# Quota claim classes decide the deterministic seat order.  Confirmed stuck
# piles are protected first; the contested unverified class is adjudicated by
# the configured policy and always documented on the card.
CLAIM_CONFIRMED = 'confirmed_stuck'
CLAIM_VERIFIED_HIGH = 'verified_high'
CLAIM_DEFAULT = 'default_fallback'
CLAIM_MEASURED = 'measured_signal'
CLAIM_CONTESTED = 'contested_unverified'

CLAIM_RANK = {CLAIM_CONFIRMED: 0, CLAIM_VERIFIED_HIGH: 1, CLAIM_DEFAULT: 2,
              CLAIM_MEASURED: 3, CLAIM_CONTESTED: 4}

STATUS_SEATED = 'quota_seated'
STATUS_PROVISIONAL = 'provisional_quota_pending'
STATUS_EXCLUDED = 'quota_excluded_by_policy'

CONTESTED_RESIDUAL = 'residual'
CONTESTED_ALWAYS = 'always'
CONTESTED_NEVER = 'never'


@dataclass(frozen=True)
class DispatchPolicy:
    quota: int
    handover_seconds: int
    risk_high_ms: float
    risk_low_ms: float
    stuck_delay_ms: float
    collision_high_ms: float
    collision_low_ms: float
    ttl_half_ratio: float
    observer_authority: dict
    contested_policy: str
    warning_seconds: int

    @classmethod
    def from_settings(cls, settings):
        authority = dict(settings.get('observer_authority') or {
            'registered': 3, 'gateway': 2, 'handheld': 1})
        contested = settings.get('contested_unverified_quota', CONTESTED_RESIDUAL)
        if contested not in (CONTESTED_RESIDUAL, CONTESTED_ALWAYS, CONTESTED_NEVER):
            contested = CONTESTED_RESIDUAL
        return cls(
            quota=int(settings.get('dispatch_quota', 3)),
            handover_seconds=int(settings.get('shift_handover_seconds', 3600)),
            risk_high_ms=float(settings.get('risk_high_ms', 500)),
            risk_low_ms=float(settings.get('risk_low_ms', 250)),
            stuck_delay_ms=float(settings.get('stuck_delay_ms', 500)),
            collision_high_ms=float(settings.get('collision_high_ms', 500)),
            collision_low_ms=float(settings.get('collision_low_ms', 250)),
            ttl_half_ratio=float(settings.get('ttl_half_ratio', 0.5)),
            observer_authority=authority,
            contested_policy=contested,
            warning_seconds=int(settings.get('handover_warning_seconds', 1800)),
        )

    def describe(self):
        return {'dispatch_quota': self.quota, 'shift_handover_seconds': self.handover_seconds,
                'risk_high_ms': self.risk_high_ms, 'risk_low_ms': self.risk_low_ms,
                'stuck_delay_ms': self.stuck_delay_ms, 'collision_high_ms': self.collision_high_ms,
                'collision_low_ms': self.collision_low_ms, 'observer_authority': self.observer_authority,
                'contested_unverified_quota': self.contested_policy}


@dataclass(frozen=True)
class SignalReading:
    origin: str
    sampled: int
    value: float
    age: int
    freshness: str
    reversed: bool = False
    reversal_reason: str | None = None

    def describe(self):
        return {'origin': self.origin, 'sampled': self.sampled, 'value': self.value, 'age': self.age,
                'freshness': self.freshness, 'reversed': self.reversed, 'reversal_reason': self.reversal_reason}


@dataclass(frozen=True)
class Collision:
    identifier: str
    low_reading: dict
    high_reading: dict
    accepted_origin: str
    accepted_value: float
    rationale: str
    codes: tuple[str, ...]

    def describe(self):
        return {'identifier': self.identifier, 'low_reading': self.low_reading,
                'high_reading': self.high_reading, 'accepted_origin': self.accepted_origin,
                'accepted_value': self.accepted_value, 'rationale': self.rationale, 'codes': self.codes}


@dataclass(frozen=True)
class DispatchEvidence:
    identifier: str
    latency_ms: float
    unit: str
    source: str
    origin: str | None
    authority_rank: int
    age: int | None
    freshness: str
    risk: str
    risk_label: str
    measured: bool
    baseline: bool
    confirmed_stuck: bool
    corroborated: bool
    collision: Collision | None
    claim: str
    basis_codes: tuple[str, ...]
    basis_text: str

    def describe(self):
        return {'identifier': self.identifier, 'latency_ms': self.latency_ms, 'unit': self.unit,
                'signal_source': self.source, 'origin': self.origin, 'authority_rank': self.authority_rank,
                'age': self.age, 'freshness': self.freshness, 'risk': self.risk, 'risk_label': self.risk_label,
                'measured': self.measured, 'baseline_default': self.baseline,
                'confirmed_stuck': self.confirmed_stuck, 'corroborated': self.corroborated,
                'collision': self.collision.describe() if self.collision else None,
                'claim': self.claim, 'basis_codes': list(self.basis_codes), 'acceptance_basis': self.basis_text}


@dataclass(frozen=True)
class DispatchLine:
    position: int
    queue_position: int
    identifier: str
    title: str
    station: str
    category: str
    source: str
    roster: str
    controller_rev: float
    quantity: int
    capacity: int
    valid_until: int
    status: str
    occupies_quota: bool
    quota_position: int | None
    deadline_at: int
    evidence: DispatchEvidence

    def describe(self):
        return {'position': self.position, 'queue_position': self.queue_position,
                'identifier': self.identifier, 'title': self.title, 'district': self.station,
                'category': self.category, 'source': self.source, 'repair_roster': self.roster,
                'controller_rev': self.controller_rev, 'quantity': self.quantity,
                'capacity': self.capacity, 'valid_until': self.valid_until,
                'dispatch_status': self.status,
                'occupies_quota': self.occupies_quota, 'quota_position': self.quota_position,
                'dispatch_deadline_at': self.deadline_at, **self.evidence.describe()}


@dataclass(frozen=True)
class DispatchCard:
    card_id: str
    request_id: str
    subject: str
    actor: str
    issued_at: int
    as_of: int
    handover_at: int
    quota: int
    occupied: int
    rule: str
    status: str
    lines: tuple[DispatchLine, ...]
    seated: tuple[str, ...]
    held: tuple[dict, ...]
    reversals_applied: tuple[dict, ...]
    policy: DispatchPolicy
    binding: dict
    digest: str = ''

    def describe(self):
        return {
            'card_id': self.card_id, 'request_id': self.request_id, 'subject': self.subject, 'actor': self.actor,
            'card_type': 'shift_repair_dispatch', 'status': self.status,
            'issued_at': self.issued_at, 'as_of': self.as_of,
            'shift': {'handover_at': self.handover_at, 'seconds_to_handover': self.handover_at - self.issued_at,
                      'quota': self.quota, 'occupied': self.occupied, 'rule': self.rule},
            'lines': [line.describe() for line in self.lines],
            'seated_identifiers': list(self.seated),
            'held_lines': [dict(item) for item in self.held],
            'reversals_applied': [dict(item) for item in self.reversals_applied],
            'policy': self.policy.describe(), 'binding': self.binding, 'digest': self.digest,
        }
