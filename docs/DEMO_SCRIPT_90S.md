# 90-Second Devpost Demo Recording Script

> **Goal**: Show Neo4j judges in under 2 minutes (1) a concrete real-world pain point solved offline with Relate `.rl`, (2) why typed graph paths + counterfactual sensitivity beat flat keyword/vector RAG, and (3) true single-file `.rl` pack portability + Cypher 25 `relate.Vector` + real Lean 4 verification.

---

## Pre-Recording Setup (10 seconds, before hitting Record)
Open one clean terminal in the repository root and make sure font size is readable (14–16pt). Optionally open a browser tab ready for `http://127.0.0.1:8765`.

---

## Scene 1 — The Pain Point & Flagship Contract Review (0:00 – 0:45)

**Voiceover / Captions:**
> "Flat vector RAG matches surface keywords—so it fires false alarms on safe contracts and misses structural traps phrased differently. StructMem uses an embedded, single-file Neo4j Relate `.rl` graph to separate quoted evidence, contrasting boundaries, and 2-hop risk paths."

**Run Command 1 (English split-liability contract — zero API keys):**
```bash
python review_contract.py data/demo_prepayment_en_split.txt
```
**Point out on screen (3 seconds each):**
1. **Verbatim Quotes**: `Payee: Ridgeway Holdings Ltd` vs `Refund: Ridgeway Equipment Ltd` + `Backstop: No advance payment guarantee`.
2. **Relate Graph Paths**:
   - `transferred -[REVIEWS_PREPAYMENT / supports_split]-> B37a`
   - `B37a -> CONFUSABLE_WITH -> B46 / B17b` (separator questions preventing false analogies)
   - `B37a -> EVOLVES_TO -> B38 -> EVOLVES_TO -> B78` (2-hop escalation trigger preview)
3. **Real Public Contracts & Baseline Proof** (Run Command 2):
```bash
python eval_real_cases.py
python eval_flat_baseline.py
```
**Voiceover:**
> "On 6 verified public procurement & US FAR/SEC contracts, StructMem passes 54/54 checks—zero false positives where a flat keyword baseline fails 3 public contracts and misses 5 out of 5 binary counterfactual flips."

---

## Scene 2 — Swapping One `.rl` File = Swapping the Entire Reasoning Graph (0:45 – 1:20)

**Voiceover:**
> "Because Relate is an embedded single-file database, swapping one `.rl` file swaps the entire reasoning graph—ontology, confusion boundaries, evolution edges, anchored cases, and Cypher 25 native `relate.Vector` embeddings—with zero server setup."

**Run Command 3 (Pluggable DLC Swap + Cypher 25 `relate.Vector` + Real Lean 4):**
```bash
python demo_dlc_swap.py --lean
```
*(Omit `--lean` if recording on a machine without Lean 4 installed.)*

**Point out on screen:**
1. **Section 1**: Two isolated `.rl` files side by side (`project-decisions` 13 mechanisms vs `analogy-smokescreen@1.1.0` 22 mechanisms / 23 English meme-backed cases).
2. **Section 2 & 3**: `B72` (*Ubisoft "The Crew" server kill-switch*) disambiguated from `B22` (*AI Slop clone flood*); `B66` (*Kafka Trap / Salem Witch test*) disambiguated from `B67` (*Motte-and-Bailey*).
3. **Section 5**: Plain-English base-rate prose auto-extracted offline into `B75` + `B76` (Simpson's Reversal) + `B78` (Ergodicity Breaking) — all `status=HOLDS | lean_verified=True`.
4. **Section 6 & 7**: Single-query Cypher 25 `vector.similarity.cosine()` returning `B72 (cosine=0.7252) | CONFUSABLE_WITH=['B22'] | EVOLVES_TO=['B31b', 'B17b']`, followed by the cross-pack isolation guard blocking accidental overwrites.

---

## Scene 3 — Quick Web UI Glimpse & Close (1:20 – 1:35) *(Optional)*

```bash
python server.py --port 8765 --demo-seed
```
Open `http://127.0.0.1:8765`, click **Run example**, show the live browser panel calling `POST /review_prepayment`.

**Closing line:**
> "Zero servers, zero mandatory API keys, 37 passing tests, and 100% local privacy inside Neo4j Relate `.rl`. Thanks for watching!"
