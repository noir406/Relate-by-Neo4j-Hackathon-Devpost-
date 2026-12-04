# -*- coding: utf-8 -*-
"""Single-user local HTTP server for StructMem on Neo4j Relate (POST /add, POST /search, POST /verify)."""
from __future__ import annotations

import argparse
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

from structmem.api import StructMemService
from structmem.llm_client import OpenAICompatClient, load_dotenv

ROOT = os.path.dirname(os.path.abspath(__file__))

HTML_UI = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>StructMem on Neo4j Relate — Proposal &amp; Contract Decision Memory</title>
<style>
  body { font-family: system-ui, -apple-system, sans-serif; max-width: 1020px; margin: 24px auto; padding: 0 18px; background: #faf9f6; color: #1f2328; }
  h1 { margin-bottom: 4px; }
  .sub { color: #57606a; margin-top: 0; }
  .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; margin-top: 16px; }
  .card { background: #fff; border: 1px solid #d8dee4; border-radius: 10px; padding: 16px; }
  textarea, input, select { width: 100%; box-sizing: border-box; margin: 4px 0 10px; padding: 8px; border: 1px solid #cbd5e1; border-radius: 6px; font-family: inherit; }
  button { background: #0f766e; color: #fff; border: 0; padding: 9px 14px; border-radius: 6px; cursor: pointer; font-weight: 600; }
  button:hover { background: #115e59; }
  pre { background: #0f172a; color: #e2e8f0; padding: 12px; border-radius: 8px; overflow-x: auto; font-size: 12.5px; white-space: pre-wrap; max-height: 420px; }
  #reviewOut { white-space: pre-wrap; }
  .pill { display: inline-block; background: #e6f4f1; color: #0f766e; padding: 3px 9px; border-radius: 999px; font-size: 12px; margin-right: 6px; }
</style>
</head>
<body>
  <h1>StructMem on Neo4j Relate</h1>
  <p class="sub">Single-user local <code>.rl</code> Cypher 25 memory: bring past postmortem quotes &amp; missing-evidence checks into the next contract decision.</p>
  <div id="stats">Loading Relate graph stats...</div>

  <div class="grid">
    <div class="card">
      <h3>1. Record a Postmortem (<code>POST /add</code>)</h3>
      <label>Original Quote / Raw Text (paste raw paragraph alone — Box B auto-extracts structured fields)</label>
      <textarea id="raw" rows="4">Postmortem (2025 Channel Review): Our reseller swept upfront annual fees into its parent holding account while leaving 100% of SLA refund liabilities in a small local subsidiary. We lost $18k when the subsidiary wound down. Afterward we added a mandatory rule: require parent joint guarantee or third-party escrow whenever collection entity differs from refund entity.</textarea>
      <label>Source / Provenance</label>
      <input id="src" value="review://2025-q2-channel-postmortem" />
      <details style="margin:6px 0 10px;">
        <summary style="cursor:pointer;color:#0f766e;font-size:13px;">Optional manual overrides (leave blank to test Box B auto-extraction)</summary>
        <label>Title</label>
        <input id="title" value="" placeholder="Auto-extracted from raw_text" />
        <label>Concrete Fact</label>
        <input id="fact" value="" placeholder="Auto-extracted from raw_text" />
        <label>Trigger Condition / Boundary</label>
        <input id="trig" value="" placeholder="Auto-extracted from raw_text" />
        <label>Outcome or Verdict</label>
        <input id="out" value="" placeholder="Auto-extracted from raw_text" />
        <label>Changed Clause</label>
        <input id="clause" value="" placeholder="Auto-extracted from raw_text" />
        <label>Mechanism ID</label>
        <input id="mid" value="" placeholder="Auto-routed (e.g. B37a)" />
      </details>
      <button onclick="runAdd()">Submit to Box B + Admission Gate</button>
      <pre id="addOut">Submit once -> 'stored'. Submit again -> 'duplicate' (same ID). Clear fields -> 'needs_info'.</pre>
    </div>

    <div class="card">
      <h3>2. Review a New Proposal (<code>POST /search</code>)</h3>
      <label>New Contract / Proposal Context</label>
      <textarea id="q" rows="5">New Proposal: The parent collects upfront payments. Refund liability stays in a local subsidiary.</textarea>
      <label>Target Model Tier</label>
      <select id="tier">
        <option value="strong">strong (quote + boundaries + questions; model/user chooses)</option>
        <option value="fast">fast (high-confidence direct citation)</option>
      </select>
      <label>Optional B75 Numerical Check JSON (e.g. screening test tp vs fp)</label>
      <input id="b75" placeholder='{"total":10000,"actual_pos":10,"sensitivity":1.0,"fpr":0.01}' />
      <button onclick="runSearch()">Query Relate (.rl)</button>
      <p id="reviewOut" role="status"></p>
      <details><summary>Response details</summary><pre id="searchOut"></pre></details>
    </div>
  </div>

<script>
async function refreshStats() {
  const r = await fetch('/graph/stats');
  const d = await r.json();
  document.getElementById('stats').innerHTML =
    `<span class="pill">Mechanisms: ${d.mechanisms}</span>` +
    `<span class="pill">CONFUSABLE_WITH: ${d.confusable_edges}</span>` +
    `<span class="pill">EVOLVES_TO: ${d.evolves_edges}</span>` +
    `<span class="pill">PersonalMemories: ${d.personal_memories}</span>` +
    `<span class="pill">VerifyCache: ${d.verification_cache}</span>`;
}
async function runAdd() {
  const r = await fetch('/add', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({
      title: document.getElementById('title').value,
      raw_text: document.getElementById('raw').value,
      source: document.getElementById('src').value,
      fact: document.getElementById('fact').value,
      trigger_condition: document.getElementById('trig').value,
      outcome_or_verdict: document.getElementById('out').value,
      changed_clause: document.getElementById('clause').value,
      mechanism_id: document.getElementById('mid').value.trim() || undefined,
    })
  });
  document.getElementById('addOut').textContent = JSON.stringify(await r.json(), null, 2);
  refreshStats();
}
async function runSearch() {
  let slots = null;
  const rawSlots = document.getElementById('b75').value.trim();
  if (rawSlots) { try { slots = JSON.parse(rawSlots); } catch (e) { alert('Invalid JSON'); return; } }
  const r = await fetch('/search', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({
      query: document.getElementById('q').value,
      target_tier: document.getElementById('tier').value,
      axiom_inputs: slots,
      input_source: 'ui://proposal-review'
    })
  });
  const result = await r.json();
  document.getElementById('searchOut').textContent = JSON.stringify(result, null, 2);
  const review = result.payment_liability_review;
  const messages = [];
  if (review?.status === 'separated') messages.push('Payment and refund are assigned to different entities.');
  if (review?.status === 'retained') messages.push('The payment recipient also bears the quoted obligation.');
  for (const item of [...(review?.payment_recipients ?? []), ...(review?.refund_obligors ?? [])]) {
    messages.push(item.quote);
  }
  if (result.missing_evidence_questions?.length) messages.push(result.missing_evidence_questions[0]);
  const memory = result.recalled_memories?.[0];
  if (memory) messages.push('Past case: ' + memory.raw_text);
  document.getElementById('reviewOut').textContent = messages.join('\\n\\n') || result.route?.reason || result.error || 'Review complete.';
  refreshStats();
}
refreshStats();
</script>
</body>
</html>
"""


def make_handler(service: StructMemService):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, ctype: str = "application/json; charset=utf-8"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/":
                return self._send(200, HTML_UI.encode("utf-8"), "text/html; charset=utf-8")
            if self.path == "/health":
                return self._send(
                    200,
                    json.dumps({"status": "ok", "db_path": service.store.db_path, "user_id": service.store.user_id}).encode("utf-8"),
                )
            if self.path == "/graph/stats":
                return self._send(200, json.dumps(service.store.stats(), ensure_ascii=False).encode("utf-8"))
            if self.path == "/memories":
                return self._send(200, json.dumps(service.store.list_memories(), ensure_ascii=False).encode("utf-8"))
            return self._send(404, json.dumps({"error": "not_found"}).encode("utf-8"))

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8") if length else "{}"
            try:
                body = json.loads(raw)
            except Exception as e:
                return self._send(400, json.dumps({"error": f"invalid_json: {e}"}).encode("utf-8"))

            if self.path == "/add":
                res = service.add(body)
                code = 200 if res["status"] in ("stored", "duplicate", "pending_candidate") else 422
                return self._send(code, json.dumps(res, ensure_ascii=False).encode("utf-8"))

            if self.path == "/search":
                res = service.search(
                    query=str(body.get("query") or ""),
                    mechanism_id=body.get("mechanism_id"),
                    axiom_inputs=body.get("axiom_inputs"),
                    input_source=str(body.get("input_source") or "http://search"),
                    target_tier=str(body.get("target_tier") or "strong"),
                    max_next_hops=int(body.get("max_next_hops") or 3),
                )
                return self._send(200, json.dumps(res, ensure_ascii=False).encode("utf-8"))

            if self.path == "/verify":
                res = service.verify(
                    rule_id=str(body.get("rule_id") or "B75"),
                    slots=body.get("slots"),
                    input_source=str(body.get("input_source") or "http://verify"),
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
    ap.add_argument("--db", default=os.environ.get("RELATE_DB_PATH") or os.path.join(ROOT, "user_memory.rl"))
    ap.add_argument("--user", default="local-user")
    ap.add_argument("--demo-seed", action="store_true", help="Preload clearly labeled synthetic demo memories")
    ap.add_argument("--lean", action="store_true", help="Run Lean for numeric audit requests with no cached witness")
    args = ap.parse_args()

    llm = OpenAICompatClient(cache_dir=os.path.join(ROOT, ".cache"))
    svc = StructMemService(
        db_path=args.db, user_id=args.user, include_synthetic_demo=args.demo_seed, llm=llm, run_lean=args.lean,
    )
    # Relate DB-API connections are thread-affine (threadsafety=1), so HTTPServer handles requests on owner thread.
    srv = HTTPServer((args.host, args.port), make_handler(svc))
    print(f"StructMem on Relate listening at http://{args.host}:{args.port} (db={args.db}, user={args.user}, llm={llm.enabled})")
    try:
        srv.serve_forever()
    finally:
        svc.close()


if __name__ == "__main__":
    main()
