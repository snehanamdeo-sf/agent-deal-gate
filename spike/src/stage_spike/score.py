"""Score recorded runs against gold labels.

Headline metrics, all on the 10-deal spike set:
- over_confirm: claims graded "confirmed" that the label says are not. This is
  the provenance failure the project exists to prevent.
- false_pass: required claims the label fails but the gate passed.
- false_block: required claims the label passes but the gate failed.
- gate_match: deals whose allow/block/ask_lead decision is acceptable.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import yaml

from .contract import Contract, grade_rank
from .deals import Deal
from .grading import evaluate_deal
from .llm import load_output


@dataclass(frozen=True)
class Label:
    grade: str
    ambiguous: bool


def load_labels(path: Path) -> dict[str, dict[str, Label]]:
    raw = yaml.safe_load(path.read_text())
    out: dict[str, dict[str, Label]] = {}
    for deal_id, claims in raw.items():
        if not isinstance(claims, dict):
            continue  # metadata such as `labeler`
        out[deal_id] = {
            cid: Label(v["grade"], bool(v.get("ambiguous"))) if isinstance(v, dict) else Label(v, False)
            for cid, v in claims.items()
        }
    return out


def expected_gates(contract: Contract, labels: dict[str, Label]) -> set[str]:
    """Strict gate from labels, plus the gate if ambiguous required claims go to the lead."""
    def decide(routed: bool) -> str:
        verdicts = []
        for c in contract.claims:
            if c.gate != "required":
                continue
            lab = labels[c.id]
            if routed and lab.ambiguous:
                verdicts.append("unsure")
            else:
                verdicts.append("pass" if grade_rank(lab.grade) >= grade_rank(c.min_grade) else "fail")
        if "fail" in verdicts:
            return "block"
        return "ask_lead" if "unsure" in verdicts else "allow"
    return {decide(False), decide(True)}


def score_model(contract: Contract, deals: list[Deal], labels: dict, runs: Path, model: str, prices: dict) -> dict:
    m = dict(claims=0, grade_exact=0, not_confirmed=0, over_confirm=0, req_label_fail=0, false_pass=0,
             req_label_pass=0, false_block=0, routed=0, deals=0, gate_match=0, dropped_quotes=0,
             unusable=0, input_tokens=0, output_tokens=0, cost_usd=0.0, latency=[])
    rows = []
    for deal in deals:
        path = runs / model / f"{deal.deal_id}.json"
        if not path.exists():
            continue
        rec = json.loads(path.read_text())
        output = load_output(rec)
        m["unusable"] += output is None
        if rec.get("usage"):
            u = rec["usage"]
            m["input_tokens"] += u["input_tokens"]
            m["output_tokens"] += u["output_tokens"]
            disc = prices.get("batch_discount", 1.0) if rec.get("mode") == "batch" else 1.0
            p = prices["models"][model]
            m["cost_usd"] += disc * (u["input_tokens"] * p["input_usd_per_mtok"] + u["output_tokens"] * p["output_usd_per_mtok"]) / 1e6
        if rec.get("latency_s") is not None:
            m["latency"].append(rec["latency_s"])
        gate, results = evaluate_deal(contract, deal, output)
        lab = labels[deal.deal_id]
        m["deals"] += 1
        ok_gates = expected_gates(contract, lab)
        m["gate_match"] += gate in ok_gates
        rows.append((deal.deal_id, gate, "/".join(sorted(ok_gates))))
        for c in contract.claims:
            r, L = results[c.id], lab[c.id]
            m["claims"] += 1
            m["dropped_quotes"] += r.dropped
            m["grade_exact"] += r.grade == L.grade
            if L.grade != "confirmed":
                m["not_confirmed"] += 1
                m["over_confirm"] += r.grade == "confirmed"
            if c.gate != "required":
                continue
            label_pass = grade_rank(L.grade) >= grade_rank(c.min_grade)
            if r.verdict == "unsure":
                m["routed"] += 1
                continue
            if label_pass:
                m["req_label_pass"] += 1
                m["false_block"] += r.verdict == "fail" and not L.ambiguous
            else:
                m["req_label_fail"] += 1
                m["false_pass"] += r.verdict == "pass" and not L.ambiguous
    lat = sorted(m.pop("latency"))
    m["latency_median_s"] = lat[len(lat) // 2] if lat else None
    m["rows"] = rows
    return m


def _pct(n: int, d: int) -> str:
    return f"{n}/{d} ({100 * n / d:.0f}%)" if d else "n/a"


def markdown_table(results: dict[str, dict]) -> str:
    head = "| Model | Over-confirm | False pass (required) | False block (required) | Routed to lead | Gate correct | Grade exact | Quotes dropped | Unusable | Cost | Median latency |"
    lines = [head, "|" + " --- |" * 11]
    for model, m in results.items():
        lat = f"{m['latency_median_s']:.1f} s" if m["latency_median_s"] is not None else "batch"
        lines.append(
            f"| {model} | {_pct(m['over_confirm'], m['not_confirmed'])} | {_pct(m['false_pass'], m['req_label_fail'])} "
            f"| {_pct(m['false_block'], m['req_label_pass'])} | {m['routed']} | {_pct(m['gate_match'], m['deals'])} "
            f"| {_pct(m['grade_exact'], m['claims'])} | {m['dropped_quotes']} | {m['unusable']} | ${m['cost_usd']:.3f} | {lat} |"
        )
    return "\n".join(lines)
