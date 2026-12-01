# Stage 2 — contract selection

Hard pass/fail option-contract gates. Joins Stage 1 via `signal_id`.

## Output

`Stage2ContractResult`: `signal_id`, `symbol`, `passed`, `fail_reason`, `contract`.

Any failed gate rejects that candidate with that `fail_reason`. No compensatory scoring.

## Gates (order)

Defaults below are **temporary starting values** (see `GateLimits` in `models.py`). Keep as-is until Stage 4 tracking data arrives; then retune. Gate logic stays hard pass/fail.

| Gate | Default (temporary) | fail_reason examples |
|---|---|---|
| spread | `(ask−bid)/ask ≤ 10%` | `spread_too_wide`, `invalid_quote` |
| liquidity | OI ≥ 500 (volume fallback if OI=0) | `liquidity_too_low` |
| premium/price | premium in `$1–$3`; premium/spot ≤ 5% when spot given | `premium_too_low`, `premium_too_high`, `premium_price_ratio_too_high` |
| expiry | 1 ≤ DTE ≤ 10; 0DTE rejected | `zero_dte_rejected`, `expiry_too_far`, `expiry_invalid` |

Signal pre-checks: `compliance_not_pass`, `signal_not_actionable`, `no_candidates`.

## Fixtures

Until Stage 1 lands, use:

- `fixtures/stage1_signals.json`
- `fixtures/option_candidates.json`

```bash
python3 -m contract
python3 -m unittest discover -s contract/tests -v
```

Secrets: none required for fixture runs. Live quote sources must use `.env` only.
