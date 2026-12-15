# Instructions for coding agents

Read this file, then the AGENTS.md of the unit you change. People start at [README.md](README.md).

## Layout

Each top-level folder is one unit with its own README.md, AGENTS.md and tests.

| Unit | What it is | AGENTS.md |
|---|---|---|
| spike | 10-deal experiment: can a model separate buyer-confirmed evidence from seller assertions? | [spike/AGENTS.md](spike/AGENTS.md) |

Later units (gate service, evidence store, tool server) appear when their code does. Don't create empty folders.

## Rules

1. **Evaluate before changing.** Beyond a bug fix, write the strongest case for and against, and get the owner's approval.
2. **The model never decides provenance.** Who said something and when comes from metadata. Code grades evidence; the model only finds and quotes it.
3. **Fail closed.** A refusal, timeout or unparseable answer means "not enough evidence", never a pass.
4. **No API calls in CI.** CI scores recorded responses in `spike/runs/`. Live runs cost money and are run by hand.
5. **Numbers in docs come from a run.** Paste `python -m stage_spike score` output; never hand-type a metric.
6. **No secrets, no real customer data.** Deals are invented. API keys live in the environment.
7. **Docs move with code.** If you change a command, path or number, update the README and AGENTS.md in the same commit.
