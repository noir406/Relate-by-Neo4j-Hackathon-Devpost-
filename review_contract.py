"""Review a contract text file with the Relate prepayment evidence graph."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from structmem.api import StructMemService
from structmem.llm_client import OpenAICompatClient, load_dotenv
from structmem.prepayment import review_prepayment


EN_CASES = {
    "retained": ("The payee also owes the refund", "The cited clauses name the same party as payee and refund obligor.", "Check the refund trigger, available remedies, deadline, amount and currency."),
    "agency": ("Collection through an agent", "A platform collects on behalf of the supplier, which still owes delivery and any refund.", "Verify the collection authorization and who must refund the advance."),
    "transferred": ("Payment and refund obligations are split", "A group collects the advance while its project company alone owes a refund.", "Check direct recourse against the payee and the refund obligor's ability to pay."),
    "backstopped": ("A backstop is stated for the advance", "The supplier owes delivery and refunds, and a bank guarantee covers the advance.", "Check the original guarantee, beneficiary, amount, trigger and expiry."),
    "insufficient": ("The contract excerpt leaves evidence gaps", "The receiving account is listed while delivery or refund obligations remain unclear.", "Reconcile payment, contracting parties, the refund clause and any security attachment."),
}
EN_QUESTIONS = {
    "payment": "What is the account holder's name, and for whom does it collect?",
    "delivery": "Who is responsible for delivery?",
    "refund": "Who must return this advance after non-delivery or termination?",
    "backstop": "Does a guarantee, escrow, lien or controlled account protect recovery of this payment?",
}


def deepseek_client(env_file: Path) -> OpenAICompatClient:
    """Load an OpenAI-compatible BYOK client from an env file (DeepSeek, OpenAI, or local Ollama)."""
    load_dotenv(str(env_file))
    client = OpenAICompatClient(disable_thinking=True, cache_dir=".cache/prepayment", timeout_sec=25)
    endpoint = urlsplit(client.base_url)
    is_local = endpoint.hostname in ("127.0.0.1", "localhost")
    if endpoint.hostname == "api.deepseek.com" and client.fast_model not in ("deepseek-flash", "deepseek-chat"):
        raise ValueError("On api.deepseek.com, set FAST_MODEL to deepseek-flash or deepseek-chat.")
    if not is_local and not (client.api_key and endpoint.scheme == "https"):
        raise ValueError("Use an HTTPS OpenAI-compatible endpoint with LLM_API_KEY, or a local 127.0.0.1 endpoint (e.g. Ollama).")
    return client


def english_review(result: dict) -> dict:
    """Supply English review copy while preserving graph IDs and original evidence."""
    title, excerpt, check = EN_CASES[result["match"]["id"]]
    if result["assessment"] == "agency" and result["facts"]["refund"]["state"] != "stated":
        excerpt = "The excerpt identifies a collection agent. The refund obligor still needs to be verified."
    return {
        **result,
        "match": {**result["match"], "title": title, "excerpt": excerpt, "check": check},
        "counterexamples": [
            {**row, "title": EN_CASES[row["id"]][0], "excerpt": EN_CASES[row["id"]][1]}
            for row in result["counterexamples"]
        ],
        "questions": [row["question"] for row in result.get("evidence_checks", result["evolution_paths"])
                      if row.get("question")] + [
                          EN_QUESTIONS[k] for k, fact in result["facts"].items()
                          if fact["state"] in ("missing", "unclear")
                      ] + [
                          f"[{' → '.join(w['path'][::2])}] {w['question']}"
                          for w in result.get("structural_warnings", [])
                      ] + [check],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Review a contract excerpt with Relate. Accepts .txt or .md.")
    parser.add_argument("contract", type=Path, help="Path to the contract excerpt.")
    parser.add_argument("--db", default=":memory:", help="Optional path to a persistent Relate file.")
    parser.add_argument("--env-file", type=Path, help="Use DeepSeek Flash or DeepSeek Chat. Omit for offline review.")
    parser.add_argument("--evidence-file", type=Path, help="JSON reviewer observations keyed by edge condition ID.")
    parser.add_argument("--lang", choices=("auto", "zh", "en"), default="auto")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    text = args.contract.read_text(encoding="utf-8-sig")
    llm = deepseek_client(args.env_file) if args.env_file else None
    evidence = None
    if args.evidence_file:
        try:
            evidence = json.loads(args.evidence_file.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as error:
            parser.error(str(error))
        if not isinstance(evidence, dict):
            parser.error("Condition evidence must be a JSON object.")
    service = StructMemService(args.db, mechanism_pack="project-decisions", include_synthetic_demo=True)
    try:
        result = review_prepayment(service.store, text, llm, condition_evidence=evidence)
    finally:
        service.close()
    english = args.lang == "en" or (args.lang == "auto" and not re.search(r"[\u3400-\u9fff]", text))
    if english:
        result = english_review(result)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    mode = llm.fast_model if llm else ("Offline rules" if english else "离线规则")
    print(f"{'Prepayment review' if english else '预付款核查'} · {mode}")
    labels = ("Payee", "Delivery", "Refund", "Backstop") if english else ("收款", "交付", "退款", "兜底")
    for key, label in zip(("payment", "delivery", "refund", "backstop"), labels):
        fact = result["facts"][key]
        print(f"{label}  {fact['value'] or ('Unverified' if english else '待核实')}")
        if fact.get("conflicting_quotes"):
            print("      Conflicting clauses" if english else "      冲突条款")
        for quote in fact.get("conflicting_quotes", [fact["quote"]] if fact["quote"] else []):
            print(f"      {'Quote' if english else '原文'} | {quote}")
    hit = result["match"]
    print(f"\n{'Assessment' if english else '核查结论'}  {hit['title']}")
    print(f"Relate  {hit['id']} -[{hit['edge']} / {hit['relation']}]-> {hit['mechanism']}")
    for memory in result["past_memories"]:
        print(f"{'Past case' if english else '旧案'} ({memory['source']})  {memory['raw_text']}")
    print(f"{'Synthetic case' if english else '同类示例（合成）'}  {hit['excerpt']}")
    for other in result["counterexamples"]:
        print(f"{'Synthetic contrast' if english else '反例（合成）'}  {other['excerpt']}")
    for path in result["confusable_paths"]:
        print(f"Relate  {' -> '.join(path['path'])}\n  {path['separator_question']}")
    confirm, prune, evidence = ("Confirm if", "Prune if", "Evidence to request") if english else ("确认条件", "剪枝条件", "所需证据")
    checks = {tuple(row["path"]): row for row in result["evidence_checks"]}
    for path in result["evolution_paths"]:
        for row in [path, *path["next_checks"]]:
            checks.setdefault(tuple(row["path"]), row)
    for row in result["pruned_evolution_paths"]:
        checks[tuple(row["path"])] = row
    for path, row in checks.items():
        print(f"Relate  {' -> '.join(path)}")
        if row.get("trigger_status"):
            print(f"  {row['trigger_status']}")
        print(f"  {evidence}: {row.get('evidence_check') or row['required_artifact']}")
        if row.get("clue_quotes"):
            for quote in row["clue_quotes"]:
                print(f"    {'Clue' if english else '线索'} | {quote}")
        for criterion in row.get("criterion_checks") or [row]:
            if "label" in criterion:
                print(f"  {criterion['label']} ({criterion['id']}) | {criterion['status']}")
            if criterion.get("confirm_if") and criterion.get("prune_if"):
                print(f"    {confirm}: {criterion['confirm_if']}\n    {prune}: {criterion['prune_if']}")
            for observation in criterion.get("observations", []):
                print(f"      {observation['status']} | {observation['quote']}")
        if not row.get("criterion_checks"):
            for quote in row.get("source_quotes", []):
                print(f"      {'Quote' if english else '原文'} | {quote}")
    stream_links = result.get("stream_graph", {}).get("mechanism_links", [])
    if len(stream_links) >= 2 or result.get("structural_warnings"):
        print(f"\n{'Relate PaymentStream subgraph' if english else 'Relate 资金流子图'}")
        for link in stream_links:
            tag = f" ({link['finding']})" if link.get("finding") else ""
            print(f"  {link['stream_id']} [{link['label']}] -[{link['relation']}]-> {link['mechanism_id']}{tag}")
    for question in result["questions"]:
        print(f"{'Check' if english else '待核对'}  {question}")


if __name__ == "__main__":
    main()
