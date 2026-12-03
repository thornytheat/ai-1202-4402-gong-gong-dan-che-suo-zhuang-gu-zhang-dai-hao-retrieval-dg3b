from dataclasses import replace

from ..storage import Problem, fingerprint
from .arbitration import allocate, build_evidence
from .contracts import DispatchCard, DispatchLine, DispatchPolicy


class DispatchBoard:
    """Builds the shift dispatch card for one retrieval decision.

    The card is frozen at issue time and stored in its own table so that later
    edition changes, late observations or measurement reversals never alter
    a card already handed to the patrol inspector.  New decisions consume the
    current register through the same evidence pipeline.
    """

    def __init__(self, settings):
        self.settings = settings

    def effective_quota(self, report, policy):
        requested = report.get('quota')
        if requested is None:
            return policy.quota
        return max(0, int(requested))

    def issue(self, station_book_transaction, *, fitter, report, patrol_selection, values,
              histories, reversals, at, now, binding):
        policy = DispatchPolicy.from_settings(self.settings)
        handover_at = report.get('handover_at')
        if handover_at is None:
            handover_at = at + policy.handover_seconds
        if handover_at < at:
            raise Problem('invalid_handover', 'handover_at must not precede the decision time', 422)
        quota = self.effective_quota(report, policy)
        # A request-level quota override is the effective shift capacity for this card.
        policy = replace(policy, quota=quota)
        reversal_index = {record.target_key: record for record in reversals}

        evidence_queue = []
        for queue_position, line in enumerate(patrol_selection.lines, start=1):
            feature = values[line.candidate.fault_code]
            history = histories.get(line.candidate.fault_code, ())
            evidence = build_evidence(queue_position=queue_position, candidate=line.candidate,
                                      feature=feature, history=history, at=at, policy=policy,
                                      raw_settings=self.settings, reversal_index=reversal_index)
            evidence_queue.append((queue_position, evidence))

        allocations, seated, held = allocate(evidence_queue, policy)

        lines = []
        for queue_position, line in enumerate(patrol_selection.lines, start=1):
            identifier = line.candidate.fault_code
            allocation = allocations[identifier]
            entry = line.candidate.entry
            lines.append(DispatchLine(
                position=queue_position, queue_position=queue_position, identifier=identifier,
                title=entry.inspection_title, station=entry.patrol_station, category=entry.controller_family,
                source=entry.source, roster=entry.maintenance_roster,
                controller_rev=entry.controller_generation, quantity=line.quantity,
                capacity=entry.check_places, valid_until=entry.valid_until,
                status=allocation.status, occupies_quota=allocation.occupies_quota,
                quota_position=allocation.quota_position, deadline_at=handover_at,
                evidence=allocation.evidence))

        card_id = 'DC-' + report['request_id']
        card = DispatchCard(
            card_id=card_id, request_id=report['request_id'], subject=report['subject'], actor=fitter,
            issued_at=now, as_of=at, handover_at=handover_at, quota=quota, occupied=len(seated),
            rule=policy.contested_policy, status='dispatch_ready', lines=tuple(lines), seated=seated,
            held=held, reversals_applied=tuple(record.describe() for record in reversals),
            policy=policy, binding=binding)
        payload = card.describe()
        digest = fingerprint(payload)
        sealed = replace(card, digest=digest)
        sealed_payload = sealed.describe()
        station_book_transaction.save_dispatch_card(fitter, card_id, report['request_id'], digest,
                                                     sealed_payload, now)
        return sealed_payload

    def read(self, station_book_transaction, fitter, request_id=None, card_id=None):
        if not request_id and not card_id:
            raise Problem('invalid_request_id', 'card readback requires request_id or card_id', 400)
        stored = station_book_transaction.dispatch_card(fitter, card_id=card_id, request_id=request_id)
        if stored is None:
            raise Problem('dispatch_card_missing', 'no dispatch card for the current reader', 404)
        return stored[1]
