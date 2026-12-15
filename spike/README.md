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

Not run yet. This section is filled from `python -m stage_spike score` output only.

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
