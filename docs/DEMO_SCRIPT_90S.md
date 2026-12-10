# StructMem on Neo4j Relate — Final Demo Script (~105s, Ceiling + Solid Floor)

> **Design Principle**: **Lock in the verifiable floor** (real signed SEC filings, transparent 3-arm ablation, 73/73 offline tests, zero hallucination) and **push the technical ceiling** (live orthogonal `.rl` graph algebra `Flow.rl ⊗ Rules.rl`, local isolation vs. shared-entity broadcast, native Relate Cypher `*2..6` cross-contract cycles with counterfactual cut, 3D sphere fiber-bundle linkage, and live Axis-Y `.rl` swap + binary `.rl` export).

---

## Pre-Recording Setup (1 minute)

```bash
python server.py --port 8765 --db :memory: --demo-packs
```

- Open `http://127.0.0.1:8765` in a clean 1920×1080 browser window (zoom **110%–120%**, hide bookmarks bar).
- Record silent screen at 1080p 30fps (we will synthesize synced English narration via `edge-tts` + burn crisp subtitles via `ffmpeg`).
- Keep mouse movements calm and deliberate; pause ~1.5s after each major state change so viewers can read the badges.

---

## Shot-by-Shot Choreography & English Voiceover (~260 words ≈ 105s)

### Shot 1 · 0:00–0:16 — Problem & Verifiable Floor (Real SEC Safe Control)
- **Actions**:
  1. Click **`Contract and memory tools`** → **`Run example`** (pause 2s on **Entity Split**, highlighted Payee vs. Refund Obligor quotes, and `B37a → B17b` path).
  2. Click **`Real US SEC clause (Retained)`** (pause 3s on **Liability Retained** — evolution warnings cleanly withdrawn!).
- **Voiceover**:
  > "Before wiring a contract advance, flat RAG retrieves keyword matches—and misses who actually owes the refund. StructMem runs an embedded Neo4j Relate graph locally in a single `.rl` file. On a split-liability contract, it isolates exact quotes and directed checks. Switch to a real signed SEC supply agreement where the supplier retains liability, and every false alarm disappears."

### Shot 2 · 0:16–0:32 — Real SEC Multi-Stream → Live `flow.rl`
- **Actions**:
  1. Click **`Real US SEC Multi-Stream (Azul/ATR)`**.
  2. Scroll briefly to **`Payment streams & structural findings`** (highlight `blank_security_template` + `reversed_security_beneficiary → B46`, separate `conditional_deposit_return → B37a`).
  3. Click **`Send to State .rl Workbench ⊗`** (auto-loads `S1 → B46`, `S2 → B37a` into live `flow.rl`).
- **Voiceover**:
  > "Real contracts rarely have one payment flow. On this signed SEC aircraft agreement, StructMem separates a blank vendor-beneficiary letter of credit from a conditional deposit—routing each stream to its own mechanism node—and sends the extracted flow directly into our live State-Transition Workbench."

### Shot 3 · 0:32–0:56 — Ceiling #1: Orthogonal `.rl` Algebra (`Flow.rl ⊗ Rules.rl`) — Local Isolation vs. Shared-Entity Broadcast
- **Actions**:
  1. Click preset **`C1/C2/C3 Multi-Stream`** (pause 2s on matrix: `C1 = REFUTED`, `C2 = OPEN`, `C3 = OPEN`).
  2. Click **`Quick: Broadcast D1 (C1 & C3)`** (pause 3s: `C3 → CONFIRMED (⇐ broadcast: D1)`, `C1 → CONFLICT`, while `C2` routed to `D2` stays **`OPEN`**!).
  3. Click **`Quick: Ambiguous 'C1 or C2'`** (pause 2s: `C2 → SCOPE_AMBIGUOUS`, pruning blocked).
- **Voiceover**:
  > "Instead of flattening instances onto rules, StructMem composes two orthogonal `.rl` graphs: a live instance flow graph times a swappable rule pack. Refuting payment C1 prunes only C1—never C2 or C3. Broadcast evidence on shared branch D1, and Relate propagates along active edges to C1 and C3 while leaving C2 untouched. Submit an ambiguous quote like 'C1 or C2', and pruning is blocked until clarified."

### Shot 4 · 0:56–1:13 — Ceiling #2: Cross-Contract Cycle (`*2..6`) + Live Counterfactual Cut
- **Actions**:
  1. Click preset **`3-Doc Cash-Sweep Loop`** (pause 2s on red SVG loop + `Cycles (*2..6): 1` + `CYCLE_ALERT`).
  2. Click **`Enabled (Click to Cut)`** on edge `e3 (SWEEPS_CASH_TO)` (pause 3s: red loop vanishes, `Cycles (*2..6): 0`).
  3. Click **`Disabled (Restore)`** to restore the loop.
- **Voiceover**:
  > "Across multiple contracts, native Relate Cypher variable-length traversal catches loops invisible in any single document—here, a three-contract supply, subcontract, and treasury cash-sweep cycle. Cut the cash-sweep edge as a counterfactual, and the cycle alert drops to zero instantly."

### Shot 5 · 1:13–1:33 — Ceiling #3: 3D Sphere Fiber Bundle + Axis-Y `.rl` Pack Swap + Portable `.rl` Export
- **Actions**:
  1. Click **`Project onto 3D Sphere ↗`** → drag the 3D sphere gently (base rules sphere `r = 1.0` + orbital fiber satellites `r = 1.18`), click a satellite to reveal `Orthogonal fiber` in the inspector.
  2. In the top bar **`Mechanism pack`**, switch from `project-decisions` to **`analogy-smokescreen`** (watch the exact same `flow.rl` re-project onto a completely different domain sphere!).
  3. Click **`Edit in State .rl Workbench ⊗`** → click **`Export Orthogonal Product .rl`** (triggers binary `.rl` download).
- **Voiceover**:
  > "Project onto the 3D sphere, and instance streams orbit above their anchored rule nodes as a live fiber bundle. Swap the rule pack on the Y-axis, and the exact same flow graph re-projects onto a new domain without touching a line of code. Export the flow, rules, or composite product as portable Neo4j Relate `.rl` files—and re-import them live."

### Shot 6 · 1:33–1:45 — Verifiable Proof & Headless MCP Closing
- **Actions**:
  - Switch briefly to terminal / README summary card showing:
    - `77 / 77` unit tests OK (100% offline, zero API keys; optional BYOK LLM & Lean 4 numeric verifier)
    - **Self-Describing `:GraphManifest` & L0–L3 Graceful Degradation** (exact `L3`, semantic proposal `L2`, alien external `.rl` pure-topology `L1`)
    - **12-task 3-Arm Structural Benchmark (`eval_orthogonal_benchmark.py`)**: `flat_contract_rules` (`2/12`) vs. `flat_independent_rows` (`4/12`) vs. Neo4j Relate (`12/12`)
    - **Real SEC 3-arm ablation**: `pure_flat` (`0/4` checks, `1/7` actions) → Relate `graph` (**`3/4` checks, `7/7` actions**, `100%` safe controls clean)
    - Headless Python SDK, CLI, and zero-dependency stdio **MCP Server (`structmem_mcp.py`)**
- **Voiceover**:
  > "Everything runs 100% offline with 77 passing tests, an orthogonal benchmark where Relate scores 12 out of 12 versus 4 out of 12 for flat tables, real SEC contract ablations, and a headless Python SDK and MCP server—all powered by Neo4j Relate `.rl`."
