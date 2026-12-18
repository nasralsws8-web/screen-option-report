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
2. Stage 3 `contract_quality` (weaker of spread / liquidity / premium sub-grades)

No compensatory scoring: a strong signal cannot lift a weak contract (and vice versa).

## Plan (premium space)

Aligned with Stage 4 `entry_reference=ask` (no mid-spread fill):

| Field | Rule (temporary defaults in `PlanLimits`) |
|---|---|
| `entry` | option `ask` (USD per share) |
| `stop_loss` | `entry × (1 − stop_fraction)` — default risk 50% of premium |
| `targets` | TP1/TP2/TP3 at 1R / 2R / 3R above entry |
| `reward_risk` | primary RR to TP1 (`(tp1 − entry) / (entry − stop)`) |

Defaults are temporary; retune after Stage 4 tracking data. Do not widen legacy BUY gates here.

## Output fields

`signal_id`, `symbol`, contract identity (`option_symbol`, `right`, `strike`, `expiry`), `entry`, `stop_loss`, `targets`, `reward_risk`, `reward_risk_targets`, `final_grade`, `signal_strength`, `contract_quality`, `trading_active`, `inactive_reason`, quote echoes (`premium`, `bid`, `ask`), `signal`, `signal_time`.

## Run

```bash
python3 -m recommendation
python3 -m unittest discover -s recommendation/tests -v
```

Secrets: none for fixture runs. Live sources must use `.env` only (never commit keys).

## Scope

Touches only `recommendation/` (+ its tests). Does not modify `signal/`, `contract/`, `tracking/`, dashboard, or BUY gates.
