from dataclasses import dataclass

from protocol import Problem


@dataclass(frozen=True)
class KeyBinding:
    key: str
    pitch: int
    part: str


def compile_mapping(rows):
    if not isinstance(rows, list) or not rows:
        raise Problem(422, 'invalid_mapping', 'A score needs at least one key row')
    mapping = {}
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict) or row.keys() != {'key', 'pitch', 'part'}:
            raise Problem(422, 'invalid_mapping', f'Incomplete or invalid score row {index}')
        key, pitch, part = row['key'], row['pitch'], row['part']
        if not isinstance(key, str) or not key.strip():
            raise Problem(422, 'invalid_mapping', f'Empty key in row {index}')
        if key in mapping:
            raise Problem(422, 'duplicate_key', f'Duplicate key {key} in row {index}')
        if type(pitch) is not int or not 0 <= pitch <= 127:
            raise Problem(422, 'invalid_mapping', f'Invalid semitone number in row {index}')
        if not isinstance(part, str) or not part.strip():
            raise Problem(422, 'invalid_mapping', f'Empty part in row {index}')
        mapping[key] = KeyBinding(key, pitch, part)
    return mapping


def lookup_key(mapping, key):
    try:
        return mapping[key]
    except KeyError:
        raise Problem(422, 'unknown_key', f'Key {key} is absent from the fixed score') from None
