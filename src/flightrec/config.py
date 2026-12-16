"""Runtime settings, read from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Config:
    db_path: Path = Path("flightrec.db")
    prices_path: Path | None = None
    cost_cap: float | None = None

    @classmethod
    def from_env(cls) -> Config:
        prices = os.environ.get("FLIGHTREC_PRICES")
        cap = os.environ.get("FLIGHTREC_COST_CAP")
        return cls(
            db_path=Path(os.environ.get("FLIGHTREC_DB", "flightrec.db")),
            prices_path=Path(prices) if prices else None,
            cost_cap=float(cap) if cap else None,
        )
