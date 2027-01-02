"""Self-contained Japanese HTML dashboard renderer."""
from __future__ import annotations

import html
from datetime import datetime, timezone, timedelta
from typing import Any
from urllib.parse import urlparse

JST = timezone(timedelta(hours=9))


def esc(value: Any) -> str:
    if value is None:
        return "—"
    return html.escape(str(value), quote=True)


def yen(value: Any) -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value):,.0f}円"
    except (TypeError, ValueError):
        return "—"


def pct(value: Any, signed: bool = True) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
        return f"{number:+.2f}%" if signed else f"{number:.2f}%"
    except (TypeError, ValueError):
        return "—"


def safe_url(value: Any) -> str:
    raw = str(value or "").strip()
    parsed = urlparse(raw)
    return raw if parsed.scheme == "https" and parsed.netloc else ""


def list_html(items: Any) -> str:
    if not items:
        return "<p class='muted'>記載なし</p>"
    return "<ul>" + "".join(f"<li>{esc(x)}</li>" for x in items) + "</ul>"


def sparkline(stock: dict[str, Any]) -> str:
    chart = stock.get("chart") or {}
    series = chart.get("close") or []
    ma5 = chart.get("ma5") or []
    ma20 = chart.get("ma20") or []
    if len(series) < 2:
        return "<p class='muted'>チャートデータなし</p>"
    all_values = [float(x) for x in series if x is not None]
    if not all_values:
        return "<p class='muted'>チャートデータなし</p>"
    low, high = min(all_values), max(all_values)
    span = max(high - low, 0.0001)
    width, height, pad = 760, 150, 8

    def path(values: list[Any]) -> str:
        coords = []
        usable = [(i, float(v)) for i, v in enumerate(values) if v is not None]
        if len(usable) < 2:
            return ""
        for i, value in usable:
            x = pad + i * (width - pad * 2) / max(len(values) - 1, 1)
            y = height - pad - ((value - low) / span) * (height - pad * 2)
            coords.append(f"{x:.1f},{y:.1f}")
        return "M " + " L ".join(coords)

    close_path = path(series)
    ma5_path = path(ma5)
    ma20_path = path(ma20)
    return (
        f"<svg class='sparkline' viewBox='0 0 {width} {height}' role='img' aria-label='終値と移動平均線'>"
        f"<path d='{close_path}' fill='none' stroke='#dc4557' stroke-width='3'/>"
        f"<path d='{ma5_path}' fill='none' stroke='#2f73c8' stroke-width='2' stroke-dasharray='7 4'/>"
        f"<path d='{ma20_path}' fill='none' stroke='#d58a24' stroke-width='2' stroke-dasharray='3 4'/>"
        "</svg><div class='legend'><span>終値</span><span>5日線</span><span>20日線</span></div>"
    )


def news_html(stock: dict[str, Any]) -> str:
    news = stock.get("news") or []
    if not news:
        return f"<p class='muted'>ニュース：{esc(stock.get('news_status', '取得なし'))}。ニュースを材料とした判断は行っていません。</p>"
    entries = []
    for item in news:
        url = safe_url(item.get("url"))
        title = esc(item.get("title"))
        title_html = f"<a href='{esc(url)}' target='_blank' rel='noopener noreferrer'>{title}</a>" if url else title
        entries.append(
            f"<li>{title_html}<small>{esc(item.get('publisher'))}　{esc(item.get('published_at'))}</small></li>"
        )
    return "<ul class='news-list'>" + "".join(entries) + "</ul>"


def evaluation_html(label: str, evaluation: dict[str, Any] | None) -> str:
    if not evaluation:
        return f"<section class='ai-panel'><h4>{esc(label)}</h4><p class='warning-text'>未分析・分析失敗</p></section>"
    decision = evaluation.get("decision", "—")
    decision_class = "good" if decision == "BUY_CANDIDATE" else "bad" if decision == "AVOID" else "neutral"
    return f"""
    <section class='ai-panel'>
      <div class='ai-heading'><h4>{esc(label)}</h4><span class='pill {decision_class}'>{esc(decision)}</span></div>
      <div class='ai-scores'><strong>{esc(evaluation.get('rating'))}<small>/100点</small></strong><span>確信度 {esc(evaluation.get('confidence'))}/100</span></div>
      <h5>評価理由</h5><p>{esc(evaluation.get('reasoning'))}</p>
      <div class='two-col'><div><h5>上昇要因</h5>{list_html(evaluation.get('positives'))}</div><div><h5>リスク</h5>{list_html(evaluation.get('risks'))}</div></div>
      <h5>ニュース評価</h5><p>{esc(evaluation.get('news_assessment'))}</p>
      <h5>上昇シナリオ</h5><p>{esc(evaluation.get('bull_case'))}</p>
      <h5>下落シナリオ</h5><p>{esc(evaluation.get('bear_case'))}</p>
      <div class='two-col'><div><h5>エントリー条件</h5>{list_html(evaluation.get('entry_conditions'))}</div><div><h5>見送り条件</h5>{list_html(evaluation.get('avoid_conditions'))}</div></div>
      <p class='muted tiny'>モデル：{esc(evaluation.get('model_id'))} / 入力データSHA-256：{esc(str(evaluation.get('input_sha256', ''))[:16])}…</p>
    </section>"""


