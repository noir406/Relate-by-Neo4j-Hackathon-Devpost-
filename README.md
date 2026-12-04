# StructMem on Neo4j Relate

**Structural Agent Memory & Proof-Carrying Cache in a Single Embedded `.rl` Graph File**  
*Built for the [Relate by Neo4j Hackathon 2026](https://relate.devpost.com/) — Theme: **Context, Connected***

---

## Why Flat Vector Memory Breaks (And Why a Relate Graph Fixes It)

Most AI agent memory systems chunk past chats into flat vector stores. That fails in three predictable ways:
1. **Cross-domain blindness**: A lesson learned in *real estate* ("parent sweeps upfront rent, shell subsidiary absorbs refunds") shares almost zero keywords with a *manufacturing supply contract* ("offshore buyer locks terminal margin, factories absorb raw-material and penalty liability") — flat RAG misses it completely.
2. **Multi-turn smokescreen drift**: When earlier conversation turns prime a near-neighbor mechanism (e.g., *moral hazard* or *euphemistic rebranding*), even strong frontier models drift away from the true structural boundary.
3. **Memory poisoning degrades strong models**: In our 8-case independent blind evaluation (96 graded items), injecting uncurated, slogan-only, duplicate, or mis-anchored memory cards into Top-1 actively dragged a frontier model down (`-0.100`) even when structural routing achieved `8/8 (100%)`.

**StructMem** solves all three inside a **single portable Neo4j Relate (`.rl`) embedded graph database** queried with **Cypher 25**:

```mermaid
flowchart LR
    U["Incoming Query / Multi-Turn Context"] --> R["Fast Structural Router (<1s, BYOK or Offline)"]
    R --> B["(:Bridge) 103 Mechanism Primitives"]
    subgraph Relate ["Neo4j Relate Embedded Graph (.rl · Cypher 25)"]
        B -->|"[:ANCHORED_TO]"| PM["(:PersonalMemory) Gated Private Postmortems"]
        B -->|"[:CONFUSABLE_WITH]"| D["Sibling Decoy Boundary (Δ Separator)"]
        B -->|"[:EVOLVES_TO]"| NH["392 Conditional Next-Hop Risks"]
        A["(:Axiom) Lean 4 / Deterministic Proof Cache"] -->|"[:VERIFIES]"| B
    end
    Add["POST /add"] --> Gate["4-Gate Admission Control\n(Valid Bridge · Concrete Fact · Delta · Dedup)"]
    Gate -->|"Accepted"| PM
    Gate -->|"Rejected"| Rej["Poisoned / Slogan / Duplicate Blocked"]
```

---

## Relate Cypher 25 Graph Schema

All public structure and private experience live in one zero-infrastructure `.rl` file:
- `(:Bridge {id, name, domain, one_line, theory})` — **103** fine-grained mechanism primitives
- `(:Bridge)-[:EVOLVES_TO {prob, edge_type, trigger}]->(:Bridge)` — **392** conditional evolution edges
- `(:Bridge)-[:CONFUSABLE_WITH {shared_s, delta_rule}]->(:Bridge)` — **16** directed sibling-decoy guard edges (`8` empirically validated near-neighbor pairs)
- `(:Axiom {id, verifier_kind, lean_theorem, summary})-[:VERIFIES]->(:Bridge)` — Proof-carrying numerical verifiers (`B75` mean-median scissors, `B76` compounding drawdown, `B78` discrete probability conservation & tail-risk EV) plus soft-premise `CONDITIONAL` checklists (`B71`)
- `(:PersonalMemory {id, title, fact, trigger_delta, outcome, verdict})-[:ANCHORED_TO]->(:Bridge)` — Portable private user lessons that survive model switches

---

## Empirical Motivation (8-Case Independent Third-Party Blind Eval)

Before building StructMem on Relate, we ran an 8-case multi-turn smokescreen + hidden subject-swap benchmark graded blindly by an independent third-party model (96 items, 4-tier contrastive rubric `T3=+1.0 / T2=+0.25 / T1=0.0 / T0=-0.5`, weighted `0.6/0.3/0.1`):
- **Zero-leakage 103-bridge fast router (thinking OFF)**: **`8/8 (100%)`** leaf-bridge hit rate in **`0.65s`** average.
- **Fast-model gain (`DeepSeek`)**: Structural routing + memory (`1.17s` thinking OFF) scored **`+0.509`** (`0` decoy traps) vs bare thinking-ON baseline (`6.88s`, **`+0.363`**, `1` decoy trap + `1` token-exhaustion empty output) — **6x faster and `+0.146` higher**.
- **Frontier-model boundary correction (`Gemini 4 Neon High`)**: Even a high-thinking frontier model drifted on `S4` (*dog-whistle dual coding* vs *smiling dagger*), where the `0.60s` structural router beat bare Neon by **`+0.675` (`+0.925` vs `+0.250`)** — while uncurated legacy cards caused the only drag (`-0.100`), directly motivating **4-Gate Admission Control** and **Tiered Injection (`fast` vs `strong`)**.
- **Lean 4.36.0 numerical kernel**: Numerical axioms (`B75/B76/B78`) verified with zero `sorry`, cutting reasoning cost by `60%–78%` while eliminating arithmetic/sycophancy drift.

---

## 3-Minute Quickstart (Works 100% Offline or BYOK)

```bash
pip install -r requirements.txt

# 1. Run real Neo4j Relate (.rl) integration tests
python -m unittest discover -s tests -v

# 2. Run the 3-scenario comparison (Naive surface RAG vs StructMem on Relate)
python demo_benchmark.py

# 3. Start the REST API (/add, /search, /graph/stats) & interactive UI
python server.py --port 8765
# Open http://127.0.0.1:8765
```

### Bring Your Own API Key (Optional)
Copy `.env.example` to `.env` and fill in any OpenAI-compatible provider (`OpenAI`, `DeepSeek`, or a local gateway):
```env
LLM_BASE_URL=https://api.openai.com/v1
LLM_API_KEY=your-key-here
FAST_MODEL=gpt-4o-mini
STRONG_MODEL=gpt-4o
```
Without an API key, StructMem still runs end-to-end against the real **Neo4j Relate `.rl`** database using deterministic routing, Cypher 25 graph traversal, 4-gate Admission Control, and the Proof-Carrying Cache.

---

## API Contract (Aligned with Agent Memory Leaderboard)
- `POST /add`: Runs 4-Gate Admission Control (valid Relate Bridge, concrete fact `>=20` chars, explicit `trigger_delta`, actionable `outcome/verdict`, same-bridge deduplication) before committing `(:PersonalMemory)-[:ANCHORED_TO]->(:Bridge)` into `.rl`.
- `POST /search`: Routes query to a `(:Bridge)` coordinate, executes Cypher 25 traversal for cross-domain `PersonalMemory`, `CONFUSABLE_WITH` decoy guards, `EVOLVES_TO` next hops, and `Axiom` proof verification, returning tiered `fast` or `strong` context policies.
- `GET /graph/stats` & `GET /memories`: Live Cypher 25 counts and persisted `.rl` memory inspection.

## License
MIT
