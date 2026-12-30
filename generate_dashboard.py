import os
import io
import json
import datetime
import requests
import yfinance as yf
import pandas as pd
from google import genai

# ==========================================
# 【設定エリア】ここを書き換えてチューニングします
# ==========================================
API_KEY = os.environ.get("GEMINI_API_KEY")

MAX_BUDGET = 150000             # 100株あたりの上限予算（円）
MIN_PRICE = 100                 # 最低株価（円）
MIN_TRADING_VALUE = 100_000_000 # 最低売買代金（1億円以上）

MIN_VOL_RATIO = 1.5             # 出来高急増の基準（5日平均の何倍以上か）
MAX_VOL_RATIO = 10.0            # 異常値除外ライン（10倍以上の特殊な大口取引・仕手株を除外）
MAX_CHG_PCT = 10.0              # 上がりすぎ除外ライン（前日比 +10%以上は高値掴み回避のため除外）
TAKE_PROFIT_PCT = 0.05          # 利確ライン（+5.0%）
STOP_LOSS_PCT = 0.03            # 損切りライン（-3.0%）
TOP_N = 5                       # ピックアップする最大銘柄数

# GitHubリポジトリ情報（再出力ボタン用）
GH_OWNER = "nnishioka25-hub"
GH_REPO = "ai-stock-signal"
GH_WORKFLOW = "main.yml"
# ==========================================

client = genai.Client(api_key=API_KEY)
CACHE_FILE = "tse_stocks.csv"
MANUAL_XLSX = "data_j.xlsx"

def get_tse_all_stocks():
    url = "https://www." + "jpx.co.jp/markets/statistics-equities/misc/tvdivq0000001vg2-att/data_j.xlsx"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    df = None

    if os.path.exists(MANUAL_XLSX):
        print("ローカルの data_j.xlsx を読み込みます...")
        df = pd.read_excel(MANUAL_XLSX)
    else:
        try:
            print("JPXから東証全銘柄リストを取得中...")
            res = requests.get(url, headers=headers, timeout=15)
            res.raise_for_status()
            df = pd.read_excel(io.BytesIO(res.content))
        except Exception as e:
            print(f"JPX取得エラー: {e}")

    if df is not None:
        markets = ["プライム（内国株式）", "スタンダード（内国株式）", "グロース（内国株式）"]
        df = df[df["市場・商品区分"].isin(markets)].copy()
        stock_dict = {}
        for _, row in df.iterrows():
            code = str(row["コード"]).strip()
            if len(code) == 4 and code.isdigit():
                stock_dict[f"{code}.T"] = str(row["銘柄名"]).strip()
        pd.DataFrame(list(stock_dict.items()), columns=["ticker", "name"]).to_csv(CACHE_FILE, index=False, encoding="utf-8-sig")
        print(f"対象銘柄数: {len(stock_dict)} 社を取得しました。")
        return stock_dict

    if os.path.exists(CACHE_FILE):
        df_cache = pd.read_csv(CACHE_FILE)
        return dict(zip(df_cache["ticker"], df_cache["name"]))

    raise RuntimeError("銘柄リストを取得できませんでした。")

