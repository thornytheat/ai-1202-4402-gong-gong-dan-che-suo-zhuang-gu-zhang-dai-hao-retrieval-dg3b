from dataclasses import dataclass

from ..storage import Problem, as_object, key, number, whole

LABEL = 'unlock_delay'
CURRENT = 'ms'
LEGACY = 's'


@dataclass(frozen=True)
class AlarmLatencyObservation:
    fault_code: str
    sampled: int
    received: int
    schema: int
    unit: str
    value: float
    origin: str

    @classmethod
    def read(cls, raw):
        station_book_row = as_object(raw, 'observation')
        if station_book_row.get('field') != LABEL:
            raise Problem('unknown_feature', LABEL)
        sampled = whole(station_book_row.get('sampled'), 'sampled')
        received = whole(station_book_row.get('received'), 'received')
        if received < sampled:
            raise Problem('observation_clock_order', 'received before sampling')
        unit = key(station_book_row.get('unit'), 'unit')
        schema = whole(station_book_row.get('schema'), 'schema', 1, 100)
        measurement_value = number(station_book_row.get('value'), 'value')
        return cls(key(station_book_row.get('identifier'), 'identifier'), sampled, received,
                   schema, unit, measurement_value, key(station_book_row.get('origin'), 'origin'))

    @property
    def unique_key(self):
        return self.fault_code, self.sampled, self.received, self.schema, self.origin


@dataclass(frozen=True)
class AlarmLatencyFeature:
    value: float
    source: str
    age: int | None
    reason: str | None
    observations: tuple[tuple[str, int], ...] = ()

    def describe(self):
        return {'field': LABEL, 'value': self.value, 'unit': CURRENT, 'source': self.source,
                'age': self.age, 'reason': self.reason, 'observations': self.observations}


@dataclass(frozen=True)
class MeasurementReversal:
    """A correction that withdraws one stored observation.

    The original observation is never deleted; the reversal carries the reason
    and is itself kept in the append-only reversals edition.
    """
    fault_code: str
    sampled: int
    received: int
    schema: int
    unit: str
    origin: str
    reason: str
    reversed_at: int | None
    actor: str | None
    original_value: float | None

    @classmethod
    def read(cls, raw, default_time=None):
        station_book_row = as_object(raw, 'reversal')
        sampled = whole(station_book_row.get('sampled'), 'sampled')
        received = whole(station_book_row.get('received'), 'received')
        if received < sampled:
            raise Problem('observation_clock_order', 'received before sampling')
        unit = key(station_book_row.get('unit'), 'unit')
        schema = whole(station_book_row.get('schema'), 'schema', 1, 100)
        reason = key(station_book_row.get('reason'), 'reversal_reason', 400)
        reversed_at = whole(station_book_row['reversed_at'], 'reversed_at') if station_book_row.get('reversed_at') is not None else default_time
        actor = key(station_book_row['actor'], 'actor', 120) if station_book_row.get('actor') else None
        original_value = number(station_book_row['value'], 'original_value') if station_book_row.get('value') is not None else None
        return cls(key(station_book_row.get('identifier'), 'identifier'), sampled, received,
                   schema, unit, key(station_book_row.get('origin'), 'origin'), reason,
                   reversed_at, actor, original_value)

    @property
    def target_key(self):
        return self.fault_code, self.sampled, self.received, self.schema, self.origin

    @property
    def signature(self):
        return self.target_key + (self.reason,)

    def describe(self):
        return {'identifier': self.fault_code, 'target': {'sampled': self.sampled, 'received': self.received,
                'schema': self.schema, 'unit': self.unit, 'origin': self.origin},
                'reason': self.reason, 'reversed_at': self.reversed_at, 'actor': self.actor,
                'original_value': self.original_value}
