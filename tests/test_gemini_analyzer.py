from dataclasses import replace

from stock_signal import gemini_analyzer


def test_daily_analyzer_performs_50_individual_evaluations_per_model(monkeypatch):
    monkeypatch.setattr(
        gemini_analyzer,
        "settings",
        replace(gemini_analyzer.settings, ai_request_delay_seconds=0, model_a="model-A", model_b="model-B"),
    )
    calls = []

    def fake_analyze_one(stock, model_id, role):
        calls.append((stock["ticker"], model_id, role))
        return {
            "ticker": stock["ticker"],
            "model_id": model_id,
            "role": role,
            "decision": "WATCH",
            "rating": 60,
            "confidence": 70,
            "input_sha256": "same-market-payload",
            "status": "completed",
            "attempts": 1,
        }

    monkeypatch.setattr(gemini_analyzer, "analyze_one_stock", fake_analyze_one)
    candidates = [{"ticker": f"{1000 + i}.T"} for i in range(50)]

    model_a, model_b, errors = gemini_analyzer.analyze_universe(candidates)

    assert len(model_a) == 50
    assert len(model_b) == 50
    assert len(calls) == 100
    assert sum(1 for call in calls if call[2] == "A") == 50
    assert sum(1 for call in calls if call[2] == "B") == 50
    assert errors == []
