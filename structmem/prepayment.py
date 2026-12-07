"""Buyer-side prepayment review. Keep observations, decisions, and past cases separate.

The extractor is intentionally conservative: a fact is only reported when the
contract text states it, and every reported value carries a verbatim quote.
Public procurement contracts are longer and messier than the demo fixtures, so
three normalization steps run before extraction:

1. CJK compatibility radicals from PDF text layers (e.g. ``⾦``, ``⼈``) are
   mapped to their unified ideographs; other punctuation is kept verbatim.
2. Party headers (``甲方/乙方``, ``采购人``, ``供应商``) are resolved to full
   names so a quote that names only ``乙方`` can still report the company.
3. Role-based prose patterns (``支付到合同约定的乙方账户``) complement the
   label-based patterns (``收款账户户名：…``); a matched role token is
   resolved through the party headers.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any
import unicodedata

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
_EN_ROLES = r"buyer|seller|supplier|contractor|purchaser|customer|client|payment agent|collection agent|escrow agent|government"
_EN_PARTY = rf"(?P<party>(?:the\s+)?(?:{_EN_ROLES}))\b"
_EN_FUNDS = r"(?:advances?|prepayments?|deposits?|product price|supply price|milestone payments?|payments? made|amounts? paid)\b"
_EN_CLAUSE = r"[^;\n]"
# Chinese role-based prose patterns: the party is a contract alias (乙方/供应商),
# resolved through the party header block to the full company name.
_PROSE = {
    "payment": (
        rf"(?:预付款|首款|首期款|订金)(?:全部|直接|统一)?(?:汇入|打入|支付给|付给|转入){_ENTITY}",
        rf"{_ENTITY}(?:直接|受托|仅负责|统一|仅)?(?:收取|接收|代收)(?:全部|首期|本笔|该笔)?(?:预付款|首款|订金)",
        rf"\b{_EN_FUNDS}{_EN_CLAUSE}{{0,100}}?\b(?:paid|payable|remitted)\s+to\s+{_EN_PARTY}",
        rf"\b(?:pay|remit|transfer)\b{_EN_CLAUSE}{{0,75}}?\b{_EN_FUNDS}{_EN_CLAUSE}{{0,40}}?\bto\s+{_EN_PARTY}",
        rf"\b(?:paid|payable)\s+to\s+{_EN_PARTY}",
        rf"\b(?:previous|further|milestone|advance)\s+payments?\s+to\s+{_EN_PARTY}",
        rf"{_EN_PARTY}\s+(?:shall\s+|will\s+)?(?:collects?|receives?)\s+(?:the\s+)?{_EN_FUNDS}",
        rf"\b(?:shall|must|will)\s+pay\s+{_EN_PARTY}\s+(?:the\s+)?{_EN_FUNDS}",
        rf"\b(?:has\s+already\s+)?paid\s+{_EN_PARTY}\s+for\s+(?:an?\s+)?(?:replacement\s+)?shipment\b",
        # real public contracts: "支付到合同约定的乙方账户" / "向乙方支付合同价款"
        r"(?:支付|付|汇|转入|打入)(?:到|至|给)?(?:合同约定的|合同规定的|指定的)?(?P<party>乙方|供应商)(?:的)?(?:账户|账户户名)",
        r"向(?P<party>乙方|供应商)支付(?:合同)?(?:价款|货款|预付款|款项)",
        r"预付(?:合同)?(?:金额|款)的\d+%(?:至|到)?(?P<party>乙方)[^。；;\n]{0,40}账户",
    ),
    "delivery": (
        rf"(?:供货|交付|履约)由{_ENTITY}(?:负责|完成|承担)",
        rf"{_ENTITY}(?:独立|负责|承担|依约)(?:供货|交付|履约|发货|完成交付)",
        rf"{_EN_PARTY}\s+(?:(?:shall|must|will)\s+)?(?:deliver|supply|manufacture|delivers|supplies|manufactures)\b",
        # real public contracts: "乙方应按照合同要求履约" / "收到乙方交付的货物"
        r"(?P<party>乙方)(?:应|应当|须|需|负责|承担)?(?:按照|按)?(?:合同|合同约定|约定)?(?:要求|的规定|约定)?(?:履约|履行|提供货物|供货|交付|交货)",
        r"收到(?P<party>乙方)(?:交付|提供|供货)",
    ),
    "refund": (
        rf"(?:预付款|首款)(?:仅|只)?由{_ENTITY}(?:全额)?(?:退还|返还)",
        rf"{_ENTITY}(?:须|应|负责|承担|必须)(?:全额|无条件)?(?:退还|返还)(?:本笔|该笔|未交付部分的)?(?:预付款|首款|订金)",
        rf"{_EN_PARTY}\s+(?:(?:shall|must|will)\s+)?(?:refund|return|repay|refunds)\b{_EN_CLAUSE}{{0,130}}?\b{_EN_FUNDS}",
        rf"\b(?:right|rights|entitlement)\s+to\s+a\s+refund\b{_EN_CLAUSE}{{0,220}}?{_EN_PARTY}['’]s\s+sole\s+obligation\b",
        # real public contracts; exclude refund of the guarantee letter itself
        r"(?P<party>乙方)(?:应|应当|须|需|负责|承担)?(?:全额|无条件)?(?:退还|返还)(?:已支付|已付|该笔|本笔|未交付部分的)?(?:预付款|合同款项|合同价款|货款)(?!保函|保证金|担保)",
    ),
}
_PENDING = re.compile(r"待定|另行协商|另行约定|待补|尚未明确|未约定|不明|未明确|未提交|未签发|正在办理|subject to agreement|tbd|unspecified", re.I)
_NONE = re.compile(
    r"无(?:任何)?(?:担保|保函|托管|兜底)|不提供(?:任何)?(?:担保|保函|托管)|未设置(?:担保|保函|托管)"
    r"|\bno (?:advance payment )?(?:refund )?(?:guarantee|escrow)\b|^(?:无|none|not provided)$",
    re.I,
)
_AGENCY = re.compile(r"代收|受托收取|\b(?:collection agent|on behalf of|for the benefit of)\b", re.I)
# Only a guarantee explicitly pointing at the prepayment is a backstop. A generic
# 履约保证金/履约担保 clause must not be read as coverage for the prepayment:
# that is exactly the confusion the real Gansu public contract exposes.
_COVER = re.compile(
    r"预付款[^。；;\n]{0,16}(?:保函|保证金|返还担保|返还保证|托管)"
    r"|(?:保函|担保函)[^。；;\n]{0,20}(?:预付款|首款)"
    r"|(?:返还|退还|收回)(?:该笔|本笔)?(?:已付)?预付款[^。；;\n]{0,12}(?:保函|担保)",
    re.I,
)
_EN_SECURITY = re.compile(r"\b(?:advance payment (?:guarantee|security)|refund guarantee)\b", re.I)
_EN_ESCROW = re.compile(
    r"\b(?:(?:held|deposited|placed|retained)\s+in\s+(?:(?:an?|the)\s+)?escrow|escrow agent\s+(?:shall|must)\s+hold)\b",
    re.I,
)
_EN_ADVANCE = re.compile(r"\b(?:advances?|prepayments?|deposits?|amounts? paid|refunds?|repayment)\b", re.I)
_EN_RECIPIENT = re.compile(r"\b(?:in favor of|beneficiary is|payable to|for the benefit of)\s+(?:the\s+)?(?P<party>[^,;\n]+)", re.I)
_EN_BUYER_ROLES = ("buyer", "purchaser", "government", "payer", "payor", "customer", "client")
_EN_BUYER = re.compile(rf"^(?:{'|'.join(_EN_BUYER_ROLES)})\b", re.I)
_EN_LIEN = re.compile(r"\b(?:secured[^;\n]{0,100}?by\s+(?:a\s+)?lien|paramount lien|lien[^.;\n]{0,90}?secure\s+the\s+repayment)\b", re.I)
_EN_ACCOUNT = re.compile(r"\bspecial account\b", re.I)
_EN_ACCOUNT_CONTROL = re.compile(r"\b(?:countersign\w*|(?:shall|must)\s+not\s+be\s+(?:co)?mingled|none of the funds[^.;\n]{0,110}mingled)\b", re.I)
_EN_NOT_PAYEE = re.compile(
    r"^if\b.*\bexcess\b.*\bpaid to\b|\bletter of credit\b"
    r"|\b(?:guarantee|security)(?:\s+has\s+been\s+issued\s+and)?\s+is\s+payable\b",
    re.I,
)
_CONDITIONAL = re.compile(
    r"须另行|拟提供|拟签发|如能提供|以另行签署|尚待|可考虑|签约后(?:再|另行)?提供|计划(?:提供|出具)"
    r"|\b(?:(?:shall|will|may)\s+|(?:plans?|intends?)\s+to\s+)(?:provide|issue|obtain)\b"
    r"|\b(?:shall|will|may)\s+be\s+(?:provided|issued|obtained)\b"
    r"|\bsubject\s+to\s+(?:prior\s+)?(?:the\s+)?(?:bank|board)(?:['’]s)?\s+approval\b"
    r"|\bnot\s+(?:yet\s+)?(?:been\s+)?issued\b",
    re.I,
)
_ALIAS_ROLE = r"[甲乙丙]方|Buyer|Seller|Supplier|Purchaser|Contractor|Payment Agent"
_ALIAS_LABEL_END = r"[^\S\r\n]*(?:（[^）\n]+）|\([^\n)]+\))?[^\S\r\n]*[:：][^\S\r\n]*"
_ALIAS_LINE = re.compile(
    rf"(?:^|(?<=[.；;。\n]))[^\S\r\n]*({_ALIAS_ROLE}){_ALIAS_LABEL_END}([^\n；;。]+?)"
    rf"(?=\.[^\S\r\n]*(?:{_ALIAS_ROLE}){_ALIAS_LABEL_END}|[\n；;。]|$)",
    re.I,
)
_NAMED_ALIAS = re.compile(r"([\w· -]+?(?:公司|集团|机构|银行))\s*[（(]\s*(?:以下)?(?:简称|下称)\s*[“\"]?([^）)”\"\n]+)[”\"]?\s*[）)]")
_EN_DEFINITION = re.compile(
    r'(?:\b(?i:by and between|between|and)\s+)(?P<name>[A-Z][\w&.\'’ -]{1,85}?(?:,\s*(?:Inc\.|Ltd\.)|\b(?:GmbH|LLC|LLP|LP|PLC|Inc\.?|Ltd\.?|Limited|Company|Corporation))?)'
    r'(?:,\s+(?i:an?)\s+[^()]{1,260})?\s*\([^()"“]{0,105}["“](?P<alias>[^"”\n]{1,45})["”]\s*\)'
)
_EN_PROMPT = (
    "Extract four sets of facts from this procurement or supply text. Payment is the actual payee for an advance payment, "
    "prepayment, deposit, Product Price, Supply Price, or milestone payment. Delivery is the party expressly obligated to "
    "deliver, supply, or manufacture the subject goods. Refund is the party expressly obligated to refund, repay, or return "
    "an advance, or the Product Price paid when goods are rejected. Preserve any stated conditions and alternatives in the quote. "
    "For a collection agent, name the actual payee and include the agency wording. Ignore unrelated payments, obligations to "
    "return physical goods, and payments by a refund obligor back to the buyer. Backstop is security that protects the buyer or "
    "payer's recovery of paid funds, such as an advance payment guarantee, escrow, a controlled special account, or a lien. "
    "A buyer-issued letter of credit payable to a seller or carrier and a generic performance guarantee do not qualify. "
    "Include a clear denial or pending status only for relevant security. Use the actual name or defined alias for the first three "
    "values. Copy each quote as one verbatim contiguous excerpt in its original language, including punctuation and spacing. "
    "Never translate, paraphrase, or infer an unstated party or obligation. Return only JSON and include all four arrays. "
    'Example: {"payment":[{"value":"Supplier","quote":"The advance is payable to Supplier."}],"delivery":[],"refund":[],"backstop":[]}.'
)
_NEGATED = {
    "payment": re.compile(r"不(?:承担收款|直接收款|收取|代收)|未(?:收款|收取)"),
    "delivery": re.compile(r"不(?:负责|承担)(?:供货|交付|履约)|不予交付"),
    "refund": re.compile(r"不(?:负责|承担)(?:任何)?退款|不(?:退还|返还)|不予退款"),
}
# CJK compatibility-radical ranges seen in Chinese PDF text layers.
_RADICAL_RANGES = ((0x2E80, 0x2EFF), (0x2F00, 0x2FDF), (0xFE30, 0xFE4F))
# A few radicals have no NFKC decomposition; map the ones observed in public PDFs.
_RADICAL_FALLBACK = {
    "⻚": "页", "⻅": "见", "⻔": "门", "⺠": "民", "⻛": "风", "⻓": "长", "⻋": "车", "⻜": "飞",
}
_ROLE_COLON = re.compile(
    r"(?P<role>甲\s*方|乙\s*方|采购人|采购单位|中标[（(]成交[)）]?\s*供应商|供应商)"
    r"\s*(?:[（(][^）)]{0,8}[)）])?\s*[:：]"
)
_NAME_TAIL = re.compile(r"(?:有限责任公司|股份有限公司|有限公司|公司|集团|银行|医院|大学|学院|中心|研究院|事务所|平台|工厂|供销社|合作社)")
_NAME_STOP = re.compile(r"[_；;，,。\n]|签\s*订|地\s*址|联\s*系|电\s*话|邮\s*编")
_ACCOUNT_COMPANY = re.compile(r"[（(]\s*([^（()）:：]{2,40}?(?:有限责任公司|股份有限公司|有限公司|公司|集团|医院|大学|中心|平台))\s*[:：>]")


def normalize_text(text: str) -> str:
    """Map CJK compatibility radicals to unified ideographs, keep the rest verbatim."""
    if not text:
        return text
    out: list[str] = []
    for ch in text:
        cp = ord(ch)
        if any(lo <= cp <= hi for lo, hi in _RADICAL_RANGES):
            mapped = unicodedata.normalize("NFKC", ch)
            out.append(mapped if mapped != ch else _RADICAL_FALLBACK.get(ch, ch))
        else:
            out.append(ch)
    return "".join(out)


def _party(value: str) -> str:
    return re.split(r"[（(，,；;]|(?:受托|仅代收|代收|负责|承担|提供)", value.strip(" \t“”\"。：:"))[0].strip()


def _party_key(value: str) -> str:
    return re.sub(r"^the\s+", "", value.strip().casefold())


def _clean_party_name(raw: str) -> str:
    name = raw.strip(" \t\r\n_")
    name = _NAME_STOP.split(name)[0].strip(" \t\r\n_")
    return name


def _resolve_parties(text: str) -> dict[str, str]:
    """Map role tokens (甲方/乙方/采购人/供应商/…) to full party names."""
    parties: dict[str, str] = {}
    for match in _ROLE_COLON.finditer(text):
        role = re.sub(r"\s+", "", match.group("role"))
        segment = text[match.end(): match.end() + 120]
        name_match = re.match(r"\s*([^\n（(]{1,60})", segment)
        if not name_match:
            continue
        name = _clean_party_name(name_match.group(1))
        if not (2 <= len(name) <= 40) or not _NAME_TAIL.search(name):
            continue
        if "乙" in role or "供应商" in role:
            key = "乙方"
        elif "甲" in role or "采购" in role:
            key = "甲方"
        else:
            continue
        parties.setdefault(key, name)
    aliases: dict[str, str] = {}
    if "甲方" in parties:
        for token in ("甲方", "采购人", "采购单位"):
            aliases[token] = parties["甲方"]
    if "乙方" in parties:
        for token in ("乙方", "供应商", "中标供应商", "中标（成交）供应商", "中标(成交)供应商"):
            aliases[token] = parties["乙方"]
    return aliases


def _alias_ok(value: str, quote: str, aliases: dict[str, str]) -> bool:
    for token, name in aliases.items():
        if value == name and re.search(rf"(?<![A-Za-z]){re.escape(token)}(?![A-Za-z])", quote, re.I):
            return True
    return False


def _payment_target(value: str, quote: str) -> str:
    """Prefer the company named inside a bank-account clause over the bank branch."""
    inner = _ACCOUNT_COMPANY.search(value)
    if inner:
        return inner.group(1).strip()
    if re.search(r"银行|支行|分行", value):
        for candidate in re.finditer(r"[\u4e00-\u9fff]{2,30}?(?:有限责任公司|股份有限公司|有限公司|公司|集团|医院|大学|中心|平台)", quote):
            name = candidate.group(0)
            if not re.search(r"银行|支行|分行", name):
                return name
    return _party(value)


def _covered(quote: str, aliases: dict[str, str]) -> bool:
    if _COVER.search(quote):
        return True
    if re.search(r"\bletter\s+of\s+credit\b", quote, re.I):
        return False
    recipient = _EN_RECIPIENT.search(quote)
    if recipient:
        buyer_names = [aliases[role] for role in _EN_BUYER_ROLES if role in aliases]
        buyer_named = any(re.match(rf"{re.escape(name)}(?!\w)", recipient["party"], re.I) for name in buyer_names)
        if not _EN_BUYER.match(recipient["party"]) and not buyer_named:
            return False
    return bool(
        _EN_SECURITY.search(quote)
        or (_EN_ADVANCE.search(quote) and (_EN_ESCROW.search(quote) or _EN_LIEN.search(quote)))
        or (_EN_ACCOUNT.search(quote) and _EN_ACCOUNT_CONTROL.search(quote))
    )


def _quote_state(field: str, quote: str, value: str, aliases: dict[str, str]) -> str:
    if field == "payment" and _AGENCY.search(quote):
        return "agent"
    if field == "backstop":
        if _NONE.search(value) or _NONE.search(quote):
            return "none"
        if _CONDITIONAL.search(quote):
            return "unclear"
        if _covered(quote, aliases):
            return "covered"
        return "unclear"
    return "stated"


def _score(field: str, row: dict[str, str]) -> int:
    """Prefer the most specific quote when several rows agree on the same value."""
    quote = row["quote"]
    if field == "payment":
        return 2 if "账户" in quote else 1
    if field == "delivery":
        return 2 if any(key in quote for key in ("交付", "供货", "交货", "提供货物")) else 1
    return 1


def _fact(field: str, value: str, quote: str, aliases: dict[str, str]) -> dict[str, str]:
    if _PENDING.search(value) or (
        field != "backstop" and (not _party(value) or _NEGATED[field].search(quote))
    ):
        return {"state": "unclear", "value": "", "quote": quote}
    return {"state": _quote_state(field, quote, value, aliases), "value": value, "quote": quote}


def extract_facts(text: str, llm: OpenAICompatClient | None = None) -> dict[str, dict[str, Any]]:
    text = normalize_text(text)
    found: dict[str, list[dict[str, str]]] = {field: [] for field in FIELDS}
    aliases = {_party_key(alias): name.strip().removesuffix(".") for alias, name in _ALIAS_LINE.findall(text)} | {
        _party_key(alias): name.strip() for name, alias in _NAMED_ALIAS.findall(text)
    } | {_party_key(token): name for token, name in _resolve_parties(text).items()}
    english_names = {m["alias"]: m["name"] for m in _EN_DEFINITION.finditer(text)}
    aliases.update({_party_key(alias): name for alias, name in english_names.items()})
    aliases.update({_party_key(name): name for name in english_names.values()})
    if llm is not None:
        prompt = _EN_PROMPT if not re.search(r"[\u3400-\u9fff]", text) else (
            "从采购合同的原文抽取四项：payment 实际收款主体、delivery 交付义务主体、"
            "refund 预付款退款义务主体、backstop 关于该笔预付款的兜底条款。"
            "主体字段只提取明确条款。意向、否定其他主体担责、催款人的话均不能当成肯定的主体证据。"
            "每项输出数组，每个元素有 value 和 quote。前三项 value 是原文中的主体（可以是全称，"
            "也可以是“乙方/供应商”这类合同代称），代收时 quote 要包含代收措辞。"
            "backstop 必须抽取明确声明的有担保、无担保或待定；只有明确指向预付款的保函、保证金或"
            "担保才算有兜底，履约保证金本身不是预付款兜底。"
            "例如原文写“兜底安排：无”，backstop 输出 [{\"value\":\"无\",\"quote\":\"兜底安排：无\"}]；"
            "原文写“本合同无担保”，value 和 quote 均为“本合同无担保”。"
            "有相互冲突的肯定条款时全部摘出。缺项用空数组。quote 必须是合同中的逐字连续片段。"
            "真实政府采购合同的首部通常写“甲方（全称）/乙方（全称）”或“采购人/供应商”并给出全称；"
            "付款条款常写“支付到合同约定的乙方账户”“向乙方支付…”“收款人：…”。"
            "合同中的乙方（供应商）一般就是收款到账方和交付义务方；只要付款条款明确指向乙方账户，"
            "就可以把乙方列为 payment 并引用该付款条款原文。不要因为全称只出现在首部而漏抽。"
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
                    if field != "backstop":
                        value = value if _party_key(value) in aliases else _party(value)
                    if field == "backstop" and quote:
                        headings = "|".join(map(re.escape, FIELDS[field]))
                        value = re.sub(rf"^(?:{headings})\s*[:：]\s*", "", quote, flags=re.I)
                    if value and quote and quote in text and (value in quote or _alias_ok(value, quote, aliases)):
                        found[field].append(dict(_fact(field, value, quote, aliases), source="deepseek"))
    # A model row wins for its field only when it carries a decisive state. An
    # "unclear" model row (e.g. a guarantee letter that never names the advance)
    # must not suppress an explicit clause found in the contract text.
    model_fields = {field for field, rows in found.items() if rows and any(row["state"] != "unclear" for row in rows)}
    english_terms = sorted({*english_names, *english_names.values()}, key=lambda name: (-len(name), name))
    names = "|".join(re.escape(name) for name in english_terms)
    any_english_party = rf"(?<!\w)(?P<party>(?:the\s+)?(?:{names}|{_EN_ROLES}))(?!\w)" if names else _EN_PARTY
    for clause in re.split(r"[;\n；。！？]+|(?<=[.!?])\s+", text):
        quote = clause.strip()
        for field, labels in FIELDS.items():
            if field in model_fields:
                continue
            pattern = "|".join(map(re.escape, labels))
            label = re.search(rf"(?:{pattern})\s*[:：]\s*(.+)", quote, re.I)
            if label:
                raw = label[1].strip()
                if field == "payment":
                    raw = _payment_target(raw, quote)
                elif field != "backstop" and _party_key(raw) not in aliases:
                    raw = _party(raw)
                found[field].append(dict(_fact(field, raw, quote, aliases), source="pattern"))
                continue
            if field == "backstop":
                explicit_none = _NONE.search(quote)
                if _covered(quote, aliases) or (explicit_none and re.search(r"担保|保函|兜底|托管|\bescrow\b", quote, re.I)):
                    matched = _COVER.search(quote)
                    value = matched.group(0) if matched else quote
                    found[field].append(dict(_fact(field, value, quote, aliases), source="pattern"))
                continue
            if field == "payment" and _EN_NOT_PAYEE.search(quote):
                continue
            for predicate in _PROSE[field]:
                match = re.search(predicate.replace(_EN_PARTY, any_english_party), quote, re.I)
                if match:
                    raw = match["party"]
                    value = raw if _party_key(raw) in aliases else _party(raw)
                    found[field].append(dict(_fact(field, value, quote, aliases), source="pattern"))
                    break
    facts = {}
    for field, rows in found.items():
        if field != "backstop":
            rows = [dict(row, value=aliases.get(_party_key(row["value"]), row["value"])) for row in rows]
        if not rows:
            facts[field] = {"state": "missing", "value": "", "quote": ""}
            continue
        known = [row for row in rows if row["state"] != "unclear"]
        signals = {(row["state"], _party_key(row["value"]) if field != "backstop" else "") for row in known}
        facts[field] = max(known, key=lambda row: _score(field, row)) if len(signals) == 1 else {
            "state": "unclear", "value": "", "quote": rows[0]["quote"],
        }
        if len(signals) > 1:
            facts[field]["conflicting_quotes"] = list(dict.fromkeys(row["quote"] for row in known))
        facts[field]["sources"] = sorted({row["source"] for row in (known or rows)})
    return facts


def _classify(facts: dict[str, Any]) -> str:
    payment, delivery, refund, backstop = (facts[k] for k in FIELDS)
    if not payment["value"] or not delivery["value"]:
        return "insufficient"
    if refund["value"] and _party_key(payment["value"]) == _party_key(refund["value"]):
        return "retained"
    if payment["state"] == "agent":
        return "agency"
    if backstop["state"] == "covered":
        # An explicit prepayment guarantee answers "can the buyer recover it?"
        # even when the contract never names a refund obligor.
        return "backstopped"
    if not refund["value"]:
        return "insufficient"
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
    text = normalize_text(text)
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
        ] if kind in ("transferred", "backstopped", "agency") else [],
        "questions": [ASK[k] for k in FIELDS if facts[k]["state"] in ("missing", "unclear")] + [primary["check"]],
    }
