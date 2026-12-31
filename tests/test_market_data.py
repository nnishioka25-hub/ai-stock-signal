import sys
import types

# The code-cleaning helper does not use yfinance; stub its optional runtime module
# so this unit test can run in minimal environments without installing the downloader.
sys.modules.setdefault("yfinance", types.ModuleType("yfinance"))

from stock_signal.market_data import _clean_code


def test_clean_code_accepts_numeric_and_new_alphanumeric_tse_codes():
    assert _clean_code("7203.0") == "7203"
    assert _clean_code("130A") == "130A"
    assert _clean_code("13A0") == "13A0"
    assert _clean_code("ABC") is None
