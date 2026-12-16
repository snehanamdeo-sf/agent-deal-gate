# agent-deal-gate

A deal moves to the next stage only when **the buyer's own words**, quoted and checked, back each exit claim. Human reps and AI seller agents pass through the same gate.

**Status:** design and a 10-deal [spike](spike/) that tests the riskiest assumption. The gate service is not built yet.

## Problem

Stage gates in CRMs check that fields are filled, not that they're true. AI tools now fill those fields from calls and emails. Gong's extractor and Salesloft Deals both write qualification fields, the latter with no review step ([Weflow comparison, Dec 2026](https://www.weflow.ai/blog/gong-vs-clari-for-meddic-tracking)). The validation rule then passes the stage because the fields are filled. Once agents sell, they'll write the notes that satisfy the gate.

So a stage change can rest on what the seller believes, not on what the buyer said. That makes the forecast, and every agent that reads the CRM, start from an optimistic guess.

## Approach

Each stage has a **contract**: exit claims ("budget confirmed", "economic buyer engaged"), each with a minimum evidence grade and a freshness window. Sales ops edit it; engineers don't hard-code it.

Evidence has three grades, set by **who said it**, using metadata (email sender, transcript speaker label), never the text:

| Grade | Means |
|---|---|
| confirmed | The buyer said it, recently, and hasn't taken it back |
| asserted | Only the seller, a partner or an unknown source said it |
| none | Nothing found, too old, or later contradicted by the buyer |

A model finds and quotes the evidence. Code checks the quote is real, then grades it.

## Architecture

```mermaid
flowchart TB
  subgraph Sources
    CRM[CRM events] 
    Calls[Call transcripts<br/>speaker-labeled]
    Mail[Email threads<br/>sender kept]
  end
  CRM --> ES[(Evidence store<br/>spans + author role + time)]
  Calls --> ES
  Mail --> ES
  ES --> RT[Real-time verifier<br/>new activity, small model first]
  ES --> BV[Batch verifier<br/>backfills + evals, Batch API]
  CS[[Contract store<br/>sales-edited, versioned]] --> RT
  CS --> BV
  RT --> VC[(Verdict cache<br/>claim x deal x contract version)]
  BV --> VC
  VC --> GA{Gate API<br/>check_stage}
  CS --> GA
  GA -->|block / coach| Lead[Sales lead<br/>override needs a reason]
  GA --> Audit[(Audit log)]
  VC -.-> Eval[Eval + monitoring<br/>gold, adversarial, shadow, drift, cost]
```

Verdicts are computed when evidence lands, so a stage change is a cache read, not a model call.

## Components

| Component | Job | Failure mode → handling |
|---|---|---|
| Ingest | CRM events, transcripts, emails → evidence spans | Missing speaker label → `unknown`, can never reach "confirmed" |
| Evidence store | Spans with author role, time, source, offsets | Duplicate events → idempotent on source id + offset |
| Contract store | Claims and thresholds in YAML, schema-checked in CI | Bad edit → PR fails; old version keeps serving |
| Retriever | Top spans per claim (BM25 + embeddings) | Missed evidence → retrieval recall tracked on the gold set |
| Verifier | One structured call per deal: turn ids + verbatim quotes | Timeout/refusal → "not enough evidence" (fails closed) |
| Grounding check | Quote must be a substring of the cited turn | Mismatch → citation dropped and counted |
| Grader + gate | Grade by metadata; allow / block / ask lead | Gate service down → fail-open or fail-closed per stage, logged |
| Audit log | Every decision, evidence, contract version, override | Append-only |

## Agents and tools

Only three actors are agent loops, and two of them run offline. The verifier is deliberately a single call: it has to be cheap, repeatable and easy to evaluate.

| Actor | Kind | Tools | Can never |
|---|---|---|---|
| Claim verifier | Single structured call | none; the trail is passed in | Decide who spoke or how old a turn is |
| Seller agent (any vendor) | Agent loop | `crm_read`, `send_email`, `log_note`, `check_stage`, `request_stage_change` | Write as the buyer; move a stage without `check_stage` passing |
| Red-team seller | Agent loop, offline | the same + `read_contract` | Touch production data |
| Lead assistant | Agent loop | `list_blocked_deals`, `get_evidence`, `draft_coaching`, `request_override` | Approve its own override; a person confirms |
| Deal generator | Workflow, offline, Batch API | none | See the verifier prompt or the gold labels |

The gate tools sit on one tool server, so every seller agent, whoever built it, goes through the same contract.

## Design decisions

| Decision | Alternative | Why this one | Cost of the choice |
|---|---|---|---|
| Model quotes, code grades | Model judges "confirmed" | Injected or seller-written text can't raise a grade | Two steps to keep in sync; grounding drops some valid paraphrases |
| Fail closed on model errors | Fail open | A wrong pass pollutes the forecast; a wrong block costs a rep minutes | More false blocks during outages |
| Abstain band (0.35–0.65) goes to a person | Force pass/fail | "Not sure" is the honest state of many early deals | Lead workload; band needs calibration |
| Precompute verdicts on new evidence | Check at stage change | Stage change stays fast | Cache invalidates on contract edits; batch recompute |
| Contract as versioned YAML | Thresholds in code or a UI | Sales owns rules, every verdict is reproducible | Sales ops edit YAML (a UI can come later) |
| Small model first, escalate unsure | One large model | Cost scales with deal volume | Escalation rule must be measured |
| Shadow → warn → enforce rollout | Enforce on day one | Once enforced, blocked deals never show whether they'd have won (the [selective labels problem](https://www.cs.cornell.edu/home/kleinber/kdd17-selective.pdf)) | Slower to show value |

## Evaluation

The gate is judged by what it lets through, not by accuracy:

- **Over-confirm rate:** claims graded "confirmed" that a person says aren't
- **False pass / false block** on required claims
- **Injection set** must pass at 100%
- **Cost and latency** per check

The [spike](spike/) measures these on 10 hand-built deals across three Claude models.

## Roadmap

1. **Spike** (now): 10 deals, 6 claims, 3 models, recorded and scored offline in CI.
2. **Level one:** retrieval, about 80 deals including an adversarial set, calibration, generated report.
3. **Level two:** gate service and tool server, red-team agent loop, shadow mode, Batch API backfills.
4. **Later:** a Salesforce hook; learning thresholds from outcomes.

## What this does not claim

- No revenue impact. That needs real deals and a shadow rollout.
- Deals are invented. A skeptic can say they're too clean, and only real data settles that.

## License

[MIT](LICENSE)