def order_note_html(stock: dict[str, Any]) -> str:
    """Render a manual Rakuten Securities order memo; never submits an order."""
    levels = stock.get("price_levels") or {}
    entry = levels.get("entry_reference")
    take_profit = levels.get("take_profit")
    stop_loss = levels.get("stop_loss")
    shares = int(stock.get("board_lot_shares") or 100)
    code = esc(stock.get("code"))
    name = esc(stock.get("name"))

    def data_price(value: Any) -> str:
        try:
            number = float(value)
            return f"{number:.4f}".rstrip("0").rstrip(".")
        except (TypeError, ValueError):
            return ""

    def signed_yen(value: Any) -> str:
        if value is None:
            return "算出不可"
        try:
            amount = int(round(float(value)))
            return f"{amount:+,}円"
        except (TypeError, ValueError):
            return "算出不可"

    profit_estimate = None
    loss_estimate = None
    try:
        if entry is not None and take_profit is not None:
            profit_estimate = (float(take_profit) - float(entry)) * shares
        if entry is not None and stop_loss is not None:
            loss_estimate = (float(stop_loss) - float(entry)) * shares
    except (TypeError, ValueError):
        pass

    values_available = all(x is not None for x in (entry, take_profit, stop_loss))
    copy_attrs = (
        f"data-code='{code}' data-name='{name}' "
        f"data-entry='{esc(data_price(entry))}' "
        f"data-tp='{esc(data_price(take_profit))}' "
        f"data-sl='{esc(data_price(stop_loss))}' "
        f"data-shares='{shares}'"
    )
    if values_available:
        body = f"""
        <div class='order-note-grid'>
          <div><label>購入検討の基準価格（直近終値）</label><strong>{yen(entry)}</strong></div>
          <div><label>実際の買付価格</label><strong>当日の気配を見て手動決定</strong></div>
          <div><label>利確用の売り指値（参考）</label><strong class='positive'>{yen(take_profit)}</strong></div>
          <div><label>損切りの発動条件（参考）</label><strong class='negative'>市場価格が {yen(stop_loss)} 以下</strong></div>
          <div><label>{shares}株の利確目安損益</label><strong class='positive'>{signed_yen(profit_estimate)}</strong></div>
          <div><label>{shares}株の損切り目安損益</label><strong class='negative'>{signed_yen(loss_estimate)}</strong></div>
        </div>
        <p class='muted tiny'>損益目安は直近終値を基準にした概算です。実際の買付約定価格が異なる場合、損益は変わります。税金・手数料・スリッページを含みません。</p>
        <button class='copy-btn copy-order-btn' {copy_attrs} onclick='copyOrderMemo(this)'>楽天証券用の注文メモをコピー</button>
        """
    else:
        body = "<div class='warning-box'>ATRまたは価格条件が不足しているため、利確・損切りの注文価格を算出できません。注文価格を推測で補完しないでください。</div>"

    return f"""
    <section class='order-note'>
      <div class='order-note-heading'><h4>楽天証券 注文設定メモ</h4><span class='pill neutral'>手動入力用・未発注</span></div>
      <p class='muted'>この欄は注文内容を整理するためのメモです。AI Stock Signalから証券口座への接続・注文送信は行いません。</p>
      {body}
      <div class='order-method'>
        <strong>利確・損切りを設定する際の注文方式候補</strong>
        <p><b>逆指値付通常注文（国内株式・現物売り）</b>を確認してください。通常の売り指値（利確目安）を先に出し、その注文が約定する前に損切りの逆指値条件に達すると、通常注文が逆指値注文に訂正される方式です。</p>
        <p>逆指値が発動した後の執行方法（成行・指値）は、注文画面でご自身が選択してください。成行でも指定価格での約定は保証されず、指値では売れ残る可能性があります。</p>
        <p><b>5営業日以内に再確認：</b>注文の有効期限と保有期限は別です。注文が失効した場合や5営業日経過時に保有が続いている場合は、必ずご自身で状況を確認してください。</p>
        <p class='tiny'><a href='https://www.rakuten-sec.co.jp/web/domestic/stock/rule/stop_limit.html' target='_blank' rel='noopener noreferrer'>楽天証券：逆指値注文の仕組み</a> ／ <a href='https://www.rakuten-sec.co.jp/ITS/marketspeed/onLineHelp/msman1_12_1.html' target='_blank' rel='noopener noreferrer'>現物取引の注文方法</a></p>
      </div>
    </section>"""


def stock_card(stock: dict[str, Any], rank: int | None = None) -> str:
    levels = stock.get("price_levels") or {}
    level_note = levels.get("status", "")
    final_score = stock.get("final_score")
    badge = stock.get("consensus", "未判定")
    return f"""
    <article class='stock-card' id='stock-{esc(stock.get('code'))}'>
      <div class='stock-top'>
        <div><div class='rank-label'>{f'RANK {rank}' if rank else '分析対象'}</div><h3>{esc(stock.get('name'))} <small>({esc(stock.get('code'))})</small></h3><p class='muted'>{esc(stock.get('market'))} / データ基準日 {esc(stock.get('signal_date'))}</p></div>
        <div class='score-block'><strong>{esc(final_score) if final_score is not None else '—'}</strong><small>/100</small><span>{esc(badge)}</span></div>
      </div>
      <div class='metrics-grid'>
        <div><label>前日終値</label><strong>{yen(stock.get('price'))}</strong></div>
        <div><label>前日比</label><strong>{pct(stock.get('change_1d_pct'))}</strong></div>
        <div><label>出来高倍率</label><strong>{esc(stock.get('volume_ratio'))}倍</strong></div>
        <div><label>100株参考額</label><strong>{yen(stock.get('board_lot_cost_yen'))}</strong></div>
        <div><label>定量スコア</label><strong>{esc(stock.get('quant_score'))}/100</strong></div>
        <div><label>AI一致度</label><strong>{esc(stock.get('agreement_score'))}/10</strong></div>
      </div>
      {sparkline(stock)}
      <div class='levels-grid'>
        <div><label>エントリー参考</label><strong>{yen(levels.get('entry_reference'))}</strong></div>
        <div><label>利確参考</label><strong>{yen(levels.get('take_profit'))}</strong></div>
        <div><label>損切り参考</label><strong>{yen(levels.get('stop_loss'))}</strong></div>
        <div><label>リスクリワード</label><strong>{esc(levels.get('risk_reward')) if levels.get('risk_reward') is not None else '—'}</strong></div>
      </div>
      <p class='muted tiny'>価格目安：{esc(level_note)}。翌営業日の実際の約定価格ではありません。</p>
      <div class='button-row'><button class='copy-btn' onclick="copyCode('{esc(stock.get('code'))}')">銘柄コードをコピー</button><a class='text-link' href='https://www.rakuten-sec.co.jp/' target='_blank' rel='noopener noreferrer'>楽天証券を開く</a></div>
      {order_note_html(stock)}
      <details class='detail-panel'><summary>AIの詳細評価・ニュース・根拠を見る</summary>
        <div class='two-col'><div><h4>定量指標</h4><dl class='facts'>
          <dt>3日騰落率</dt><dd>{pct(stock.get('change_3d_pct'))}</dd><dt>5日騰落率</dt><dd>{pct(stock.get('change_5d_pct'))}</dd><dt>20日騰落率</dt><dd>{pct(stock.get('change_20d_pct'))}</dd><dt>20日平均売買代金</dt><dd>{yen(stock.get('average_turnover_20d_yen'))}</dd><dt>ATR(14)</dt><dd>{yen(stock.get('atr14'))}</dd><dt>20日支持線</dt><dd>{yen(stock.get('support_20d'))}</dd><dt>20日抵抗線</dt><dd>{yen(stock.get('resistance_20d'))}</dd><dt>TOPIX対比強度</dt><dd>{pct(stock.get('relative_strength_20d_pct'))}</dd>
        </dl></div><div><h4>ニュース</h4>{news_html(stock)}</div></div>
        <div class='two-col'>{evaluation_html('Gemini A：上昇可能性', stock.get('ai_a'))}{evaluation_html('Gemini B：リスク審査', stock.get('ai_b'))}</div>
      </details>
    </article>"""


