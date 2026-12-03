from pathlib import Path
import json


ROOT = Path(__file__).resolve().parents[2]


def load_settings(directory=None):
    location = Path(directory) if directory else ROOT/'configs'/'policy.json'
    with location.open(encoding='utf-8') as handle:
        return json.load(handle)


def load_scenario(dirty=False):
    path = ROOT/'sample_data'/('operational_changes.json' if dirty else 'working_register.json')
    with path.open(encoding='utf-8') as handle:
        return json.load(handle)


def load_shift_scenario():
    path = ROOT/'sample_data'/'shift_dispatch.json'
    with path.open(encoding='utf-8') as handle:
        return json.load(handle)


def stage_initial(desk, station_book_data):
    with desk.ledger.transaction(writing=True) as station_book_transaction:
        if station_book_transaction.edition('catalog').generation:
            return False
        prepared = desk.catalog.stage(station_book_transaction, station_book_data['catalog'])
        if prepared['rejected']:
            raise ValueError('initial records failed validation')
        desk.catalog.publish(station_book_transaction, station_book_data['publication'])
        desk.rewrite.update(station_book_transaction, station_book_data['lexicon'])
        desk.policies.update(station_book_transaction, station_book_data['policy'])
        desk.features.append(station_book_transaction, station_book_data['observations'])
        if desk.experiments is not None:
            desk.experiments.update(station_book_transaction, station_book_data['experiment'])
    return True


def follow_changes(desk, updates):
    staged = desk.manage('stage', updates['catalog'])
    checked = {'feed': staged, 'publication': desk.manage('publish', updates['publication'])}
    for operation, field in [('lexicon','lexicon'), ('restrictions','policy'), ('observations','observations')]:
        checked[field] = desk.manage(operation, updates[field])
    if desk.experiments is not None and 'experiment' in updates:
        checked['experiment'] = desk.manage('experiment', updates['experiment'])
    return checked


def walkthrough(desk, dirty=False):
    normal = load_scenario()
    if not stage_initial(desk, normal):
        raise ValueError('the walkthrough starts with an empty data file')
    report = normal['query']
    initial = desk.search(report, 'reader')
    out = {'initial': initial}
    if dirty:
        updates = load_scenario(True)
        out['changes'] = follow_changes(desk, updates)
        out['current'] = desk.search(updates['query'], 'reader')
        with desk.ledger.transaction() as station_book_transaction:
            out['observed_versions'] = {alarm_name: station_book_transaction.edition(alarm_name).marker for alarm_name in desk.streams}
    else:
        out['current'] = initial
    return out


def shift_walkthrough(desk):
    """End-to-end narrative: collision card, reversal, late arrival, verbatim readback."""
    scenario = load_shift_scenario()
    if not stage_initial(desk, scenario):
        raise ValueError('the shift walkthrough starts with an empty data file')
    clock = {'now': scenario['query']['at']}
    desk.clock = lambda: clock['now']

    clock['now'] = scenario['query']['at']
    card_one = desk.search(scenario['query'], 'reader')

    reversal_feed = desk.manage('reversals', scenario['reversal'])
    late_feed = desk.manage('observations', scenario['late_observations'])

    clock['now'] = scenario['query_after_reversal']['at']
    card_two = desk.search(scenario['query_after_reversal'], 'reader')

    clock['now'] = scenario['query_late']['at']
    card_three = desk.search(scenario['query_late'], 'reader')

    readback = desk.dispatch_card('reader', request_id=scenario['query']['request_id'])
    readback_by_card_id = desk.dispatch_card('reader', card_id=readback['card_id'])

    with desk.ledger.transaction() as transaction:
        observations_head = transaction.edition('observations')
        reversals_head = transaction.edition('reversals')
        audit = {
            'observations_generation': observations_head.generation,
            'observation_rows_preserved': len(observations_head.value or ()),
            'original_gateway_row_present': any(
                row['fault_code'] == 'dock-collision' and row['origin'] == 'gateway'
                and row['value'] == 180.0 for row in observations_head.value or ()),
            'reversals_generation': reversals_head.generation,
            'reversal_records_preserved': list(reversals_head.value or ()),
        }
    return {
        'scenario': 'shift-dispatch',
        'card1': card_one['dispatch_card'],
        'card2': card_two['dispatch_card'],
        'card3': card_three['dispatch_card'],
        'readback_card1': readback,
        'readback_by_card_id': readback_by_card_id,
        'readback_verbatim': readback == card_one['dispatch_card']
                             and readback_by_card_id == card_one['dispatch_card'],
        'reversal_feed': reversal_feed,
        'late_feed': late_feed,
        'audit': audit,
    }
