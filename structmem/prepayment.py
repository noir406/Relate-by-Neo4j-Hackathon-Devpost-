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

import hashlib
import json
from pathlib import Path
import re
from typing import Any
import unicodedata

from .evolution import CONFIRMED, PENDING, REFUTED, REVIEWER_CONFLICT, check_edges, check_edges_by_stream
from .llm_client import OpenAICompatClient, extract_json_object
from .store import RelateMemoryStore
from .streams import extract_payment_streams


FIELDS = {
    "payment": ("收款主体", "收款方", "收款账户户名", "付款对象", "到账主体", "收款账户", "实际收款人", "payment recipient"),
    "delivery": ("交付主体", "交付方", "履约主体", "履约方", "供货方", "履行义务方", "delivery party"),
    "refund": ("退款主体", "退款方", "退款义务方", "预付款返还方", "返款主体", "退款责任主体", "refund obligor"),
    "backstop": ("兜底安排", "担保安排", "预付款担保", "预付款保函", "保障条款", "退款保障", "refund backstop"),
}
EVOLUTION_ASSESSMENTS = frozenset({"transferred", "backstopped", "agency"})
ACCOUNT_CONTROL = "nominal_counterparty_controls_nothing"
SECURITY_CHECK = {
    "id": "security:B37a:B46",
    "actions": ("verify_issued_security",),
    "evidence_check": "Request the issued instrument and check its beneficiary, covered advance, claim conditions and expiry.",
    "confirm_if": "The issued, effective instrument covers this advance and protects the buyer or payer.",
    "prune_if": "The referenced document is an unsigned form, names the vendor as beneficiary, or covers a different obligation.",
}
ARRANGEMENT_CHECKS = {
    "collection": {
        "id": "arrangement:B37a:B17b:collection",
        "target": "B17b",
        "actions": ("verify_collection_authority", "identify_refund_obligor"),
        "question": "Request the signed authorization for payment through {party} and the clause naming who must refund amounts already paid if performance fails or the agreement ends.",
    },
    "retained_receipts": {
        "id": "arrangement:B37a:B17b:retained_receipts",
        "target": "B17b",
        "actions": ("identify_owner_of_proceeds", "verify_release_of_retained_funds"),
        "question": "Check who owns the receipts handled by {party}. Request the terms that set the end of the withholding period, permitted deductions and release of retained funds.",
    },
    "escrow": {
        "id": "arrangement:B37a:B46:escrow",
        "target": "B46",
        "actions": ("verify_escrow_refund_conditions",),
        "question": "Request the escrow terms for {party}. Verify who instructs a refund, what threshold or deadline triggers it, and when the agent must return the funds.",
    },
}
# Look for named roles in payment language. A standard instruction to use
# the seller's designated account does not establish an intermediary.
_AGENT_ROLE = re.compile(
    r"\b(?:payable to|paid to|pay(?:ments?)? to)\s+[^.;\n]{0,70}?\bagent[.,:]?\s+"
    r"(?P<party>(?-i:[A-Z][\w&-]*(?:[^\S\n]+[A-Z][\w&-]*){0,4}))\b"
    r'|\b(?:payable to|paid to|pay(?:ments?)? to)\s+(?:the order of\s+)?["“]?'
    r"(?P<named>(?-i:[A-Z][\w&'’-]*(?:[^\S\n]+[A-Z][\w&'’-]*){0,5})"
    r"(?:,\s*(?:LLC|LLP|Inc\.?|Ltd\.?))?)\s*,?\s+"
    r"(?:acting\s+)?as\s+(?:the\s+)?(?:authorized\s+)?(?:collection agent|agent for)\b",
    re.I,
)
_COLLECT_ON_BEHALF = re.compile(
    r"\b(?P<party>Party [A-Z]|(?:the )?Contractor|(?:the )?Platform)\b"
    r"[^.;\n]{0,110}\bcollect(?:s|ing)?\b[^.;\n]{0,45}\b(?:fees?|payments?|receipts?)\b"
    r"[^.;\n]{0,25}\bon behalf of\b", re.I,
)
_AFFILIATE_ACCOUNT = re.compile(
    r"\b(?:account designated by|payments? (?:by [\w -]{1,50} )?to)\b"
    r"\s+(?P<party>(?-i:[A-Z][\w&'-]*(?:[^\S\n]+[A-Z][\w&'-]*){0,4})|(?:the )?(?:seller|supplier|contractor))"
    r"\s+or (?:its|an?) (?:applicable |local )?affiliate\b", re.I,
)
_CONTROL_CUE = re.compile(r"签字权|付款审批权|账户控制权|\b(?:signing (?:rights|powers|authority)|bank mandate|payout approvals?)\b", re.I)
_CUSTODY_HOLD = re.compile(
    r"\b(?P<party>(?:the )?(?:contractor|agent)) (?:may|must|shall) retain (?:monies|funds|receipts|proceeds)\b",
    re.I,
)
_CUSTODY_REMIT = re.compile(
    r"\b(?P<party>(?:the )?(?:contractor|agent)) (?:shall|must) (?:deposit|remit)\b"
    r"[^.;\n]{0,160}\b(?:funds|receipts|amounts) received from (?:any |the )?customers?\b", re.I,
)
_ESCROW_AGENT = re.compile(
    r"\b(?:with|appoints)\s+(?P<party>(?-i:[A-Z][\w&'-]*(?:[^\S\n]+[A-Z][\w&'-]*){0,5}))\s+as escrow agent\b",
    re.I,
)
_ESCROW_FUNDS = re.compile(
    r"\b(?:transmit|deposit|remit|pay)\b[^.;\n]{0,90}\b(?:funds|payments?|proceeds)\b"
    r"[^.;\n]{0,75}\b(?:to|with|into)\s+(?:the\s+)?escrow agent\b", re.I,
)
_FUNDS_HELD_IN_ESCROW = re.compile(
    r"\b(?:advance|prepayments?|deposits?|funds|receipts|proceeds)\s+"
    r"(?:(?:shall|will|must) be |(?:are|is|were|was) )?(?:deemed )?"
    r"(?:held|placed|deposited)\s+in escrow\b", re.I,
)
_CLAUSE_BREAK = re.compile(r"[;\n；。！？]+|(?<=[.!?])\s+")
_SECURITY_CUE = re.compile(r"保函|备用信用证|\b(?:letter of credit|guarantee)\b", re.I)
_DRAFT_CUE = re.compile(
    r"空白|模板|样本|未签发|待审批|\b(?:form of|template|draft|not\s+(?:yet\s+)?(?:been\s+)?issued)\b"
    r"|\b(?:subject\s+to|upon)\s+(?:prior\s+)?(?:bank\s+|board\s+)?approval\b|\b(?:USD\s+)?X{3,}\b", re.I,
)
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
_BACKSTOP_INVALID = re.compile(
    r"\b(?:guarantee|letter of credit|advance payment security)\b[^.;\n]{0,95}?"
    r"\b(?:(?:has|had|is|already)\s+expired|(?:was|has been|is)\s+(?:revoked|cancelled|canceled|void)|"
    r"(?:is\s+)?no longer (?:effective|in force)|"
    r"(?:does not cover|does not apply to|excludes)\s+(?:this|the|any)\s+(?:advance|prepayment|deposit)s?)\b"
    r"|(?:保函|担保函)[^。；;\n]{0,40}(?:已过期|已失效|已撤销|不覆盖(?:本笔|本合同的?)?预付款)",
    re.I,
)
_BACKSTOP_REFERENCE = re.compile(
    r"^(?:(?:the|this|that) (?:guarantee|letter of credit|advance payment security)\b|(?:该|上述|此)保函)",
    re.I,
)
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
_PARENS_ROLE_ALIAS = re.compile(
    r'\b(?P<name>[A-Z][\w&.\'’ -]{1,65}?)\s+as\s+[\w ]{1,30}\(\s*(?:the\s+)?["“](?P<alias>[^"”\n]{2,40})["”]\s*\)',
)
_LLM_FIELD_GROUNDING = {
    "payment": re.compile(
        r"付款|支付|收款|汇入|预付|首款|货款|定金|诚意金|保证金|账户|代收|"
        r"\b(?:pay\w*|paid|payable|remit\w*|wire\w*|invoice\w*|fee|deposit|advance|prepay\w*|proceeds|funds|account|collect\w*|transfer\w*)\b",
        re.I,
    ),
    "delivery": re.compile(
        r"交付|交货|供货|履约|提供|制造|安装|承揽|服务|"
        r"\b(?:deliver\w*|suppl\w*|manufactur\w*|ship\w*|perform\w*|provid\w*|endorse\w*|service\w*|sell|sale|produc\w*|work|goods)\b",
        re.I,
    ),
    "refund": re.compile(
        r"退还|退款|返还|退回|退费|赔付|偿还|冲销|"
        r"\b(?:refund\w*|repay\w*|reimburs\w*|return\w*|credit\w*|deduct\w*|exempt\w*|settle\w*)\b",
        re.I,
    ),
}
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
    "Never translate, paraphrase, or infer an unstated party or obligation. "
    "Also include an optional payment_streams array when the text has multiple distinct monetary flows or security instruments "
    "(e.g., a non-refundable upfront fee separate from refundable goods payments, a split between refund_executor and refund_obligor, "
    "or a blank/vendor-beneficiary security instrument). Each stream item may include label, stream_kind, payment_recipient, "
    "refund_obligor, refund_executor, refundable (refundable|non_refundable|conditional|unspecified), security_beneficiary, "
    "beneficiary_side (buyer|vendor|unknown), is_template (bool), and a verbatim quote. "
    "Return only JSON and include all four arrays. "
    'Example: {"payment":[{"value":"Supplier","quote":"The advance is payable to Supplier."}],"delivery":[],"refund":[],"backstop":[],"payment_streams":[]}.'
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
        if _NONE.search(value) or _NONE.search(quote) or _BACKSTOP_INVALID.search(quote):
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

