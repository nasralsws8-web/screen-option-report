# Proposed GitHub Actions schedule (America/New_York)

**Why a separate PR?** Live workflows live under `.github/workflows/`, outside Stage 1 folder ownership (`signal/`). Canonical logic is `signal/schedule.py` + `signal/schedule_gate.py`. Apply the YAML below in a **tiny schedule-only PR** (do not merge from this agent).

GitHub `on.schedule.cron` is **UTC-only**. Fix = wide UTC trigger + **NY gate** so DST cannot skew the first hour.

## Target ET windows (source of truth: `signal/schedule.py`)

| Kind | America/New_York |
|------|------------------|
| Full scan first hour | every 5 min, 09:00–09:55 |
| Full scan rest | every 15 min, 10:00–15:45 |
| Full scan close | 16:00 |
| Price update | every 5 min, 10:00–16:00 |
| EOD | 16:30 and 17:30 |

## Applied as separate PR

Live workflow edits are in **schedule-only PR** (not this Stage 1 PR):
`.github/scripts/ny_schedule_gate.py` + updates to `run_screener.yml` / `price_update.yml` / `eod_outcome.yml`.

That gate prefers `signal/schedule.py` when present; otherwise uses an inlined copy of the same windows. `workflow_dispatch` bypasses the gate.

## `run_screener.yml` — replace `on.schedule`

```yaml
on:
  schedule:
    # Wide UTC grid covering 9:00 ET (EDT) through late EOD (EST).
    # Exact slots enforced in America/New_York by the NY gate script.
    - cron: '*/5 13-22 * * 1-5'
  workflow_dispatch:
```

Gate step (after checkout + setup-python):

```yaml
      - name: NY schedule gate (full_scan)
        id: ny_gate
        run: |
          if [ "${{ github.event_name }}" = "workflow_dispatch" ]; then
            echo "run=true" >> "$GITHUB_OUTPUT"
          else
            python .github/scripts/ny_schedule_gate.py --kind full_scan
            # or: python signal/schedule_gate.py --kind full_scan --github-output
          fi
```

Guard heavy steps with `if: steps.ny_gate.outputs.run == 'true'`.

## `price_update.yml` — replace `on.schedule`

```yaml
on:
  schedule:
    - cron: '*/5 13-22 * * 1-5'
  workflow_dispatch:
```

Gate:

```yaml
      - name: NY schedule gate (price_update)
        id: ny_gate
        run: python signal/schedule_gate.py --kind price_update --github-output
```

Guard remaining steps with `if: steps.ny_gate.outputs.run == 'true'`.

## `eod_outcome.yml` — replace `on.schedule`

```yaml
on:
  schedule:
    - cron: '*/30 20-22 * * 1-5'
  workflow_dispatch:
```

Gate:

```yaml
      - name: NY schedule gate (eod)
        id: ny_gate
        run: python signal/schedule_gate.py --kind eod --github-output
```

## VPS note (`scripts/vps_minute_update.sh`)

Still uses fixed UTC. Out of Stage 1 ownership for this change set; follow-up should call `signal/schedule_gate.py --kind price_update --fail-if-skip` instead of the UTC hour block.

## Verification

```bash
python -m unittest tests.test_signal_schedule -v
python signal/schedule_gate.py --kind full_scan --now 2026-11-03T09:05:00-05:00
# expect run=true
python signal/schedule_gate.py --kind full_scan --now 2026-11-03T08:05:00-05:00
# expect run=false
```
