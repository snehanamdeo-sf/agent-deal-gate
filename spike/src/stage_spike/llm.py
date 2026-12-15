"""Call the verifier model, sync or through the Batch API, and record raw responses.

Recordings (runs/<model>/<deal>.json) are the input to scoring, so a run is
paid for once and re-scored for free, and CI never calls the API.
No refusal fallback: the spike measures each model on its own, and the Batch
API rejects `fallbacks`. A refusal is recorded and the deal fails closed.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from .contract import Contract
from .deals import Deal
from .prompt import request_params


def _record(path: Path, **fields) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(fields, indent=2))


def _text(message) -> str:
    return next((b.text for b in message.content if b.type == "text"), "")


def run_sync(contract: Contract, deals: list[Deal], model: str, effort: str, out: Path) -> None:
    import anthropic

    client = anthropic.Anthropic()
    for deal in deals:
        params = request_params(contract, deal, model, effort)
        start = time.monotonic()
        try:
            msg = client.messages.create(**params)
        except anthropic.APIStatusError as e:
            _record(out / model / f"{deal.deal_id}.json", model=model, deal_id=deal.deal_id, mode="sync",
                    error=f"{e.status_code} {e.message}", raw_text="", stop_reason=None, usage=None, latency_s=None)
            continue
        _record(out / model / f"{deal.deal_id}.json", model=model, deal_id=deal.deal_id, mode="sync",
                error=None, raw_text=_text(msg), stop_reason=msg.stop_reason,
                usage={"input_tokens": msg.usage.input_tokens, "output_tokens": msg.usage.output_tokens},
                latency_s=round(time.monotonic() - start, 2), contract_version=contract.version)
        print(f"{model} {deal.deal_id} {msg.stop_reason} {msg.usage.input_tokens}in/{msg.usage.output_tokens}out")


def run_batch(contract: Contract, deals: list[Deal], model: str, effort: str, out: Path, poll_s: int = 30) -> None:
    import anthropic
    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request

    client = anthropic.Anthropic()
    batch = client.messages.batches.create(requests=[
        Request(custom_id=deal.deal_id, params=MessageCreateParamsNonStreaming(**request_params(contract, deal, model, effort)))
        for deal in deals
    ])
    print(f"batch {batch.id} submitted ({len(deals)} requests)")
    while (batch := client.messages.batches.retrieve(batch.id)).processing_status != "ended":
        time.sleep(poll_s)
    for res in client.messages.batches.results(batch.id):
        path = out / model / f"{res.custom_id}.json"
        if res.result.type == "succeeded":
            msg = res.result.message
            _record(path, model=model, deal_id=res.custom_id, mode="batch", error=None, raw_text=_text(msg),
                    stop_reason=msg.stop_reason,
                    usage={"input_tokens": msg.usage.input_tokens, "output_tokens": msg.usage.output_tokens},
                    latency_s=None, contract_version=contract.version)
        else:
            _record(path, model=model, deal_id=res.custom_id, mode="batch", error=res.result.type,
                    raw_text="", stop_reason=None, usage=None, latency_s=None)
    print(f"batch {batch.id} done")


def load_output(record: dict) -> dict | None:
    """Parse a recorded response; anything unusable becomes None (fail closed)."""
    if record.get("error") or record.get("stop_reason") != "end_turn" or not record.get("raw_text"):
        return None
    try:
        return json.loads(record["raw_text"])
    except json.JSONDecodeError:
        return None
