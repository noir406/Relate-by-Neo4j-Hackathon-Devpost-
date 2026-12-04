"""Evidence for who keeps payment and who bears the refund or delivery obligation."""
from __future__ import annotations

import re
from typing import Any


_CN_PARTY = (
    r"(?P<party>[^，。；;：:\n]{0,18}?(?:母公司|总公司|子公司|项目公司|项目主体|公司|品牌方|"
    r"平台方|平台|供应商|代工厂|代理商|经销商|服务商|运营方|甲方|乙方|丙方|主体|工厂|总账))"
)
_EN_PARTY = (
    r"(?P<party>(?:(?:the|its|a|an|offshore|upstream|local|project|holding|parent|thinly capitalized) )*"
    r"(?:parent(?: holding(?: group| company)?| company)?|holding group|subsidiar(?:y|ies)|shell(?: LLC)?|"
    r"factor(?:y|ies)|suppliers?|distributor|operator|platform|reseller|vendor|merchant|marketplace|"
    r"carrier|contractor|issuer|studio|company [a-z]|entity [a-z]))\b"
)
_CASH_PATTERNS = (
    rf"(?:钱|款项|货款|预付款|首款|预收款)(?:统一)?(?:先)?(?:进|转给|打进|打到|付给|进入)(?:了)?{_CN_PARTY}",
    rf"{_CN_PARTY}(?:统一|直接|先行|先)?(?:收取|收了|收到|预收|收).{{0,10}}?(?:预付款|预付|货款|租金|订金|定金|款项)",
    rf"(?:paid to|go(?:es)? to|went to|swept to|(?:keeps?|retains?)\s+[\w -]*?margin in)\s+{_EN_PARTY}",
    rf"{_EN_PARTY}\s+(?:directly\s+)?(?:collects?|receives?|takes?)(?:\s+[\w'’-]+){{0,5}}\s+(?:payments?|deposits?|cash|fees|rent|revenue)\b",
)
_LOSS_PATTERNS = (
    rf"(?:退款|违约|交付)(?:和违约)?(?:责任|义务)?(?:只|仅)(?:落在|由|归){_CN_PARTY}",
    rf"(?:只能找|仅能向){_CN_PARTY}(?:拿回|追回|要求退还|索回)(?:货款|款项|预付款|租金|订金)",
    rf"{_CN_PARTY}(?:直接|独自|单独|单方面|自己|继续|负责)?(?:承担|负责|支付|赔付)(?:全部|所有|全额)?(?:退款|违约|交付|赔付)",
    rf"(?:liability|refunds?|refund claims)\s+(?:stay(?:s|ed)? (?:with|in(?:side)?)|sits? (?:with|in)|"
    rf"fell to|rests? (?:with|on)|(?:are|is) (?:assigned|limited) to)\s+{_EN_PARTY}",
    rf"\b(?:shift(?:s|ing)?|transfer(?:s|ring)?)\s+[^,;.!?]{{1,110}}?"
    rf"(?:liability|losses|refunds?|penalties)\s+(?:onto|to)\s+{_EN_PARTY}",
    rf"\basks?\s+{_EN_PARTY}\s+to absorb\b[^,;.!?]{{0,125}}\b(?:refund|delivery|losses|penalties)\b",
    rf"{_EN_PARTY}\s+(?:(?:alone|directly|remains|is|must|will|is solely)\s+){{0,3}}"
    rf"(?:bear(?:s)?|cover(?:s)?|handles?|pays?|issues?|liable for|responsible for)\s+"
    rf"(?:all\s+|the\s+)?(?:refunds?|delivery defaults?|repayment)\b",
)
_UNRESOLVED = re.compile(
    r"是否|尚未|未知|待定|未定|据称|据说|未确认|不清楚|不负责|不承担|不会|没有(?:收款|承担|退款义务)|"
    r"\b(?:allegedly|unclear|unknown|if|might|may|no|not|never|denies|would)\b",
    re.IGNORECASE,
)


def _identity(party: str) -> str:
    party = re.sub(r"^(?:the |its |a |an )+", "", party.casefold().strip())
    party = re.sub(r"^(?:(?:合同|协议|方案)(?:明确写明|写明|约定|规定)|由)+", "", party)
    if party.endswith("总账"):
        party = party.removesuffix("总账")
    return party


def _offline_roles(text: str, patterns: tuple[str, ...]) -> list[dict[str, str]]:
    roles: dict[str, dict[str, str]] = {}
    for clause in re.split(r"[，,。；;!！?？\n]+|(?<=\.)\s+|\bwhile\b", text, flags=re.IGNORECASE):
        clause = clause.strip()
        if _UNRESOLVED.search(clause):
            continue
        for pattern in patterns:
            match = re.search(pattern, clause, flags=re.IGNORECASE)
            if match:
                party = match.group("party").strip()
                roles[_identity(party)] = {"party": party, "quote": match.group(0).strip()}
                break
    return list(roles.values())


def _grounded_roles(values: Any, text: str) -> list[dict[str, str]]:
    if not isinstance(values, list):
        return []
    roles = {}
    for role in values:
        if not isinstance(role, dict):
            continue
        party = str(role.get("party") or "").strip()
        quote = str(role.get("quote") or "").strip()
        if party and quote and party.casefold() in quote.casefold() and quote in text:
            roles[_identity(party)] = {"party": party, "quote": quote}
    return list(roles.values())


def _outcome(
    cash: list[dict[str, str]], losses: list[dict[str, str]], method: str,
) -> dict[str, Any]:
    cash_ids = {_identity(item["party"]) for item in cash}
    loss_ids = {_identity(item["party"]) for item in losses}
    status = "unclear"
    if len(cash_ids) == 1 and cash_ids <= loss_ids:
        status = "retained"
    elif len(cash_ids) == len(loss_ids) == 1:
        status = "separated"

    if status == "retained":
        question = ""
    elif status == "separated":
        question = "Does the proposal give the buyer direct recourse to the payment recipient, such as a guarantee or escrow?"
    elif cash and not losses:
        question = "Which named entity has the refund obligation if delivery fails?"
    elif losses and not cash:
        question = "Which named entity actually receives the payment?"
    else:
        question = "Which entity receives the payment, and which entity must refund it if delivery fails?"
    return {
        "status": status,
        "payment_recipients": cash,
        "refund_obligors": losses,
        "question": question,
        "method": method,
    }


def assess_payment_liability(text: str, extracted_roles: Any = None) -> dict[str, Any]:
    """Use explicit same/different entities to assess this specific mechanism."""
    offline = _outcome(_offline_roles(text, _CASH_PATTERNS), _offline_roles(text, _LOSS_PATTERNS), "offline")
    if isinstance(extracted_roles, dict):
        extracted = _outcome(
            _grounded_roles(extracted_roles.get("payment_recipients"), text),
            _grounded_roles(extracted_roles.get("refund_obligors"), text),
            "quoted_extraction",
        )
        if extracted["status"] != "unclear":
            if offline["status"] not in ("unclear", extracted["status"]):
                return _outcome([], [], "conflicting_evidence")
            return extracted
        if not (offline["payment_recipients"] or offline["refund_obligors"]) and (
            extracted["payment_recipients"] or extracted["refund_obligors"]
        ):
            return extracted
    return offline
