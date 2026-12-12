"""Data quality bookkeeping shared by every stage. KAN-13 turns this into the run report."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field


@dataclass
class Quality:
    records_read: int = 0
    accepted: Counter = field(default_factory=Counter)  # kind -> records that passed ingest
    current: Counter = field(default_factory=Counter)  # kind -> current (not ceased) records
    quarantined: Counter = field(default_factory=Counter)  # reason -> count
    fixed: Counter = field(default_factory=Counter)
    dropped: Counter = field(default_factory=Counter)
    warnings: Counter = field(default_factory=Counter)
    ceased_excluded: Counter = field(default_factory=Counter)  # kind -> count
    corporate_edges: Counter = field(default_factory=Counter)  # outcome -> count
    resolution: Counter = field(default_factory=Counter)  # chain-walk outcomes
    max_depth: int = 0  # deepest level reached by any company's walk
    quarantine: list[dict] = field(default_factory=list)  # the quarantined records themselves

    def quarantine_record(self, reason: str, line: int | None, raw: str, detail: str = "") -> None:
        self.quarantined[reason] += 1
        self.quarantine.append({"reason": reason, "line": line, "detail": detail, "raw": raw})
