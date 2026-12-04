"""Buyer-side prepayment review. Keep observations, decisions, and past cases separate."""
from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

from .llm_client import OpenAICompatClient, extract_json_object
from .store import RelateMemoryStore


FIELDS = {
    "payment": ("收款主体", "收款方", "收款账户户名", "付款对象", "到账主体", "收款账户", "实际收款人", "payment recipient"),
    "delivery": ("交付主体", "交付方", "履约主体", "履约方", "供货方", "履行义务方", "delivery party"),
    "refund": ("退款主体", "退款方", "退款义务方", "预付款返还方", "返款主体", "退款责任主体", "refund obligor"),
    "backstop": ("兜底安排", "担保安排", "预付款担保", "预付款保函", "保障条款", "退款保障", "refund backstop"),
}
ASK = {
    "payment": "实际收款账户户名是什么？它是为自己收款，还是受谁委托代收？",
    "delivery": "哪一主体承担交付义务？请核对签约主体、履约条款与验收附件。",
    "refund": "交付失败或合同解除后，哪一主体必须返还该笔预付款？",
    "backstop": "这笔预付款有无可核对的返还担保或托管？请查金额、触发条件和期限。",
}
_ENTITY = r"(?P<party>[\w·（）() -]{0,36}?(?:公司|集团|银行|银行支行|机构|平台|工厂|供应商|甲方|乙方|丙方))"
_EN_PARTY = r"(?P<party>(?:the\s+)?(?:buyer|seller|supplier|contractor|purchaser|payment agent))\b"
_PROSE = {
    "payment": (
        rf"(?:预付款|首款|首期款|订金)(?:全部|直接|统一)?(?:汇入|打入|支付给|付给|转入){_ENTITY}",
        rf"{_ENTITY}(?:直接|受托|仅负责|统一|仅)?(?:收取|接收|代收)(?:全部|首期|本笔|该笔)?(?:预付款|首款|订金)",
        rf"(?:pay|remit|transfer)\b[^.;\n]{{0,75}}\b(?:advance|prepayment|deposit)\b[^.;\n]{{0,35}}\bto\s+{_EN_PARTY}",
        rf"{_EN_PARTY}\s+(?:shall\s+|will\s+)?(?:collects?|receives?)\s+the\s+(?:advance|prepayment|deposit)",
    ),
    "delivery": (
        rf"(?:供货|交付|履约)由{_ENTITY}(?:负责|完成|承担)",
        rf"{_ENTITY}(?:独立|负责|承担|依约)(?:供货|交付|履约|发货|完成交付)",
        rf"{_EN_PARTY}\s+(?:(?:shall|must|will)\s+)?(?:deliver|supply|delivers|supplies)\b",
    ),
    "refund": (
        rf"(?:预付款|首款)(?:仅|只)?由{_ENTITY}(?:全额)?(?:退还|返还)",
        rf"{_ENTITY}(?:须|应|负责|承担|必须)(?:全额|无条件)?(?:退还|返还)(?:本笔|该笔|未交付部分的)?(?:预付款|首款|订金)",
        rf"{_EN_PARTY}\s+(?:(?:shall|must|will)\s+)?(?:refund|return|repay|refunds)\b[^.;\n]{{0,55}}\b(?:advance|prepayment|deposit)\b",
    ),
}
_PENDING = re.compile(r"待定|另行协商|另行约定|待补|尚未明确|未约定|不明|未明确|未提交|未签发|正在办理|subject to agreement|tbd|unspecified", re.I)
_NONE = re.compile(r"无(?:任何)?(?:担保|保函|托管|兜底)|不提供(?:任何)?(?:担保|保函|托管)|未设置(?:担保|保函|托管)|\bno (?:advance payment |refund )?(?:guarantee|escrow)\b|^(?:无|none|not provided)$", re.I)
_AGENCY = re.compile(r"代收|受托收取|collection agent|collects on behalf", re.I)
_COVER = re.compile(r"预付款.{0,12}(?:保函|返还担保|返还保证|托管)|(?:保函|担保|托管).{0,22}(?:预付款|首款)|advance payment guarantee|refund guarantee|escrow", re.I)
_CONDITIONAL = re.compile(r"须另行|拟提供|拟签发|如能提供|以另行签署|尚待|可考虑|签约后(?:再|另行)?提供|计划(?:提供|出具)|(?:shall|will) (?:provide|issue|obtain)|not yet issued", re.I)
_ALIAS_LINE = re.compile(
    r"(?:^|[；;\n])\s*([甲乙丙]方|Buyer|Seller|Supplier|Purchaser|Contractor|Payment Agent)"
    r"\s*(?:（[^）\n]+）|\([^\n)]+\))?\s*[:：]\s*([^\n；;。]+)", re.I,
)
_NAMED_ALIAS = re.compile(r"([\w· -]+?(?:公司|集团|机构|银行))\s*[（(]\s*(?:以下)?(?:简称|下称)\s*[“\"]?([^）)”\"\n]+)[”\"]?\s*[）)]")
_NEGATED = {
    "payment": re.compile(r"不(?:承担收款|直接收款|收取|代收)|未(?:收款|收取)"),
    "delivery": re.compile(r"不(?:负责|承担)(?:供货|交付|履约)|不予交付"),
    "refund": re.compile(r"不(?:负责|承担)(?:任何)?退款|不(?:退还|返还)|不予退款"),
}


