from dataclasses import asdict, dataclass, field

from protocol import Problem, decode, encode
from review.summary import PartSummary
from review.timeline import TimelineEntry


@dataclass(frozen=True)
class ReviewSheet:
    close_id: str
    round_id: str
    console_id: str
    revision_id: str
    timeline: list[TimelineEntry]
    parts: list[PartSummary]
    unheard_touches: list[str] = field(default_factory=list)


def initialize_archive(db):
    db.execute('''CREATE TABLE IF NOT EXISTS close_requests (
        close_id TEXT PRIMARY KEY, round_id TEXT NOT NULL REFERENCES rounds(round_id)
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS reviews (
        close_id TEXT PRIMARY KEY REFERENCES close_requests(close_id),
        round_id TEXT NOT NULL UNIQUE REFERENCES rounds(round_id), result TEXT NOT NULL
    )''')


def claim_close_id(db, close_id, round_id):
    row = db.execute('SELECT round_id FROM close_requests WHERE close_id = ?', (close_id,)).fetchone()
    if row is None:
        db.execute('INSERT INTO close_requests VALUES (?, ?)', (close_id, round_id))
    elif row['round_id'] != round_id:
        raise Problem(409, 'close_id_conflict', 'Close ID belongs to a different round')


def seal_review(db, sheet, *, solo=False):
    result = asdict(sheet)
    if not solo:
        for entry in result['timeline']:
            entry.pop('segment_no', None)
        result.pop('unheard_touches', None)
    db.execute('INSERT INTO reviews VALUES (?, ?, ?)', (sheet.close_id, sheet.round_id, encode(result)))
    return result


def read_review(db, close_id, *, required=True):
    row = db.execute('SELECT result FROM reviews WHERE close_id = ?', (close_id,)).fetchone()
    if row is None:
        if required:
            raise Problem(404, 'review_not_found', 'No sealed review for this close ID')
        return None
    return decode(row['result'])
