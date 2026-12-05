from dataclasses import dataclass

from review.timeline import TimelineEntry


@dataclass(frozen=True)
class PartSummary:
    part: str
    voices: int
    by_reason: dict[str, int]


def summarize_parts(timeline: list[TimelineEntry], configured_parts):
    totals = {part: {'key_release': 0, 'pedal_up': 0} for part in sorted(configured_parts)}
    for entry in timeline:
        # Reconciliation has paired every end with exactly one original start.
        if entry.kind == 'end':
            counts = totals[entry.part]
            counts[entry.reason] = counts.get(entry.reason, 0) + 1
    return [PartSummary(part, sum(counts.values()), counts) for part, counts in totals.items()]
