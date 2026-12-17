# spike: instructions for coding agents

Test command (free, offline): `cd spike && python -m pytest -q`

- `src/stage_spike/grading.py` is pure: grounding, grade, verdict, gate. Keep model calls out of it.
- `prompt.py` asks the model for turn ids and verbatim quotes only. Do not ask it who spoke or how old a turn is.
- `labels.yaml` is the gold set. Change a label only with the owner's approval, and note why in a comment.
- `runs/<model>/<deal>.json` are recorded API responses. Never edit them by hand; re-run instead.
- `python -m stage_spike run` spends money. Don't run it in CI or without the owner's go-ahead.
- Model ids and prices live in `models.yaml`. Re-check prices before a large run.
- `src/stage_spike/web.py` is the Vercel endpoint. Live mode must stay behind `live_refusal()` (GATE_LIVE + GATE_TOKEN + key); never let the caller choose the model. Tests mock the HTTP call; CI never calls the API.
