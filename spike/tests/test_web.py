import io
import json
from pathlib import Path

from wsgiref.util import setup_testing_defaults

from stage_spike import web

TOKEN = "t" * 32
LIVE_ENV = {"GATE_LIVE": "1", "GATE_TOKEN": TOKEN, "ANTHROPIC_API_KEY": "sk-test"}


def call(path, qs="", method="GET", auth=None):
    env = {}
    setup_testing_defaults(env)
    env.update(PATH_INFO=path, QUERY_STRING=qs, REQUEST_METHOD=method)
    if auth:
        env["HTTP_AUTHORIZATION"] = auth
    status = []
    body = b"".join(web.app(env, lambda s, h: status.append(s)))
    return status[0], json.loads(body)


def test_replay_returns_gate_decision():
    status, body = call("/api/check", "deal=d03")
    assert status == "200 OK"
    assert body["source"] == {"mode": "replay", "model": web.DEFAULT_MODEL}
    assert body["gate"] in ("allow", "block", "ask_lead")
    assert set(body["claims"]) == {c.id for c in web.CONTRACT.claims}


def test_rejects_unknown_deal_and_model():
    assert call("/api/check", "deal=../contract")[0].startswith("400")
    assert call("/api/check", "deal=d03&model=gpt")[0].startswith("400")


def test_live_is_refused_unless_every_guard_holds():
    good = f"Bearer {TOKEN}"
    assert "GATE_LIVE" in web.live_refusal({}, good)
    assert "GATE_TOKEN" in web.live_refusal({"GATE_LIVE": "1", "GATE_TOKEN": "short"}, good)
    assert "token" in web.live_refusal(LIVE_ENV, "Bearer wrong")
    assert "token" in web.live_refusal(LIVE_ENV, "")
    assert "ANTHROPIC_API_KEY" in web.live_refusal({**LIVE_ENV, "ANTHROPIC_API_KEY": ""}, good)
    assert web.live_refusal(LIVE_ENV, good) is None


def test_post_without_live_env_never_calls_model(monkeypatch):
    monkeypatch.delenv("GATE_LIVE", raising=False)
    monkeypatch.setattr(web, "call_model", lambda *a, **k: (_ for _ in ()).throw(AssertionError("called")))
    status, body = call("/api/check", "deal=d03", method="POST", auth=f"Bearer {TOKEN}")
    assert status.startswith("403")


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_call_model_parses_a_message_and_fails_closed_on_error():
    rec = json.loads((web.ROOT / "runs" / web.DEFAULT_MODEL / "d03.json").read_text())
    msg = {"content": [{"type": "text", "text": rec["raw_text"]}], "stop_reason": "end_turn", "usage": rec["usage"]}
    deal = web.load_deal(web.ROOT / "deals" / "d03.json")
    seen = {}

    def ok(req, timeout):
        seen["headers"], seen["timeout"] = dict(req.header_items()), timeout
        return FakeResp(json.dumps(msg).encode())

    out = web.call_model(deal, web.DEFAULT_MODEL, "sk-test", urlopen=ok)
    assert out["error"] is None and web.load_output(out) is not None
    assert seen["headers"]["X-api-key"] == "sk-test" and seen["timeout"] <= 50

    def boom(req, timeout):
        raise TimeoutError()

    bad = web.call_model(deal, web.DEFAULT_MODEL, "sk-test", urlopen=boom)
    assert web.load_output(bad) is None  # fail closed
    decision, _ = web.evaluate_deal(web.CONTRACT, deal, None)
    assert decision != "allow"


def test_vercel_function_points_at_the_app():
    cfg = json.loads((web.ROOT / "vercel.json").read_text())
    assert list(cfg["functions"]) == ["api/check.py"]
    assert cfg["functions"]["api/check.py"]["maxDuration"] > web.LIVE_TIMEOUT_S
    assert "stage_spike.web import app" in (web.ROOT / "api" / "check.py").read_text()
