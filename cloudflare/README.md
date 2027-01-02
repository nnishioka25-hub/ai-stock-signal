# Private trade-journal sync (Cloudflare Worker)

This relay keeps the GitHub write token off the public GitHub Pages site. The Worker merges records by stable `id` and writes only to the private repository's `trade-journal.json`.

## One-time setup

1. Create/sign in to a Cloudflare account and install Node.js (LTS) on your computer.
2. From this directory run:
   ```sh
   npm install -g wrangler
   npx wrangler login
   npx wrangler secret put GITHUB_TOKEN
   ```
   Enter a **new fine-grained GitHub token** with access only to `nnishioka25-hub/ai-stock-signal-private`, Contents: Read and write, Metadata: Read-only. Do not reuse the read-only `TRADE_FEEDBACK_TOKEN` and never paste a token into the repository or chat.
3. Deploy:
   ```sh
   npx wrangler deploy
   ```
   Copy the resulting `https://ai-stock-signal-private-sync.<your-subdomain>.workers.dev` URL.
4. In Cloudflare Zero Trust → Access → Applications, add a Self-hosted application for the exact Worker hostname. Add an Allow policy for your own verified email address. This protects the endpoint with Cloudflare Access login; do not leave it publicly accessible.
5. Add the Worker URL to `TRADE_SYNC_ENDPOINT` in the page's JavaScript (the one-time deployment-specific setting), then publish the page. The endpoint must use HTTPS.

## Normal use

- Sign in to the protected Worker URL through Cloudflare Access when prompted.
- Download the Rakuten Securities domestic-stock cash-trade CSV and select it in the AI Stock Signal page.
- The page parses the CSV locally, saves the journal in browser storage, and sends the sanitized journal JSON over HTTPS to the Access-protected Worker.
- The Worker merges by record ID and writes to the private repository. The public repository and public page never receive the trade journal.
- The next scheduled Actions run reads the private journal using the existing read-only `TRADE_FEEDBACK_TOKEN`.

## Security and behavior

- Never place `GITHUB_TOKEN` or `TRADE_FEEDBACK_TOKEN` in HTML, JavaScript, or this repository.
- Worker is restricted by exact Origin and should also be protected by Cloudflare Access. CORS alone is not authentication.
- Only allow-listed journal fields are accepted. Raw CSV files are never uploaded.
- Sync is merge/upsert by record ID. Deleting a row in one browser does not delete the private copy; this avoids accidental loss from stale browser storage. To erase a record, remove it deliberately from the private journal.
- The Worker currently writes the whole merged journal in one GitHub Contents API update. If simultaneous syncs occur, one may receive a conflict; retry the CSV import after a short wait.
- The current Cloudflare deployment and Access configuration are user-side one-time setup steps; until completed and the endpoint URL is configured, the page will keep local-only behavior and show a clear sync-not-configured status.
