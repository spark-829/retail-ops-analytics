"""Shared settings for the ingest scripts.

Dates in this project come in two kinds:
- business dates: the dates inside the data (Dec 2009 to Dec 2011);
- run dates: the real calendar date a pipeline run happens.

The daily pipeline "replays" the source history: the first backfill loads data up
to BACKFILL_END, then each real day after REPLAY_START releases one more business
day, so incremental models and late-arriving files get exercised on every run.
"""
from __future__ import annotations

import os
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get("DATA_DIR", ROOT / "data"))
CACHE_DIR = DATA_DIR / "cache"
LANDING_DIR = DATA_DIR / "landing"

DATASET_START = date(2009, 12, 1)
DATASET_END = date(2011, 12, 9)
BACKFILL_END = date(2011, 9, 30)
# Real date of the first scheduled run. Override with the REPLAY_START env var.
REPLAY_START = date.fromisoformat(os.environ.get("REPLAY_START", "2026-12-07"))

SEED = 20111209  # fixed seed: the synthetic ERP data is fully reproducible


def as_of_date(today: date | None = None) -> date:
    """Business date the warehouse should be loaded up to.

    AS_OF (YYYY-MM-DD) overrides everything; local and CI runs use it to load all data.
    """
    if os.environ.get("AS_OF"):
        return date.fromisoformat(os.environ["AS_OF"])
    today = today or date.today()
    days = max((today - REPLAY_START).days + 1, 0)
    return min(BACKFILL_END + timedelta(days=days), DATASET_END)
