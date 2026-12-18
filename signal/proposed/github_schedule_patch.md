# Proposed GitHub Actions schedule (America/New_York)

**Applied / kept in sync by schedule-only PR #7.**

## Native timezone cron (preferred)

Since March 2026, each schedule entry may set `timezone: America/New_York`.
Do **not** use a wide UTC grid + exact-minute Python gate (that cancelled late starts).

### `run_screener.yml`

```yaml
on:
  schedule:
    - cron: '*/5 9 * * 1-5'
      timezone: America/New_York
    - cron: '*/15 10-15 * * 1-5'
      timezone: America/New_York
    - cron: '0 16 * * 1-5'
      timezone: America/New_York
  workflow_dispatch:
```

Optional soft gate (session hours only — **never** `minute % N`):

```yaml
      - name: NY session-hours soft gate
        id: ny_gate
        run: |
          if [ "${{ github.event_name }}" = "workflow_dispatch" ]; then
            echo "run=true" >> "$GITHUB_OUTPUT"
          else
            python .github/scripts/ny_schedule_gate.py --kind full_scan
          fi
```

### `price_update.yml`

```yaml
on:
  schedule:
    - cron: '*/5 10-15 * * 1-5'
      timezone: America/New_York
    - cron: '0 16 * * 1-5'
      timezone: America/New_York
  workflow_dispatch:
```

### `eod_outcome.yml`

```yaml
on:
  schedule:
    - cron: '30 16 * * 1-5'
      timezone: America/New_York
    - cron: '30 17 * * 1-5'
      timezone: America/New_York
  workflow_dispatch:
```

## Soft gate contract

`signal/schedule.py` / `ny_schedule_gate.py`:

- Weekday + inside session window (with ≤10 minute late tolerance after nominal end / EOD anchor).
- **Must not** require exact minute alignment.
- Tests: `tests/test_signal_schedule.py` (`TestLateStartNotCancelled`).