def screen_and_analyze():
    stock_pool = get_tse_all_stocks()
    tickers = list(stock_pool.keys())
    candidates = []

    print(f"全銘柄をスクリーニング中（予算上限: {MAX_BUDGET:,}円 / 出来高 {MIN_VOL_RATIO}〜{MAX_VOL_RATIO}倍）...")
    for i in range(0, len(tickers), 500):
        batch = tickers[i:i + 500]
        print(f"  処理中: {i + 1} 〜 {min(i + 500, len(tickers))} 社目...")
        try:
            data = yf.download(batch, period="1mo", group_by="ticker", progress=False, threads=True)
        except Exception:
            continue

        for ticker in batch:
            try:
                if ticker not in data.columns.levels[0]:
                    continue
                hist = data[ticker].dropna(subset=["Close", "Volume"])
                if len(hist) < 10:
                    continue

                price = float(hist["Close"].iloc[-1])
                funds = price * 100
                if funds > MAX_BUDGET or price < MIN_PRICE:
                    continue

                vol = float(hist["Volume"].iloc[-1])
                if (price * vol) < MIN_TRADING_VALUE:
                    continue

                prev = float(hist["Close"].iloc[-2])
                chg = round(((price - prev) / prev) * 100, 2)
                if chg <= 0 or chg >= MAX_CHG_PCT:
                    continue

                ma5_series = hist["Close"].rolling(window=5).mean()
                ma5 = float(ma5_series.iloc[-1])
                avg_vol = float(hist["Volume"].iloc[-6:-1].mean())
                v_ratio = round(vol / avg_vol, 2) if avg_vol > 0 else 1.0

                if price > ma5 and (MIN_VOL_RATIO <= v_ratio <= MAX_VOL_RATIO):
                    dates = [d.strftime("%m/%d") for d in hist.index]
                    closes = [round(float(x), 1) for x in hist["Close"]]
                    ma5_vals = [round(float(x), 1) if pd.notna(x) else None for x in ma5_series]

                    candidates.append({
                        "ticker": ticker,
                        "code": ticker.replace(".T", ""),
                        "name": stock_pool[ticker],
                        "price": round(price, 1),
                        "funds": int(funds),
                        "chg": chg,
                        "v_ratio": v_ratio,
                        "score": v_ratio * (1 + chg / 5),
                        "dates": dates,
                        "closes": closes,
                        "ma5_vals": ma5_vals
                    })
            except Exception:
                continue

    candidates.sort(key=lambda x: x["score"], reverse=True)
    top_picks = candidates[:TOP_N]
    results = []
    print(f"条件突破 {len(candidates)} 社から上位 {len(top_picks)} 社をAI分析中...")

    for item in top_picks:
        stock_obj = yf.Ticker(item["ticker"])
        tp = round(item["price"] * (1 + TAKE_PROFIT_PCT), 1)
        sl = round(item["price"] * (1 - STOP_LOSS_PCT), 1)
        tp_yen = int((tp - item["price"]) * 100)
        sl_yen = int((item["price"] - sl) * 100)

        news = [n.get("title", "") for n in (stock_obj.news or [])[:3]]
        news_txt = "\n".join(news) if news else "直近ニュースなし（需給・材料による上昇の可能性）"

        prompt = (
            f"日本株の短期トレード専門家として、以下の初動上昇銘柄が注目される背景と戦略を150文字以内で簡潔に解説してください。文字数は書かないでください。\n"
            f"銘柄: {item['name']} ({item['code']}) / 現在値: {item['price']}円 (+{item['chg']}%) / 出来高倍率: {item['v_ratio']}倍 / ニュース: {news_txt}"
        )
        res = client.models.generate_content(model="gemini-3.5-flash-lite", contents=prompt)
        item.update({"tp": tp, "sl": sl, "tp_yen": tp_yen, "sl_yen": sl_yen, "comment": res.text.strip()})
        results.append(item)

    return results

