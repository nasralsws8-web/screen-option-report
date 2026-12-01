# Stage 1 — signal/

Owns `Stage1Signal` per `docs/stage-data-contract.md` (Project store).

## Status (2026-12-02)

**Step 1 only:** latency / zero-BUY analysis for the unsupervised month.  
See [`LATENCY_ANALYSIS.md`](./LATENCY_ANALYSIS.md).

No production signal implementation in this PR. AAOIFI filter + VWAP/volume signals start **only after** user / Project coordinator approval of that analysis.

## Boundaries

- Edit only this folder (+ its tests).
- Do not touch `contract/`, `recommendation/`, `tracking/`.
- No API keys in repo; secrets via `.env`.
- No commits to `main`.
