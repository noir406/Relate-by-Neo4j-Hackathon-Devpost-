# -*- coding: utf-8 -*-
"""Zero-dependency HTTP server & interactive UI for StructMem on Neo4j Relate."""
from __future__ import annotations

import argparse
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

from structmem.engine import StructMemEngine
from structmem.llm_client import OpenAICompatClient, load_dotenv

ROOT = os.path.dirname(os.path.abspath(__file__))

HTML_UI = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>StructMem on Neo4j Relate — Context, Connected</title>
<style>
  body { font-family: system-ui, -apple-system, sans-serif; max-width: 980px; margin: 28px auto; padding: 0 18px; background: #faf9f6; color: #1f2328; }
  h1 { margin-bottom: 4px; }
  .sub { color: #57606a; margin-top: 0; }
  .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; margin-top: 18px; }
  .card { background: #fff; border: 1px solid #d8dee4; border-radius: 10px; padding: 16px; }
  textarea, input, select { width: 100%; box-sizing: border-box; margin: 6px 0 10px; padding: 8px; border: 1px solid #cbd5e1; border-radius: 6px; font-family: inherit; }
  button { background: #0f766e; color: #fff; border: 0; padding: 9px 14px; border-radius: 6px; cursor: pointer; font-weight: 600; }
  button:hover { background: #115e59; }
  pre { background: #0f172a; color: #e2e8f0; padding: 12px; border-radius: 8px; overflow-x: auto; font-size: 12.5px; white-space: pre-wrap; }
  .pill { display: inline-block; background: #e6f4f1; color: #0f766e; padding: 3px 8px; border-radius: 999px; font-size: 12px; margin-right: 6px; }
</style>
</head>
<body>
  <h1>StructMem on Neo4j Relate</h1>
  <p class="sub">Single-file <code>.rl</code> Cypher 25 Structural Agent Memory · Anti-Smokescreen Boundaries · Admission Control · Proof-Carrying Cache</p>
  <div id="stats">Loading Relate graph stats...</div>

  <div class="grid">
    <div class="card">
      <h3>POST /search — Structural Recall</h3>
      <label>Query / Multi-turn Transcript</label>
      <textarea id="q" rows="5">A cross-border electronics distributor keeps order volume unchanged, locks terminal margin in its parent company, and shifts raw-material and delivery liability to small factories.</textarea>
      <label>Target Model Tier</label>
      <select id="tier">
        <option value="strong">strong (coordinate + boundary + private verdicts)</option>
        <option value="fast">fast (direct structural anchor)</option>
      </select>
      <label>Optional Axiom Slots JSON (for B75 / B76 / B78)</label>
      <input id="slots" placeholder='e.g. {"outcomes":[{"prob":0.95,"payoff":10},{"prob":0.05,"payoff":-300}]}' />
      <button onclick="runSearch()">Run Cypher 25 /search</button>
      <pre id="searchOut">Click Run to query Neo4j Relate (.rl)...</pre>
    </div>

    <div class="card">
      <h3>POST /add — Gated Personal Memory</h3>
      <label>Bridge ID (optional, auto-routed if empty)</label>
      <input id="bid" value="B37a" />
      <label>Title</label>
      <input id="title" value="2025 SaaS Channel Chargeback Trap" />
      <label>Concrete Fact (&gt;=20 chars)</label>
      <textarea id="fact" rows="2">Partner swept upfront annual fees into its holding entity while assigning 100% SLA breach refunds to our subsidiary.</textarea>
      <label>Trigger / Boundary Delta (&gt;=15 chars)</label>
      <input id="delta" value="Check if revenue collection and refund liability sit in separate legal entities." />
      <label>Outcome</label>
      <input id="outcome" value="Absorbed $18k in unilateral refund clawbacks." />
      <label>Actionable Verdict / Rule</label>
      <input id="verdict" value="CONTRACT_RULE: Keep revenue split and refund liability in the same legal entity." />
      <button onclick="runAdd()">Submit to Admission Gate (/add)</button>
      <pre id="addOut">Try submitting a valid memory OR delete the fact to test Admission Control rejection.</pre>
    </div>
  </div>

<script>
async function refreshStats() {
  const r = await fetch('/graph/stats');
  const d = await r.json();
  document.getElementById('stats').innerHTML =
    `<span class="pill">Bridges: ${d.bridges}</span>` +
    `<span class="pill">EVOLVES_TO: ${d.evolves_edges}</span>` +
    `<span class="pill">CONFUSABLE_WITH: ${d.confusable_edges}</span>` +
    `<span class="pill">Axioms: ${d.axioms}</span>` +
    `<span class="pill">PersonalMemories: ${d.personal_memories}</span>`;
}
async function runSearch() {
  let slots = null;
  const rawSlots = document.getElementById('slots').value.trim();
  if (rawSlots) { try { slots = JSON.parse(rawSlots); } catch (e) { alert('Invalid JSON in slots'); return; } }
  const r = await fetch('/search', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({ query: document.getElementById('q').value, target_tier: document.getElementById('tier').value, axiom_slots: slots })
  });
  document.getElementById('searchOut').textContent = JSON.stringify(await r.json(), null, 2);
}
async function runAdd() {
  const r = await fetch('/add', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({
      bridge_id: document.getElementById('bid').value,
      title: document.getElementById('title').value,
      fact: document.getElementById('fact').value,
      trigger_delta: document.getElementById('delta').value,
      outcome: document.getElementById('outcome').value,
      verdict: document.getElementById('verdict').value
    })
  });
  document.getElementById('addOut').textContent = JSON.stringify(await r.json(), null, 2);
  refreshStats();
}
refreshStats();
</script>
</body>
</html>
"""


def make_handler(engine: StructMemEngine):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, content_type: str = "application/json; charset=utf-8"):
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/":
                return self._send(200, HTML_UI.encode("utf-8"), "text/html; charset=utf-8")
            if self.path == "/health":
                return self._send(200, json.dumps({"status": "ok", "db_path": engine.store.db_path}).encode("utf-8"))
            if self.path == "/graph/stats":
                return self._send(200, json.dumps(engine.store.stats(), ensure_ascii=False).encode("utf-8"))
            if self.path == "/memories":
                return self._send(200, json.dumps(engine.store.list_personal_memories(), ensure_ascii=False).encode("utf-8"))
            return self._send(404, json.dumps({"error": "not_found"}).encode("utf-8"))

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8") if length else "{}"
            try:
                body = json.loads(raw)
            except Exception as e:
                return self._send(400, json.dumps({"error": f"invalid_json: {e}"}).encode("utf-8"))

            if self.path == "/add":
                res = engine.add(body)
                return self._send(200 if res["status"] == "accepted" else 422, json.dumps(res, ensure_ascii=False).encode("utf-8"))

            if self.path == "/search":
                res = engine.search(
                    query=str(body.get("query") or ""),
                    bridge_id=body.get("bridge_id"),
                    axiom_slots=body.get("axiom_slots"),
                    target_tier=str(body.get("target_tier") or "strong"),
                    max_next_hops=int(body.get("max_next_hops") or 3),
                )
                return self._send(200, json.dumps(res, ensure_ascii=False).encode("utf-8"))

            return self._send(404, json.dumps({"error": "not_found"}).encode("utf-8"))

        def log_message(self, fmt, *args):
            pass

    return Handler


def main() -> None:
    load_dotenv(os.path.join(ROOT, ".env"))
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--db", default=os.environ.get("RELATE_DB_PATH") or os.path.join(ROOT, "structmem.rl"))
    args = ap.parse_args()

    llm = OpenAICompatClient(cache_dir=os.path.join(ROOT, ".cache"))
    engine = StructMemEngine(db_path=args.db, llm=llm)
    # Neo4j Relate connections are thread-affine (DB-API threadsafety=1), so HTTPServer handles requests on the owner thread.
    srv = HTTPServer((args.host, args.port), make_handler(engine))
    print(f"StructMem on Relate listening at http://{args.host}:{args.port} (db={args.db}, llm_enabled={llm.enabled})")
    try:
        srv.serve_forever()
    finally:
        engine.close()


if __name__ == "__main__":
    main()
