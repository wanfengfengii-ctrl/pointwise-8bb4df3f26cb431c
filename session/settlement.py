from console.history import list_actions
from console.store import console_transaction
from protocol import Problem, text
from review.archive import ReviewSheet, claim_close_id, read_review, seal_review
from review.reconcile import reconcile_round
from review.summary import summarize_parts
from review.timeline import build_timeline
from score.catalog import get_revision
from session.rounds import mark_closed, require_open_round


def close(database, round_id, close_id, fetch_snapshot):
    text(round_id, 'round_id')
    text(close_id, 'close_id')
    blocked = None
    with console_transaction(database, write=True) as db:
        existing = read_review(db, close_id, required=False)
        if existing is not None:
            if existing['round_id'] != round_id:
                raise Problem(409, 'close_id_conflict', 'Close ID belongs to a different round')
            return existing

        binding = require_open_round(db, round_id)
        claim_close_id(db, close_id, round_id)
        actions = list_actions(db, round_id)
        revision = get_revision(db, binding.revision_id)
        snapshot = fetch_snapshot(round_id)
        try:
            reconciliation = reconcile_round(round_id, actions, snapshot, revision.mapping)
        except Problem as error:
            if error.code != 'unfinished_round':
                raise
            blocked = error
        else:
            timeline = build_timeline(reconciliation)
            parts = summarize_parts(timeline, {item.part for item in revision.mapping.values()})
            result = seal_review(db, ReviewSheet(close_id, round_id, binding.console_id,
                                                binding.revision_id, timeline, parts,
                                                list(reconciliation.unheard_touches)),
                                 solo=binding.solo_low_key is not None)
            mark_closed(db, round_id)
            return result

    raise blocked
