"""Review a contract text file with the Relate prepayment evidence graph."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from structmem.api import StructMemService
from structmem.llm_client import OpenAICompatClient, load_dotenv
from structmem.prepayment import review_prepayment


def flash_client(env_file: Path) -> OpenAICompatClient:
    load_dotenv(str(env_file))
    client = OpenAICompatClient(disable_thinking=True, cache_dir=".cache/prepayment", timeout_sec=25)
    endpoint = urlsplit(client.base_url)
    if not (client.api_key and client.fast_model == "deepseek-flash" and endpoint.scheme == "https"
            and endpoint.hostname == "api.deepseek.com"):
        raise ValueError("联调需要 DeepSeek 官方 HTTPS 地址、deepseek-flash 和项目环境中的密钥。")
    return client


def main() -> None:
    parser = argparse.ArgumentParser(description="用 Relate 核查采购预付款合同。支持 .txt 或 .md。")
    parser.add_argument("contract", type=Path)
    parser.add_argument("--db", default=":memory:", help="可选的个人 Relate 文件。")
    parser.add_argument("--env-file", type=Path, help="用配置中的 DeepSeek Flash 抽取，默认离线。")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    text = args.contract.read_text(encoding="utf-8-sig")
    llm = flash_client(args.env_file) if args.env_file else None
    service = StructMemService(args.db, mechanism_pack="project-decisions", include_synthetic_demo=True)
    try:
        result = review_prepayment(service.store, text, llm)
    finally:
        service.close()
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    print(f"预付款核查 · {'DeepSeek Flash' if llm else '离线规则'}")
    for key, label in zip(("payment", "delivery", "refund", "backstop"), ("收款", "交付", "退款", "兜底")):
        fact = result["facts"][key]
        print(f"{label}  {fact['value'] or '待核实'}")
        if fact["quote"]:
            print(f"      原文｜{fact['quote']}")
    hit = result["match"]
    print(f"\n核查结论  {hit['title']}\nRelate 路径  {hit['id']} -[{hit['edge']} / {hit['relation']}]-> {hit['mechanism']}")
    print(f"同类示例（合成）  {hit['excerpt']}")
    for other in result["counterexamples"]:
        print(f"反例（合成）  {other['excerpt']}")
    for memory in result["past_memories"]:
        print(f"旧案（{memory['source']}）  {memory['raw_text']}")
    for question in result["questions"]:
        print(f"待核对  {question}")


if __name__ == "__main__":
    main()
