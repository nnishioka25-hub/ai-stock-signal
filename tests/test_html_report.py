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
