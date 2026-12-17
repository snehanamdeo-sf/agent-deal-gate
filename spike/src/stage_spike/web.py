"""HTTP endpoint for the gate, deployable as one Vercel Python function (WSGI, stdlib only).

    GET  /api/check?deal=d03[&model=claude-haiku-5-5]   replay a recorded run. Free, no key.
    POST /api/check?deal=d03                             live: one model call. Guarded, see below.
    GET  /                                               what this endpoint can do

Live calls spend the owner's Anthropic credit, so all of these must hold, or the
request is refused before any network call:
  - env GATE_LIVE is "1" (set it per environment in Vercel; leave it off for previews)
  - env GATE_TOKEN is set and the caller sends `Authorization: Bearer <GATE_TOKEN>`
  - env ANTHROPIC_API_KEY is set (use a key from a workspace with a low spend limit)
The model is fixed by env GATE_MODEL (default: the cheapest in models.yaml), never by the caller.
A failed or unusable model answer fails closed, exactly like the spike.
"""
from __future__ import annotations

import hmac
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs

import yaml

from .contract import Contract, load_contract
from .deals import load_deal
from .grading import evaluate_deal
from .llm import load_output
from .prompt import request_params

API_URL = "https://api.anthropic.com/v1/messages"
DEAL_ID = re.compile(r"^d\d{2}$")
LIVE_TIMEOUT_S = 50  # under vercel.json maxDuration (60), so we answer before Vercel kills us


def _root() -> Path:
    # Vercel runs from the project root (spike/); locally the package sits in spike/src/.
    for cand in (Path.cwd(), Path(__file__).resolve().parents[2]):
        if (cand / "contract.yaml").is_file():
            return cand
    raise RuntimeError("cannot find contract.yaml")


ROOT = _root()
CONTRACT: Contract = load_contract(ROOT / "contract.yaml")
MODELS: dict = yaml.safe_load((ROOT / "models.yaml").read_text())["models"]
DEALS = sorted(p.stem for p in (ROOT / "deals").glob("*.json"))
DEFAULT_MODEL = min(MODELS, key=lambda m: MODELS[m]["output_usd_per_mtok"])


def _reply(start_response, status: str, body: dict):
    data = json.dumps(body, indent=2).encode()
    start_response(status, [("Content-Type", "application/json"), ("Cache-Control", "no-store"),
                            ("Content-Length", str(len(data)))])
    return [data]


def _decision(deal, output: dict | None, source: dict) -> dict:
    decision, results = evaluate_deal(CONTRACT, deal, output)
    return {
        "deal": deal.deal_id, "name": deal.name, "gate": decision, "contract_version": CONTRACT.version,
        "source": source,
        "claims": {cid: {"grade": r.grade, "verdict": r.verdict, "contradicted": r.contradicted,
                         "evidence": [f"{e['turn_id']} ({e['role']})" for e in r.evidence]}
                   for cid, r in results.items()},
    }


def live_refusal(env: dict, auth_header: str) -> str | None:
    """Why a live call is refused, or None if allowed. Pure, so it is unit-tested."""
    if env.get("GATE_LIVE") != "1":
        return "live mode is off in this environment (GATE_LIVE != 1)"
    token = env.get("GATE_TOKEN", "")
    if len(token) < 16:
        return "GATE_TOKEN is not set (or shorter than 16 chars) in this environment"
    if not hmac.compare_digest(auth_header.encode(), f"Bearer {token}".encode()):
        return "missing or wrong Authorization: Bearer token"
    if not env.get("ANTHROPIC_API_KEY"):
        return "ANTHROPIC_API_KEY is not set in this environment"
    return None


def call_model(deal, model: str, api_key: str, urlopen=urllib.request.urlopen) -> dict:
    """One Messages API call with stdlib HTTP; returns a record shaped like runs/<model>/<deal>.json."""
    params = request_params(CONTRACT, deal, model, MODELS[model]["effort"])
    req = urllib.request.Request(API_URL, data=json.dumps(params).encode(), method="POST", headers={
        "x-api-key": api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    start = time.monotonic()
    try:
        with urlopen(req, timeout=LIVE_TIMEOUT_S) as r:
            msg = json.loads(r.read())
    except (OSError, ValueError) as e:  # HTTP errors, timeouts, bad JSON: fail closed
        code = getattr(e, "code", None)
        return {"error": f"{code or type(e).__name__}", "raw_text": "", "stop_reason": None, "usage": None}
    text = next((b.get("text", "") for b in msg.get("content", []) if b.get("type") == "text"), "")
    return {"error": None, "raw_text": text, "stop_reason": msg.get("stop_reason"), "usage": msg.get("usage"),
            "latency_s": round(time.monotonic() - start, 2)}


def app(environ, start_response):
    path = environ.get("PATH_INFO", "/").rstrip("/") or "/"
    method = environ.get("REQUEST_METHOD", "GET")
    q = {k: v[0] for k, v in parse_qs(environ.get("QUERY_STRING", "")).items()}

    if path in ("/", "/api"):
        return _reply(start_response, "200 OK", {
            "replay": "GET /api/check?deal=d01..d10[&model=...]  (free, recorded runs)",
            "live": "POST /api/check?deal=d03 with Authorization: Bearer <GATE_TOKEN> (guarded)",
            "deals": DEALS, "models": list(MODELS), "live_enabled": os.environ.get("GATE_LIVE") == "1",
            "env": os.environ.get("VERCEL_ENV", "local")})
    if path != "/api/check":
        return _reply(start_response, "404 Not Found", {"error": "unknown path"})

    deal_id = q.get("deal", "")
    if not DEAL_ID.match(deal_id) or deal_id not in DEALS:
        return _reply(start_response, "400 Bad Request", {"error": f"deal must be one of {DEALS}"})
    deal = load_deal(ROOT / "deals" / f"{deal_id}.json")

    if method == "GET":
        model = q.get("model", DEFAULT_MODEL)
        if model not in MODELS:
            return _reply(start_response, "400 Bad Request", {"error": f"model must be one of {list(MODELS)}"})
        rec = json.loads((ROOT / "runs" / model / f"{deal_id}.json").read_text())
        return _reply(start_response, "200 OK", _decision(deal, load_output(rec), {"mode": "replay", "model": model}))

    if method == "POST":
        why = live_refusal(dict(os.environ), environ.get("HTTP_AUTHORIZATION", ""))
        if why:
            print(f"live refused: {why}")  # shows in Vercel's runtime logs
            return _reply(start_response, "403 Forbidden", {"error": why})
        model = os.environ.get("GATE_MODEL", DEFAULT_MODEL)
        if model not in MODELS:
            return _reply(start_response, "500 Internal Server Error", {"error": f"GATE_MODEL {model} not in models.yaml"})
        rec = call_model(deal, model, os.environ["ANTHROPIC_API_KEY"])
        print(f"live {deal_id} {model} error={rec['error']} stop={rec['stop_reason']} usage={rec['usage']}")
        return _reply(start_response, "200 OK", _decision(deal, load_output(rec), {
            "mode": "live", "model": model, "error": rec["error"], "usage": rec["usage"],
            "latency_s": rec.get("latency_s")}))

    return _reply(start_response, "405 Method Not Allowed", {"error": "use GET (replay) or POST (live)"})
