import json

from flightrec.pricing import PriceTable
from flightrec.sanitize import REDACTED, sanitize


def test_sanitize_redacts_secret_keys_and_key_like_values():
    data = {
        "api_key": "abc",
        "headers": {"Authorization": "Bearer abcdefghijklmnopqrstuvwxyz"},
        "text": "my key is sk-abcdefghijklmnopqrstuv ok",
        "max_tokens": 100,
        "nested": [{"password": "p"}],
    }
    clean = sanitize(data)
    assert clean["api_key"] == REDACTED
    assert clean["headers"]["Authorization"] == REDACTED
    assert "sk-abc" not in clean["text"] and REDACTED in clean["text"]
    assert clean["max_tokens"] == 100
    assert clean["nested"][0]["password"] == REDACTED


def test_sanitize_makes_values_json_safe():
    class Thing:
        def __str__(self) -> str:
            return "thing"

    json.dumps(sanitize({"t": Thing(), "s": {1, 2}, "tuple": (1, 2)}))


def test_price_table_cost_exact_prefix_and_unknown():
    prices = PriceTable(
        {"gpt-4o": {"input": 2.0, "output": 10.0}, "gpt-4o-mini": {"input": 1.0, "output": 2.0}}
    )
    assert prices.cost("gpt-4o", 1_000_000, 100_000) == 3.0
    assert prices.cost("gpt-4o-mini-2024", 1_000_000, 0) == 1.0  # longest prefix wins
    assert prices.cost("llama3.1", 5000, 5000) == 0.0
    assert prices.cost(None, 5, 5) == 0.0


def test_bundled_prices_load_and_local_models_are_free():
    prices = PriceTable.load()
    assert prices.cost("gpt-4o-mini", 1_000_000, 0) > 0
    assert prices.cost("llama3.1:8b", 1000, 1000) == 0
