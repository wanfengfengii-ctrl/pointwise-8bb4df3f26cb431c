from dataclasses import dataclass

from review.reconcile import Reconciliation


@dataclass(frozen=True)
class TimelineEntry:
    event_no: int
    kind: str
    touch_id: str
    key: str
    pitch: int
    part: str
    action_id: str
    reason: str | None
    segment_no: int = 1


def build_timeline(reconciliation: Reconciliation):
    return [TimelineEntry(**event) for event in reconciliation.events]