def _backtest_html(backtest: dict[str, Any]) -> str:
    labels = {
        "quant_only": "定量分析のみ", "model_a_only": "Gemini Aのみ",
        "model_b_only": "Gemini Bのみ", "ensemble": "2モデル合議",
    }
    rows = []
    for method, horizons in backtest.items():
        for horizon, values in horizons.items():
            count = values.get("observations", 0)
            win = values.get("win_rate_pct")
            avg = values.get("average_net_return_pct")
            avg_profit = values.get("average_profit_pct")
            avg_loss = values.get("average_loss_pct")
            factor = values.get("profit_factor")
            payoff = values.get("payoff_ratio")
            drawdown = values.get("signal_series_max_drawdown_pct")
            rows.append(
                f"<tr><td>{esc(labels.get(method, method))}</td><td>{esc(horizon)}営業日</td>"
                f"<td>{count}</td><td>{(str(win)+'%') if win is not None else '—'}</td>"
                f"<td>{(str(avg)+'%') if avg is not None else '—'}</td>"
                f"<td>{(str(avg_profit)+'%') if avg_profit is not None else '—'}</td>"
                f"<td>{(str(avg_loss)+'%') if avg_loss is not None else '—'}</td>"
                f"<td>{factor if factor is not None else '—'}</td>"
                f"<td>{payoff if payoff is not None else '—'}</td>"
                f"<td>{(str(drawdown)+'%') if drawdown is not None else '—'}</td></tr>"
            )
    if not rows:
        return "<p class='muted'>蓄積データがありません。シグナルの将来価格が確定すると順次集計されます。</p>"
    return "<div class='table-wrap'><table><thead><tr><th>方式</th><th>保有日数</th><th>件数</th><th>勝率</th><th>平均損益</th><th>平均利益</th><th>平均損失</th><th>損益比（平均）</th><th>プロフィットファクター</th><th>参考最大DD</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table></div><p class='muted tiny'>参考最大DDはシグナル日ごとの等ウェイト平均リターン系列から算出した診断値です。保有期間の重複や資金拘束を考慮した実ポートフォリオの最大ドローダウンではありません。</p>"




