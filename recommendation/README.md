# Stage 3 — recommendation

Consumes one `Stage1Signal` + matching `Stage2ContractResult` with `passed: true`.
Emits `Stage3Recommendation` numbers only (entry, stop loss, targets, reward:risk, `final_grade`).

Narrative / Claude explanation is **out of scope** for this package.

## Sharia hold (options DISABLED)

**Options trading recommendations are inactive until a sharia specialist resolves the ruling.**

| Flag | Location | Current value |
|---|---|---|
| `OPTIONS_RECOMMENDATIONS_ENABLED` | `recommendation/sharia.py` | `False` |

- Every `Stage3Recommendation` has `trading_active: false` and `inactive_reason: "pending_sharia_specialist_ruling"`.
- An environment variable / `.env` secret **cannot** flip trading on.
- Enabling requires specialist clearance **and** an explicit, user-reviewed code change to that constant.

## Final grade

`final_grade` = **weaker** of signal `strength` and `contract_quality` (A–C only for passed Stage 2 contracts, scaled from `GateLimits`). No compensatory scoring.

## Plan (stock levels — no delta)

| Field | Unit | Rule |
|---|---|---|
| `entry` | option premium USD/share | Stage 2 `ask` |
| `stop_loss` | **stock** USD | `stock_stop` (defaults to VWAP) |
| `targets` | **stock** USD | 1R/2R/3R: `spot ± \|spot − VWAP\| × {1,2,3}` (no new indicators) |
| `stop_distance_pct` | fraction | `\|spot − VWAP\| / spot` — surfaced on every recommendation |
| `reward_risk` | stock R:R | Exit-plan geometry only — **not** a quality metric; not used for ranking or `final_grade` |

`final_grade` = weaker of signal `strength` and `contract_quality` only.

**No conversion of stock risk % into option premium stop/target prices.** There is no delta. Extra target sources (session high, etc.) are deferred until Stage 4 data.

- Reject if `spot` is missing (legacy Stage1).
- Reject if `stop_distance_pct` is below `PlanLimits.min_spot_vwap_frac` (default 0.25%).

Fixtures with levels: `fixtures/stage1_with_levels.json`.

## Run

```bash
python3 -m recommendation
python3 -m unittest discover -s recommendation/tests -v
```

CI: `.github/workflows/stage_tests.yml` runs `contract/tests` and `recommendation/tests`.

Secrets: none for fixture runs. Live sources must use `.env` only (never commit keys).

## Scope

`recommendation/` (+ tests) and the stage test workflow. Does not edit `signal/` in this PR. Sharia lock stays on.
