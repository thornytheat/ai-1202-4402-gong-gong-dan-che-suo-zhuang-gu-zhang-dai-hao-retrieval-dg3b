"""Narrative acceptance for the shift dispatch card (M8).

Covers:
* the issued card is a dispatchable artifact with quota seats and 采信依据;
* late observations feed later decisions while issued cards read back verbatim;
* measurement reversal withdraws a reading for new cards but keeps the original
  row and the reversal reason;
* default-delay piles are never classified low risk;
* the gateway-low / handheld-high collision is arbitrated against confirmed
  stuck piles under the shift quota, with the policy deciding occupancy;
* the card readback surface is principal-scoped and HTTP-reachable.
"""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from bikedock.desk import MaintenanceDesk
from bikedock.fixtures import (load_scenario, load_settings, load_shift_scenario,
                               stage_initial, shift_walkthrough)
from bikedock.storage import MaintenanceLedger, Problem
from bikedock.alarm_manuals.contracts import AlarmManualsEntry
from bikedock.alarm_latency.service import AlarmLatencyObservations
from bikedock.dispatch_board.arbitration import classify_risk
from bikedock.dispatch_board.contracts import (RISK_DEFAULT, RISK_LOW,
                                               CONTESTED_NEVER)
from bikedock.server import Service

ROOT = Path(__file__).resolve().parents[1]
T1 = 1780001000
T_REV = 1780001200
T2 = 1780001300
T3 = 1780001500


def ask(site, route, body=None, token=None, method=None):
    headers = {'Content-Type': 'application/json'}
    if token is not None:
        headers['Authorization'] = 'Bearer ' + token
    data = json.dumps(body).encode() if body is not None else None
    request = Request(site + route, data=data, headers=headers,
                      method=method or ('POST' if body is not None else 'GET'))
    try:
        with urlopen(request, timeout=5) as result:
            return result.status, json.load(result)
    except HTTPError as error:
        with error:
            return error.code, json.load(error)


