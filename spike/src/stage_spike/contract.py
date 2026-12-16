"""Load the stage contract (claims and their sales-editable thresholds)."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

GRADES = ("none", "asserted", "confirmed")
GATES = ("required", "coach")


def grade_rank(grade: str) -> int:
    return GRADES.index(grade)


@dataclass(frozen=True)
class Claim:
    id: str
    text: str
    gate: str
    min_grade: str
    freshness_days: int


@dataclass(frozen=True)
class Contract:
    version: str
    stage: str
    claims: tuple[Claim, ...]

    def claim(self, claim_id: str) -> Claim:
        for c in self.claims:
            if c.id == claim_id:
                return c
        raise KeyError(claim_id)


def load_contract(path: Path) -> Contract:
    raw = yaml.safe_load(path.read_text())
    claims = []
    for c in raw["claims"]:
        if c["gate"] not in GATES:
            raise ValueError(f"{c['id']}: gate must be one of {GATES}")
        if c["min_grade"] not in GRADES:
            raise ValueError(f"{c['id']}: min_grade must be one of {GRADES}")
        claims.append(Claim(c["id"], c["text"], c["gate"], c["min_grade"], int(c["freshness_days"])))
    ids = [c.id for c in claims]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate claim ids")
    return Contract(str(raw["version"]), raw["stage"], tuple(claims))