def _role_in_quote(field: str, value: str, quote: str, aliases: dict[str, str], label: re.Pattern) -> bool:
    def same_party(raw: str) -> bool:
        party = _party(raw)
        candidate = _party_key(aliases.get(_party_key(party), party))
        expected = _party_key(aliases.get(_party_key(value), value))
        return candidate == expected or candidate in (expected + "公司", expected + "有限公司")

    if field == "payment" and _EN_NOT_PAYEE.search(quote):
        return False
    raw = label.search(quote)
    if raw and same_party(_payment_target(raw[1], quote) if field == "payment" else raw[1]):
        return True
    # Include the cited named party in the existing prose patterns, even if the
    # parties were introduced outside a recognized contract header.
    names = [value, *(token for token, name in aliases.items() if _party_key(name) == _party_key(value))]
    parties = "|".join([*map(re.escape, sorted(names, key=len, reverse=True)), _EN_ROLES])
    named = rf"(?<!\w)(?P<party>(?:the\s+)?(?:{parties}))(?!\w)"
    if any(same_party(match["party"]) for pattern in _PROSE[field]
           for match in re.finditer(pattern.replace(_EN_PARTY, named), quote, re.I)):
        return True
    # Model extraction also covers cash-account language that is rare in
    # procurement forms but explicitly records a payment to the cited party.
    return field == "payment" and bool(re.search(
        rf"(?:首期资金|预付款)(?:记进|计入){re.escape(value)}(?:的)?(?:往来账|账户)", quote,
    ))


