"""Review a contract text file with the Relate prepayment evidence graph."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from structmem.api import StructMemService
from structmem.llm_client import OpenAICompatClient, load_dotenv
from structmem.prepayment import review_prepayment


EN_CASES = {
    "retained": ("The payee also owes the refund", "The supplier receives payment and must refund the undelivered portion.", "Check the refund deadline, amount and currency."),
    "agency": ("Collection through an agent", "A platform collects on behalf of the supplier, which still owes delivery and any refund.", "Verify the collection authorization and who must refund the advance."),
    "transferred": ("Payment and refund obligations are split", "A group collects the advance while its project company alone owes a refund.", "Check direct recourse against the payee and the refund obligor's ability to pay."),
    "backstopped": ("A backstop is stated for the advance", "The supplier owes delivery and refunds, and a bank guarantee covers the advance.", "Check the original guarantee, beneficiary, amount, trigger and expiry."),
    "insufficient": ("The contract excerpt leaves evidence gaps", "The receiving account is listed while delivery or refund obligations remain unclear.", "Reconcile payment, contracting parties, the refund clause and any security attachment."),
}
EN_QUESTIONS = {
    "payment": "What is the account holder's name, and for whom does it collect?",
    "delivery": "Who is responsible for delivery?",
    "refund": "Who must return this advance after non-delivery or termination?",
    "backstop": "Is this advance covered by a refund guarantee or escrow?",
}


def deepseek_client(env_file: Path) -> OpenAICompatClient:
    load_dotenv(str(env_file))
    client = OpenAICompatClient(disable_thinking=True, cache_dir=".cache/prepayment", timeout_sec=25)
    endpoint = urlsplit(client.base_url)
    if not (client.api_key and client.fast_model in ("deepseek-flash", "deepseek-chat") and endpoint.scheme == "https"
            and endpoint.hostname == "api.deepseek.com"):
        raise ValueError("Use the official DeepSeek HTTPS endpoint, a key, and deepseek-flash or deepseek-chat.")
    return client


def main() -> None:
    parser = argparse.ArgumentParser(description="用 Relate 核查采购预付款合同。支持 .txt 或 .md。")
    parser.add_argument("contract", type=Path)
    parser.add_argument("--db", default=":memory:", help="可选的个人 Relate 文件。")
    parser.add_argument("--env-file", type=Path, help="Use DeepSeek Flash or DeepSeek Chat. Omit for offline review.")
    parser.add_argument("--lang", choices=("zh", "en"), default="zh")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    text = args.contract.read_text(encoding="utf-8-sig")
    llm = deepseek_client(args.env_file) if args.env_file else None
    service = StructMemService(args.db, mechanism_pack="project-decisions", include_synthetic_demo=True)
    try:
        result = review_prepayment(service.store, text, llm)
    finally:
        service.close()
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    english = args.lang == "en"
    mode = llm.fast_model if llm else ("Offline rules" if english else "离线规则")
    print(f"{'Prepayment review' if english else '预付款核查'} · {mode}")
    labels = ("Payee", "Delivery", "Refund", "Backstop") if english else ("收款", "交付", "退款", "兜底")
    for key, label in zip(("payment", "delivery", "refund", "backstop"), labels):
        fact = result["facts"][key]
        print(f"{label}  {fact['value'] or ('Unverified' if english else '待核实')}")
        if fact["quote"]:
            print(f"      {'Quote' if english else '原文'} | {fact['quote']}")
    hit = result["match"]
    title, example, check = EN_CASES[hit["id"]] if english else (hit["title"], hit["excerpt"], hit["check"])
    print(f"\n{'Assessment' if english else '核查结论'}  {title}")
    print(f"Relate  {hit['id']} -[{hit['edge']} / {hit['relation']}]-> {hit['mechanism']}")
    print(f"{'Synthetic case' if english else '同类示例（合成）'}  {example}")
    for other in result["counterexamples"]:
        print(f"{'Synthetic contrast' if english else '反例（合成）'}  {EN_CASES[other['id']][1] if english else other['excerpt']}")
    for path in result["confusable_paths"]:
        print(f"Relate  {' -> '.join(path['path'])}\n  {path['separator_question']}")
    for path in result["evolution_paths"]:
        print(f"Relate  {' -> '.join(path['path'])}\n  Verify trigger: {path['trigger']}\n  Evidence: {path['evidence_check']}")
        for next_path in path["next_checks"]:
            print(f"Relate  {' -> '.join(next_path['path'])}\n  Follow-on trigger: {next_path['trigger']}\n  Evidence: {next_path['evidence_note']}")
    for memory in result["past_memories"]:
        print(f"{'Past case' if english else '旧案'} ({memory['source']})  {memory['raw_text']}")
    questions = result["questions"]
    if english:
        questions = [EN_QUESTIONS[k] for k, fact in result["facts"].items() if fact["state"] in ("missing", "unclear")] + [check]
    for question in questions:
        print(f"{'Check' if english else '待核对'}  {question}")


if __name__ == "__main__":
    main()
