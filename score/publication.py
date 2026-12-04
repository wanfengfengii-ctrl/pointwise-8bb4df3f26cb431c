from console.store import console_transaction
from protocol import Problem, text
from score.catalog import Revision, get_revision, record_revision
from score.drafts import load_draft, save_draft
from score.mapping import compile_mapping


def publish(database, draft_id, revision_id, *, rows=None):
    text(draft_id, 'draft_id')
    text(revision_id, 'revision_id')
    with console_transaction(database, write=True) as db:
        raw = load_draft(db, draft_id).rows if rows is None else rows
        proposed = Revision(revision_id, draft_id, compile_mapping(raw))
        existing = get_revision(db, revision_id, required=False)
        if existing is not None:
            if proposed != existing:
                raise Problem(409, 'revision_conflict', 'Revision already has a fixed score')
            return existing
        if rows is not None:
            save_draft(db, draft_id, rows)
        return record_revision(db, proposed)
