from dataclasses import asdict, dataclass

from protocol import Problem, decode, encode
from score.mapping import KeyBinding


@dataclass(frozen=True)
class Revision:
    revision_id: str
    draft_id: str
    mapping: dict[str, KeyBinding]


def initialize_revisions(db):
    db.execute('''CREATE TABLE IF NOT EXISTS revisions (
        revision_id TEXT PRIMARY KEY, draft_id TEXT NOT NULL, mapping TEXT NOT NULL
    )''')


def record_revision(db, revision):
    db.execute('INSERT INTO revisions VALUES (?, ?, ?)', (
        revision.revision_id, revision.draft_id,
        encode({key: asdict(binding) for key, binding in revision.mapping.items()}),
    ))
    return revision


def get_revision(db, revision_id, *, required=True):
    row = db.execute('SELECT * FROM revisions WHERE revision_id = ?', (revision_id,)).fetchone()
    if row is None:
        if required:
            raise Problem(404, 'revision_not_found', 'Unknown published revision')
        return None
    mapping = {key: KeyBinding(**item) for key, item in decode(row['mapping']).items()}
    return Revision(row['revision_id'], row['draft_id'], mapping)