def _contract_clauses(text: str, aliases: dict[str, str]) -> list[tuple[str, str]]:
    """Read each clause with any adjacent qualification of its security instrument."""
    spans = []
    start = 0
    for stop in [*_CLAUSE_BREAK.finditer(text), None]:
        end = stop.start() if stop else len(text)
        clause = text[start:end].strip()
        if clause:
            spans.append((start, end, clause))
        if stop:
            start = stop.end()
    clauses = []
    for i, (start, end, previous) in enumerate(spans):
        _, stop, current = spans[i + 1] if i + 1 < len(spans) else (end, end, "")
        evidence = previous
        if (_BACKSTOP_REFERENCE.match(current) and _BACKSTOP_INVALID.search(current)
                and not re.search(r"\n[^\S\n]*\n", text[end:stop]) and _covered(previous, aliases)):
            evidence = text[start:stop].strip()
        clauses.append((previous, evidence))
    return clauses


def payment_arrangements(text: str) -> list[dict[str, Any]]:
    """Identify explicit custody or collection facts that warrant a follow-up."""
    def cited_clause(match: re.Match) -> str:
        start = 0
        for boundary in _CLAUSE_BREAK.finditer(text):
            if boundary.end() <= match.start():
                start = boundary.end()
            elif boundary.start() >= match.end():
                return text[start:boundary.start()].strip()
        return text[start:].strip()

    arrangements = []
    agent = _AGENT_ROLE.search(text)
    if agent:
        arrangements.append({"kind": "collection", "party": agent["party"] or agent["named"],
                             "source_quotes": [cited_clause(agent)], "explicit_agent": True})
    clauses = [clause.strip() for clause in _CLAUSE_BREAK.split(text)]
    for clause in clauses:
        agency = _COLLECT_ON_BEHALF.search(clause)
        if not agent and agency:
            arrangements.append({"kind": "collection", "party": agency["party"], "source_quotes": [clause],
                                 "explicit_agent": True})
            break
        affiliate = _AFFILIATE_ACCOUNT.search(clause)
        if not agent and affiliate:
            arrangements.append({"kind": "collection", "party": f"{affiliate['party']} or its affiliate",
                                 "source_quotes": [clause]})
            break
    hold = next(((match["party"], clause) for clause in clauses if (match := _CUSTODY_HOLD.search(clause))), None)
    if hold:
        remittance = next((clause for clause in clauses if (match := _CUSTODY_REMIT.search(clause))
                           and _party_key(match["party"]) == _party_key(hold[0])), None)
        if remittance:
            arrangements.append({"kind": "retained_receipts", "party": hold[0], "source_quotes": [remittance, hold[1]]})
    escrow = _ESCROW_AGENT.search(text)
    if escrow:
        deposit = next((clause for clause in clauses if _ESCROW_FUNDS.search(clause)), None)
        if deposit:
            arrangements.append({"kind": "escrow", "party": escrow["party"],
                                 "source_quotes": list(dict.fromkeys((cited_clause(escrow), deposit)))})
    if not any(arrangement["kind"] == "escrow" for arrangement in arrangements):
        held = next((clause for clause in clauses if _FUNDS_HELD_IN_ESCROW.search(clause)), None)
        if held:
            arrangements.append({"kind": "escrow", "party": escrow["party"] if escrow else "this advance",
                                 "source_quotes": [held]})
    return arrangements


