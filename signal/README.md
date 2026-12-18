# Stage 1 — signal/

Owns `Stage1Signal` per the Project stage data contract.

## Status

1. ~~Latency analysis~~ — approved.
2. **America/New_York schedule** — canonical in `schedule.py` / `schedule_gate.py`. Live `.github/workflows` cron cannot live in this folder; see `proposed/github_schedule_patch.md` and the separate schedule-only PR.
3. **AAOIFI + VWAP/volume** — `aaoifi.py`, `vwap_signal.py`, `pipeline.py` emit contract-shaped signals. No legacy BUY-gate widening.

## Modules

| File | Role |
|------|------|
| `schedule.py` | DST-aware NY scan slots |
| `schedule_gate.py` | CLI / GITHUB_OUTPUT gate for Actions |
| `NY_SCHEDULE_RIYADH.md` | DST explanation + Riyadh clock tables |
| `aaoifi.py` | Activity → dated ratios → pass/fail/pending |
| `AAOIFI_RATIOS.md` | Exact ratios + AAOIFI SS 21 clause cites |
| `vwap_signal.py` | Session VWAP + volume (bars ≤ `signal_time`; no actionable side outside rec window) |
| `pipeline.py` | `build_stage1_signal(...)` → Stage1Signal dict |
| `envutil.py` | Load secrets from `.env` only |
| `proposed/github_schedule_patch.md` | Patch spec for `.github` (separate PR) |

## Tests

```bash
python -m unittest tests.test_signal_schedule tests.test_signal_aaoifi tests.test_signal_vwap_pipeline -v
```

## Boundaries

- Edit only this folder (+ its tests under `tests/test_signal_*.py`).
- Do not touch `contract/`, `recommendation/`, `tracking/`, or legacy BUY gates.
- No API keys in repo; use `.env` via `envutil.load_dotenv()`.
- No commits/merges to `main` from this agent.
