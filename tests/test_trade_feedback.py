from stock_signal.trade_feedback import load_trade_feedback


def test_manual_feedback_aggregates_closed_and_open_positions(tmp_path):
    path = tmp_path / "journal.json"
    path.write_text('{"records": ['
        '{"id":"1","code":"1111","status":"決済済み","entryPrice":"100","exitPrice":"110","shares":"100","fees":"10"},'
        '{"id":"2","code":"2222","status":"保有中","entryPrice":"200","shares":"50"}'
        ']}', encoding="utf-8")
    result = load_trade_feedback(path)
    assert result["available"] is True
    assert result["closed_count"] == 1
    assert result["realized_pl_yen"] == 990
    assert result["invested_amount_yen"] == 10000
    assert result["realized_pl_pct"] == 9.9
    assert "銘柄別" not in result["prompt_context"]


def test_csv_feedback_uses_remaining_cost_basis_and_ignores_private_rows(tmp_path):
    path = tmp_path / "journal.json"
    path.write_text('{"records": ['
        '{"id":"b","source":"rakuten_csv","code":"1111","side":"買付","tradeDate":"2026-01-01","rowOrder":0,"shares":100,"price":100,"fee":0,"tax":0,"expense":0},'
        '{"id":"s","source":"rakuten_csv","code":"1111","side":"売付","tradeDate":"2026-01-02","rowOrder":1,"shares":40,"price":110,"fee":0,"tax":0,"expense":0,"realizedPL":400}'
        ']}', encoding="utf-8")
    result = load_trade_feedback(path)
    assert result["closed_count"] == 1
    assert result["realized_pl_yen"] == 400
    assert result["invested_amount_yen"] == 6000
    assert result["realized_pl_pct"] == 10
