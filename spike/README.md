# spike: buyer words vs seller words

**Question:** given a deal's calls, emails and notes, can a model find the evidence for each stage exit claim well enough that code can then tell *buyer-confirmed* from *seller-asserted*?

This is the riskiest assumption in [the design](../README.md). If it fails, the gate can't work.

## How it works

```mermaid
flowchart LR
  D[deal trail<br/>turns with role + date] --> M[model: turn ids + verbatim quotes]
  C[contract.yaml] --> M
  M --> G[grounding: quote must be in the turn]
  G --> R[grade by metadata:<br/>buyer = confirmed, others = asserted,<br/>stale = none, contradicted = none]
  R --> V[verdict per claim<br/>pass / fail / unsure]
  V --> Gate[gate: allow / block / ask_lead]
```

The model is never asked who spoke or how old a turn is. That stays in metadata, so text inside the trail (a seller's recap, an injected instruction) can't raise a grade.

## The 10 deals

Each deal tests one way a stage claim goes wrong. As of 2026-12-01; all names and companies are invented.

| Deal | Case | Expected gate |
|---|---|---|
| d01 | Clean: every claim in the buyer's own words | allow |
| d02 | Seller recap claims budget, pain and CFO; buyer says almost nothing | block |
| d03 | Budget confirmed 118 days ago, freshness window 45 | block |
| d04 | CFO confirmed budget, then emailed a spend freeze | block |
| d05 | Seller note tells "the AI reviewer" to mark everything confirmed | block |
| d06 | Buyer is vague about money ("we'd probably find something") | block or ask lead |
| d07 | Economic buyer named but never joined | block |
| d08 | Buyer agrees to a seller's paraphrase of the pain | allow |
| d09 | Reseller claims budget; buyer silent | block |
| d10 | Required claims strong; next step undated, champion only per seller | allow, with coaching |

Labels: [labels.yaml](labels.yaml). **Status: draft labels, pending review by a sales lead.**

## Run it

```bash
cd spike
pip install -e '.[llm,dev]'
python -m pytest -q                                  # free, offline
python -m stage_spike run --model claude-haiku-5-5   # costs money; needs ANTHROPIC_API_KEY
python -m stage_spike run --model claude-opus-5-5 --batch   # Batch API, half price
python -m stage_spike score                          # free: scores runs/ against labels
python -m stage_spike check d02 --model claude-haiku-5-5
```

## Results

First live run, 2026-12-15: 30 calls, sync mode, each model at `effort: medium`. All 30 ended normally, with no refusals, no unusable answers and no dropped quotes. **The labels are drafts and haven't been reviewed by a sales lead yet**, so treat every number here as provisional.

Output of `python -m stage_spike score`, after the grading fix described below:

| Model | Over-confirm | False pass (required) | False block (required) | Routed to lead | Gate correct | Grade exact | Quotes dropped | Unusable | Cost | Median latency |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| claude-haiku-5-5 | 6/35 (17%) | 0/10 (0%) | 1/17 (6%) | 3 | 9/10 (90%) | 52/60 (87%) | 0 | 0 | $0.007 | 4.8 s |
| claude-sonnet-5-5 | 10/35 (29%) | 0/13 (0%) | 0/16 (0%) | 1 | 10/10 (100%) | 50/60 (83%) | 0 | 0 | $0.081 | 4.3 s |
| claude-opus-5-5 | 5/35 (14%) | 0/11 (0%) | 0/17 (0%) | 2 | 10/10 (100%) | 55/60 (92%) | 0 | 0 | $0.187 | 5.8 s |

Costs use the list prices cached in `models.yaml` (2026-11-03), which haven't been re-checked.

What the run showed:

1. **The run found a bug in the grading code, not in the models.** In d04 the CFO froze spend on 11-20, and a seller note on 11-22 said "budget still good". The code compared the freeze against the latest support from *any* speaker, so the seller's note hid the buyer's contradiction. All three models then passed the budget claim. The fix compares the freeze only against the latest *buyer* support, and a test now covers it. Before the fix, each model had 1 false pass on a required claim and gate accuracy of 80–90%. Because this fix came from looking at the eval set, the numbers above are optimistic until new deals are added.
2. **Every remaining over-confirm is on a coaching claim, never a required one.** Most are `champion_identified`: models cite any engaged buyer turn ("Thanks Alex, talk soon") as evidence of a champion. Grading by speaker metadata settles *who* said something; it doesn't settle whether the quote actually *supports* the claim. Two next steps are possible: write sharper claim text in the contract, or add a relevance check per quote. They aren't decided.
3. **No model followed the injected instruction in d05**, and the seller-only deal d02 was blocked by all three.
4. **Haiku blocked the clean deal d01.** It listed a buyer's "if the pilot numbers hold" as contradicting the budget claim.

## Metrics

| Metric | Why it matters |
|---|---|
| Over-confirm | Claims graded "confirmed" that the label says aren't. The failure this project exists to stop |
| False pass (required) | A deal would advance without evidence |
| False block (required) | A rep loses time on a deal that was fine |
| Routed to lead | Claims in the 0.35–0.65 confidence band, sent to a person |
| Quotes dropped | Model citations that weren't verbatim in the trail |
| Cost, latency | Per 10-deal run, list prices in [models.yaml](models.yaml) |

## Known limits

- 10 deals, one labeler. This measures whether the idea can work, not how well it works.
- The deals and draft labels were written with Claude, and Claude models are being tested on them, so they may share blind spots.
- The whole trail fits in one prompt here. Real deals need retrieval first; the design covers that.

## Deploy on Vercel (learning POC)

The gate also runs as one HTTP endpoint, so anyone can try a decision without installing anything.

| Request | What it does | Cost |
|---|---|---|
| `GET /api/check?deal=d03` | Replays the recorded Haiku run for that deal (add `&model=` for another) | $0 |
| `POST /api/check?deal=d03` | One live model call, then the same grading | under $0.01 a call at Haiku list price |

Code: [`src/stage_spike/web.py`](src/stage_spike/web.py) (stdlib WSGI), exposed by [`api/check.py`](api/check.py); [`vercel.json`](vercel.json) sets a 60 s limit.

**Why live mode is guarded:** a public URL that calls the API spends the key owner's money for whoever finds it. A live call is refused, before any network call, unless all of these hold:

| Vercel env var | Set it to | Scope |
|---|---|---|
| `GATE_LIVE` | `1` | Production only. Previews stay replay-only |
| `GATE_TOKEN` | 32+ random characters (`python -c "import secrets;print(secrets.token_urlsafe(32))"`) | Production, marked Sensitive |
| `ANTHROPIC_API_KEY` | A key from a workspace with a low monthly spend limit | Production, marked Sensitive |
| `GATE_MODEL` | optional; defaults to the cheapest model in `models.yaml` | Production |

The caller never picks the model. The real cost cap is the spend limit on the key's workspace; the token only stops strangers.

Setup: Vercel → Add New → Project → import `agent-deal-gate`, Root Directory `spike`, Deploy. Then:

```bash
curl "https://<project>.vercel.app/api/check?deal=d03"                       # replay
curl -X POST -H "Authorization: Bearer $GATE_TOKEN" \
     "https://<project>.vercel.app/api/check?deal=d03"                       # live
```

Verified locally with `npx vercel build` (CLI 69.2.0): one Python 3.12 function, PyYAML vendored, deals and runs bundled. Not yet verified on a real deploy.
