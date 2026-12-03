"""Public entry points for the shift dispatch card (M8).

The implementation lives in :mod:`bikedock.dispatch_board`; this module is the
stable, discovery-friendly import surface for card issuance, arbitration and
measurement reversals.
"""
from .dispatch_board.contracts import (DispatchCard, DispatchLine, DispatchEvidence,
                                      DispatchPolicy, Collision, SignalReading,
                                      CLAIM_CONFIRMED, CLAIM_CONTESTED, CLAIM_DEFAULT,
                                      CLAIM_MEASURED, CLAIM_VERIFIED_HIGH,
                                      STATUS_SEATED, STATUS_PROVISIONAL, STATUS_EXCLUDED,
                                      CONTESTED_RESIDUAL, CONTESTED_ALWAYS, CONTESTED_NEVER,
                                      RISK_HIGH, RISK_WATCH, RISK_LOW, RISK_DEFAULT)
from .dispatch_board.arbitration import Allocation
from .dispatch_board.service import DispatchBoard
from .dispatch_board.arbitration import (allocate, build_evidence, classify_risk,
                                         detect_collision, claim_rank)
from .alarm_latency.contracts import MeasurementReversal
from .alarm_latency.reversals import (consolidate_reversals, active_records,
                                      reversal_index, observation_keys)

__all__ = [
    'DispatchCard', 'DispatchLine', 'DispatchEvidence', 'DispatchPolicy', 'Allocation',
    'Collision', 'SignalReading', 'DispatchBoard',
    'allocate', 'build_evidence', 'classify_risk', 'detect_collision', 'claim_rank',
    'MeasurementReversal', 'consolidate_reversals', 'active_records',
    'reversal_index', 'observation_keys',
    'CLAIM_CONFIRMED', 'CLAIM_CONTESTED', 'CLAIM_DEFAULT', 'CLAIM_MEASURED',
    'CLAIM_VERIFIED_HIGH', 'STATUS_SEATED', 'STATUS_PROVISIONAL', 'STATUS_EXCLUDED',
    'CONTESTED_RESIDUAL', 'CONTESTED_ALWAYS', 'CONTESTED_NEVER',
    'RISK_HIGH', 'RISK_WATCH', 'RISK_LOW', 'RISK_DEFAULT',
]
