import pandas as pd
from stock_signal.screener import score_history


def test_score_history_returns_features_for_eligible_stock():
    dates = pd.bdate_range("2026-09-01", periods=70)
    closes = [1000 + i * 1.0 for i in range(69)] + [1075.0]
    volumes = [120_000] * 69 + [260_000]
    frame = pd.DataFrame({
        "Open": [x - 1 for x in closes],
        "High": [x + 8 for x in closes],
        "Low": [x - 8 for x in closes],
        "Close": closes,
        "Volume": volumes,
    }, index=dates)
    info = {"code": "1234", "name": "テスト", "market": "プライム"}
    result = score_history("1234.T", info, frame, benchmark_return_20d=1.0)
    assert result is not None
    assert 0 <= result["quant_score"] <= 100
    assert result["atr14"] is not None
    assert result["support_20d"] < result["resistance_20d"]
    assert len(result["chart"]["close"]) == 60


def test_liquid_with_weak_short_term_momentum_stays_in_30_stock_review_pool():
    # Momentum and volume conditions affect ranking rather than hard eligibility.
    dates = pd.bdate_range("2026-09-01", periods=70)
    closes = [1000 + i for i in range(69)] + [1050.0]  # last day below recent average
    volumes = [110_000] * 70  # turnover >= 100m yen; no volume expansion
    frame = pd.DataFrame({
        "Open": [x - 1 for x in closes],
        "High": [x + 8 for x in closes],
        "Low": [x - 8 for x in closes],
        "Close": closes,
        "Volume": volumes,
    }, index=dates)
    info = {"code": "5678", "name": "監視候補", "market": "スタンダード"}
    result = score_history("5678.T", info, frame, benchmark_return_20d=1.0)
    assert result is not None
    assert result["volume_ratio"] == 1.0
    assert result["price"] < result["ma5"]


def test_screener_returns_top_30_from_wider_eligible_pool():
    from stock_signal.screener import screen_stocks

    dates = pd.bdate_range("2026-09-01", periods=70)
    universe = {}
    histories = {}
    for i in range(55):
        code = f"{2000 + i}"
        ticker = f"{code}.T"
        universe[ticker] = {"code": code, "name": f"銘柄{i}", "market": "プライム"}
        closes = [900 + i + day * 0.4 for day in range(70)]
        volumes = [80_000] * 69 + [120_000]
        histories[ticker] = pd.DataFrame({
            "Open": [x - 1 for x in closes],
            "High": [x + 5 for x in closes],
            "Low": [x - 5 for x in closes],
            "Close": closes,
            "Volume": volumes,
        }, index=dates)

    candidates, valid_histories = screen_stocks(universe, histories, None)
    assert valid_histories == 55
    assert len(candidates) == 30
    assert len({item["ticker"] for item in candidates}) == 30
    assert candidates[0]["quant_score"] >= candidates[-1]["quant_score"]
