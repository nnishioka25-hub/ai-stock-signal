import json

from stock_signal.backtest import summarize_backtest


def test_backtest_summary_includes_win_loss_profit_factor_and_drawdown(tmp_path):
    run = {
        "signal_date": "2026-01-05",
        "backtest": {
            "ensemble": {
                "1111.T": {"1": {"estimated_net_return_pct": 2.0}},
                "2222.T": {"1": {"estimated_net_return_pct": -1.0}},
            }
        },
    }
    (tmp_path / "20260105.json").write_text(json.dumps(run), encoding="utf-8")
    result = summarize_backtest(tmp_path)["ensemble"]["1"]
    assert result["observations"] == 2
    assert result["win_rate_pct"] == 50.0
    assert result["average_net_return_pct"] == 0.5
    assert result["average_profit_pct"] == 2.0
    assert result["average_loss_pct"] == -1.0
    assert result["profit_factor"] == 2.0
    assert result["payoff_ratio"] == 2.0
    assert result["signal_series_max_drawdown_pct"] is not None