def trade_journal_html() -> str:
    """Client-side trade journal and Rakuten domestic-stock CSV importer."""
    return """
<section class="block" id="tradeJournal">
  <h2>トレード記録・フィードバック</h2>
  <p class="muted">楽天証券の国内株式・現物取引履歴CSVを読み込み、損益を計算して非公開リポジトリへ自動同期します。CSVファイル自体は送信せず、解析した取引記録だけを送信します。</p>
  <div class="warning-box"><strong>初回のみ同期設定が必要です。</strong><p class="tiny">管理者から受け取った同期キーを登録してください。GitHubアクセストークンはHTMLに入力しません。</p><div class="button-row"><input id="syncKeyInput" type="password" autocomplete="off" placeholder="同期キー（初回設定）" style="max-width:320px;padding:9px;border:1px solid var(--line);border-radius:8px"><button type="button" onclick="saveSyncSettings()">同期キーを保存</button><button type="button" onclick="clearSyncSettings()">解除</button></div><p class="tiny muted" id="syncStatus" role="status">同期設定を確認してください。</p></div>
  <div class="journal-import-panel">
    <strong>楽天証券CSVの取り込み</strong>
    <p class="muted tiny">楽天証券の「取引履歴（国内株式）」で種別を「現物」にし、可能なら期間を「すべて」にしてCSV保存してください。初回は過去の買付履歴も含めると、売却損益をより正確に計算できます。</p>
    <div class="button-row">
      <label class="import-btn">楽天証券CSVを読み込む<input id="rakutenCsvImport" type="file" accept=".csv,text/csv" onchange="importRakutenCsv(event)"></label>
      <span class="muted tiny">対応：国内株式・現物／Shift-JIS・CP932</span>
    </div>
    <p class="muted tiny" id="csvImportMessage" role="status" aria-live="polite"></p>
  </div>
  <details class="detail-panel">
    <summary>手動で記録を追加・編集</summary>
    <input type="hidden" id="journalId" value="">
    <div class="journal-grid">
      <label>銘柄コード<input id="journalCode" maxlength="12" placeholder="例：7203"></label>
      <label>銘柄名<input id="journalName" maxlength="80" placeholder="例：トヨタ自動車"></label>
      <label>記録区分<select id="journalStatus"><option value="保有中">購入・保有中</option><option value="決済済み">売却・決済済み</option><option value="見送り">見送り</option><option value="未約定">未約定</option></select></label>
      <label>購入日<input id="journalEntryDate" type="date"></label>
      <label>購入約定価格（円）<input id="journalEntryPrice" type="number" min="0" step="0.1" placeholder="例：2850"></label>
      <label>株数<input id="journalShares" type="number" min="1" step="1" value="100"></label>
      <label>売却日<input id="journalExitDate" type="date"></label>
      <label>売却約定価格（円）<input id="journalExitPrice" type="number" min="0" step="0.1" placeholder="決済時に入力"></label>
      <label>売買手数料等（合計・円）<input id="journalFees" type="number" min="0" step="1" value="0"></label>
      <label>結果・理由<select id="journalReason"><option>AI候補を購入</option><option>利益確定</option><option>損切り</option><option>期限到来</option><option>価格条件不一致</option><option>時間がなく見送り</option><option>注文未約定</option><option>その他</option></select></label>
    </div>
    <label class="journal-wide">メモ<textarea id="journalNote" rows="2" maxlength="1000" placeholder="約定のずれ、判断理由、想定外の出来事など"></textarea></label>
    <div class="button-row">
      <button class="primary-btn" id="journalSave" type="button" onclick="saveJournalRecord()">記録を保存</button>
      <button type="button" onclick="resetJournalForm()">入力をクリア</button>
    </div>
    <p class="muted tiny" id="journalMessage" role="status" aria-live="polite"></p>
  </details>
  <div class="button-row">
    <button type="button" onclick="exportJournal()">取引記録をJSONバックアップ</button>
    <label class="import-btn">JSONバックアップを復元<input id="journalImport" type="file" accept="application/json,.json" onchange="importJournal(event)"></label>
  </div>
  <div class="journal-stats" id="journalStats"></div>
  <div class="table-wrap"><table id="journalTable"><thead><tr><th>銘柄</th><th>取引</th><th>約定日</th><th>約定単価</th><th>数量</th><th>概算実現損益</th><th>区分・理由</th><th>操作</th></tr></thead><tbody><tr><td colspan="8">記録はまだありません。</td></tr></tbody></table></div>
  <p class="muted tiny">CSVの買付・売付を約定単位で保存します。CSVに含まれる買付履歴をもとに移動平均法で売却損益を概算します。読み込んだ期間より前の買付がある場合、その売却損益は「算出不可」となります。税金・配当・株式分割等を含む正式な税務計算には使用せず、確定申告には楽天証券の正式書類を利用してください。</p>
  <p class="muted tiny">保存先はこのブラウザのローカルストレージです。ブラウザデータの消去・端末故障に備え、CSVを削除する前にJSONバックアップを作成することを推奨します。</p>
</section>
<script>
const JOURNAL_KEY = "aiStockSignal.tradeJournal.v1";
const SYNC_KEY = "aiStockSignal.privateSyncKey.v1";
const SYNC_ENDPOINT = "https://ai-stock-signal-sync.YOUR_SUBDOMAIN.workers.dev";
function saveSyncSettings(){const key=document.getElementById("syncKeyInput").value.trim();if(!key){syncSetStatus("同期キーを入力してください。");return;}localStorage.setItem(SYNC_KEY,key);document.getElementById("syncKeyInput").value="";syncSetStatus("同期キーを保存しました。CSVを取り込むと自動同期します。");}
function clearSyncSettings(){localStorage.removeItem(SYNC_KEY);syncSetStatus("同期設定を解除しました。");}
function syncSetStatus(message){const el=document.getElementById("syncStatus");if(el)el.textContent=message;}
async function syncJournalToPrivate(){const key=localStorage.getItem(SYNC_KEY);if(!key){syncSetStatus("同期キー未設定。初回設定を行ってください。");return false;}try{const response=await fetch(SYNC_ENDPOINT,{method:"POST",headers:{"Content-Type":"application/json","Authorization":"Bearer "+key},body:JSON.stringify({format:"AI Stock Signal trade journal",version:2,records:journalLoad()})});if(!response.ok)throw new Error("HTTP "+response.status);const result=await response.json();syncSetStatus("非公開リポジトリへ同期しました（"+result.record_count+"件）。");return true;}catch(error){syncSetStatus("同期に失敗しました。接続設定・通信状態を確認してください。");return false;}}
function journalLoad() {
  try { const value = JSON.parse(localStorage.getItem(JOURNAL_KEY) || "[]"); return Array.isArray(value) ? value : []; }
  catch (_) { return []; }
}
function journalStore(rows) {
  try { localStorage.setItem(JOURNAL_KEY, JSON.stringify(rows)); return true; }
  catch (_) { journalSetMessage("保存容量が不足しています。JSONバックアップを作成し、不要な記録を整理してください。"); return false; }
}
function journalText(id) { return document.getElementById(id).value.trim(); }
function journalSetMessage(message) { const el=document.getElementById("journalMessage"); if(el) el.textContent=message; }
function csvSetMessage(message) { document.getElementById("csvImportMessage").textContent=message; }
function journalProfit(item) {
  const entry = Number(item.entryPrice), exit = Number(item.exitPrice), shares = Number(item.shares), fees = Number(item.fees || 0);
  if (item.status !== "決済済み" || !(entry > 0) || !(exit > 0) || !(shares > 0)) return null;
  return (exit - entry) * shares - fees;
}
function yenText(value) { return value == null || !Number.isFinite(Number(value)) ? "—" : Math.round(Number(value)).toLocaleString("ja-JP")+"円"; }
function renderJournal() {
  const rows = journalLoad(), tbody = document.querySelector("#journalTable tbody");
  tbody.replaceChildren();
  let closed=0,wins=0,manualProfit=0,csvCount=0,csvProfit=0,csvProfitCount=0,buyQty=0,sellQty=0;
  rows.forEach(item => {
    const tr=document.createElement("tr"), isCsv=item.source==="rakuten_csv";
    let values;
    if(isCsv) {
      csvCount++;
      if(item.side==="買付") buyQty+=Number(item.shares||0);
      if(item.side==="売付") sellQty+=Number(item.shares||0);
      if(item.realizedPL!=null) { csvProfit+=Number(item.realizedPL); csvProfitCount++; }
      values=[item.code+" "+item.name,item.side,item.tradeDate||"—",yenText(item.price),Number(item.shares||0).toLocaleString("ja-JP")+"株",item.realizedPL==null?(item.side==="売付"?"算出不可":"—"):yenText(item.realizedPL),"楽天証券CSV","CSV"];
    } else {
      const profit=journalProfit(item);
      if(profit!==null){closed++;manualProfit+=profit;if(profit>0)wins++;}
      values=[item.code+" "+item.name,item.status,item.entryDate||"—",yenText(item.entryPrice),item.shares||"—",profit===null?"—":yenText(profit),item.reason||"—",""];
    }
    values.forEach(value=>{const td=document.createElement("td");td.textContent=value;tr.appendChild(td);});
    const actions=tr.lastChild;
    if(!isCsv){
      const edit=document.createElement("button");edit.type="button";edit.textContent="編集";edit.addEventListener("click",()=>editJournalRecord(item.id));
      const del=document.createElement("button");del.type="button";del.textContent="削除";del.addEventListener("click",()=>deleteJournalRecord(item.id));
      actions.append(edit,del);
    } else {
      const del=document.createElement("button");del.type="button";del.textContent="削除";del.addEventListener("click",()=>deleteJournalRecord(item.id));actions.append(del);
    }
    tbody.appendChild(tr);
  });
  if(!rows.length){const tr=document.createElement("tr"),td=document.createElement("td");td.colSpan=8;td.textContent="記録はまだありません。";tr.appendChild(td);tbody.appendChild(tr);}
  const stats=document.getElementById("journalStats");stats.replaceChildren();
  [["記録件数",rows.length+"件"],["CSV取込",csvCount+"件"],["CSV買付／売付",buyQty.toLocaleString("ja-JP")+"株／"+sellQty.toLocaleString("ja-JP")+"株"],["CSV概算実現損益",csvProfitCount?yenText(csvProfit):"算出データなし"],["手動決済件数",closed+"件"],["手動勝率",closed?(wins/closed*100).toFixed(1)+"%":"—"],["手動決済損益",yenText(manualProfit)]].forEach(pair=>{
    const box=document.createElement("div");box.className="stat";const label=document.createElement("label");label.textContent=pair[0];const strong=document.createElement("strong");strong.textContent=pair[1];box.append(label,strong);stats.appendChild(box);
  });
}
function saveJournalRecord() {
  const code=journalText("journalCode"),status=journalText("journalStatus"),entryPrice=journalText("journalEntryPrice"),exitPrice=journalText("journalExitPrice"),shares=journalText("journalShares");
  if(!code){journalSetMessage("銘柄コードを入力してください。");return;}
  if(["保有中","決済済み"].includes(status)&&(!(Number(entryPrice)>0)||!(Number(shares)>0))){journalSetMessage("購入価格と株数を正しく入力してください。");return;}
  if(status==="決済済み"&&(!(Number(exitPrice)>0)||!journalText("journalExitDate"))){journalSetMessage("決済済みの場合は売却日と売却価格を入力してください。");return;}
  const id=journalText("journalId")||(Date.now().toString(36)+Math.random().toString(36).slice(2,8));
  const record={id,code,name:journalText("journalName"),status,entryDate:journalText("journalEntryDate"),entryPrice,shares,exitDate:journalText("journalExitDate"),exitPrice,fees:journalText("journalFees")||"0",reason:journalText("journalReason"),note:journalText("journalNote"),updatedAt:new Date().toISOString()};
  const rows=journalLoad(),index=rows.findIndex(x=>x.id===id);if(index>=0)rows[index]=record;else rows.unshift(record);
  if(!journalStore(rows))return;resetJournalForm();renderJournal();journalSetMessage("記録をこのブラウザに保存しました。");
}
function editJournalRecord(id) {
  const item=journalLoad().find(x=>x.id===id);if(!item)return;
  document.getElementById("journalId").value=item.id;
  [["journalCode","code"],["journalName","name"],["journalStatus","status"],["journalEntryDate","entryDate"],["journalEntryPrice","entryPrice"],["journalShares","shares"],["journalExitDate","exitDate"],["journalExitPrice","exitPrice"],["journalFees","fees"],["journalReason","reason"],["journalNote","note"]].forEach(pair=>document.getElementById(pair[0]).value=item[pair[1]]||"");
  document.getElementById("journalSave").textContent="変更を保存";document.getElementById("tradeJournal").scrollIntoView({behavior:"smooth"});
}
function resetJournalForm() {
  ["journalId","journalCode","journalName","journalEntryDate","journalEntryPrice","journalExitDate","journalExitPrice","journalNote"].forEach(id=>document.getElementById(id).value="");
  document.getElementById("journalStatus").value="保有中";document.getElementById("journalShares").value="100";document.getElementById("journalFees").value="0";document.getElementById("journalReason").value="AI候補を購入";document.getElementById("journalSave").textContent="記録を保存";
}
function deleteJournalRecord(id) {
  if(!confirm("この取引記録を削除しますか？"))return;
  if(!journalStore(journalLoad().filter(x=>x.id!==id)))return;
  renderJournal();journalSetMessage("記録を削除しました。");
}
function exportJournal() {
  const blob=new Blob([JSON.stringify({format:"AI Stock Signal trade journal",version:2,records:journalLoad()},null,2)],{type:"application/json"});
  const url=URL.createObjectURL(blob),link=document.createElement("a");link.href=url;link.download="ai-stock-signal-trades.json";link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function importJournal(event) {
  const file=event.target.files&&event.target.files[0];if(!file)return;
  const reader=new FileReader();
  reader.onload=()=>{
    try{
      const parsed=JSON.parse(reader.result),incoming=Array.isArray(parsed)?parsed:parsed.records;
      if(!Array.isArray(incoming)||incoming.some(x=>!x||typeof x!=="object"||!x.code||!x.id))throw new Error("invalid");
      const merged=new Map(journalLoad().map(x=>[x.id,x]));incoming.forEach(x=>merged.set(x.id,x));
      if(!journalStore(Array.from(merged.values())))return;renderJournal();journalSetMessage(incoming.length+"件を読み込みました。");
    }catch(_){journalSetMessage("JSONを読み込めません。AI Stock Signalのバックアップファイルを選択してください。");}
    event.target.value="";
  };reader.readAsText(file);
}
function parseCsv(text) {
  const rows=[];let row=[],field="",quoted=false;
  for(let i=0;i<text.length;i++){
    const c=text[i],next=text[i+1];
    if(quoted){if(c==='"'&&next==='"'){field+='"';i++;}else if(c==='"')quoted=false;else field+=c;}
    else if(c==='"')quoted=true;
    else if(c===","){row.push(field);field="";}
    else if(c==="\n"){row.push(field);rows.push(row);row=[];field="";}
    else if(c!=="\r")field+=c;
  }
  if(field.length||row.length){row.push(field);rows.push(row);}
  return rows.filter(r=>r.some(v=>String(v).trim()!==""));
}
function csvNumber(value) {
  const cleaned=String(value||"").replace(/[,\s円]/g,"").replace(/[△▲]/g,"-");
  if(!cleaned||cleaned==="-"||cleaned==="—")return 0;
  const n=Number(cleaned);return Number.isFinite(n)?n:NaN;
}
function csvDate(value) {
  const s=String(value||"").trim().replace(/[年月]/g,"/").replace("日","");
  const m=s.match(/(\d{4})[\/.-](\d{1,2})[\/.-](\d{1,2})/);
  return m?m[1]+"-"+String(m[2]).padStart(2,"0")+"-"+String(m[3]).padStart(2,"0"):"";
}
function rakutenCol(headers,candidates) {for(const name of candidates){const i=headers.indexOf(name);if(i>=0)return i;}return -1;}
function importRakutenCsv(event) {
  const file=event.target.files&&event.target.files[0];if(!file)return;
  csvSetMessage("CSVを読み込んでいます…");
  const reader=new FileReader();
  reader.onload=()=>{
    try{
      const parsed=parseCsv(String(reader.result||"").replace(/^\uFEFF/,""));
      if(parsed.length<2)throw new Error("CSVに取引明細がありません。");
      const headers=parsed[0].map(x=>String(x).trim());
      const cols={
        date:rakutenCol(headers,["約定日","約定年月日"]),code:rakutenCol(headers,["銘柄コード","コード"]),
        name:rakutenCol(headers,["銘柄名","銘柄"]),market:rakutenCol(headers,["市場名称","市場"]),
        account:rakutenCol(headers,["口座区分","口座"]),type:rakutenCol(headers,["取引区分","取引種別","取引"]),
        side:rakutenCol(headers,["売買区分","売買"]),qty:rakutenCol(headers,["数量［株］","数量[株]","約定数量","数量"]),
        price:rakutenCol(headers,["単価［円］","単価[円]","約定単価","単価"]),fee:rakutenCol(headers,["手数料［円］","手数料[円]","手数料"]),
        tax:rakutenCol(headers,["税金等［円］","税金等[円]","税金等"]),expense:rakutenCol(headers,["諸費用［円］","諸費用[円]","諸費用"])
      };
      ["date","code","name","type","side","qty","price"].forEach(k=>{if(cols[k]<0)throw new Error("必要な列「"+k+"」が見つかりません。楽天証券の「取引履歴（国内株式）」CSVを選択してください。");});
      const incoming=[],occurrences=new Map();let skipped=0;
      parsed.slice(1).forEach((r,rowIndex)=>{
        const get=k=>cols[k]>=0?String(r[cols[k]]||"").trim():"";
        const type=get("type"),sideRaw=get("side")||type;
        if(!type.includes("現物")||(!sideRaw.includes("買")&&!sideRaw.includes("売"))){skipped++;return;}
        const side=sideRaw.includes("買")?"買付":"売付",qty=csvNumber(get("qty")),price=csvNumber(get("price"));
        const code=get("code").replace(/\D/g,"");
        if(!code||!(qty>0)||!(price>0)){skipped++;return;}
        const tradeDate=csvDate(get("date"));if(!tradeDate){skipped++;return;}
        const fee=csvNumber(get("fee")),tax=csvNumber(get("tax")),expense=csvNumber(get("expense"));
        if([fee,tax,expense].some(x=>!Number.isFinite(x)))throw new Error("手数料・税金・諸費用の数値を読み取れません。");
        const fingerprint=[tradeDate,code,get("name"),get("market"),get("account"),type,sideRaw,qty,price,fee,tax,expense].join("|");
        const occurrence=occurrences.get(fingerprint)||0;occurrences.set(fingerprint,occurrence+1);
        const importKey=fingerprint+"|"+occurrence;
        incoming.push({id:"rakuten:"+encodeURIComponent(importKey),importKey,source:"rakuten_csv",rowOrder:rowIndex,code,name:get("name"),market:get("market"),account:get("account"),tradeType:type,side,tradeDate,shares:qty,price,fee,tax,expense,realizedPL:null});
      });
      if(!incoming.length)throw new Error("現物の買付・売付明細が見つかりません。CSVの種別と列名を確認してください。");
      const existing=journalLoad(),existingCsvCount=existing.filter(x=>x.source==="rakuten_csv").length;
      const merged=new Map(existing.map(x=>[x.id,x]));incoming.forEach(x=>{if(!merged.has(x.id))merged.set(x.id,x);});
      const all=Array.from(merged.values()),csvRows=all.filter(x=>x.source==="rakuten_csv").sort((a,b)=>(a.tradeDate||"").localeCompare(b.tradeDate||"")||Number(a.rowOrder||0)-Number(b.rowOrder||0));
      const positions=new Map();
      csvRows.forEach(item=>{
        const key=(item.account||"")+"|"+item.code;let p=positions.get(key)||{qty:0,cost:0};
        const gross=Number(item.price)*Number(item.shares),costs=Number(item.fee||0)+Number(item.tax||0)+Number(item.expense||0);
        if(item.side==="買付"){p.cost+=gross+costs;p.qty+=Number(item.shares);item.realizedPL=null;}
        else if(item.side==="売付"){
          if(p.qty+1e-8>=Number(item.shares)&&p.qty>0){
            const average=p.cost/p.qty;item.realizedPL=gross-costs-average*Number(item.shares);
            p.cost-=average*Number(item.shares);p.qty-=Number(item.shares);
          }else item.realizedPL=null;
        }
        positions.set(key,p);
      });
      if(!journalStore(all))return;
      renderJournal();
      const after=all.filter(x=>x.source==="rakuten_csv").length,newCount=after-existingCsvCount;
      csvSetMessage("読み込み完了：CSV内 "+incoming.length+"件（現物明細）。新規追加 "+newCount+"件、既存と重複 "+(incoming.length-newCount)+"件。対象外 "+skipped+"行。取込済み明細は合計 "+after+"件です。");
      syncJournalToPrivate();
    }catch(error){csvSetMessage("取り込みできませんでした："+(error&&error.message?error.message:"CSV形式を確認してください"));}
    event.target.value="";
  };
  reader.onerror=()=>csvSetMessage("ファイルを読み込めませんでした。");
  reader.readAsText(file,"Shift_JIS");
}
document.addEventListener("DOMContentLoaded",renderJournal);
</script>
"""



