"""Multi-stream payment, dual-role refund, and security-direction analysis.

Addresses three structural contract patterns that a single 4-slot scalar verdict
cannot represent cleanly:
  1. Multiple distinct payment streams in one contract (e.g., refundable goods
     shipments alongside an explicitly non-refundable upfront fee).
  2. Split refund execution vs. economic bearing (e.g., platform/escrow agent
     disbursing refunds while another party bears settlement deduction or duty).
  3. Security-instrument beneficiary direction & unexecuted blank templates
     (e.g., a standby letter of credit template issued in favor of the vendor
     alongside a separate conditional security-deposit return clause).

All extracted quotes are strictly verified verbatim (`quote in text`).
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any


_CLAUSE_SPLIT = re.compile(r"[;\n；。！？]+|(?<=[.!?])\s+")

_BUYER_ROLE_WORDS = (
    "buyer", "purchaser", "customer", "client", "company", "sponsor",
    "licensee", "subscriber", "government", "payer", "payor", "owner",
    "甲方", "买方", "采购人", "采购单位", "客户",
)
_VENDOR_ROLE_WORDS = (
    "seller", "supplier", "vendor", "contractor", "repairer", "builder",
    "manufacturer", "licensor", "service provider", "carrier", "subcontractor",
    "乙方", "卖方", "供应商", "承包商", "承揽方", "维修方",
)

_AS_ROLE_DEF = re.compile(
    r"(?P<name>[A-Z][A-Z0-9&.,'’\- ]{2,80}?)\s*\(\s*(?:as\s+|hereinafter\s+(?:referred\s+to\s+as\s+)?)?"
    r'["“]?(?P<role>Buyer|Purchaser|Customer|Client|Company|Seller|Supplier|Vendor|Contractor|Repairer|Builder|Manufacturer|Licensor)["”]?\s*\)',
    re.I,
)
_QUOTED_ACRONYM = re.compile(
    r'(?P<name>[A-Z][A-Za-zÀ-ÿ0-9&.,\'’\- ]{2,70}?)\s*\(\s*(?:the\s+)?["“](?P<alias>[A-Z][A-Za-z0-9&\-]{1,24})["”]\s*\)',
)

_NON_REFUNDABLE_CLAUSE = re.compile(
    r"(?:\bnon[-\s]?refundable\b[^.\n]{0,90}\b(?:upfront|initial|advance|milestone|license|production|signing)?\s*(?:fee|payment|deposit|sum|amount)\b"
    r"|\b(?:upfront|initial|advance|milestone|production)\s+(?:fee|payment|deposit)\b[^.\n]{0,90}\bnon[-\s]?refundable\b"
    r"|(?:预付款|首付款|前期费用|定金)[^。；;\n]{0,30}(?:不予退还|不可退还|概不退还))",
    re.I,
)
_EXCEPT_AS_SET_OUT = re.compile(r"\bnon[-\s]?refundable\s+except\s+as\b", re.I)

_REFUND_SETTLEMENT_DEDUCT = re.compile(
    r"\b(?:refund|fee refund)\b[^.\n]{0,110}\bdeducted\s+by\s+(?P<exec>Party\s+[A-Z]|[A-Z][\w&.\- ]{1,40}?)\b"
    r"[^.\n]{0,80}\bsettlement\s+with\s+(?P<bearer>Party\s+[A-Z]|[A-Z][\w&.\- ]{1,40}?)\b"
    r"|\bdeducted\s+from\s+(?:the\s+)?(?:Settled|settlement)[^.\n]{0,120}\b(?P<exec2>Party\s+[A-Z]|[A-Z][\w&.\- ]{1,40}?)\s+shall\s+refund\b"
    r"|由(?P<exec_zh>[\u4e00-\u9fffA-Za-z0-9]{2,20})(?:先行)?(?:退还|退费)[^。；;\n]{0,40}从(?P<bearer_zh>[\u4e00-\u9fffA-Za-z0-9]{2,20})[^。；;\n]{0,15}结算款中扣除",
    re.I,
)
_CAUSE_TO_REFUND = re.compile(
    r"\b(?P<obligor>(?:the\s+)?(?:Company|Seller|Supplier|Buyer|Party\s+[A-Z]|Licensor|Vendor|Contractor))\s+"
    r"(?:shall|will|must)\s+(?:cause|instruct|direct)\s+(?:the\s+)?(?P<exec>Escrow\s+Agent|Paying\s+Agent|Payment\s+Agent|[A-Z][\w&.\-]{1,30}(?:\s+[A-Z][\w&.\-]{1,20}){0,2})"
    r"(?:\s*\([^)]{1,40}\))?\s+to\s+refund\b",
    re.I,
)

_SECURITY_INSTRUMENT = re.compile(
    r"\b(?:standby\s+letter\s+of\s+credit|irrevocable\s+(?:and\s+confirmed\s+)?(?:standby\s+)?letter\s+of\s+credit|"
    r"advance\s+payment\s+(?:guarantee|bond|security)|refund\s+guarantee|bank\s+guarantee)\b"
    r"|(?:备用信用证|预付款保函|银行保函|不可撤销保函)",
    re.I,
)
_TEMPLATE_SIGNALS = re.compile(
    r"\bform\s+of\s+(?:standby\s+|irrevocable\s+)?(?:letter\s+of\s+credit|refund\s+guarantee|advance\s+payment\s+guarantee|guarantee)\b"
    r"|\b(?:USD\s+)?X{3,}\b|\[[A-Z0-9_ ]{3,35}\]"
    r"|\((?:issuing\s+bank|date|insert\s+[^)]{1,30}|letter\s+of\s+credit\s+reference)\)"
    r"|空白(?:保函|模板)|保函样本",
    re.I,
)
_IN_FAVOR_OF = re.compile(
    r"\b(?:in\s+favou?r\s+of|beneficiary\s+is|for\s+the\s+benefit\s+of)\s+(?:the\s+)?"
    r'(?P<party>[^,.;\n]{2,90}?)(?=\s*(?:,\s*located|\s+located\b|\s+for\s+the\b|\s+in\s+the\b|\s+to\s+cover\b|[.;\n]|$))',
    re.I,
)
_DEPOSIT_RETURN = re.compile(
    r"\b(?:shall\s+(?:pay|return|refund|repay)\s+to\s+(?:the\s+)?(?P<to>Company|Buyer|Purchaser|Customer|Client|[A-Z][\w&.\- ]{1,40}?)\s+"
    r"[^.\n]{0,80}\b(?:balance\s+of\s+(?:the\s+)?)?Security\s+Deposit\b"
    r"|return\s+(?:the\s+)?(?:balance\s+of\s+(?:the\s+)?)?Security\s+Deposit\b)"
    r"|退还(?:该笔)?保证金余额",
    re.I,
)


def _norm(s: str) -> str:
    folded = "".join(ch for ch in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", folded.strip()).casefold()


def _extract_role_sides(text: str, aliases: dict[str, str]) -> tuple[set[str], set[str]]:
    """Build normalized name sets for buyer-side and vendor-side entities in the contract."""
    buyers = {_norm(w) for w in _BUYER_ROLE_WORDS}
    vendors = {_norm(w) for w in _VENDOR_ROLE_WORDS}
    for key, val in aliases.items():
        nk, nv = _norm(key), _norm(val)
        if any(w == nk or nk.endswith(" " + w) for w in _BUYER_ROLE_WORDS):
            buyers.add(nv)
        if any(w == nk or nk.endswith(" " + w) for w in _VENDOR_ROLE_WORDS):
            vendors.add(nv)
    for m in _AS_ROLE_DEF.finditer(text):
        name, role = _norm(m["name"]), _norm(m["role"])
        if role in buyers:
            buyers.add(name)
        elif role in vendors:
            vendors.add(name)
    # Propagate quoted acronyms (e.g., Avions de Transport Régional ... ("ATR"))
    for m in _QUOTED_ACRONYM.finditer(text):
        full_n, short_n = _norm(m["name"]), _norm(m["alias"])
        if any(full_n in v or v in full_n for v in list(vendors) if len(v) >= 6):
            vendors.add(full_n)
            vendors.add(short_n)
        if any(full_n in b or b in full_n for b in list(buyers) if len(b) >= 6):
            buyers.add(full_n)
            buyers.add(short_n)
    return buyers, vendors


def _classify_beneficiary_side(party: str, buyers: set[str], vendors: set[str]) -> str:
    np = _norm(party)
    if not np:
        return "unknown"
    # Strip trailing parentheticals like '("ATR")'
    tokens = [np]
    for m in re.finditer(r'["“]([^"”]+)["”]', party):
        tokens.append(_norm(m.group(1)))
    clean_head = _norm(re.split(r"[,(]", party, maxsplit=1)[0])
    if clean_head:
        tokens.append(clean_head)
    for tok in tokens:
        if any(tok == v or (len(v) >= 5 and (v in tok or tok in v)) for v in vendors):
            return "vendor"
    for tok in tokens:
        if any(tok == b or (len(b) >= 5 and (b in tok or tok in b)) for b in buyers):
            return "buyer"
    return "unknown"


def _split_clauses(text: str) -> list[str]:
    return [c.strip() for c in _CLAUSE_SPLIT.split(text) if c.strip()]


def _normalize_llm_streams(text: str, raw_streams: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if not isinstance(raw_streams, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw_streams:
        if not isinstance(item, dict):
            continue
        raw_quotes = item.get("quotes") if isinstance(item.get("quotes"), list) else (
            [item["quote"]] if isinstance(item.get("quote"), str) else []
        )
        quotes = [q.strip() for q in raw_quotes if isinstance(q, str) and q.strip() and q.strip() in text]
        if not quotes:
            continue
        refundable = str(item.get("refundable") or "unspecified").strip().lower()
        if refundable not in ("refundable", "non_refundable", "conditional", "unspecified"):
            refundable = "unspecified"
        side = str(item.get("beneficiary_side") or "unknown").strip().lower()
        if side not in ("buyer", "vendor", "unknown"):
            side = "unknown"
        is_template = bool(item.get("is_template"))
        obligor = str(item.get("refund_obligor") or "").strip()
        executor = str(item.get("refund_executor") or "").strip()
        stream_kind = str(item.get("stream_kind") or "goods_or_service_payment").strip()
        quote_mentions_security = any(_SECURITY_INSTRUMENT.search(q) for q in quotes)
        is_security_stream = quote_mentions_security or (
            stream_kind in ("security_instrument", "letter_of_credit", "bank_guarantee") and quote_mentions_security
        )
        # Never fire security warnings unless the stream's own verbatim quotes actually reference a security instrument.
        if not is_security_stream:
            is_template = False
            if side == "vendor":
                side = "unknown"
        findings: list[str] = []
        if refundable == "non_refundable":
            findings.append("non_refundable_exposure")
        if obligor and executor and _norm(obligor) != _norm(executor):
            findings.append("split_refund_executor_and_bearer")
        if is_security_stream and side == "vendor":
            findings.append("reversed_security_beneficiary")
        if is_security_stream and is_template:
            findings.append("blank_security_template")
        stream_ref = str(item.get("stream_id") or item.get("id") or "").strip()
        out.append({
            "stream_ref": stream_ref,
            "label": str(item.get("label") or "Payment stream").strip(),
            "stream_kind": stream_kind,
            "payment_recipient": str(item.get("payment_recipient") or "").strip(),
            "refund_obligor": obligor,
            "refund_executor": executor,
            "refundable": refundable,
            "security_beneficiary": str(item.get("security_beneficiary") or "").strip() if is_security_stream else "",
            "beneficiary_side": side,
            "is_template": is_template,
            "findings": findings,
            "quotes": quotes,
            "source": "llm",
        })
    return out


def _classify_stream(stream: dict[str, Any], top_assessment: str) -> tuple[str, str, str]:
    """Return (stream_assessment, target_mechanism, graph_relation) for a single PaymentStream."""
    findings = set(stream.get("findings") or ())
    kind = stream.get("stream_kind") or ""
    if "reversed_security_beneficiary" in findings:
        return ("reversed_security_beneficiary", "B46", "reversed_security_beneficiary")
    if "blank_security_template" in findings:
        return ("blank_security_template", "B46", "blank_security_template")
    if "split_refund_executor_and_bearer" in findings:
        return ("split_refund_chain", "B17b", "split_refund_chain")
    if "non_refundable_exposure" in findings or stream.get("refundable") == "non_refundable":
        return ("non_refundable_exposure", "B37a", "non_refundable_exposure")
    if "conditional_deposit_return" in findings or kind == "security_deposit":
        return ("conditional_deposit_return", "B37a", "conditional_deposit_return")
    payee = _norm(stream.get("payment_recipient", ""))
    obligor = _norm(stream.get("refund_obligor", ""))
    if payee and obligor and payee == obligor:
        return ("retained", "B37a", "rebuts_split")
    if top_assessment == "retained" and kind in ("goods_or_service_payment", "goods_payment"):
        return ("retained", "B37a", "rebuts_split")
    if top_assessment == "agency" or kind == "collection_agent":
        return ("agency", "B37a", "collection_boundary")
    if top_assessment == "transferred":
        return ("transferred", "B37a", "supports_split")
    if top_assessment == "backstopped" or kind in ("escrow_deposit", "security_instrument", "letter_of_credit"):
        return ("backstopped", "B46", "mitigates_split")
    return ("insufficient", "B37a", "needs_evidence")


def extract_payment_streams(
    text: str,
    facts: dict[str, Any],
    aliases: dict[str, str],
    llm_streams: list[dict[str, Any]] | None = None,
    *,
    top_assessment: str = "insufficient",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract distinct payment/security streams and structural warnings grounded verbatim in text."""
    clauses = _split_clauses(text)
    buyers, vendors = _extract_role_sides(text, aliases)

    streams: list[dict[str, Any]] = _normalize_llm_streams(text, llm_streams)
    seen_quotes = {q for s in streams for q in s["quotes"]}

    def _quote_novel(q: str) -> bool:
        return all(q not in sq and sq not in q for sq in seen_quotes)

    # 1. Primary payment/refund stream from core facts (if not already covered by LLM streams)
    core_quotes = [facts[k]["quote"] for k in ("payment", "refund") if facts.get(k, {}).get("quote")]
    core_quotes = [q for q in dict.fromkeys(core_quotes) if q in text]
    if core_quotes and not streams:
        streams.append({
            "label": "Primary contract payment",
            "stream_kind": "goods_or_service_payment",
            "payment_recipient": facts["payment"].get("value", ""),
            "refund_obligor": facts["refund"].get("value", ""),
            "refund_executor": "",
            "refundable": "refundable" if facts["refund"].get("value") else "unspecified",
            "security_beneficiary": "",
            "beneficiary_side": "unknown",
            "is_template": False,
            "findings": [],
            "quotes": core_quotes,
            "source": "facts",
        })
        seen_quotes.update(core_quotes)

    # 2. Structural detector: explicit non-refundable upfront/advance payment carve-out (#4)
    for clause in clauses:
        if _NON_REFUNDABLE_CLAUSE.search(clause) and not _EXCEPT_AS_SET_OUT.search(clause):
            if _quote_novel(clause):
                streams.append({
                    "label": "Non-refundable upfront/advance fee",
                    "stream_kind": "advance_or_fee",
                    "payment_recipient": facts["payment"].get("value", ""),
                    "refund_obligor": "",
                    "refund_executor": "",
                    "refundable": "non_refundable",
                    "security_beneficiary": "",
                    "beneficiary_side": "unknown",
                    "is_template": False,
                    "findings": ["non_refundable_exposure"],
                    "quotes": [clause],
                    "source": "structural",
                })
                seen_quotes.add(clause)
            break

    # 3. Structural detector: split refund executor vs. economic bearer (#3 & #6)
    split_exec_quotes: list[str] = []
    exec_party = ""
    bearer_party = ""
    for clause in clauses:
        m_ded = _REFUND_SETTLEMENT_DEDUCT.search(clause)
        if m_ded:
            split_exec_quotes.append(clause)
            exec_party = exec_party or (m_ded.group("exec") or m_ded.group("exec2") or m_ded.group("exec_zh") or "").strip()
            bearer_party = bearer_party or (m_ded.group("bearer") or m_ded.group("bearer_zh") or "").strip()
            continue
        m_cause = _CAUSE_TO_REFUND.search(clause)
        if m_cause:
            split_exec_quotes.append(clause)
            bearer_party = bearer_party or m_cause.group("obligor").strip()
            exec_party = exec_party or m_cause.group("exec").strip()
    if split_exec_quotes and not any("split_refund_executor_and_bearer" in s["findings"] for s in streams):
        # Resolve Party B if settlement clause mentions "with Party B" or "Party B's"
        if not bearer_party:
            for q in split_exec_quotes:
                mb = re.search(r"\b(Party\s+[A-Z])\b", q)
                if mb and _norm(mb.group(1)) != _norm(exec_party):
                    bearer_party = mb.group(1)
                    break
        resolved_exec = aliases.get(_norm(exec_party), exec_party)
        resolved_bearer = aliases.get(_norm(bearer_party), bearer_party)
        streams.append({
            "label": "Two-party refund execution & settlement flow",
            "stream_kind": "settlement_flow",
            "payment_recipient": facts["payment"].get("value", ""),
            "refund_obligor": resolved_bearer or "contracting obligor",
            "refund_executor": resolved_exec or "disbursing/escrow party",
            "refundable": "refundable",
            "security_beneficiary": "",
            "beneficiary_side": "unknown",
            "is_template": False,
            "findings": ["split_refund_executor_and_bearer"],
            "quotes": list(dict.fromkeys(split_exec_quotes))[:2],
            "source": "structural",
        })
        seen_quotes.update(split_exec_quotes)

    # 4. Structural detector: security instrument beneficiary direction & blank template (#5)
    sec_clauses = [c for c in clauses if _SECURITY_INSTRUMENT.search(c)]
    if sec_clauses and not any(
        "reversed_security_beneficiary" in s["findings"] or "blank_security_template" in s["findings"]
        for s in streams
    ):
        is_tmpl = any(_TEMPLATE_SIGNALS.search(c) for c in sec_clauses) or bool(_TEMPLATE_SIGNALS.search(text))
        beneficiary = ""
        ben_side = "unknown"
        cited: list[str] = []
        for c in sec_clauses:
            mf = _IN_FAVOR_OF.search(c)
            if mf:
                cand = mf.group("party").strip()
                side = _classify_beneficiary_side(cand, buyers, vendors)
                if side != "unknown" or not beneficiary:
                    beneficiary, ben_side = cand, side
                    cited.append(c)
            elif _TEMPLATE_SIGNALS.search(c):
                cited.append(c)
        if not cited:
            cited = sec_clauses[:1]
        sec_findings: list[str] = []
        if is_tmpl:
            sec_findings.append("blank_security_template")
        if ben_side == "vendor":
            sec_findings.append("reversed_security_beneficiary")
        if sec_findings:
            streams.append({
                "label": "Security instrument (L/C or guarantee)",
                "stream_kind": "security_instrument",
                "payment_recipient": "",
                "refund_obligor": "",
                "refund_executor": "",
                "refundable": "unspecified",
                "security_beneficiary": beneficiary,
                "beneficiary_side": ben_side,
                "is_template": is_tmpl,
                "findings": sec_findings,
                "quotes": list(dict.fromkeys(cited))[:2],
                "source": "structural",
            })
            seen_quotes.update(cited)

    # 5. Separate conditional security-deposit return stream (#5 Azul §13.5)
    for clause in clauses:
        if _DEPOSIT_RETURN.search(clause) and _quote_novel(clause):
            streams.append({
                "label": "Conditional security-deposit return",
                "stream_kind": "security_deposit",
                "payment_recipient": "",
                "refund_obligor": "",
                "refund_executor": "",
                "refundable": "conditional",
                "security_beneficiary": "",
                "beneficiary_side": "unknown",
                "is_template": False,
                "findings": ["conditional_deposit_return"],
                "quotes": [clause],
                "source": "structural",
            })
            seen_quotes.add(clause)
            break

    # Build actionable structural warnings (only when genuine structural nuances fire)
    warnings: list[dict[str, Any]] = []
    has_refundable = bool(facts.get("refund", {}).get("value")) or any(
        s["refundable"] == "refundable" for s in streams
    )
    non_ref_streams = [s for s in streams if "non_refundable_exposure" in s["findings"]]
    if non_ref_streams and has_refundable:
        quotes = [q for s in non_ref_streams for q in s["quotes"]][:2]
        warnings.append({
            "code": "multi_stream_non_refundable_carve_out",
            "path": ["B37a", "CONFUSABLE_WITH", "B46"],
            "question": (
                "Multiple payment streams detected: a separate non-refundable upfront/advance fee coexists with "
                "the refundable goods/service clause. Confirm whether termination or non-performance provides any "
                "recovery right for the non-refundable payment."
            ),
            "quotes": quotes,
        })

    split_ref_streams = [s for s in streams if "split_refund_executor_and_bearer" in s["findings"]]
    if split_ref_streams:
        s = split_ref_streams[0]
        exec_name = s["refund_executor"] or "disbursing party"
        obligor_name = s["refund_obligor"] or "contracting obligor"
        warnings.append({
            "code": "split_refund_executor_and_bearer",
            "path": ["B37a", "CONFUSABLE_WITH", "B17b"],
            "question": (
                f"Refund execution and economic bearing are split ({exec_name} executes/deducts; "
                f"{obligor_name} bears the obligation). Verify settlement-offset or escrow release authority "
                "and buyer recourse if the settlement balance is insufficient."
            ),
            "quotes": s["quotes"][:2],
        })

    sec_warn_streams = [
        s for s in streams
        if "reversed_security_beneficiary" in s["findings"] or "blank_security_template" in s["findings"]
    ]
    if sec_warn_streams:
        s = sec_warn_streams[0]
        if "reversed_security_beneficiary" in s["findings"]:
            ben = s["security_beneficiary"] or "the vendor"
            q_text = (
                f"Security instrument names the vendor side ({ben}) as beneficiary"
                + (" and is an unexecuted blank template" if s["is_template"] else "")
                + ". It secures buyer obligations to the vendor and does NOT protect buyer prepayment recovery."
            )
            code = "reversed_security_beneficiary"
        else:
            q_text = (
                "Security exhibit is an unexecuted form/template with placeholders. "
                "Request the bank-issued executed original and verify beneficiary direction before relying on it."
            )
            code = "blank_security_template"
        warnings.append({
            "code": code,
            "path": ["B37a", "CONFUSABLE_WITH", "B46"],
            "question": q_text,
            "quotes": s["quotes"][:2],
        })

    has_sec_inst = any(
        s["stream_kind"] in ("security_instrument", "letter_of_credit", "bank_guarantee")
        or s["beneficiary_side"] == "vendor" or s["is_template"]
        for s in streams
    )
    has_dep_ret = any(s["stream_kind"] == "security_deposit" for s in streams)
    if has_sec_inst and has_dep_ret:
        dep_quotes = [q for s in streams if s["stream_kind"] == "security_deposit" for q in s["quotes"]][:1]
        warnings.append({
            "code": "multi_stream_separate_security_and_deposit",
            "path": ["B37a", "CONFUSABLE_WITH", "B46"],
            "question": (
                "Contract separates the security instrument (L/C/guarantee) from conditional security-deposit return; "
                "verify default-offset conditions and timing for returning the deposit balance independently."
            ),
            "quotes": dep_quotes,
        })

    for stream in streams:
        s_assess, target_mech, relation = _classify_stream(stream, top_assessment)
        stream["stream_assessment"] = s_assess
        stream["target_mechanism"] = target_mech
        stream["graph_relation"] = relation

    return streams, warnings
