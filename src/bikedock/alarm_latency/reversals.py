"""Measurement reversals (测量冲正).

A reversal references one immutable observation by its full unique key and
carries the correction reason.  Original observation rows and every reversal
record are retained forever; feature selection simply skips withdrawn keys.
"""
from dataclasses import asdict
from itertools import groupby

from ..storage import Problem, many
from .contracts import AlarmLatencyObservation, MeasurementReversal


def observation_keys(observation_snapshot):
    return {AlarmLatencyObservation(**row).unique_key for row in observation_snapshot or ()}


def reversal_feed(supplied, default_time=None):
    parsed = []
    invalid = []
    for offset, raw in enumerate(many(supplied, 'rows'), start=1):
        try:
            reversal = MeasurementReversal.read(raw, default_time=default_time)
        except Problem as rejected:
            invalid.append(dict(row=offset, reason=rejected.code))
            continue
        parsed.append((reversal.target_key, offset, asdict(reversal)))
    return parsed, invalid


def _target_key(row):
    return row['fault_code'], row['sampled'], row['received'], row['schema'], row['origin']


def consolidate_reversals(existing, supplied, known_observation_keys):
    """Merge reversal rows into the append-only reversal register.

    The same target may be reversed exactly once with one reason.  A repeated
    identical reversal is idempotent; a conflicting correction is quarantined
    rather than overwriting the audit trail.
    """
    register = {_target_key(row): row for row in existing or ()}
    changes, invalid = reversal_feed(supplied)
    for target_key, batch in groupby(sorted(changes, key=lambda change: change[0]),
                                     key=lambda change: change[0]):
        gathered = list(batch)
        representative = gathered[0][2]
        offsets = [offset for _, offset, _ in gathered]
        if target_key not in known_observation_keys:
            invalid += [dict(row=offset, reason='observation_not_found') for offset in offsets]
            continue
        conflicting_batch = any(answer != representative for _, _, answer in gathered)
        stored = register.get(target_key)
        if conflicting_batch or (stored is not None and stored != representative):
            invalid += [dict(row=offset, reason='conflicting_reversal') for offset in offsets]
            continue
        register[target_key] = representative
    return [register[key] for key in sorted(register)], sorted(invalid, key=lambda issue: issue['row'])


def active_records(edition_value):
    return tuple(MeasurementReversal(**row) for row in edition_value or ())


def reversal_index(records):
    """Map withdrawn observation keys to their audit records."""
    return {record.target_key: record for record in records}
