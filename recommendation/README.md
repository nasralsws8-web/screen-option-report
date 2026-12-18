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
- Numbers may still be computed for review and Stage 4 prep; they must not auto-activate trading.

## Final grade

`final_grade` = **weaker** of:

1. Stage 1 signal `strength` (`A` > `B` > `C` > `D`)
2. Stage 3 `contract_quality` (**A–C only** for Stage-2-passed contracts)

No compensatory scoring.

`contract_quality` sub-grades (spread / liquidity / premium) are scaled from Stage 2 `GateLimits` (`max_spread_pct`, `min_open_interest`, `prem_min`, `prem_max`). A passed contract never receives `D`.

## Plan (stock → premium)

Entry = option `ask` (Stage 4 alignment). Stop and targets are derived from Stage 1 stock levels so reward:risk **varies by opportunity**:

| Stock input | Role |
|---|---|
| `spot` | Underlying at `signal_time` |
| `stock_stop` | Structure / ATR stop on the stock |
| `vwap` | Directional extension context |

Premium stop scales by `|spot − stock_stop| / spot`. Targets mirror stock-risk multiples adjusted by `|spot − vwap|` so R:R is not fixed at 1.0.

### Stage 1 gap (blocked)

`Stage1Signal` today does **not** carry `spot` or `stock_stop` (`vwap` is optional only). Until Stage 1 emits those fields, `build_recommendation` raises `RecommendationError` listing the exact missing names. This package will **not** invent Stage 1 fields.

## Output fields

`signal_id`, `symbol`, contract identity (`option_symbol`, `right`, `strike`, `expiry`), `entry`, `stop_loss`, `targets`, `reward_risk`, `reward_risk_targets`, `final_grade`, `signal_strength`, `contract_quality`, `trading_active`, `inactive_reason`, quote echoes (`premium`, `bid`, `ask`), `signal`, `signal_time`.

## Run

```bash
python3 -m recommendation
python3 -m unittest discover -s recommendation/tests -v
```

CI: `.github/workflows/stage_tests.yml` runs `contract/tests` and `recommendation/tests`.

Secrets: none for fixture runs. Live sources must use `.env` only (never commit keys).

## Scope

Primary surface is `recommendation/` (+ its tests). CI workflow wires stage test discovery. Does not modify `signal/`, `contract/` package logic, `tracking/`, dashboard, or BUY gates. Sharia lock stays on.
