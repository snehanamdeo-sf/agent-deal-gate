"""CLI: python -m stage_spike {run,score,check}."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

from .contract import load_contract
from .deals import load_deal, load_deals
from .grading import evaluate_deal
from .llm import load_output, run_batch, run_sync
from .score import load_labels, markdown_table, score_model

ROOT = Path(__file__).resolve().parents[2]  # spike/


def main() -> None:
    ap = argparse.ArgumentParser(prog="stage_spike")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="call a model on every deal and record the responses (costs money)")
    r.add_argument("--model", required=True)
    r.add_argument("--batch", action="store_true", help="use the Batch API (half price, slower)")
    s = sub.add_parser("score", help="score recorded runs against labels (free)")
    s.add_argument("--runs", default=str(ROOT / "runs"))
    s.add_argument("--json", action="store_true")
    c = sub.add_parser("check", help="show the gate decision for one deal from a recorded run")
    c.add_argument("deal_id")
    c.add_argument("--model", required=True)
    c.add_argument("--runs", default=str(ROOT / "runs"))
    a = ap.parse_args()

    contract = load_contract(ROOT / "contract.yaml")
    prices = yaml.safe_load((ROOT / "models.yaml").read_text())
    if a.cmd == "run":
        if a.model not in prices["models"]:
            raise SystemExit(f"unknown model {a.model}; add it to models.yaml")
        deals = load_deals(ROOT / "deals")
        effort = prices["models"][a.model]["effort"]
        (run_batch if a.batch else run_sync)(contract, deals, a.model, effort, ROOT / "runs")
    elif a.cmd == "score":
        runs = Path(a.runs)
        deals, labels = load_deals(ROOT / "deals"), load_labels(ROOT / "labels.yaml")
        models = [m for m in prices["models"] if (runs / m).is_dir()]
        if not models:
            raise SystemExit(f"no recorded runs under {runs}")
        results = {m: score_model(contract, deals, labels, runs, m, prices) for m in models}
        if a.json:
            print(json.dumps(results, indent=2))
        else:
            print(markdown_table(results))
    else:
        deal = load_deal(ROOT / "deals" / f"{a.deal_id}.json")
        rec = json.loads((Path(a.runs) / a.model / f"{a.deal_id}.json").read_text())
        decision, results = evaluate_deal(contract, deal, load_output(rec))
        print(f"{deal.deal_id} {deal.name}\ngate: {decision}  (contract {contract.version})")
        for cid, res in results.items():
            mark = "contradicted" if res.contradicted else ""
            ev = ", ".join(f"{e['turn_id']}({e['role']})" for e in res.evidence) or "-"
            print(f"  {cid:24} {res.verdict:6} {res.grade:9} {mark:12} evidence: {ev}")


if __name__ == "__main__":
    main()