def _party(value: str) -> str:
    return re.split(r"[（(，,；;]|(?:受托|仅代收|代收|负责|承担|提供)", value.strip(" \t“”\"。：:"))[0].strip()


def _party_key(value: str) -> str:
    return re.sub(r"^the\s+", "", value.strip().casefold())


def _quote_state(field: str, quote: str, value: str) -> str:
    if field == "payment" and _AGENCY.search(quote):
        return "agent"
    if field == "backstop":
        if _NONE.search(value):
            return "none"
        if _CONDITIONAL.search(quote):
            return "unclear"
        if _COVER.search(value):
            return "covered"
        return "unclear"
    return "stated"


def _fact(field: str, value: str, quote: str) -> dict[str, str]:
    if _PENDING.search(value) or (
        field != "backstop" and (not _party(value) or _NEGATED[field].search(quote))
    ):
        return {"state": "unclear", "value": "", "quote": quote}
    return {"state": _quote_state(field, quote, value), "value": value if field == "backstop" else _party(value), "quote": quote}


def extract_facts(text: str, llm: OpenAICompatClient | None = None) -> dict[str, dict[str, Any]]:
    found: dict[str, list[dict[str, str]]] = {field: [] for field in FIELDS}
    if llm is not None:
        prompt = (
            "从采购合同的原文抽取四项：payment 实际收款主体、delivery 交付义务主体、"
            "refund 预付款退款义务主体、backstop 关于该笔预付款的兜底条款。"
            "主体字段只提取明确条款。意向、否定其他主体担责、催款人的话均不能当成肯定的主体证据。"
            "每项输出数组，每个元素有 value 和 quote。前三项 value 是原文中的主体简称，"
            "代收时 quote 要包含代收措辞。backstop 必须抽取明确声明的有担保、无担保或待定。"
            "例如原文写“兜底安排：无”，backstop 输出 [{\"value\":\"无\",\"quote\":\"兜底安排：无\"}]；"
            "原文写“本合同无担保”，value 和 quote 均为“本合同无担保”。"
            "有相互冲突的肯定条款时全部摘出。缺项用空数组。quote 必须是合同中的逐字连续片段。"
            '只输出 JSON，且必须含四个数组：{"payment":[],"delivery":[],"refund":[],"backstop":[]}。'
        )
        answer, _, _ = llm.chat([{"role": "system", "content": prompt}, {"role": "user", "content": text}], temp=0)
        items = extract_json_object(answer)
        if any(not isinstance(items.get(field), list) for field in FIELDS):
            raise ValueError("模型未返回完整的四项抽取结构。")
        for field in FIELDS:
            for row in items[field]:
                if isinstance(row, dict) and isinstance(row.get("quote"), str) and isinstance(row.get("value"), str):
                    value, quote = row["value"].strip(), row["quote"].strip()
                    if field == "backstop" and quote:
                        headings = "|".join(map(re.escape, FIELDS[field]))
                        value = re.sub(rf"^(?:{headings})\s*[:：]\s*", "", quote, flags=re.I)
                    if value and quote and quote in text and value in quote:
                        found[field].append(dict(_fact(field, value, quote), source="deepseek"))
    model_fields = {field for field, rows in found.items() if rows}
    for clause in re.split(r"[;\n；。！？]+|(?<=[.!?])\s+", text):
        quote = clause.strip()
        for field, labels in FIELDS.items():
            if field in model_fields:
                continue
            pattern = "|".join(map(re.escape, labels))
            label = re.search(rf"(?:{pattern})\s*[:：]\s*(.+)", quote, re.I)
            if label:
                found[field].append(dict(_fact(field, label[1].strip(), quote), source="pattern"))
                continue
            if field == "backstop":
                if _COVER.search(quote) or _NONE.search(quote):
                    found[field].append(dict(_fact(field, quote, quote), source="pattern"))
                continue
            for predicate in _PROSE[field]:
                match = re.search(predicate, quote, re.I)
                if match:
                    found[field].append(dict(_fact(field, match["party"], quote), source="pattern"))
                    break
    aliases = {_party_key(alias): name.strip().removesuffix(".") for alias, name in _ALIAS_LINE.findall(text)}
    aliases.update({_party_key(alias): name.strip() for name, alias in _NAMED_ALIAS.findall(text)})
    facts = {}
    for field, rows in found.items():
        if field != "backstop":
            rows = [dict(row, value=aliases.get(_party_key(row["value"]), row["value"])) for row in rows]
        if not rows:
            facts[field] = {"state": "missing", "value": "", "quote": ""}
            continue
        known = [row for row in rows if row["state"] != "unclear"]
        signals = {(row["state"], _party_key(row["value"]) if field != "backstop" else "") for row in known}
        facts[field] = known[0] if len(signals) == 1 else {
            "state": "unclear", "value": "", "quote": rows[0]["quote"],
        }
        if len(signals) > 1:
            facts[field]["conflicting_quotes"] = list(dict.fromkeys(row["quote"] for row in known))
        facts[field]["sources"] = sorted({row["source"] for row in (known or rows)})
    return facts


