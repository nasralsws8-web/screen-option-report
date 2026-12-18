"""Run fixture Stage1+Stage2 → Stage3 JSONL (numbers only; trading inactive)."""

from .build import results_to_jsonl, run_fixtures

if __name__ == "__main__":
    print(results_to_jsonl(run_fixtures()), end="")
