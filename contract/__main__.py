"""python -m contract — run fixture Stage1 signals through Stage 2 gates."""

from .select import results_to_jsonl, run_fixtures

if __name__ == "__main__":
    print(results_to_jsonl(run_fixtures()), end="")