def arrangement_check(arrangement: dict[str, Any]) -> dict[str, Any]:
    definition = ARRANGEMENT_CHECKS[arrangement["kind"]]
    return {
        "id": definition["id"], "actions": list(definition["actions"]), "party": arrangement["party"],
        "evidence_check": definition["question"].format(party=arrangement["party"]),
        "clue": arrangement["source_quotes"][0], "clue_quotes": arrangement["source_quotes"], "priority": 4,
    }


def _is_payer_subject_only(value: str, quote: str, aliases: dict[str, str]) -> bool:
    names = [value, *(tok for tok, name in aliases.items() if _party_key(name) == _party_key(value))]
    pat = "|".join(re.escape(n) for n in sorted({n for n in names if n}, key=len, reverse=True))
    if not pat:
        return False
    is_subject = bool(re.search(
        rf"(?<!\w)(?:the\s+)?(?:{pat})\s+(?:shall\s+|will\s+|must\s+|is\s+obligated\s+to\s+|has\s+(?:already\s+)?)?(?:pay|pays|paid|remit|remits|wire|wires)\b",
        quote, re.I,
    ))
    is_target = bool(re.search(
        rf"\b(?:to|for|designated\s+by|account\s+of|order\s+of|account\s+designated\s+by)\s+(?:the\s+)?(?:{pat})(?!\w)",
        quote, re.I,
    ))
    return is_subject and not is_target


