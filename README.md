# AI Stock Signal 2.0

日本株の短期分析レポートを毎営業日に生成するPythonプロジェクトです。

- 東証プライム・スタンダード・グロースの対象銘柄を取得
- 定量条件で最大50銘柄を抽出
- Gemini A / B が**1銘柄につき1リクエストずつ**独立評価
- 50銘柄が揃う場合、毎日合計100件の成功評価を要求
- 2モデルの合議で候補を最大5銘柄に絞る
- 50銘柄すべての評価・チャート・ニュースを `index.html` に掲載
- GitHub Actionsで平日08:15 JSTに実行、GitHub Pagesで公開
- 楽天証券への接続・ログイン・注文は行わない

## 1. このZIPを既存リポジトリへ反映

既存リポジトリ `nnishioka25-hub/ai-stock-signal` のバックアップを作成し、このプロジェクトのファイルをリポジトリのルートへ反映してください。既存の `generate_dashboard.py` と `.github/workflows/main.yml` は置き換えます。既存の `tse_stocks.csv` は削除せず、JPX一覧取得に失敗した場合のキャッシュとして残してください。古いHTMLにあったGitHub PATの入力・localStorage保存処理は使用しません。

## 2. GitHub Secrets / Variables

GitHubリポジトリの Settings → Secrets and variables → Actions で設定します。

**Secret**
- `GEMINI_API_KEY`: Google AI Studioで作成したGemini APIキー

**Variables（任意）**
- `GEMINI_MODEL_A`: 初期値 `gemini-4-hydrogen`
- `GEMINI_MODEL_B`: 初期値 `gemini-helium`

Googleの公式ドキュメントでは、`gemini-4-hydrogen` と `gemini-helium` はGemini API / Google AI Studioで利用可能なモデルとして案内されています。利用可否は対象プロジェクト・リージョン・アカウントの設定でも確認してください。

モデルIDは利用するGoogle AI Studioプロジェクトで利用可能か、実行前に確認してください。

## 3. GitHub Pages

GitHubリポジトリの Settings → Pages で、Deploy from a branch → `main` → `/ (root)` を指定してください。Actionsに `contents: write` 権限が必要です。

## 4. ローカル実行

Python 3.11以上を推奨します。Gemini 4 Hydrogen / Heliumの現行API仕様に合わせ、`google-genai >= 3.3.0` を使用します。

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# .env の GEMINI_API_KEY を設定
python generate_dashboard.py --force
```

`--force` は休日の手動テストにも実行する指定です。通常の自動実行では不要です。

## 5. 毎日の100件の評価について

評価はバッチで1回だけ呼ぶ方式ではありません。モデルAが各銘柄を個別に50回、モデルBも同じ50銘柄を個別に50回、合計100回の個別評価リクエストを実行します。再試行は失敗時のみ追加されます。再試行しても失敗した銘柄は未完了として記録し、100件完了とは表示しません。

抽出の必須条件は、株価データの有効性、100株購入額の予算内、最低売買代金です。短期トレンド・前日騰落率・出来高倍率は候補を落とす固定条件ではなく順位付けの評価項目にし、幅広く50銘柄を抽出します。それでも50銘柄に満たなければ、実際の抽出数を表示し、架空の銘柄で補完しません。完全なTOP5は50銘柄×2モデルの評価と合議がすべて完了した場合のみ表示します。

## 6. データとコストに関する注意

- 現在の価格データ取得は `yfinance` を利用します。データの完全性・遅延・利用条件を確認し、実運用に適した有料データ提供元への変更も検討してください。
- yfinanceのニュース取得はベストエフォートです。取得できないニュースをAIが推測で補うことは禁止しています。
- 50銘柄×2モデルを個別呼び出しするため、毎日モデルAに50リクエスト、モデルBに50リクエスト、合計100リクエストを実行します。各モデルについて、プロジェクトのRPD（日次リクエスト上限）が最低50以上である必要があります。RPM（日次ではなく分あたりの上限）に合わせて初期間隔を12秒にしていますが、実際の上限に応じて `AI_REQUEST_DELAY_SECONDS` を調整してください。Google AI Studioの無料枠では、モデルやプロジェクトによって50 RPDに届かない場合があり、その場合は毎日100件を完了できません。実際の制限は [Google AI Studio Rate limits](https://aistudio.google.com/rate-limit) で確認してください。必要に応じて有料利用枠や上限引き上げを検討してください。料金表上のトークン単価が無料でも、必要なRPDが付与されることを意味しません。
- GitHub Actionsのスケジュール実行には遅延や一時的な未実行が起きることがあります。手動実行のworkflow_dispatchも残しています。
- `jpholiday` による祝日判定と土日・年末年始判定を行います。東証の臨時休場は別途確認してください。

## 7. 利確・損切り目安

価格目安はATR(14)・20日支持線・20日抵抗線から機械的に算出します。前日終値を基準とした参考値であり、AIが作った価格ではありません。実際の翌営業日価格、指値、約定を保証しません。

## 8. バックテスト

保存済みの過去シグナルについて、次の営業日の始値でエントリーし、1・3・5営業日後の終値で評価する参考集計を行います。定量分析、モデルA、モデルB、合議方式を比較し、勝率、平均損益、平均利益、平均損失、平均損益比、プロフィットファクター、シグナル系列の参考最大DDを表示します。参考最大DDは保有期間の重複や資金拘束を考慮した実ポートフォリオの最大ドローダウンではありません。往復コスト率は `ESTIMATED_ROUND_TRIP_COST_PCT` で変更できます。実際の手数料・スリッページと一致するとは限りません。

## 9. テスト

```bash
pytest -q
python -m compileall -q .
```

このプロジェクトは投資判断の参考情報を作るものであり、利益を保証したり、証券注文を実行したりしません。最終判断と発注は利用者自身が行います。
