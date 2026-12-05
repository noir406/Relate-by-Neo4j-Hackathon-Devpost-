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
    return {
        **result,
        "match": {**result["match"], "title": title, "excerpt": excerpt, "check": check},
        "counterexamples": [
            {**row, "title": EN_CASES[row["id"]][0], "excerpt": EN_CASES[row["id"]][1]}
            for row in result["counterexamples"]
        ],
        "questions": [EN_QUESTIONS[k] for k, fact in result["facts"].items()
                      if fact["state"] in ("missing", "unclear")] + [check],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="用 Relate 核查采购预付款合同。支持 .txt 或 .md。")
    parser.add_argument("contract", type=Path)
    parser.add_argument("--db", default=":memory:", help="可选的个人 Relate 文件。")
    parser.add_argument("--env-file", type=Path, help="Use DeepSeek Flash or DeepSeek Chat. Omit for offline review.")
    parser.add_argument("--lang", choices=("auto", "zh", "en"), default="auto")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    text = args.contract.read_text(encoding="utf-8-sig")
    llm = deepseek_client(args.env_file) if args.env_file else None
    service = StructMemService(args.db, mechanism_pack="project-decisions", include_synthetic_demo=True)
    try:
        result = review_prepayment(service.store, text, llm)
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
        if fact["quote"]:
            print(f"      {'Quote' if english else '原文'} | {fact['quote']}")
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
    verify, evidence, follow_on = ("Verify trigger", "Evidence", "Follow-on trigger") if english else ("待核触发条件", "证据核查", "后续触发条件")
    for path in result["evolution_paths"]:
        print(f"Relate  {' -> '.join(path['path'])}\n  {verify}: {path['trigger']}\n  {evidence}: {path['evidence_check']}")
        for next_path in path["next_checks"]:
            print(f"Relate  {' -> '.join(next_path['path'])}\n  {follow_on}: {next_path['trigger']}\n  {evidence}: {next_path['evidence_note']}")
    for question in result["questions"]:
        print(f"{'Check' if english else '待核对'}  {question}")


if __name__ == "__main__":
    main()