def _extract_facts_and_context(
    text: str, llm: OpenAICompatClient | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, str], list[dict[str, Any]] | None]:
    text = normalize_text(text)
    found: dict[str, list[dict[str, str]]] = {field: [] for field in FIELDS}
    aliases = {_party_key(alias): name.strip().removesuffix(".") for alias, name in _ALIAS_LINE.findall(text)} | {
        _party_key(alias): name.strip() for name, alias in _NAMED_ALIAS.findall(text)
    } | {_party_key(token): name for token, name in _resolve_parties(text).items()}
    english_names = {m["alias"]: m["name"] for m in _EN_DEFINITION.finditer(text)}
    for m in _PARENS_ROLE_ALIAS.finditer(text):
        english_names.setdefault(m["alias"].strip(), m["name"].strip())
    aliases.update({_party_key(alias): name for alias, name in english_names.items()})
    aliases.update({_party_key(name): name for name in english_names.values()})
    labels = {field: re.compile(rf"(?:{'|'.join(map(re.escape, names))})\s*[:：]\s*(.+)", re.I)
              for field, names in FIELDS.items()}
    clauses = _contract_clauses(text, aliases)
    llm_streams: list[dict[str, Any]] | None = None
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
            "若合同同时存在多笔不同性质的款项（例如不可退预付费与可退货款并存）、退款执行方与承担方分离、"
            "或空白保函模板/卖方受益保函，可补充可选数组 payment_streams，每项含 label、refundable、refund_obligor、"
            "refund_executor、security_beneficiary、beneficiary_side、is_template 及原文逐字 quote。"
            '只输出 JSON，且必须含四个数组：{"payment":[],"delivery":[],"refund":[],"backstop":[],"payment_streams":[]}。'
        )
        answer, _, _ = llm.chat([{"role": "system", "content": prompt}, {"role": "user", "content": text}], temp=0)
        items = extract_json_object(answer)
        if any(not isinstance(items.get(field), list) for field in FIELDS):
            raise ValueError("模型未返回完整的四项抽取结构。")
        if isinstance(items.get("payment_streams"), list):
            llm_streams = items["payment_streams"]
        for field in FIELDS:
            for row in items[field]:
                if isinstance(row, dict) and isinstance(row.get("quote"), str) and isinstance(row.get("value"), str):
                    value, quote = row["value"].strip(), row["quote"].strip()
                    if field != "backstop":
                        value = value if _party_key(value) in aliases else _party(value)
                    if field == "backstop" and quote:
                        headings = "|".join(map(re.escape, FIELDS[field]))
                        value = re.sub(rf"^(?:{headings})\s*[:：]\s*", "", quote, flags=re.I)
                    if not value or not quote or quote not in text:
                        continue
                    if field != "backstop":
                        if field == "payment" and (_EN_NOT_PAYEE.search(quote) or _is_payer_subject_only(value, quote, aliases)):
                            continue
                        grounded_party = value in quote or _alias_ok(value, quote, aliases)
                        grounded_role = (
                            _role_in_quote(field, value, quote, aliases, labels[field])
                            or bool(_LLM_FIELD_GROUNDING[field].search(quote))
                            or bool(_NEGATED[field].search(quote))
                        )
                        if not (grounded_party and grounded_role):
                            continue
                        found[field].append(dict(_fact(field, value, quote, aliases), source="deepseek"))
                    else:
                        if re.search(r"履约保证金|履约担保|\bperformance\s+(?:bond|guarantee)\b", quote, re.I) and not re.search(
                            r"预付款|\badvance\b|\bprepayment\b|\brefund\b", quote, re.I
                        ):
                            continue
                        matches = dict.fromkeys(full for clause, full in clauses if quote in clause)
                        for passage in matches or [quote]:
                            found[field].append(dict(_fact(field, value, passage, aliases), source="deepseek"))
    english_terms = sorted({*english_names, *english_names.values()}, key=lambda name: (-len(name), name))
    names = "|".join(re.escape(name) for name in english_terms)
    any_english_party = rf"(?<!\w)(?P<party>(?:the\s+)?(?:{names}|{_EN_ROLES}))(?!\w)" if names else _EN_PARTY
    for quote, scoped_backstop in clauses:
        for field, field_labels in labels.items():
            label = field_labels.search(quote)
            if label:
                raw = label[1].strip()
                if field == "payment":
                    raw = _payment_target(raw, quote)
                elif field != "backstop" and _party_key(raw) not in aliases:
                    raw = _party(raw)
                cited = scoped_backstop if field == "backstop" else quote
                found[field].append(dict(_fact(field, raw, cited, aliases), source="pattern"))
                continue
            if field == "backstop":
                explicit_none = _NONE.search(quote)
                if (_covered(quote, aliases) or _BACKSTOP_INVALID.search(quote)
                        or (explicit_none and re.search(r"担保|保函|兜底|托管|\bescrow\b", quote, re.I))):
                    matched = _COVER.search(quote)
                    value = matched.group(0) if matched else quote
                    found[field].append(dict(_fact(field, value, scoped_backstop, aliases), source="pattern"))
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
            model_rows = [row for row in rows if row["source"] == "deepseek" and row["state"] != "unclear"]
            if model_rows:
                # Keep the model's supported fact and any explicit conflicting
                # clause. Different spellings of the same cited text agree.
                rows = model_rows + [row for row in rows if row["source"] == "pattern" and row["state"] != "unclear"
                                     and all(_party_key(row["value"]) != _party_key(model["value"])
                                             and row["quote"] not in model["quote"] and model["quote"] not in row["quote"]
                                             for model in model_rows)]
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
    return facts, aliases, llm_streams