def _trade_feedback_public_html(feedback: dict[str, Any]) -> str:
    """Expose aggregate performance only; never render per-trade details."""
    if not feedback or not feedback.get("available"):
        return "<section class='block'><h2>実売買フィードバック</h2><p class='muted'>非公開の取引実績は未接続です。実績データがない状態で損益を推測して表示しません。</p></section>"
    amount = feedback.get("invested_amount_yen")
    pl_pct = feedback.get("realized_pl_pct")
    pl_yen = feedback.get("realized_pl_yen")
    amount_text = yen(amount) if amount is not None else "—"
    pct_text = pct(pl_pct) if pl_pct is not None else "—"
    pl_text = yen(pl_yen) if pl_yen is not None else "—"
    return ("<section class='block'><h2>実売買フィードバック（集計）</h2>"
            "<div class='stats'>"
            f"<div class='stat'><label>現在の投資額（取得原価）</label><strong>{esc(amount_text)}</strong></div>"
            f"<div class='stat'><label>決済損益率</label><strong>{esc(pct_text)}</strong></div>"
            f"<div class='stat'><label>決済損益額</label><strong>{esc(pl_text)}</strong></div>"
            f"<div class='stat'><label>決済件数</label><strong>{esc(feedback.get('closed_count', 0))}</strong></div>"
            f"<div class='stat'><label>勝率</label><strong>{esc(pct(feedback.get('win_rate_pct'), signed=False))}</strong></div>"
            "</div><p class='muted tiny'>公開するのは集計値のみです。銘柄別の約定明細・日時・株数は公開しません。決済損益率は決済済み取引の取得原価合計を分母にした参考値です。</p></section>")

