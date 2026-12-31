from stock_signal.html_report import build_html


def test_html_report_is_japanese_and_has_no_secret_or_trade_api():
    report = {
        "generated_at_jst": "2026-12-31 08:15:00",
        "complete": False,
        "summary": {
            "candidate_count": 0, "model_a_count": 0, "model_b_count": 0,
            "evaluation_count": 0, "consensus_count": 0,
            "downloaded_history_count": 0, "price_basis_date": "取得なし",
        },
        "errors": [], "candidates": [], "top_picks": [], "backtest_summary": {},
    }
    html = build_html(report)
    assert "AI Stock Signal" in html
    assert "楽天証券への自動ログイン" in html
    assert "localStorage" not in html
    assert "gh_pat" not in html
    assert "GEMINI_API_KEY" not in html



def test_html_report_contains_manual_rakuten_order_memo_without_order_integration():
    report = {
        "generated_at_jst": "2026-12-31 08:15:00",
        "complete": True,
        "summary": {
            "candidate_count": 1, "model_a_count": 1, "model_b_count": 1,
            "evaluation_count": 2, "consensus_count": 1,
            "downloaded_history_count": 1, "price_basis_date": "2026-12-30",
        },
        "errors": [],
        "top_picks": [],
        "backtest_summary": {},
        "candidates": [{
            "ticker": "1234.T", "code": "1234", "name": "テスト銘柄",
            "market": "プライム", "signal_date": "2026-12-30",
            "price": 1000, "change_1d_pct": 1.2, "volume_ratio": 2.0,
            "board_lot_cost_yen": 100000, "board_lot_shares": 100,
            "quant_score": 80, "agreement_score": 10,
            "consensus": "両AI一致・候補", "final_score": 85,
            "price_levels": {
                "entry_reference": 1000, "take_profit": 1040,
                "stop_loss": 970, "risk_reward": 1.33,
                "status": "参考値・前日終値基準",
            },
            "chart": {"dates": [], "close": [], "ma5": [], "ma20": []},
            "news": [], "news_status": "取得なし",
            "ai_a": None, "ai_b": None,
        }],
    }
    rendered = build_html(report)
    assert "楽天証券 注文設定メモ" in rendered
    assert "逆指値付通常注文" in rendered
    assert "利確用の売り指値" in rendered
    assert "損切りの発動条件" in rendered
    assert "copyOrderMemo" in rendered
    assert "自動注文" in rendered
