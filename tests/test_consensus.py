from stock_signal.consensus import merge_consensus, calculate_price_levels


def sample_stock(ticker="1234.T"):
    return {
        "ticker": ticker, "code": "1234", "name": "テスト銘柄", "market": "プライム",
        "price": 1000.0, "quant_score": 80.0, "atr14": 20.0,
        "support_20d": 960.0, "resistance_20d": 1050.0,
    }


def sample_eval(ticker="1234.T", decision="BUY_CANDIDATE", rating=80):
    return {
        "ticker": ticker, "decision": decision, "rating": rating,
        "confidence": 75, "model_id": "test-model", "status": "completed",
    }


def test_price_levels_are_data_derived():
    levels = calculate_price_levels(sample_stock())
    assert levels["entry_reference"] == 1000.0
    assert levels["take_profit"] > 1000.0
    assert levels["stop_loss"] < 1000.0
    assert levels["risk_reward"] is not None


def test_consensus_requires_both_models_and_50_for_complete_recommendations():
    stock = sample_stock()
    merged, picks = merge_consensus(
        [stock], {"1234.T": sample_eval()}, {"1234.T": sample_eval()}, []
    )
    assert merged[0]["consensus"] == "両AI一致・候補"
    # A partial universe is never falsely marked as a fully completed daily TOP5.
    assert picks == []


def test_avoid_from_either_model_excludes_recommendation():
    stock = sample_stock()
    merged, picks = merge_consensus(
        [stock],
        {"1234.T": sample_eval(decision="BUY_CANDIDATE")},
        {"1234.T": sample_eval(decision="AVOID")},
        [],
    )
    assert merged[0]["consensus"] == "見送り"
    assert not merged[0]["eligible_for_top5"]
    assert picks == []
