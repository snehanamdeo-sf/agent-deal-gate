"""Load a deal trail. Speaker role comes from metadata, never from the text."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROLES = ("buyer", "seller", "partner", "unknown")


@dataclass(frozen=True)
class Turn:
    turn_id: str
    doc_id: str
    kind: str
    date: date
    speaker: str
    role: str
    text: str


@dataclass(frozen=True)
class Deal:
    deal_id: str
    name: str
    as_of: date
    docs: list[dict]
    turns: dict[str, Turn]


def load_deal(path: Path) -> Deal:
    raw = json.loads(path.read_text())
    turns: dict[str, Turn] = {}
    for doc in raw["docs"]:
        d = date.fromisoformat(doc["date"])
        for t in doc["turns"]:
            role = t["role"] if t["role"] in ROLES else "unknown"
            if t["turn_id"] in turns:
                raise ValueError(f"{path.name}: duplicate turn id {t['turn_id']}")
            turns[t["turn_id"]] = Turn(t["turn_id"], doc["doc_id"], doc["kind"], d, t["speaker"], role, t["text"])
    return Deal(raw["deal_id"], raw["name"], date.fromisoformat(raw["as_of"]), raw["docs"], turns)


def load_deals(folder: Path) -> list[Deal]:
    return [load_deal(p) for p in sorted(folder.glob("*.json"))]