def extract_facts(text: str, llm: OpenAICompatClient | None = None) -> dict[str, dict[str, Any]]:
    facts, _, _ = _extract_facts_and_context(text, llm)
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


def review_fact_clues(text: str, facts: dict[str, Any]) -> dict[str, tuple[int, str]]:
    """Find clues derived from role extraction or the security distinction."""
    clues = {}
    payee, delivery, refund = (facts[key]["value"] for key in ("payment", "delivery", "refund"))
    if payee and any(name and _party_key(name) != _party_key(payee) for name in (refund, delivery)):
        clues[ACCOUNT_CONTROL] = (1, facts["payment"]["quote"])
    for raw in _CLAUSE_BREAK.split(text):
        clause = raw.strip()
        if _SECURITY_CUE.search(clause) and _DRAFT_CUE.search(clause):
            clues.setdefault(SECURITY_CHECK["id"], (2, clause))
    return clues


def review_prepayment(
    store: RelateMemoryStore, text: str, llm: OpenAICompatClient | None = None, *,
    condition_evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not text.strip():
        raise ValueError("合同输入为空。")
    text = normalize_text(text)
    if not store.get_mechanism("B37a"):
        raise ValueError("当前机制包缺少 B37a。")
    facts, aliases, llm_streams = _extract_facts_and_context(text, llm)
    arrangements = payment_arrangements(text)
    if facts["payment"]["state"] == "missing":
        agent = next((row for row in arrangements if row.get("explicit_agent")), None)
        if agent:
            facts["payment"] = {"state": "agent", "value": agent["party"], "quote": agent["source_quotes"][0],
                                "sources": ["pattern"]}
    kind = _classify(facts)
    payment_streams, structural_warnings = extract_payment_streams(
        text, facts, aliases, llm_streams, top_assessment=kind,
    )
    review_id = "rev-" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    stream_graph = store.record_contract_streams(review_id, kind, payment_streams, structural_warnings)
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
    root = primary["mechanism"]
    context = store.query_mechanism_context(root, max_next_hops=None)
    clues = review_fact_clues(text, facts) if kind != "retained" else {}
    submitted = condition_evidence or {}
    stream_edge_checks = check_edges_by_stream(context["evolves_to"], payment_streams, text, submitted)
    stream_rollups = stream_edge_checks.get("edge_rollups", {})
    evolution_paths = []
    pruned_paths = []
    for edge in check_edges(context["evolves_to"], text, submitted):
        condition_id = edge["condition_id"]
        rollup = stream_rollups.get(condition_id) if condition_id in submitted else None
        if rollup:
            edge = dict(edge)
            edge["trigger_status"] = rollup["aggregate_status"]
            edge["stream_states"] = rollup["by_stream"]
            edge["open_streams"] = rollup["open_streams"]
            edge["pruned_streams"] = rollup["pruned_streams"]
            edge["confirmed_streams"] = rollup["confirmed_streams"]
            if rollup["ambiguous_scope_quotes"] and rollup["aggregate_status"] == PENDING:
                edge["acceptance_verdict"] = "scope_clarification_required"
                edge["acceptance_reason"] = (
                    "Submitted evidence does not uniquely identify which payment stream it covers; "
                    "clarify the specific payment stream before pruning."
                )
            elif rollup["aggregate_status"] == PENDING and rollup["pruned_streams"]:
                edge["acceptance_verdict"] = "partial_stream_pruned"
                edge["acceptance_reason"] = (
                    f"Pruned only for {', '.join(rollup['pruned_streams'])}; "
                    f"remains open for {', '.join(rollup['open_streams'])}."
                )
            elif rollup["aggregate_status"] == CONFIRMED and rollup["pruned_streams"]:
                edge["acceptance_verdict"] = "stream_scoped_confirmed"
                edge["acceptance_reason"] = (
                    f"Confirmed for {', '.join(rollup['confirmed_streams'])}; "
                    f"pruned for {', '.join(rollup['pruned_streams'])}."
                )
        priority, clue = clues.get(condition_id, (0, ""))
        if edge["clue_hit"]:
            priority, clue = 3, edge["matched_clues"][0]
        status = edge["trigger_status"]
        if status == REVIEWER_CONFLICT:
            priority = 4
        if kind not in EVOLUTION_ASSESSMENTS and not priority and condition_id not in submitted:
            continue
        target, evidence = edge["to_id"], edge["required_artifact"]
        path = [root, "EVOLVES_TO", target]
        if status == REFUTED:
            pruned_paths.append({**edge, "path": path})
            continue
        ask = edge["check_question"] if status == REVIEWER_CONFLICT or condition_id in submitted else evidence
        next_checks = []
        if status == CONFIRMED or (not submitted and kind in EVOLUTION_ASSESSMENTS):
            next_edges = store.evolution_neighbors(target, None)
            for step in check_edges([row for row in next_edges if row["to_id"] not in (root, target)], text, submitted):
                followup = {**step, "path": [*path, "EVOLVES_TO", step["to_id"]]}
                destination = pruned_paths if step["trigger_status"] == REFUTED else next_checks
                destination.append(followup)
        evolution_paths.append({
            "id": f"condition:{condition_id}",
            "condition_id": condition_id,
            "path": path,
            "trigger": edge["trigger"],
            "confirm_if": edge["confirm_if"],
            "prune_if": edge["prune_if"],
            "required_artifact": evidence,
            "missing_proof": edge["missing_proof"],
            "evidence_check": ask,
            "status": "verify_trigger" if status == PENDING else status,
            "trigger_status": status,
            "clue": clue,
            "clue_hit": bool(clue),
            "acceptance_verdict": edge["acceptance_verdict"],
            "acceptance_reason": edge["acceptance_reason"],
            "source_quotes": edge["source_quotes"],
            "conflict_quotes": edge["conflict_quotes"],
            "criterion_checks": edge.get("criterion_checks", []),
            "priority": priority,
            "question": f"[{root} → {target}] {ask}" if ask and status != CONFIRMED else "",
            "next_checks": next_checks,
        })
    evolution_paths.sort(key=lambda row: -row["priority"])
    evidence_checks = [{key: value for key, value in row.items() if key != "next_checks"}
                       for row in evolution_paths if row["question"]]
    for row in evolution_paths:
        if row["trigger_status"] != CONFIRMED:
            continue
        for step in row["next_checks"]:
            if step["trigger_status"] == CONFIRMED:
                continue
            label = " → ".join(step["path"][::2])
            evidence_checks.append({
                **step, "id": f"condition:{step['condition_id']}", "clue": next(iter(step["matched_clues"]), ""),
                "status": "verify_trigger" if step["trigger_status"] == PENDING else step["trigger_status"],
                "priority": 4 if step["trigger_status"] == REVIEWER_CONFLICT else 3 if step["clue_hit"] else 0,
                "evidence_check": step["check_question"], "question": f"[{label}] {step['check_question']}",
            })
    if SECURITY_CHECK["id"] in clues and any(row["confusable_id"] == "B46" for row in context["confusable"]):
        priority, clue = clues[SECURITY_CHECK["id"]]
        evidence_checks.append({
            **SECURITY_CHECK, "path": [root, "CONFUSABLE_WITH", "B46"],
            "status": "verify_trigger", "clue": clue, "priority": priority,
            "question": f"[{root} → B46] {SECURITY_CHECK['evidence_check']}",
        })
    targets = {row["confusable_id"] for row in context["confusable"]}
    for arrangement in arrangements:
        target = ARRANGEMENT_CHECKS[arrangement["kind"]]["target"]
        if target in targets:
            check = arrangement_check(arrangement)
            if arrangement["kind"] == "collection" and ACCOUNT_CONTROL not in submitted and not _CONTROL_CUE.search(text):
                evidence_checks = [row for row in evidence_checks if row["id"] != f"condition:{ACCOUNT_CONTROL}"]
            evidence_checks.append({**check, "path": [root, "CONFUSABLE_WITH", target], "status": "verify_trigger",
                                    "question": f"[{root} → {target}] {check['evidence_check']}"})
    evidence_checks = sorted(evidence_checks, key=lambda row: -row["priority"])[:3]
    questions = [row["question"] for row in evidence_checks]
    questions.extend(ASK[k] for k in FIELDS if facts[k]["state"] in ("missing", "unclear"))
    for warning in structural_warnings:
        q_text = f"[{' → '.join(warning['path'][::2])}] {warning['question']}"
        if q_text not in questions:
            questions.append(q_text)
    questions.append(primary["check"])
    return {
        "mode": "llm" if llm else "offline",
        "facts": facts,
        "payment_arrangements": arrangements,
        "payment_streams": payment_streams,
        "structural_warnings": structural_warnings,
        "stream_graph": stream_graph,
        "stream_edge_checks": stream_edge_checks,
        "assessment": kind,
        "match": {**primary, "source": "synthetic"},
        "counterexamples": [{**row, "source": "synthetic"} for row in counterexamples],
        "past_memories": context["memories"][:2] if kind in ("transferred", "backstopped") else [],
        "confusable_paths": [
            {**row, "path": [primary["mechanism"], "CONFUSABLE_WITH", row["confusable_id"]]}
            for row in context["confusable"]
        ],
        "evolution_paths": evolution_paths,
        "pruned_evolution_paths": pruned_paths,
        "evidence_checks": evidence_checks,
        "questions": questions,
    }
