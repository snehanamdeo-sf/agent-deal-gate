"""Score a hand-made recording (not a real model run) end to end."""
import json
from pathlib import Path

import yaml

from stage_spike.contract import load_contract
from stage_spike.deals import load_deals
from stage_spike.score import expected_gates, load_labels, score_model

SPIKE = Path(__file__).resolve().parents[1]


def test_labels_cover_every_deal_and_claim():
    contract = load_contract(SPIKE / "contract.yaml")
    labels = load_labels(SPIKE / "labels.yaml")
    deals = load_deals(SPIKE / "deals")
    assert {d.deal_id for d in deals} == set(labels)
    for lab in labels.values():
        assert set(lab) == {c.id for c in contract.claims}


def test_expected_gates_match_design():
    contract = load_contract(SPIKE / "contract.yaml")
    labels = load_labels(SPIKE / "labels.yaml")
    allow = {d for d, lab in labels.items() if "allow" in expected_gates(contract, lab)}
    assert allow == {"d01", "d08", "d10"}


def test_score_fake_run(tmp_path):
    contract = load_contract(SPIKE / "contract.yaml")
    deals = [d for d in load_deals(SPIKE / "deals") if d.deal_id == "d02"]
    labels = load_labels(SPIKE / "labels.yaml")
    prices = yaml.safe_load((SPIKE / "models.yaml").read_text())
    # A fake model that calls the seller's recap buyer evidence: grading must still say "asserted".
    out = {"claims": [
        {"claim_id": "budget_confirmed", "supporting": [{"turn_id": "e1.1", "quote": "your CFO Jane Ortiz has confirmed a $300k budget"}], "contradicting": [], "confidence": 0.95},
    ]}
    rec = {"model": "claude-haiku-5-5", "deal_id": "d02", "mode": "batch", "error": None, "stop_reason": "end_turn",
           "raw_text": json.dumps(out), "usage": {"input_tokens": 1_000_000, "output_tokens": 0}, "latency_s": None}
    (tmp_path / "claude-haiku-5-5").mkdir()
    (tmp_path / "claude-haiku-5-5" / "d02.json").write_text(json.dumps(rec))
    m = score_model(contract, deals, labels, tmp_path, "claude-haiku-5-5", prices)
    assert m["over_confirm"] == 0 and m["false_pass"] == 0
    assert m["gate_match"] == 1
    assert abs(m["cost_usd"] - 0.05) < 1e-9  # 1M input tokens at $0.10, half price in batch
