# -*- coding: utf-8 -*-
"""Single-user local HTTP server for StructMem on Neo4j Relate (POST /add, POST /search, POST /verify)."""
from __future__ import annotations

import argparse
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from review_contract import english_review
from structmem.prepayment import review_prepayment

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
  .demo { margin: 20px 0; }
  .demo h2 { margin-top: 0; }
  .demo-results { display: grid; gap: 8px; }
  .demo-results article { border-top: 1px solid #d8dee4; padding: 9px 0; }
  .demo-results p { margin: 5px 0; }
  @media (max-width: 700px) { .grid { grid-template-columns: 1fr; } }
</style>
</head>
<body>
  <h1>StructMem on Neo4j Relate</h1>
  <p class="sub">Single-user local <code>.rl</code> Cypher 25 memory: bring past postmortem quotes &amp; missing-evidence checks into the next contract decision.</p>
  <div id="stats">Loading Relate graph stats...</div>

  <section class="card demo" aria-labelledby="prepayment-title">
    <h2 id="prepayment-title">Prepayment review</h2>
    <label for="prepaymentText">Contract text</label>
    <textarea id="prepaymentText" rows="7" placeholder="Paste the payment, delivery, refund and security clauses"></textarea>
    <button type="button" onclick="runPrepayment(true)">Run example</button>
    <button type="button" onclick="runPrepayment(false)">Review contract</button>
    <p id="prepaymentStatus" role="status"></p>
    <div id="prepaymentResults" class="demo-results"></div>
  </section>

  <details><summary>Memory and graph tools</summary>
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
      <label for="rule">Numerical rule (optional)</label>
      <input id="rule" placeholder="B75 or B76" />
      <label>Numerical inputs (optional JSON)</label>
      <input id="b75" placeholder='{"total":10000,"actual_pos":10,"sensitivity":1.0,"fpr":0.01}' />
      <details>
        <summary>Confirm a directed condition</summary>
        <label for="conditions">Condition ID, reviewer status, and quote from the proposal (JSON)</label>
        <textarea id="conditions" rows="2"></textarea>
      </details>
      <button onclick="runSearch()">Query Relate (.rl)</button>
      <p id="reviewOut" role="status"></p>
      <details><summary>Response details</summary><pre id="searchOut"></pre></details>
    </div>
  </div>
  </details>

<script>
async function runPrepayment(example) {
  const status = document.getElementById('prepaymentStatus');
  const panel = document.getElementById('prepaymentResults');
  const input = document.getElementById('prepaymentText');
  const buttons = input.closest('section').querySelectorAll('button');
  buttons.forEach(button => button.disabled = true);
  panel.replaceChildren();
  status.textContent = 'Reviewing contract…';
  const section = (title, values) => {
    if (!values.length) return;
    const row = document.createElement('article');
    const heading = document.createElement('strong');
    heading.textContent = title;
    row.append(heading);
    for (const value of values) {
      const paragraph = document.createElement('p');
      paragraph.textContent = value;
      row.append(paragraph);
    }
    panel.append(row);
  };
  try {
    if (example) {
      const sample = await fetch('/review_prepayment/example');
      if (!sample.ok) throw new Error('Could not load the example contract.');
      input.value = await sample.text();
    }
    const response = await fetch('/review_prepayment', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({text: input.value})
    });
    const review = await response.json();
    if (!response.ok) throw new Error(review.error);
    status.textContent = review.match.title;
    const labels = {payment: 'Payee', delivery: 'Delivery', refund: 'Refund', backstop: 'Backstop'};
    section('Contract evidence', Object.entries(review.facts).map(([key, fact]) =>
      labels[key] + ': ' + (fact.value || 'Unverified') + (fact.quote ? ' — ' + fact.quote : '')));
    section('Past review from another industry', review.past_memories.map(memory => memory.source + ' — ' + memory.raw_text));
    section('Relate paths', [
      review.match.id + ' → ' + review.match.edge + ' → ' + review.match.mechanism,
      ...review.confusable_paths.map(p => p.path.join(' → ') + ' — ' + p.separator_question),
      ...review.evolution_paths.flatMap(p => [
        p.path.join(' → ') + ' — Check trigger: ' + p.trigger + ' Evidence: ' + p.evidence_check,
        ...p.next_checks.map(n => n.path.join(' → ') + ' — Check trigger: ' + n.trigger + ' Evidence: ' + n.evidence_note)
      ])
    ]);
    section('Contrasting examples', review.counterexamples.map(item => item.excerpt));
    section('What to verify next', review.questions);
  } catch (error) {
    status.textContent = String(error.message || error);
  } finally {
    buttons.forEach(button => button.disabled = false);
  }
}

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
  let conditionEvidence = null;
  const rawEvidence = document.getElementById('conditions').value.trim();
  if (rawEvidence) { try { conditionEvidence = JSON.parse(rawEvidence); } catch (e) { alert('Invalid condition JSON'); return; } }
  const r = await fetch('/search', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({
      query: document.getElementById('q').value,
      target_tier: document.getElementById('tier').value,
      axiom_inputs: slots,
      axiom_id: document.getElementById('rule').value.trim() || undefined,
      condition_evidence: conditionEvidence,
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
  for (const path of result.confirmed_evolution_paths ?? []) {
    messages.push('Directed path: ' + path.mechanism_ids.join(' → '));
    if (path.recalled_memories.length) messages.push('Past case: ' + path.recalled_memories[0].raw_text);
    for (const check of path.next_checks.filter(item => item.trigger_status === 'unverified_check_needed')) {
      messages.push(check.check_question);
    }
  }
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
            if self.path == "/review_prepayment/example":
                example = Path(ROOT) / "data" / "demo_prepayment_en_split.txt"
                return self._send(200, example.read_bytes(), "text/plain; charset=utf-8")
            if self.path == "/health":
                return self._send(
                    200,
                    json.dumps({"status": "ok", "db_path": service.store.db_path, "user_id": service.store.user_id,
                                "mechanism_pack": service.store.pack}).encode("utf-8"),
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

            if self.path == "/review_prepayment":
                text = body.get("text") if isinstance(body, dict) else None
                if not isinstance(text, str) or not text.strip():
                    return self._send(400, b'{"error":"Enter contract text to review."}')
                try:
                    res = english_review(review_prepayment(service.store, text))
                except ValueError as exc:
                    return self._send(422, json.dumps({"error": str(exc)}, ensure_ascii=False).encode("utf-8"))
                return self._send(200, json.dumps(res, ensure_ascii=False).encode("utf-8"))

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
                    condition_evidence=body.get("condition_evidence"),
                    axiom_id=body.get("axiom_id"),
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
    ap.add_argument("--db", default=os.environ.get("RELATE_DB_PATH"))
    ap.add_argument("--user", default="local-user")
    ap.add_argument("--pack", help="Seed package name or JSON path. Brand-new default store uses project-decisions.")
    ap.add_argument("--demo-seed", action="store_true", help="Preload clearly labeled synthetic demo memories")
    ap.add_argument("--lean", action="store_true", help="Run Lean for numeric audit requests with no cached witness")
    args = ap.parse_args()

    llm = OpenAICompatClient(cache_dir=os.path.join(ROOT, ".cache"))
    db_name = "user_memory" if args.pack == "public-demo" else Path(args.pack or "project_decisions").stem
    db_path = args.db or os.path.join(ROOT, db_name + ".rl")
    pack = args.pack or ("project-decisions" if not os.path.exists(db_path) else None)
    svc = StructMemService(
        db_path=db_path, user_id=args.user, include_synthetic_demo=args.demo_seed, llm=llm, run_lean=args.lean,
        mechanism_pack=pack,
    )
    # Relate DB-API connections are thread-affine (threadsafety=1), so HTTPServer handles requests on owner thread.
    srv = HTTPServer((args.host, args.port), make_handler(svc))
    print(f"StructMem on Relate listening at http://{args.host}:{args.port} (db={db_path}, pack={svc.store.pack['id']}, llm={llm.enabled})")
    try:
        srv.serve_forever()
    finally:
        svc.close()


if __name__ == "__main__":
    main()
