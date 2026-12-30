import os
import io
import json
import datetime
import requests
import yfinance as yf
import pandas as pd
from google import genai

API_KEY = os.environ.get("GEMINI_API_KEY")

MAX_BUDGET = 150000
MIN_PRICE = 100
MIN_TRADING_VALUE = 100_000_000
MIN_VOL_RATIO = 1.5
MAX_VOL_RATIO = 10.0
MAX_CHG_PCT = 10.0
TAKE_PROFIT_PCT = 0.05
STOP_LOSS_PCT = 0.03
TOP_N = 5

GH_OWNER = "nnishioka25-hub"
GH_REPO = "ai-stock-signal"
GH_WORKFLOW = "main.yml"

client = genai.Client(api_key=API_KEY)
CACHE_FILE = "tse_stocks.csv"
MANUAL_XLSX = "data_j.xlsx"

def get_tse_all_stocks():
    url = "https://www." + "jpx.co.jp/markets/statistics-equities/misc/tvdivq0000001vg2-att/data_j.xlsx"
    headers = {"User-Agent": "Mozilla/5.0"}
    df = None
    if os.path.exists(MANUAL_XLSX):
        df = pd.read_excel(MANUAL_XLSX)
    else:
        try:
            res = requests.get(url, headers=headers, timeout=15)
            res.raise_for_status()
            df = pd.read_excel(io.BytesIO(res.content))
        except Exception as e:
            print(f"JPX取得エラー: {e}")

    if df is not None:
        markets = ["プライム（内国株式）", "スタンダード（内国株式）", "グロース（内国株式）"]
        df = df[df["市場・商品区分"].isin(markets)].copy()
        stock_dict = {f"{str(r['コード']).strip()}.T": str(r["銘柄名"]).strip() for _, r in df.iterrows() if len(str(r["コード"]).strip()) == 4 and str(r["コード"]).strip().isdigit()}
        pd.DataFrame(list(stock_dict.items()), columns=["ticker", "name"]).to_csv(CACHE_FILE, index=False, encoding="utf-8-sig")
        print(f"対象銘柄数: {len(stock_dict)} 社")
        return stock_dict

    if os.path.exists(CACHE_FILE):
        df_c = pd.read_csv(CACHE_FILE)
        return dict(zip(df_c["ticker"], df_c["name"]))
    raise RuntimeError("銘柄リストを取得できませんでした。")

def screen_and_analyze():
    stock_pool = get_tse_all_stocks()
    tickers = list(stock_pool.keys())
    candidates = []
    print("全銘柄スクリーニング中...")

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
                ma5_s = hist["Close"].rolling(window=5).mean()
                ma5 = float(ma5_s.iloc[-1])
                avg_vol = float(hist["Volume"].iloc[-6:-1].mean())
                v_ratio = round(vol / avg_vol, 2) if avg_vol > 0 else 1.0

                if price > ma5 and (MIN_VOL_RATIO <= v_ratio <= MAX_VOL_RATIO):
                    candidates.append({
                        "ticker": ticker, "code": ticker.replace(".T", ""), "name": stock_pool[ticker],
                        "price": round(price, 1), "funds": int(funds), "chg": chg, "v_ratio": v_ratio,
                        "score": v_ratio * (1 + chg / 5),
                        "dates": [d.strftime("%m/%d") for d in hist.index],
                        "closes": [round(float(x), 1) for x in hist["Close"]],
                        "ma5_vals": [round(float(x), 1) if pd.notna(x) else None for x in ma5_s]
                    })
            except Exception:
                continue

    candidates.sort(key=lambda x: x["score"], reverse=True)
    top_picks = candidates[:TOP_N]
    results = []
    print(f"上位 {len(top_picks)} 社をAI分析中...")

    for item in top_picks:
        stock_obj = yf.Ticker(item["ticker"])
        tp = round(item["price"] * (1 + TAKE_PROFIT_PCT), 1)
        sl = round(item["price"] * (1 - STOP_LOSS_PCT), 1)
        news = [n.get("title", "") for n in (stock_obj.news or [])[:3]]
        news_txt = "\n".join(news) if news else "直近ニュースなし（需給・材料による上昇の可能性）"
        prompt = f"日本株の短期トレード専門家として、以下の初動上昇銘柄の背景と戦略を150文字以内で解説してください。文字数は書かないでください。\n銘柄: {item['name']} ({item['code']}) / 現在値: {item['price']}円 (+{item['chg']}%) / 出来高倍率: {item['v_ratio']}倍 / ニュース: {news_txt}"
        res = client.models.generate_content(model="gemini-3.5-flash-lite", contents=prompt)
        item.update({"tp": tp, "sl": sl, "tp_yen": int((tp - item["price"]) * 100), "sl_yen": int((item["price"] - sl) * 100), "comment": res.text.strip()})
        results.append(item)
    return results

