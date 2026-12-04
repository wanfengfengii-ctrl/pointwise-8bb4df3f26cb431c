from dataclasses import dataclass

from protocol import Problem, decode, encode, text


@dataclass(frozen=True)
class Draft:
    draft_id: str
    rows: list


def initialize_drafts(db):
    db.execute('''CREATE TABLE IF NOT EXISTS drafts (
        draft_id TEXT PRIMARY KEY, rows_json TEXT NOT NULL
    )''')


def save_draft(db, draft_id, rows):
    text(draft_id, 'draft_id')
    if not isinstance(rows, list):
        raise Problem(422, 'invalid_mapping', 'Draft rows must be an array')
    db.execute('''INSERT INTO drafts VALUES (?, ?)
        ON CONFLICT(draft_id) DO UPDATE SET rows_json = excluded.rows_json''',
               (draft_id, encode(rows)))
    return Draft(draft_id, rows)


def load_draft(db, draft_id):
    row = db.execute('SELECT rows_json FROM drafts WHERE draft_id = ?', (draft_id,)).fetchone()
    if row is None:
        raise Problem(404, 'draft_not_found', 'Unknown draft')
    return Draft(draft_id, decode(row['rows_json']))
