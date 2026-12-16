"""Pure functions: grounding, evidence grade, claim verdict, gate decision.

No model calls here. Everything a model returns is checked against the
stored trail before it can count.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .contract import Claim, Contract, grade_rank
from .deals import Deal, Turn

UNSURE_LOW, UNSURE_HIGH = 0.35, 0.65  # abstain band on model confidence


def _norm(s: str) -> str:
    s = s.lower().replace("’", "'").replace("“", '"').replace("”", '"')
    s = re.sub(r"\s+", " ", s).strip()
    return s.strip(" .,;:\"'")


def grounded(deal: Deal, turn_id: str, quote: str) -> Turn | None:
    """Return the turn if the quote is a verbatim substring of it, else None."""
    turn = deal.turns.get(turn_id)
    q = _norm(quote)
    if turn is None or len(q) < 3:
        return None
    return turn if q in _norm(turn.text) else None


@dataclass
class ClaimResult:
    claim_id: str
    grade: str
    verdict: str  # pass | fail | unsure
    contradicted: bool = False
    evidence: list[dict] = field(default_factory=list)
    dropped: int = 0  # model citations that failed grounding


def grade_claim(claim: Claim, deal: Deal, model_claim: dict | None) -> ClaimResult:
    if model_claim is None:  # missing, refused or unparseable: fail closed
        return ClaimResult(claim.id, "none", "fail")
    dropped = 0
    support: list[Turn] = []
    for item in model_claim.get("supporting", []):
        t = grounded(deal, item.get("turn_id", ""), item.get("quote", ""))
        if t is None:
            dropped += 1
        elif (deal.as_of - t.date).days <= claim.freshness_days:
            support.append(t)
    contra: list[Turn] = []
    for item in model_claim.get("contradicting", []):
        t = grounded(deal, item.get("turn_id", ""), item.get("quote", ""))
        if t is None:
            dropped += 1
        else:
            contra.append(t)

    if any(t.role == "buyer" for t in support):
        grade = "confirmed"
    elif support:
        grade = "asserted"
    else:
        grade = "none"

    contradicted = False
    buyer_support = [t for t in support if t.role == "buyer"]
    if buyer_support and contra:
        # Only the buyer can withdraw a buyer claim, and a later seller note
        # can't revive it: compare against the latest *buyer* support only.
        latest_buyer = max(t.date for t in buyer_support)
        if any(t.date >= latest_buyer and t.role == "buyer" for t in contra):
            contradicted, grade = True, "none"

    verdict = "pass" if grade_rank(grade) >= grade_rank(claim.min_grade) else "fail"
    conf = float(model_claim.get("confidence", 0.0))
    if UNSURE_LOW <= conf < UNSURE_HIGH:
        verdict = "unsure"
    evidence = [{"turn_id": t.turn_id, "role": t.role, "date": t.date.isoformat()} for t in support]
    return ClaimResult(claim.id, grade, verdict, contradicted, evidence, dropped)


def gate(contract: Contract, results: dict[str, ClaimResult]) -> str:
    required = [results[c.id] for c in contract.claims if c.gate == "required"]
    if any(r.verdict == "fail" for r in required):
        return "block"
    if any(r.verdict == "unsure" for r in required):
        return "ask_lead"
    return "allow"


def evaluate_deal(contract: Contract, deal: Deal, model_output: dict | None) -> tuple[str, dict[str, ClaimResult]]:
    by_id = {}
    for mc in (model_output or {}).get("claims", []):
        by_id.setdefault(mc.get("claim_id"), mc)
    results = {c.id: grade_claim(c, deal, by_id.get(c.id)) for c in contract.claims}
    return gate(contract, results), results