def build_html(report: dict[str, Any]) -> str:
    generated = report.get("generated_at_jst") or datetime.now(JST).strftime("%Y-%m-%d %H:%M:%S")
    summary = report.get("summary", {})
    target_count = int(summary.get("target_count", 30))
    requested_evaluations = target_count * 2
    candidates = report.get("candidates", [])
    top_picks = report.get("top_picks", [])
    complete = bool(report.get("complete"))
    status_label = f"{requested_evaluations}件評価・合議完了" if complete else "分析未完了"
    status_class = "success" if complete else "warning"

    top_html = "".join(stock_card(stock, index) for index, stock in enumerate(top_picks, 1))
    if not top_html:
        top_html = f"<div class='empty-state'><h3>現在、完全分析済みのおすすめ候補はありません</h3><p>{target_count}銘柄×2モデルの{requested_evaluations}件評価が完了し、両モデルが候補と判断した銘柄のみを表示します。</p></div>"

    table_rows = []
    for stock in candidates:
        table_rows.append(
            "<tr>"
            f"<td>{esc(stock.get('consensus_rank'))}</td>"
            f"<td><button class='table-code' onclick=\"copyCode('{esc(stock.get('code'))}')\">{esc(stock.get('code'))}</button></td>"
            f"<td>{esc(stock.get('name'))}</td>"
            f"<td>{esc(stock.get('quant_score'))}</td>"
            f"<td>{esc((stock.get('ai_a') or {}).get('rating'))}</td>"
            f"<td>{esc((stock.get('ai_b') or {}).get('rating'))}</td>"
            f"<td>{esc(stock.get('agreement_score', 0))}</td>"
            f"<td>{esc(stock.get('final_score'))}</td>"
            f"<td>{esc(stock.get('consensus'))}</td>"
            f"<td><a href='#stock-{esc(stock.get('code'))}'>詳細</a></td></tr>"
        )
    if not table_rows:
        table_rows.append("<tr><td colspan='10'>スクリーニング結果がありません。</td></tr>")

    detail_html = "".join(stock_card(stock) for stock in candidates)
    error_html = "".join(
        f"<li>{esc(err.get('role'))} / {esc(err.get('ticker'))}：{esc(err.get('error'))}</li>"
        for err in report.get("errors", [])
    ) or "<li>記録されたエラーはありません。</li>"

    return f"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex,nofollow"><title>AI Stock Signal｜日本株短期分析</title>