def _classify(facts: dict[str, Any]) -> str:
    payment, delivery, refund, backstop = (facts[k] for k in FIELDS)
    if not all(row["value"] for row in (payment, delivery, refund)):
        return "insufficient"
    if _party_key(payment["value"]) == _party_key(refund["value"]):
        return "retained"
    if payment["state"] == "agent":
        return "agency"
    if backstop["state"] == "covered":
        return "backstopped"
    return "transferred"


def _install_boundaries(store: RelateMemoryStore) -> None:
    if store._rows("MATCH (p:PrepaymentCase {id:'insufficient'}) RETURN p.id AS id"):
        return
    source = Path(__file__).resolve().parents[1] / "data" / "prepayment_boundaries.json"
    cases = json.loads(source.read_text(encoding="utf-8"))
    store.db.autocommit = False
    try:
        for case in cases:
            store.db.execute(
                """
                MATCH (m:Mechanism {id:'B37a'})
                CREATE (p:PrepaymentCase {id:$id, title:$title, excerpt:$excerpt, check:$check})
                CREATE (p)-[:REVIEWS_PREPAYMENT {relation:$relation}]->(m)
                """, {k: case[k] for k in ("id", "title", "excerpt", "check", "relation")},
            )
        for case in cases:
            for opposite in case["contrasts"]:
                store.db.execute(
                    """
                    MATCH (p:PrepaymentCase {id:$id}), (c:PrepaymentCase {id:$counter})
                    CREATE (p)-[:CONTRASTS_WITH]->(c)
                    """, {"id": case["id"], "counter": opposite},
                )
        store.db.commit()
    except Exception:
        store.db.rollback()
        raise
    finally:
        store.db.autocommit = True


def review_prepayment(store: RelateMemoryStore, text: str, llm: OpenAICompatClient | None = None) -> dict[str, Any]:
    if not text.strip():
        raise ValueError("合同输入为空。")
    if not store.get_mechanism("B37a"):
        raise ValueError("当前机制包缺少 B37a。")
    facts = extract_facts(text, llm)
    kind = _classify(facts)
    _install_boundaries(store)
    rows = store._rows(
        """
        MATCH (p:PrepaymentCase {id:$id})-[r:REVIEWS_PREPAYMENT]->(m:Mechanism)
        RETURN p.id AS id, p.title AS title, p.excerpt AS excerpt, p.check AS check,
               type(r) AS edge, r.relation AS relation, m.id AS mechanism
        """, {"id": kind},
    )
    primary = rows[0]
    counterexamples = store._rows(
        """
        MATCH (:PrepaymentCase {id:$id})-[r:CONTRASTS_WITH]->(c:PrepaymentCase)
        RETURN c.id AS id, c.title AS title, c.excerpt AS excerpt, type(r) AS edge
        ORDER BY c.id
        """, {"id": kind},
    )
    context = store.query_mechanism_context(primary["mechanism"])
    return {
        "mode": "llm" if llm else "offline",
        "facts": facts,
        "assessment": kind,
        "match": {**primary, "source": "synthetic"},
        "counterexamples": [{**row, "source": "synthetic"} for row in counterexamples],
        "past_memories": context["memories"][:2] if kind in ("transferred", "backstopped") else [],
        "confusable_paths": [
            {**row, "path": [primary["mechanism"], "CONFUSABLE_WITH", row["confusable_id"]]}
            for row in context["confusable"]
        ],
        "evolution_paths": [
            {
                "path": [primary["mechanism"], "EVOLVES_TO", edge["to_id"]],
                "trigger": edge["trigger"], "evidence_check": edge["evidence_note"], "status": "verify_trigger",
                "next_checks": [
                    {**next_edge, "path": [primary["mechanism"], "EVOLVES_TO", edge["to_id"], "EVOLVES_TO", next_edge["to_id"]]}
                    for next_edge in store.evolution_neighbors(edge["to_id"])
                    if next_edge["to_id"] not in (primary["mechanism"], edge["to_id"])
                ],
            }
            for edge in context["evolves_to"]
        ],
        "questions": [ASK[k] for k in FIELDS if facts[k]["state"] in ("missing", "unclear")] + [primary["check"]],
    }