def build_html(results):
    jst = datetime.timezone(datetime.timedelta(hours=9))
    now = datetime.datetime.now(jst).strftime("%Y/%m/%d %H:%M")
    tp_label = f"+{TAKE_PROFIT_PCT * 100:.1f}%"
    sl_label = f"-{STOP_LOSS_PCT * 100:.1f}%"
    budget_man = int(MAX_BUDGET / 10000)

    body = (
        f"<h1>AI東証全銘柄 自動発掘シグナル（予算{budget_man}万円以下）</h1>"
        f"<p>最終更新: <strong>{now} (JST)</strong> ｜ 利確: {tp_label} / 損切り: {sl_label}</p>"
        f"<div style='margin: 12px 0; padding: 12px; background: #fff; border-radius: 10px; border: 1px solid #ddd;'>"
        f"<button id='rerun-btn' onclick='triggerScreening()' style='width: 100%; padding: 12px; font-size: 16px; font-weight: bold; color: #fff; background: #2b2d42; border: none; border-radius: 8px; cursor: pointer;'>🔄 今すぐ最新データに更新（再出力）</button>"
        f"<div id='status-msg' style='margin-top: 8px; font-size: 13px; color: #555; text-align: center;'></div>"
        f"<div style='text-align: right; margin-top: 4px;'><a href='#' onclick='resetToken(); return false;' style='font-size: 11px; color: #888;'>トークン再設定</a></div>"
        f"</div><hr>"
    )
    scripts = ""
    dash_array = json.dumps([5, 5])

    if not results:
        body += "<p>現在、条件を満たす銘柄はありません。</p>"
    else:
        for idx, r in enumerate(results):
            chart_id = f"chart_{idx}"
            body += (
                f"<div style='border:2px solid #e63946; border-radius:10px; padding:15px; margin-bottom:20px; background:#fff; box-shadow:0 2px 5px rgba(0,0,0,0.05);'>"
                f"<h3>[{r['code']}] {r['name']} <span style='color:#e63946;'>【買い推奨・初動】</span></h3>"
                f"<p><strong>現在値: {r['price']:,.1f}円</strong> (前日比: +{r['chg']}% / 出来高: {r['v_ratio']}倍)</p>"
                f"<p style='background:#e0fbfc; padding:6px; border-radius:4px;'>100株あたりの必要資金: <strong>約 {r['funds']:,}円</strong></p>"
                f"<div style='height:180px; margin:12px 0;'><canvas id='{chart_id}'></canvas></div>"
                f"<p>エントリー目安: <strong>{r['price']:,.1f}円</strong><br>"
                f"<span style='color:green;'>利確({tp_label}): <strong>{r['tp']:,.1f}円</strong>（想定利益: +{r['tp_yen']:,}円）</span><br>"
                f"<span style='color:red;'>損切り({sl_label}): <strong>{r['sl']:,.1f}円</strong>（想定損失: -{r['sl_yen']:,}円）</span></p>"
                f"<p style='background:#f1f3f5; padding:10px; border-radius:6px;'><strong>AI分析・背景:</strong><br>{r['comment']}</p>"
                f"</div>"
            )
            scripts += (
                f"new Chart(document.getElementById('{chart_id}'), {{"
                f"type: 'line', data: {{ labels: {json.dumps(r['dates'])}, datasets: ["
                f"{{ label: '終値 (円)', data: {json.dumps(r['closes'])}, borderColor: '#e63946', backgroundColor: 'rgba(230,57,70,0.1)', borderWidth: 2, fill: true, tension: 0.2 }},"
                f"{{ label: '5日移動平均線', data: {json.dumps(r['ma5_vals'])}, borderColor: '#457b9d', borderWidth: 1.5, borderDash: {dash_array}, pointRadius: 0 }}"
                f"] }}, options: {{ responsive: true, maintainAspectRatio: false, plugins: {{ legend: {{ position: 'top', labels: {{ boxWidth: 12, font: {{ size: 11 }} }} }} }} }} }});\n"
            )

    api_host = "api.github." + "com"
    api_base = f"https://{api_host}/repos/{GH_OWNER}/{GH_REPO}/actions/workflows/{GH_WORKFLOW}"
    action_js = (
        "function resetToken() { localStorage.removeItem('gh_pat'); alert('トークンを消去しました。'); }\n"
        "async function triggerScreening() {\n"
        "  const btn = document.getElementById('rerun-btn');\n"
        "  const msg = document.getElementById('status-msg');\n"
        "  let token = localStorage.getItem('gh_pat');\n"
        "  if (!token) {\n"
        "    token = prompt('初回設定：GitHub専用トークン（Fine-grained PAT）を入力してください：');\n"
        "    if (!token) return;\n"
        "    localStorage.setItem('gh_pat', token.trim());\n"
