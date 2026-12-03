from .history import freshness, partition_observations, reconcile, select, selection_counts
from .reversals import active_records, consolidate_reversals, observation_keys


class AlarmLatencyObservations:
    def __init__(self, settings):
        self.settings = settings

    def append(self, station_book_transaction, patrol_form):
        latest = station_book_transaction.edition('observations')
        station_book_rows, patrol_rejects = reconcile(latest.value or (), patrol_form.get('rows'))
        actual = station_book_transaction.append('observations', patrol_form.get('expected_generation'), patrol_form.get('effective_at'), station_book_rows)
        return {'edition': actual.marker, 'stored': len(station_book_rows), 'rejected': patrol_rejects}

    def append_reversals(self, station_book_transaction, patrol_form):
        # Corrections reference the current observation register; originals stay in that stream.
        known_keys = observation_keys(station_book_transaction.edition('observations').value)
        previous = station_book_transaction.edition('reversals')
        reversal_rows, patrol_rejects = consolidate_reversals(
            previous.value or (), patrol_form.get('rows'), known_keys)
        actual = station_book_transaction.append('reversals', patrol_form.get('expected_generation'),
                                                patrol_form.get('effective_at'), reversal_rows)
        return {'edition': actual.marker, 'stored': len(reversal_rows), 'rejected': patrol_rejects}

    def reversals_at(self, station_book_transaction, as_of):
        station_book_edition = station_book_transaction.edition('reversals', at=as_of)
        return station_book_edition.marker, active_records(station_book_edition.value)

    def at(self, station_book_transaction, alarm_entries, as_of):
        marker, results, _ = self.at_with_history(station_book_transaction, alarm_entries, as_of)
        return marker, results

    def at_with_history(self, station_book_transaction, alarm_entries, as_of, reversals=()):
        station_book_edition = station_book_transaction.edition('observations', at=as_of)
        baselines = dict((item.fault_code, item.typical_unlock_ms) for item in alarm_entries)
        available = partition_observations(station_book_edition, alarm_entries)
        reversed_keys = {record.target_key for record in reversals}
        results = dict((alarm_ref, select(available[alarm_ref], as_of, default, self.settings, reversed_keys))
                      for alarm_ref, default in baselines.items())
        return station_book_edition.marker, results, available
