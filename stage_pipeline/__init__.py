"""Experimental four-stage live pipeline (Yahoo + SPUS). Separate from legacy screener.

Named ``stage_pipeline`` (not ``pipeline``) to avoid clashing with ``signal/pipeline.py``.
"""

DEFAULT_UNIVERSE = (
    "NVDA",
    "AMD",
    "MU",
    "INTC",
    "TSM",
    "MRVL",
    "AAPL",
    "MSFT",
    "GOOGL",
    "META",
    "TSLA",
    "AMZN",
)

__all__ = ["DEFAULT_UNIVERSE", "run_pipeline"]


def __getattr__(name: str):
    if name == "run_pipeline":
        from .run_stages import run_pipeline as _run

        return _run
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