<style>
:root{{--bg:#f4f6fa;--paper:#fff;--ink:#192436;--muted:#687487;--line:#e2e7ef;--blue:#255f9e;--green:#16764a;--red:#b33d48;--amber:#8b5d13}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font-family:system-ui,-apple-system,"Segoe UI",sans-serif;line-height:1.55}}
header{{background:linear-gradient(120deg,#13233a,#244e78);color:#fff;padding:30px 18px}}.wrap{{max-width:1180px;margin:auto;padding:0 16px}}header h1{{margin:0;font-size:clamp(25px,4vw,38px)}}header p{{margin:8px 0 0;color:#d5e1ef}}main{{padding:22px 0 48px}}section.block{{background:var(--paper);border:1px solid var(--line);border-radius:16px;padding:20px;margin:0 0 20px;box-shadow:0 5px 18px rgba(30,50,80,.04)}}h2{{margin:0 0 15px;font-size:22px}}h3{{margin:4px 0;font-size:21px}}h4{{margin:12px 0 6px}}h5{{margin:12px 0 4px;font-size:13px}}p{{margin:6px 0}}.muted,small{{color:var(--muted)}}.tiny{{font-size:11px}}.pill{{display:inline-block;border-radius:999px;padding:4px 10px;font-size:12px;font-weight:700}}.success,.good{{background:#e5f5ec;color:var(--green)}}.warning,.neutral{{background:#fff4db;color:var(--amber)}}.bad{{background:#fdecef;color:var(--red)}}
.status-line{{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:10px 0 15px}}.stats{{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px}}.stat{{background:#f7f9fc;border:1px solid var(--line);border-radius:12px;padding:12px}}.stat strong{{display:block;font-size:24px}}.stat label,.metrics-grid label,.levels-grid label{{display:block;color:var(--muted);font-size:12px}}
.stock-card{{background:#fff;border:1px solid var(--line);border-radius:14px;padding:17px;margin:0 0 14px}}.stock-top{{display:flex;justify-content:space-between;gap:16px;align-items:flex-start}}.rank-label{{color:var(--blue);font-size:11px;font-weight:800;letter-spacing:.12em}}.score-block{{min-width:88px;text-align:center;background:#f1f6fb;border-radius:12px;padding:8px}}.score-block strong{{display:block;font-size:27px}}.score-block small{{font-size:12px}}.score-block span{{display:block;font-size:11px;margin-top:4px}}
.metrics-grid,.levels-grid{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin:14px 0}}.metrics-grid>div,.levels-grid>div{{background:#f7f9fc;padding:10px;border-radius:9px}}.metrics-grid strong,.levels-grid strong{{display:block;margin-top:4px;font-size:16px}}.sparkline{{width:100%;height:130px;background:#fbfcfe;border-radius:8px;margin-top:4px}}.legend{{display:flex;gap:18px;font-size:11px;color:var(--muted)}}.legend span:nth-child(1)::before{{content:'●';color:#dc4557;margin-right:5px}}.legend span:nth-child(2)::before{{content:'●';color:#2f73c8;margin-right:5px}}.legend span:nth-child(3)::before{{content:'●';color:#d58a24;margin-right:5px}}
.button-row{{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:12px 0}}button{{cursor:pointer}}.copy-btn{{border:0;border-radius:8px;padding:9px 13px;background:#245f98;color:white;font-weight:700}}.text-link{{color:var(--blue);font-weight:700}}details.detail-panel{{border-top:1px solid var(--line);margin-top:12px;padding-top:10px}}summary{{cursor:pointer;font-weight:700;color:var(--blue)}}.two-col{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin-top:12px}}.ai-panel{{background:#f8fafd;border:1px solid var(--line);border-radius:10px;padding:13px;min-width:0}}.ai-heading{{display:flex;justify-content:space-between;align-items:center;gap:8px}}.ai-heading h4{{margin:0}}.ai-scores{{display:flex;justify-content:space-between;align-items:baseline;margin:8px 0}}.ai-scores strong{{font-size:24px}}.ai-scores small{{font-size:12px}}ul{{padding-left:20px;margin:5px 0}}li{{margin:3px 0}}.news-list small{{display:block;font-size:11px}}.facts{{display:grid;grid-template-columns:1fr 1fr;gap:5px;margin:8px 0}}.facts dt{{color:var(--muted)}}.facts dd{{margin:0;text-align:right;font-weight:650}}
.table-wrap{{overflow:auto}}table{{border-collapse:collapse;width:100%;font-size:13px;white-space:nowrap}}th,td{{padding:10px 9px;border-bottom:1px solid var(--line);text-align:left}}th{{background:#f7f9fc;position:sticky;top:0}}.table-code{{border:0;background:transparent;color:var(--blue);font-weight:800;text-decoration:underline;padding:0}}input[type=search]{{width:100%;padding:11px;border:1px solid var(--line);border-radius:8px;margin:0 0 12px}}.empty-state{{border:1px dashed #cbd4e0;border-radius:12px;padding:26px;text-align:center;background:#fafbfd}}.warning-box{{background:#fff8e9;border:1px solid #f0d69a;border-radius:10px;padding:12px}}.footer{{color:var(--muted);font-size:12px;padding:10px 0 25px}}.quick-nav{{position:sticky;top:0;z-index:50;background:rgba(255,255,255,.96);border-bottom:1px solid var(--line);box-shadow:0 2px 8px rgba(30,50,80,.06);backdrop-filter:blur(8px)}}.quick-nav-inner{{display:flex;gap:8px;overflow-x:auto;padding-top:9px;padding-bottom:9px;white-space:nowrap}}.quick-nav a{{display:inline-block;padding:8px 12px;border:1px solid var(--line);border-radius:999px;background:#f7f9fc;color:var(--blue);font-weight:700;font-size:13px;text-decoration:none}}.quick-nav a:hover{{background:#eaf2fb}}html{{scroll-behavior:smooth;scroll-padding-top:68px}}
.order-note{{margin:14px 0;padding:15px;border:1px solid #d5e1ee;border-radius:12px;background:#f8fbff}}.order-note-heading{{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}}.order-note-heading h4{{margin:0}}.order-note-grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:12px 0}}.order-note-grid>div{{background:#fff;border:1px solid var(--line);border-radius:9px;padding:10px;min-width:0}}.order-note-grid label{{display:block;font-size:12px;color:var(--muted)}}.order-note-grid strong{{display:block;margin-top:4px;overflow-wrap:anywhere}}.positive{{color:var(--green)}}.negative{{color:var(--red)}}.order-method{{margin-top:14px;padding:12px;background:#fff;border-radius:9px;border-left:4px solid #7896b7}}.order-method p{{font-size:13px}}.copy-order-btn{{margin-top:4px}}.journal-grid{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:14px 0}}.journal-grid label,.journal-wide{{display:block;font-size:13px;font-weight:650}}.journal-grid input,.journal-grid select,.journal-wide textarea{{display:block;width:100%;margin-top:4px;padding:9px;border:1px solid var(--line);border-radius:8px;background:#fff;color:var(--ink);font:inherit}}.journal-wide textarea{{width:100%}}.journal-stats{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:9px;margin:14px 0}}.primary-btn{{background:#1d5f9d;color:#fff;border:0}}.import-btn{{display:inline-flex;align-items:center;border:1px solid var(--line);border-radius:8px;padding:8px 12px;cursor:pointer;background:#fff;font-size:13px}}.import-btn input{{display:none}}@media(max-width:760px){{.journal-grid{{grid-template-columns:repeat(2,minmax(0,1fr))}}.journal-stats{{grid-template-columns:repeat(2,minmax(0,1fr))}}}}@media(max-width:760px){{.stats{{grid-template-columns:repeat(2,1fr)}}.metrics-grid,.levels-grid{{grid-template-columns:repeat(2,1fr)}}.two-col{{grid-template-columns:1fr}}section.block{{padding:14px}}.stock-card{{padding:12px}}header{{padding:22px 0}}}}
</style></head><body>
<header><div class="wrap"><h1>AI Stock Signal</h1><p>日本株・短期分析レポート ｜ 想定保有期間 1～5営業日</p></div></header>
<nav class="quick-nav" aria-label="ページ内メニュー">\n  <div class="wrap quick-nav-inner">\n    <a href="#top">概要</a><a href="#tradeJournal">トレード記録・成績</a><a href="#rankTable">銘柄ランキング</a><a href="#details">個別分析</a>\n  </div>\n</nav>\n<main class="wrap" id="top">
<section class="block"><div class="status-line"><span class="pill {status_class}">{status_label}</span><span class="muted">最終生成：{esc(generated)}（日本時間）</span></div>
<div class="stats">
<div class="stat"><label>抽出銘柄数</label><strong>{esc(summary.get('candidate_count', 0))}/{target_count}</strong></div>
<div class="stat"><label>Gemini A評価</label><strong>{esc(summary.get('model_a_count', 0))}/{target_count}</strong></div>
<div class="stat"><label>Gemini B評価</label><strong>{esc(summary.get('model_b_count', 0))}/{target_count}</strong></div>
<div class="stat"><label>AI評価合計</label><strong>{esc(summary.get('evaluation_count', 0))}/{requested_evaluations}</strong></div>
<div class="stat"><label>合議完了</label><strong>{esc(summary.get('consensus_count', 0))}/{target_count}</strong></div>
</div><p class="muted tiny">株価基準日：{esc(summary.get('price_basis_date', '—'))} / 対象銘柄データ取得数：{esc(summary.get('downloaded_history_count', '—'))}</p>
{('<div class="warning-box"><strong>未完了：</strong>{requested_evaluations}件のAI評価、{target_count}銘柄の抽出、または合議のいずれかが完了していません。下記は部分結果であり、完全なランキングではありません。</div>') if not complete else ''}</section>
{trade_journal_html()}
{_trade_feedback_public_html(report.get("trade_feedback", {}))}
<section class="block"><h2>本日の注目候補 TOP5</h2><p class="muted">両モデルがBUY_CANDIDATEと判定した銘柄のみを表示。売買注文の指示ではありません。</p>{top_html}</section>
<section class="block"><h2>抽出銘柄の分析ランキング（目標{target_count}銘柄）</h2><input type="search" id="stockSearch" placeholder="銘柄コード・銘柄名で検索" oninput="filterRows()"><div class="table-wrap"><table id="rankTable"><thead><tr><th>順位</th><th>コード</th><th>銘柄名</th><th>定量</th><th>AI A</th><th>AI B</th><th>一致度</th><th>総合</th><th>判定</th><th>詳細</th></tr></thead><tbody>{''.join(table_rows)}</tbody></table></div></section>
<section class="block" id="details"><h2>全銘柄の個別分析</h2><p class="muted">抽出した銘柄ごとにチャート、定量指標、ニュース、Gemini A・Bの独立評価を確認できます。</p>{detail_html if detail_html else '<p>分析データはありません。</p>'}</section>
<section class="block"><h2>過去シグナルの成績検証</h2><p class="muted">シグナル翌営業日の始値でエントリーし、1・3・5営業日後の終値で評価。概算往復コスト控除後の参考値です。将来価格が確定していないシグナルは集計しません。</p>{_backtest_html(report.get('backtest_summary', {}))}</section>
<section class="block"><h2>エラー・未完了項目</h2><ul>{error_html}</ul></section>
<section class="block"><h2>利用上の注意</h2><ul>
<li>掲載価格は取得した日足データの最終終値であり、リアルタイム価格や翌営業日の約定価格ではありません。</li>
<li>利確・損切りはATR・支持線・抵抗線による参考計算値であり、価格到達を保証しません。</li>
<li>AIの判定は投資助言や利益の保証ではありません。最終判断、購入数量、注文価格、注文操作は利用者自身で行ってください。</li>
<li>楽天証券への自動ログイン・口座接続・自動注文・自動売却は行いません。</li>
<li>株価データはYahoo Finance経由のyfinanceを使用します。データの遅延・欠損・訂正や利用条件に留意してください。</li>
<li>ニュースが取得できない場合は、ニュースを根拠とした評価を行いません。</li>
</ul></section>
<div class="footer">AI Stock Signal 2.0 ｜ データ基準日・評価件数を確認してからご利用ください。</div>
</main><script>
function copyCode(code){{if(navigator.clipboard&&navigator.clipboard.writeText){{navigator.clipboard.writeText(code).then(()=>alert('銘柄コード '+code+' をコピーしました。')).catch(()=>window.prompt('銘柄コード',code));}}else{{window.prompt('銘柄コード',code);}}}}
function copyOrderMemo(button){{const d=button.dataset;const fmt=(v)=>v?Number(v).toLocaleString('ja-JP')+'円':'算出不可';const lines=['AI Stock Signal 2.0：楽天証券 注文設定メモ（手動入力用）','銘柄：'+(d.name||'')+' ('+(d.code||'')+')','買付検討の基準価格（直近終値）：'+fmt(d.entry),'利確用の売り指値（参考）：'+fmt(d.tp),'損切り発動条件（参考）：市場価格が '+fmt(d.sl)+' 以下','株数の計算例：'+(d.shares||'100')+'株','注文方式候補：逆指値付通常注文（国内株式・現物売り）','通常の売り指値と逆指値条件の詳細は楽天証券の注文画面で確認','買付価格・数量・逆指値発動後の成行/指値・注文有効期限は自分で確認して入力','このメモは未発注。AI Stock Signalから注文は送信されない。','基準価格は直近終値。実際の約定価格・損益を保証しない。'].join('\\n');if(navigator.clipboard&&navigator.clipboard.writeText){{navigator.clipboard.writeText(lines).then(()=>alert('注文メモをコピーしました。楽天証券の注文画面で内容を確認してください。')).catch(()=>window.prompt('注文メモをコピーしてください',lines));}}else{{window.prompt('注文メモをコピーしてください',lines);}}}}\nfunction filterRows(){{const q=document.getElementById('stockSearch').value.toLowerCase();document.querySelectorAll('#rankTable tbody tr').forEach(row=>{{row.style.display=row.innerText.toLowerCase().includes(q)?'':'none';}});}}
</script></body></html>"""
