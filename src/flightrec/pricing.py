"""Per-model token prices and the cost of a call."""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path


class PriceTable:
    """USD prices per million tokens, keyed by model name or name prefix."""

    def __init__(self, prices: dict[str, dict[str, float]]) -> None:
        self._prices = prices

    @classmethod
    def load(cls, path: Path | None = None) -> PriceTable:
        text = (
            path.read_text()
            if path
            else resources.files("flightrec").joinpath("prices.json").read_text()
        )
        prices = {k: v for k, v in json.loads(text).items() if isinstance(v, dict)}
        return cls(prices)

    def cost(self, model: str | None, tokens_in: int, tokens_out: int) -> float:
        price = self._lookup(model)
        if price is None:
            return 0.0
        return (tokens_in * price["input"] + tokens_out * price["output"]) / 1_000_000

    def _lookup(self, model: str | None) -> dict[str, float] | None:
        if not model:
            return None
        if model in self._prices:
            return self._prices[model]
        prefixes = [name for name in self._prices if model.startswith(name)]
        return self._prices[max(prefixes, key=len)] if prefixes else None