def build_html(results):
    jst = datetime.timezone(datetime.timedelta(hours=9))
    now = datetime.datetime.now(jst).strftime("%Y/%m/%d %H:%M")
    tp_l, sl_l = f"+{TAKE_PROFIT_PCT*100:.1f}%", f"-{STOP_LOSS_PCT*100:.1f}%"
    api_host = "api." + "github.com"
    api_url = f"https://{api_host}/repos/{GH_OWNER}/{GH_REPO}/actions/workflows/{GH_WORKFLOW}"
    chart_cdn = "https://cdn." + "jsdelivr.net/npm/chart.js"

    cards = ""
    scripts = ""
    if not results:
        cards = "<p>現在、条件を満たす銘柄はありません。</p>"
    else:
        for i, r in enumerate(results):
            cards += f"<div style='border:2px solid #e63946;border-radius:10px;padding:15px;margin-bottom:20px;background:#fff;'><h3>[{r['code']}] {r['name']} <span style='color:#e63946;'>【買い推奨・初動】</span></h3><p><strong>現在値: {r['price']:,.1f}円</strong> (前日比: +{r['chg']}% / 出来高: {r['v_ratio']}倍)</p><p style='background:#e0fbfc;padding:6px;border-radius:4px;'>100株あたりの必要資金: <strong>約 {r['funds']:,}円</strong></p><div style='height:180px;margin:12px 0;'><canvas id='c_{i}'></canvas></div><p>エントリー目安: <strong>{r['price']:,.1f}円</strong><br><span style='color:green;'>利確({tp_l}): <strong>{r['tp']:,.1f}円</strong>（想定利益: +{r['tp_yen']:,}円）</span><br><span style='color:red;'>損切り({sl_l}): <strong>{r['sl']:,.1f}円</strong>（想定損失: -{r['sl_yen']:,}円）</span></p><p style='background:#f1f3f5;padding:10px;border-radius:6px;'><strong>AI分析・背景:</strong><br>{r['comment']}</p></div>"
            scripts += f"new Chart(document.getElementById('c_{i}'),{{type:'line',data:{{labels:{json.dumps(r['dates'])},datasets:[{{label:'終値',data:{json.dumps(r['closes'])},borderColor:'#e63946',backgroundColor:'rgba(230,57,70,0.1)',borderWidth:2,fill:true}},{{label:'5日線',data:{json.dumps(r['ma5_vals'])},borderColor:'#457b9d',borderWidth:1.5,borderDash:[5,5],pointRadius:0}}]}},options:{{responsive:true,maintainAspectRatio:false}}}});"

    js_btn = f"function resetToken(){{localStorage.removeItem('gh_pat');alert('トークンを消去しました');}}async function triggerScreening(){{const b=document.getElementById('btn'),m=document.getElementById('msg');let t=localStorage.getItem('gh_pat');if(!t){{t=prompt('GitHub専用トークン(Fine-grained PAT)を入力:');if(!t)return;localStorage.setItem('gh_pat',t.trim());}}b.disabled=true;b.style.background='#888';b.innerText='⏳ 指示を送信中...';try{{const r=await fetch('{api_url}/dispatches',{{method:'POST',headers:{{'Accept':'application/vnd.github+json','Authorization':'Bearer '+t}},body:JSON.stringify({{ref:'main'}})}});if(r.status===204){{b.innerText='🔄 分析中（約1〜2分）...';let s=0;const tm=setInterval(async()=>{{s+=10;m.innerText='分析中...('+s+'秒経過)';if(s>=40){{const rr=await fetch('{api_url}/runs?per_page=1',{{headers:{{'Authorization':'Bearer '+t}}}});if(rr.ok){{const d=await rr.json();if(d.workflow_runs&&d.workflow_runs[0].status==='completed'){{clearInterval(tm);m.innerText='✅ 更新完了！リロードします';setTimeout(()=>location.reload(true),3000);}}}}}}}},10000);}}else{{throw new Error('認証エラー:'+r.status);}}}}catch(e){{alert(e.message);b.disabled=false;b.style.background='#2b2d42';b.innerText='🔄 今すぐ最新データに更新（再出力）';}}}}"

    html = f"<!DOCTYPE html><html lang='ja'><head><meta charset='UTF-8'><meta name='viewport' content='width=device-width,initial-scale=1.0'><title>AI東証全銘柄スクリーニング</title><script src='{chart_cdn}'></script></head><body style='font-family:sans-serif;background:#f4f6f9;padding:16px;max-width:800px;margin:auto;'><h1>AI東証全銘柄 自動発掘シグナル（予算{int(MAX_BUDGET/10000)}万円以下）</h1><p>最終更新: <strong>{now} (JST)</strong> ｜ 利確: {tp_l} / 損切り: {sl_l}</p><div style='margin:12px 0;padding:12px;background:#fff;border-radius:10px;border:1px solid #ddd;'><button id='btn' onclick='triggerScreening()' style='width:100%;padding:12px;font-size:16px;font-weight:bold;color:#fff;background:#2b2d42;border:none;border-radius:8px;cursor:pointer;'>🔄 今すぐ最新データに更新（再出力）</button><div id='msg' style='margin-top:8px;font-size:13px;color:#555;text-align:center;'></div><div style='text-align:right;margin-top:4px;'><a href='#' onclick='resetToken();return false;' style='font-size:11px;color:#888;'>トークン再設定</a></div></div><hr>{cards}<script>{scripts}{js_btn}</script></body></html>"

    with open("index.html", "w", encoding="utf-8") as f:
        f.write(html)

if __name__ == "__main__":
    data = screen_and_analyze()
    build_html(data)
    print("完了: index.html を生成しました。")
