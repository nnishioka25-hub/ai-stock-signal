/**
 * AI Stock Signal private trade-journal relay.
 * Require the separate SYNC_API_KEY; keep GitHub credentials in Worker secrets.
 * Never expose GITHUB_TOKEN to the browser.
 */
const ALLOWED_FIELDS = [
  "id", "code", "name", "status", "entryDate", "entryPrice", "shares",
  "exitDate", "exitPrice", "fees", "reason", "note", "updatedAt",
  "source", "importKey", "rowOrder", "market", "account", "tradeType",
  "side", "tradeDate", "price", "fee", "tax", "expense", "realizedPL"
];

function json(data, status, origin) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      "Access-Control-Allow-Origin": origin,
      "Access-Control-Allow-Methods": "POST, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type, Authorization",
      "Vary": "Origin"
    }
  });
}

function constantTimeEqual(leftValue, rightValue) {
  const left = new TextEncoder().encode(leftValue);
  const right = new TextEncoder().encode(rightValue);
  if (left.length !== right.length) return false;
  let difference = 0;
  for (let i = 0; i < left.length; i++) difference |= left[i] ^ right[i];
  return difference === 0;
}

function cleanRecord(record) {
  if (!record || typeof record !== "object" || Array.isArray(record)) return null;
  if (typeof record.id !== "string" || !record.id || typeof record.code !== "string") return null;
  const clean = {};
  for (const key of ALLOWED_FIELDS) {
    if (Object.prototype.hasOwnProperty.call(record, key)) clean[key] = record[key];
  }
  return clean;
}

export default {
  async fetch(request, env) {
    const origin = request.headers.get("Origin") || "";
    if (origin !== env.ALLOWED_ORIGIN) return new Response("Forbidden", { status: 403 });

    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: {
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Methods": "POST, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type, Authorization",
        "Access-Control-Max-Age": "86400",
        "Vary": "Origin"
      }});
    }
    if (request.method !== "POST") return json({ error: "Method not allowed" }, 405, origin);

    if (!env.SYNC_API_KEY) {
      return json({ error: "Sync authentication is not configured" }, 503, origin);
    }
    const authorization = request.headers.get("Authorization") || "";
    const suppliedKey = authorization.startsWith("Bearer ") ? authorization.slice(7) : "";
    if (!constantTimeEqual(suppliedKey, env.SYNC_API_KEY)) {
      return json({ error: "Unauthorized: enter the sync key configured for this Worker" }, 401, origin);
    }

    const length = Number(request.headers.get("Content-Length") || 0);
    if (length > 1_000_000) return json({ error: "Payload too large" }, 413, origin);

    let body;
    try { body = await request.json(); }
    catch { return json({ error: "Invalid JSON" }, 400, origin); }
    const action = body && body.action ? body.action : "sync";
    if (!body || body.format !== "AI Stock Signal trade journal" ||
        !["sync", "read"].includes(action) ||
        (action === "sync" && (!Array.isArray(body.records) || body.records.length > 5000)) ||
        (action === "read" && body.records !== undefined)) {
      return json({ error: "Invalid journal request" }, 400, origin);
    }

    const incoming = action === "read" ? [] : body.records.map(cleanRecord);
    if (incoming.some(x => !x)) return json({ error: "Invalid trade record" }, 400, origin);

    const owner = String(env.GITHUB_OWNER || "").trim();
    const repository = String(env.GITHUB_REPO || "").trim();
    const branch = String(env.GITHUB_BRANCH || "main").trim();
    if (!owner || !repository || !branch || !env.GITHUB_TOKEN) {
      return json({ error: "Worker GitHub settings are incomplete. Check GITHUB_OWNER, GITHUB_REPO, GITHUB_BRANCH and GITHUB_TOKEN." }, 503, origin);
    }

    const repoApi = "https://api.github.com/repos/" + owner + "/" + repository;
    const api = repoApi + "/contents/trade-journal.json";
    const headers = {
      "Authorization": "Bearer " + env.GITHUB_TOKEN,
      "Accept": "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "AI-Stock-Signal-Private-Sync",
      "Content-Type": "application/json"
    };

    try {
      const repoResponse = await fetch(repoApi, { headers });
      if (!repoResponse.ok) {
        const detail = await repoResponse.text();
        throw new Error("GitHub repository lookup failed (" + repoResponse.status + "): " + detail.slice(0, 240));
      }

      const currentResponse = await fetch(api + "?ref=" + encodeURIComponent(branch), { headers });
      if (!currentResponse.ok) {
        const detail = await currentResponse.text();
        throw new Error("GitHub trade-journal.json read failed (" + currentResponse.status + "): " + detail.slice(0, 240));
      }
      const currentFile = await currentResponse.json();
      const binary = atob((currentFile.content || "").replace(/\r/g, ""));
      const bytes = Uint8Array.from(binary, c => c.charCodeAt(0));
      const currentText = new TextDecoder().decode(bytes);
      const current = JSON.parse(currentText);
      if (!current || !Array.isArray(current.records)) throw new Error("Private journal format is invalid");

      if (action === "read") {
        const records = current.records.map(cleanRecord).filter(Boolean);
        return json({
          ok: true,
          action: "read",
          total: records.length,
          records
        }, 200, origin);
      }

      const merged = new Map(current.records.filter(x => x && typeof x.id === "string").map(x => [x.id, x]));
      for (const item of incoming) merged.set(item.id, { ...(merged.get(item.id) || {}), ...item });

      // Zero-record connection tests verify authentication and private-file read access
      // without creating a Git commit or changing the user's private trade journal.
      if (incoming.length === 0) {
        return json({ ok: true, received: 0, total: merged.size, readOnlyTest: true }, 200, origin);
      }

      const result = {
        format: "AI Stock Signal trade journal",
        version: 2,
        updatedAt: new Date().toISOString(),
        records: Array.from(merged.values())
      };
      const content = JSON.stringify(result, null, 2) + "\n";
      const bytesOut = new TextEncoder().encode(content);
      let binaryOut = "";
      for (let i = 0; i < bytesOut.length; i += 0x8000) {
        binaryOut += String.fromCharCode(...bytesOut.subarray(i, i + 0x8000));
      }
      const encoded = btoa(binaryOut);
      const writeResponse = await fetch(api, {
        method: "PUT",
        headers,
        body: JSON.stringify({
          message: "Sync private trade journal from AI Stock Signal",
          content: encoded,
          sha: currentFile.sha,
          branch
        })
      });
      if (!writeResponse.ok) {
        const detail = await writeResponse.text();
        throw new Error("GitHub write failed (" + writeResponse.status + "): " + detail.slice(0, 300));
      }
      return json({ ok: true, received: incoming.length, total: result.records.length }, 200, origin);
    } catch (error) {
      return json({ error: error && error.message ? error.message : "Sync failed" }, 502, origin);
    }
  }
};