class ShiftCardWalkthrough(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / 'shift.sqlite3'
        self.settings = load_settings()
        self.scenario = load_shift_scenario()
        self.desk = MaintenanceDesk(self.path, self.settings, lambda: T3)
        self.walk = shift_walkthrough(self.desk)

    def test_card_reads_back_verbatim_after_late_feed_and_reversal(self):
        self.assertTrue(self.walk['readback_verbatim'])
        readback = self.desk.dispatch_card('reader', request_id='shift-card-1')
        self.assertEqual(readback, self.walk['card1'])
        by_id = self.desk.dispatch_card('reader', card_id='DC-shift-card-1')
        self.assertEqual(by_id, self.walk['card1'])

    def test_card_is_dispatchable_and_documents_acceptance_basis(self):
        card = self.walk['card1']
        self.assertEqual(card['card_type'], 'shift_repair_dispatch')
        self.assertEqual(len(card['lines']), 4)
        for line in card['lines']:
            self.assertTrue(line['identifier'])
            self.assertTrue(line['title'])
            self.assertTrue(line['district'])
            self.assertTrue(line['acceptance_basis'])
            self.assertTrue(line['basis_codes'])
            self.assertIn(line['dispatch_status'],
                          ('quota_seated', 'provisional_quota_pending', 'quota_excluded_by_policy'))
        by_id = {line['identifier']: line for line in card['lines']}
        confirmed = by_id['dock-confirmed']
        self.assertTrue(confirmed['confirmed_stuck'])
        self.assertEqual(confirmed['claim'], 'confirmed_stuck')
        self.assertTrue(confirmed['occupies_quota'])
        self.assertEqual(confirmed['quota_position'], 1)
        self.assertIn('confirmed_stuck', confirmed['basis_codes'])
        collision = by_id['dock-collision']
        self.assertIsNotNone(collision['collision'])
        self.assertEqual(collision['collision']['accepted_origin'], 'handheld')
        self.assertFalse(collision['occupies_quota'])
        self.assertEqual(collision['dispatch_status'], 'provisional_quota_pending')
        self.assertIn('signal_collision', collision['basis_codes'])
        self.assertIn('采信', collision['acceptance_basis'])

    def test_default_delay_pile_is_never_low_risk(self):
        by_id = {line['identifier']: line for line in self.walk['card1']['lines']}
        default_line = by_id['dock-default']
        self.assertEqual(default_line['risk'], RISK_DEFAULT)
        self.assertNotEqual(default_line['risk'], RISK_LOW)
        self.assertTrue(default_line['baseline_default'])
        self.assertIn('default_delay_without_measurement', default_line['basis_codes'])
        self.assertIn('不代表低危', default_line['acceptance_basis'])
        # A confirmed out-of-service pile whose reading expired to the default
        # keeps its protected claim and is still not labelled low risk.
        card3_by_id = {line['identifier']: line for line in self.walk['card3']['lines']}
        stale_confirmed = card3_by_id['dock-confirmed']
        self.assertEqual(stale_confirmed['claim'], 'confirmed_stuck')
        self.assertEqual(stale_confirmed['risk'], RISK_DEFAULT)
        self.assertTrue(stale_confirmed['occupies_quota'])
        self.assertIn('不得按低危', stale_confirmed['acceptance_basis'])

    def test_reversal_withdraws_reading_for_new_card_but_preserves_audit(self):
        card2 = self.walk['card2']
        collision = {line['identifier']: line for line in card2['lines']}['dock-collision']
        self.assertEqual(collision['latency_ms'], 1680.0)
        self.assertIsNone(collision['collision'])
        self.assertIn('withdrawn_reading_excluded', collision['basis_codes'])
        self.assertIn('reversal_reason_recorded', collision['basis_codes'])
        applied = {record['identifier']: record for record in card2['reversals_applied']}
        self.assertIn('dock-collision', applied)
        self.assertIn('冲正', applied['dock-collision']['reason'])
        self.assertEqual(applied['dock-collision']['target']['origin'], 'gateway')
        audit = self.walk['audit']
        self.assertTrue(audit['original_gateway_row_present'])
        self.assertEqual(audit['observation_rows_preserved'], 5)
        self.assertEqual(audit['reversals_generation'], 1)
        self.assertEqual(audit['reversal_records_preserved'][0]['reason'],
                         self.scenario['reversal']['rows'][0]['reason'])
        self.assertEqual(self.walk['reversal_feed']['rejected'], [])

    def test_late_observation_feeds_a_later_card(self):
        card3 = self.walk['card3']
        default_line = {line['identifier']: line for line in card3['lines']}['dock-default']
        self.assertEqual(default_line['latency_ms'], 410.0)
        self.assertEqual(default_line['origin'], 'registered')
        self.assertEqual(default_line['risk'], 'watch')
        self.assertEqual(self.walk['late_feed']['stored'], 5)

    def test_stale_receipt_still_rejected_while_card_readback_is_verbatim(self):
        # TRAP-54 semantics on the judgment receipt must survive the new card flow.
        with self.assertRaises(Problem) as raised:
            self.desk.receipt('reader', 'shift-card-1')
        self.assertEqual(raised.exception.code, 'edition_changed')
        self.assertEqual(self.desk.dispatch_card('reader', request_id='shift-card-1')['card_id'],
                         'DC-shift-card-1')

    def test_card_readback_is_principal_scoped(self):
        with self.assertRaises(Problem) as raised:
            self.desk.dispatch_card('other-reader', request_id='shift-card-1')
        self.assertEqual(raised.exception.code, 'dispatch_card_missing')
        with self.assertRaises(Problem) as missing:
            self.desk.dispatch_card('reader', request_id='never-issued')
        self.assertEqual(missing.exception.code, 'dispatch_card_missing')


class QuotaArbitration(unittest.TestCase):
    def _desk(self, settings, clock=T1):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        desk = MaintenanceDesk(Path(folder.name) / 'quota.sqlite3', settings, lambda: clock)
        stage_initial(desk, load_shift_scenario())
        return desk

    def test_tight_quota_protects_confirmed_stuck_from_unverified_high(self):
        settings = {**load_settings(), 'dispatch_quota': 1}
        desk = self._desk(settings)
        card = desk.search(load_shift_scenario()['query'], 'reader')['dispatch_card']
        self.assertEqual(card['shift']['quota'], 1)
        self.assertEqual(card['seated_identifiers'], ['dock-confirmed'])
        by_id = {line['identifier']: line for line in card['lines']}
        self.assertEqual(by_id['dock-confirmed']['quota_position'], 1)
        collision = by_id['dock-collision']
        self.assertFalse(collision['occupies_quota'])
        self.assertEqual(collision['dispatch_status'], 'provisional_quota_pending')
        # The huge unverified reading is still surfaced on the card for before-handover action.
        self.assertEqual(collision['latency_ms'], 1680.0)
        self.assertTrue(collision['acceptance_basis'])

    def test_residual_policy_seats_contested_only_after_higher_claims(self):
        settings = {**load_settings(), 'dispatch_quota': 4}
        desk = self._desk(settings)
        card = desk.search(load_shift_scenario()['query'], 'reader')['dispatch_card']
        self.assertEqual(card['shift']['occupied'], 4)
        collision = {line['identifier']: line for line in card['lines']}['dock-collision']
        self.assertTrue(collision['occupies_quota'])
        self.assertEqual(collision['quota_position'], 4)

    def test_never_policy_excludes_contested_from_quota_even_with_room(self):
        settings = {**load_settings(), 'dispatch_quota': 4,
                    'contested_unverified_quota': CONTESTED_NEVER}
        desk = self._desk(settings)
        card = desk.search(load_shift_scenario()['query'], 'reader')['dispatch_card']
        collision = {line['identifier']: line for line in card['lines']}['dock-collision']
        self.assertEqual(collision['dispatch_status'], 'quota_excluded_by_policy')
        self.assertFalse(collision['occupies_quota'])
        self.assertIn('contested_policy_never', collision['basis_codes'])

    def test_request_quota_overrides_policy(self):
        desk = self._desk(load_settings())
        query = dict(load_shift_scenario()['query'], quota=0)
        card = desk.search(query, 'reader')['dispatch_card']
        self.assertEqual(card['shift']['quota'], 0)
        self.assertEqual(card['shift']['occupied'], 0)
        self.assertTrue(all(not line['occupies_quota'] for line in card['lines']))

    def test_classify_risk_guard(self):
        policy = type('P', (), {'risk_high_ms': 500.0, 'risk_low_ms': 250.0})()
        self.assertEqual(classify_risk(1.0, True, policy), RISK_DEFAULT)
        self.assertEqual(classify_risk(1.0, False, policy), RISK_LOW)
        self.assertEqual(classify_risk(220.0, True, policy), RISK_DEFAULT)
        self.assertEqual(classify_risk(600.0, False, policy), 'high')


class ReversalLedger(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.ledger = MaintenanceLedger(Path(self.folder.name) / 'rev.sqlite3')
        self.features = AlarmLatencyObservations(load_settings())
        self.scenario = load_shift_scenario()
        self.entries = tuple(AlarmManualsEntry.read(row)
                             for row in self.scenario['catalog']['changes'])
        with self.ledger.transaction(writing=True) as tx:
            self.features.append(tx, self.scenario['observations'])

    def _reversal(self, expected=0, effective=T_REV, **overrides):
        row = dict(self.scenario['reversal']['rows'][0])
        row.update(overrides)
        doc = {'expected_generation': expected, 'effective_at': effective, 'rows': [row]}
        with self.ledger.transaction(writing=True) as tx:
            return self.features.append_reversals(tx, doc)

    def test_reversal_is_versioned_and_time_bounded(self):
        feed = self._reversal()
        self.assertEqual(feed['stored'], 1)
        self.assertEqual(feed['rejected'], [])
        with self.ledger.transaction() as tx:
            marker_before, records_before = self.features.reversals_at(tx, T_REV - 1)
            marker_after, records_after = self.features.reversals_at(tx, T_REV)
        self.assertEqual(marker_before['generation'], 0)
        self.assertEqual(records_before, ())
        self.assertEqual(marker_after['generation'], 1)
        self.assertEqual(records_after[0].reason, self.scenario['reversal']['rows'][0]['reason'])

    def test_reversed_key_is_skipped_in_later_feature(self):
        self._reversal()
        with self.ledger.transaction() as tx:
            _, records = self.features.reversals_at(tx, T2)
            _, values, histories = self.features.at_with_history(tx, self.entries, T2, records)
        collision = values['dock-collision']
        self.assertAlmostEqual(collision.value, 1680.0)
        self.assertIsNone(collision.reason)
        gateway_keys = [row.unique_key for row in histories['dock-collision'] if row.origin == 'gateway']
        self.assertEqual(len(gateway_keys), 1)

    def test_unknown_target_and_conflicting_reversal_are_quarantined(self):
        # A quarantined document still opens the next edition generation.
        unknown = self._reversal(identifier='dock-ghost')
        self.assertEqual(unknown['rejected'][0]['reason'], 'observation_not_found')
        first = self._reversal(expected=1)
        self.assertEqual(first['edition']['generation'], 2)
        self.assertEqual(first['stored'], 1)
        conflict = self._reversal(expected=2, effective=T_REV + 1,
                                 reason='另一个冲正缘由')
        self.assertEqual(conflict['rejected'][0]['reason'], 'conflicting_reversal')
        with self.ledger.transaction() as tx:
            _, records = self.features.reversals_at(tx, T_REV + 10)
        self.assertEqual(len(records), 1)
        self.assertIn('网关时钟漂移', records[0].reason)

    def test_identical_reversal_retry_is_idempotent(self):
        first = self._reversal()
        retry_doc = dict(self.scenario['reversal'], expected_generation=first['edition']['generation'])
        with self.ledger.transaction(writing=True) as tx:
            retry = self.features.append_reversals(tx, retry_doc)
        self.assertEqual(retry['edition']['generation'], first['edition']['generation'])
        self.assertEqual(retry['stored'], 1)


class DispatchCardHttp(unittest.TestCase):
    def test_http_card_readback_and_admin_route(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        desk = MaintenanceDesk(Path(folder.name) / 'http.sqlite3', load_settings(), lambda: T3)
        walk = shift_walkthrough(desk)
        with Service(('127.0.0.1', 0), desk, 'terminal-operator', {'staff': 'staff-roster-demo'}) as service:
            thread = Thread(target=service.serve_forever, args=(0.01,), daemon=True)
            thread.start()
            try:
                site = 'http://127.0.0.1:' + str(service.server_port)
                status, card = ask(site, '/api/maintenance/dispatch-card?request_id=shift-card-1')
                self.assertEqual(status, 200)
                self.assertEqual(card, walk['card1'])
                status404, body = ask(site, '/api/maintenance/dispatch-card?request_id=nope')
                self.assertEqual(status404, 404)
                self.assertEqual(body['error'], 'dispatch_card_missing')
                status_routes, routes = ask(site, '/routes', token='terminal-operator')
                self.assertEqual(status_routes, 200)
                self.assertIn('POST /api/admin/reversals', routes['routes'])
                status_admin, _ = ask(site, '/api/admin/editions', token='terminal-operator')
                self.assertEqual(status_admin, 200)
            finally:
                service.shutdown()
                thread.join(timeout=2)

    def test_cli_shift_demo_runs(self):
        command = [sys.executable, '-m', 'bikedock', 'demo', '--shift']
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
        proc = subprocess.run(command, capture_output=True, text=True, env=env, timeout=20, cwd=str(ROOT))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertTrue(data['readback_verbatim'])
        self.assertEqual(data['card1']['card_id'], 'DC-shift-card-1')


class OrdinaryRegisterGetsCard(unittest.TestCase):
    def test_standard_sample_search_carries_dispatch_card(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        data = load_scenario()
        desk = MaintenanceDesk(Path(folder.name) / 'ordinary.sqlite3', load_settings(),
                               lambda: data['query']['at'])
        self.assertTrue(stage_initial(desk, data))
        result = desk.search(data['query'], 'reader')
        card = result['dispatch_card']
        self.assertEqual([line['identifier'] for line in card['lines']],
                         [item['identifier'] for item in result['work_items']])
        self.assertTrue(all(line['acceptance_basis'] for line in card['lines']))
        # Retry returns the same receipt and a single stored card.
        again = desk.search(data['query'], 'reader')
        self.assertEqual(again, result)
        with desk.ledger.transaction() as tx:
            self.assertEqual(tx.sql.execute('SELECT COUNT(*) FROM dispatch_cards').fetchone()[0], 1)


if __name__ == '__main__':
    unittest.main()
