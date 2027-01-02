# Private trade-journal sync (Cloudflare Worker)

This relay keeps the GitHub write token off the public GitHub Pages site. The Worker merges records by stable `id` and writes only to the private repository's `trade-journal.json`.

## One-time setup

1. Create/sign in to a Cloudflare account.
2. In **Workers & Pages → ai-stock-signal-private-sync → Settings → Variables and Secrets**, keep the existing production variables:
   - `GITHUB_OWNER=nnishioka25-hub`
   - `GITHUB_REPO=ai-stock-signal-private`
   - `GITHUB_BRANCH=main`
   - `ALLOWED_ORIGIN=https://nnishioka25-hub.github.io`
3. Add these two **Production Secret** values:
   - `GITHUB_TOKEN`: a fine-grained GitHub token limited to `nnishioka25-hub/ai-stock-signal-private`, with Contents: Read and write and Metadata: Read-only.
   - `SYNC_API_KEY`: a separate, randomly generated secret of at least 32 characters. Do not reuse the GitHub token or a normal account password. Keep it in a password manager. Never paste either secret into the repository or chat.
4. Replace the Hello World code in the Cloudflare Worker editor with [worker.js](./worker.js), then deploy the Worker.
5. Set the Worker URL in `TRADE_SYNC_ENDPOINT` in the page's JavaScript and publish the page.
6. On the AI Stock Signal page, enter the same `SYNC_API_KEY` in the sync-key field each time you import a CSV. The key is sent over HTTPS in an Authorization header and is not saved by the page.

**Cloudflare Zero Trust / Access is not required for this configuration.** This avoids the Zero Trust onboarding payment-method screen. The Worker independently checks the sync key before accepting trade records.

## Normal use

- Download the Rakuten Securities domestic-stock cash-trade CSV and select it in the AI Stock Signal page.
- Enter the sync key configured in the Worker.
- To display records already stored in the private repository on another browser/device, enter the same sync key and select **「非公開GitHubから取引記録を読み込む」**. The Worker returns the private journal over HTTPS; the page stores it in that browser's local storage and renders the transaction table.
- The read operation does not write to GitHub. Existing browser-only records are preserved; when the same record ID exists in both locations, the private GitHub version takes precedence in the browser.
- The page parses the CSV locally, saves the journal in browser storage, and sends the sanitized journal JSON over HTTPS to the Worker.
- The Worker merges by record ID and writes to the private repository. The public repository and public page never receive the trade journal.
- The next scheduled Actions run reads the private journal using the existing read-only `TRADE_FEEDBACK_TOKEN`.

## Security and behavior

- Never place `GITHUB_TOKEN`, `SYNC_API_KEY`, or `TRADE_FEEDBACK_TOKEN` in HTML, JavaScript, or this repository.
- The Worker checks the exact `Origin` and requires the separate `SYNC_API_KEY`. CORS alone is not authentication.
- The browser page does not persist the sync key; it must be entered for each CSV import. Anyone who obtains the sync key could submit data to this Worker, so keep it private.
- Only allow-listed journal fields are accepted. Raw CSV files are never uploaded.
- Sync is merge/upsert by record ID. Deleting a row in one browser does not delete the private copy; this avoids accidental loss from stale browser storage. To erase a record, remove it deliberately from the private journal.
- The Worker currently writes the whole merged journal in one GitHub Contents API update. If simultaneous syncs occur, one may receive a conflict; retry the CSV import after a short wait.
- Until the Worker is deployed and `TRADE_SYNC_ENDPOINT` is configured in the page, the page will keep local-only behavior.
