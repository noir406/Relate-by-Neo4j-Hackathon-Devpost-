# -*- coding: utf-8 -*-
"""Build the pluggable English-Meme-Backed Analogy & Smokescreen DLC pack from abstract-map-v2 (read-only).

Design rules:
  - Strictly read-only against `abstract-map-v2`; never modifies frozen source files.
  - Exports 22 universal mechanisms with clean English demo labels (retaining `cn_source_name`
    for provenance) and 100% (22/22) mechanism coverage via iconic English tech/internet memes
    paired with verifiable real-world cases.
  - Fixes `system_cards.jsonl` `irony` vs `irony_slot` key mismatch and hard-filters BOUND,
    deprecated, pending, duplicate, and sensitive items (ST-AD5).
  - Includes 18 directional CONFUSABLE_WITH boundary edges, 22 non-empty EVOLVES_TO edges
    (with 4 Core -> D7 bridges), and all 3 Lean-backed quantitative axioms (B75, B76, B78).
  - Output conforms to `structmem.packs.validate_pack` (compatible with both repos).
"""
from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from structmem.packs import validate_pack  # noqa: E402


DEFAULT_SOURCE_REPO = REPO_ROOT.parent / "abstract-map-v2"
DEFAULT_OUT_PATH = REPO_ROOT / "data" / "analogy_smokescreen_dlc.json"

EXCLUDED_CARD_IDS = {"ST-AD5", "LT-09", "N45", "ARM-02", "ARM-06", "ARM-07"}


# Curated 22 universal mechanisms (clean English names for Western Devpost judges; exact IDs from abstract-map-v2)
MECHANISM_OVERLAY: dict[str, dict[str, Any]] = {
    "B71": {
        "name": "Model Collapse / Habsburg AI",
        "summary": "Cutting off fresh external human or real-world input and recursively training or copying only existing synthetic outputs collapses tail diversity until the system degrades into degenerate repetition.",
        "required_evidence": [
            "Is the pipeline feeding its own or derivative synthetic outputs back into subsequent generations?",
            "Has fresh external ground-truth input been cut off or crowded out?",
            "Is there an unfiltered feedback loop without hard external verification?",
        ],
        "route_groups": [
            ["model collapse", "habsburg ai", "synthetic data", "recursively generated", "self-training", "ai slop", "模型坍缩"],
            ["tail", "diversity", "degrade", "collapse", "gibberish", "inbreeding", "塌缩"],
        ],
    },
    "B72": {
        "name": "Root-Authority Revocation Invalidation",
        "summary": "Local artifacts remain physically and functionally intact with unchanged copy count, yet revoking the upstream root certificate, signing key, DRM server, or registry authority instantly invalidates them.",
        "required_evidence": [
            "Do the local artifacts remain physically/technically intact with unchanged volume?",
            "Did an upstream root authority revoke a key, certificate, license, or central auth server?",
            "Would restoring the upstream authority immediately restore validity (distinguishing from B22 oversupply)?",
        ],
        "route_groups": [
            ["root certificate", "root key", "signing key", "authority", "trust store", "auth server", "drm", "根证书", "权源"],
            ["revoked", "removed", "invalidated", "kill-switch", "intact", "brick", "unplayable", "吊销", "失效"],
        ],
    },
    "B74": {
        "name": "Flaw of Averages / Average-User Fallacy",
        "summary": "Designing rules, cockpits, or products around the population mean appears to serve everyone yet fits almost no real individual and erases critical tail requirements.",
        "required_evidence": [
            "Was a single global average used to set dimensions, thresholds, or policies for a heterogeneous population?",
            "Do individual members miss the design envelope across multiple correlated dimensions?",
        ],
        "route_groups": [
            ["average", "mean", "population mean", "one-size-fits-all", "bill gates walks into a bar", "平均人"],
            ["nobody fits", "mismatch", "tail", "cockpit", "median", "错配"],
        ],
    },
    "B75": {
        "name": "Base-Rate Fallacy / False-Positive Dominance",
        "summary": "When true prevalence is very low, even a high-sensitivity screening test yields more false positives than true positives (fp > tp), causing most flagged alerts to be false alarms.",
        "required_evidence": [
            "What are the total population size, actual positive count (base rate), sensitivity, and false-positive rate (fpr)?",
            "Do exact false positives exceed true positives (fp > tp)?",
        ],
        "route_groups": [
            ["base rate", "prevalence", "screening", "sensitivity", "accuracy", "基础概率", "筛查"],
            ["false positive", "fpr", "false alarm", "flagged", "ppv", "假阳性", "误报率"],
        ],
    },
    "B76": {
        "name": "Simpson's Reversal / Aggregation Flip",
        "summary": "A consistent directional comparison holds inside every stratified subgroup yet reverses when subgroups are pooled with unequal weights.",
        "required_evidence": [
            "What are the exact success counts and denominators for both arms within each stratum?",
            "Do unequal stratum weights cause the pooled headline rate to invert the within-stratum direction?",
        ],
        "route_groups": [
            ["simpson", "stratified", "department", "cohort", "subgroup", "辛普森", "分层"],
            ["pooled", "aggregate", "overall", "reverses", "flipped", "汇总", "翻转"],
        ],
    },
    "B78": {
        "name": "Discrete Ergodicity Breaking / Absorbing Ruin",
        "summary": "Positive ensemble expected value across parallel actors coexists with multiplicative time-average decay or a positive-probability absorbing zero (ruin) for any single actor repeating the bet.",
        "required_evidence": [
            "What is the complete set of discrete outcomes {prob, mult} (verifying probability sum = 1)?",
            "Does ensemble expectation exceed 1 while multiplicative geometric growth decays (<1) or hits mult=0 ruin?",
        ],
        "route_groups": [
            ["ergodicity", "ensemble", "expected value", "leverage", "russian roulette", "steamroller", "遍厉性"],
            ["ruin", "absorbing zero", "wiped out", "bankrupt", "time average", "清零", "吸收壁"],
        ],
    },
    "B4a5": {
        "name": "Dual-Coding / Dog-Whistle Signal",
        "summary": "Innocent everyday phrasing preserves plausible deniability to outsiders while in-group targets decode an actionable threat, hostility, warning, or sanction.",
        "required_evidence": [
            "Does the literal wording stay harmless and deniable to uninitiated outsiders?",
            "Do specific insiders decode a concrete operational threat, order, or escalation?",
        ],
        "route_groups": [
            ["dog whistle", "coded", "deniable", "quiet coffee", "per my last email", "pip", "狗哨", "暗语"],
            ["insiders", "decode", "threat", "warning", "signal", "career alignment", "警告"],
        ],
    },
    "B4a3": {
        "name": "Euphemistic Rebranding",
        "summary": "An already-open negative reality (layoffs, explosions, pay cuts) is renamed with polite or upbeat corporate jargon to dampen backlash without carrying a secret insider-only command.",
        "required_evidence": [
            "Is an openly visible negative reality simply being re-labeled with softer corporate or PR phrasing?",
            "Is there NO hidden operational command decoded exclusively by insiders (distinguishing from B4a5)?",
        ],
        "route_groups": [
            ["euphemism", "rebranding", "graduating talent", "rightsizing", "promoting employees to customers", "unscheduled disassembly", "委婉"],
            ["layoffs", "pay cut", "pr jargon", "softer", "fired", "裁员"],
        ],
    },
    "B66": {
        "name": "Kafka Trap / Unfalsifiable Accusation",
        "summary": "An accusation is framed so that any denial, defense, or request for evidence is treated as further proof of guilt, making falsification logically impossible.",
        "required_evidence": [
            "Is the target's denial or defense itself cited as evidence confirming the accusation?",
            "Is there ANY falsification condition the accuser would accept as disproving the claim?",
        ],
        "route_groups": [
            ["kafka trap", "denial proves guilt", "defensive", "unfalsifiable", "witch trial", "卡夫卡陷阱"],
            ["denying", "guilt", "proof of guilt", "fragility", "drowns", "否认即有罪"],
        ],
    },
    "B67": {
        "name": "Motte-and-Bailey Defense",
        "summary": "An advocate advances an aggressive, controversial claim (bailey) when unchallenged, retreats to a trivial truism (motte) under scrutiny, then resumes asserting the aggressive claim once criticism subsides.",
        "required_evidence": [
            "Was a bold, controversial claim made initially before criticism arrived?",
            "Did the speaker retreat to an uncontroversial truism when challenged rather than treating denial itself as guilt?",
        ],
        "route_groups": [
            ["motte and bailey", "motte-and-bailey", "retreat", "truism", "just a prank", "just asking questions", "堡垒"],
            ["controversial claim", "radical claim", "backpedaled", "only meant", "退守常识"],
        ],
    },
    "B37a": {
        "name": "Internalized Profit / Externalized Liability",
        "summary": "One entity collects upfront revenue, margin, or dividends while isolating refund, warranty, or default losses inside a separate shell or external counterparty without expanding operational risk.",
        "required_evidence": [
            "Which entity collects upfront cashflow or retains margin?",
            "Which entity bears refund, delivery, or default losses?",
            "Did operating risk stay static rather than expanding due to a bailout (distinguishing from B46)?",
        ],
        "route_groups": [
            ["upfront", "margin", "parent", "cash pool", "privatize the gains", "预付款", "母公司"],
            ["shell", "subsidiary", "refund", "liability", "socialize the losses", "空壳", "退款"],
        ],
    },
    "B46": {
        "name": "Moral Hazard / Too Big to Fail",
        "summary": "A credible external bailout, safety net, or guarantee shields an actor from downside loss and induces visibly higher leverage or risk-taking before losses occur.",
        "required_evidence": [
            "Is there a credible third-party bailout or guarantee absorbing downside losses?",
            "Did the actor increase leverage or risk exposure AFTER believing downside was covered?",
        ],
        "route_groups": [
            ["moral hazard", "bailout", "too big to fail", "safety net", "heads i win", "道德风险"],
            ["leverage", "reckless", "risk-taking", "expanded exposure", "taxpayers lose", "加杠杆"],
        ],
    },
    "B17b": {
        "name": "Nominal Counterparty / Front-Stage Shell",
        "summary": "A nominal front entity appears to sign, operate, or bear obligation while an undisclosed backstage controller directs funds and decisions.",
        "required_evidence": [
            "Does the named front entity lack staff, cash, or signing authority to perform independently?",
            "Who actually controls cashflows and operational decisions behind the scenes?",
        ],
        "route_groups": [
            ["nominal", "front entity", "shell company", "trench coat", "frontman", "挂名"],
            ["backstage", "controls funds", "actual operator", "beneficial owner", "实控"],
        ],
    },
    "B19": {
        "name": "Market for Lemons / Adverse Selection",
        "summary": "When buyers cannot verify quality before purchase, they price at the average, driving high-quality sellers out until only low-quality 'lemons' remain.",
        "required_evidence": [
            "Is there severe quality information asymmetry between seller and buyer?",
            "Are high-quality providers exiting because buyers refuse to pay above-average prices?",
        ],
        "route_groups": [
            ["market for lemons", "adverse selection", "asymmetric information", "used cars", "柠檬市场"],
            ["high quality exits", "bad drives out good", "lemons", "劣币驱逐良币"],
        ],
    },
    "B20": {
        "name": "Tragedy of the Commons / Trust Exhaustion",
        "summary": "Individual actors capture private gains while externalizing depletion costs onto a shared resource or trust pool until the commons collapses for everyone.",
        "required_evidence": [
            "Is there a shared open-access resource or channel with no per-user depletion cost?",
            "Are multiple participants over-extracting until total yield or ecosystem trust collapses?",
        ],
        "route_groups": [
            ["tragedy of the commons", "commons", "shared resource", "overgrazing", "office fridge", "公地悲剧"],
            ["depletion", "exhausted", "over-extraction", "collapse", "枯竭"],
        ],
    },
    "B21": {
        "name": "Survivorship Bias (Red-Dot Bomber)",
        "summary": "Observing only visible winners or returning samples while ignoring silent failures distorts base-rate beliefs and induces wrong defensive or investment decisions.",
        "required_evidence": [
            "Which failed, dropped, or non-returning observations are missing from the dataset?",
            "Does restoring the missing failure denominator overturn the headline conclusion?",
        ],
        "route_groups": [
            ["survivorship bias", "bomber", "bullet holes", "survivors", "dropout", "幸存者偏差"],
            ["missing failures", "silent failures", "only winners", "ignoring thousands", "漏掉分母"],
        ],
    },
    "B22": {
        "name": "Industrial Clone Oversupply / AI Slop Flood",
        "summary": "Mass-produced near-identical clones flood distribution channels, crowding out originals and eroding category value through saturation rather than upstream revocation.",
        "required_evidence": [
            "Did total clone/copy volume explode across distribution channels?",
            "Did value collapse from channel crowding and fatigue rather than an upstream kill-switch (distinguishing from B72)?",
        ],
        "route_groups": [
            ["clone", "mass-produced", "flooded", "oversupply", "copycat", "shrimp jesus", "ai slop", "洗稿"],
            ["crowding out", "saturation", "fatigue", "drowned us out", "channel spam", "挤出"],
        ],
    },
    "B31b": {
        "name": "Performative Compliance / Security Theater",
        "summary": "An organization builds elaborate procedures, committees, and metrics that satisfy formal audit checklists while delivering zero real operational output.",
        "required_evidence": [
            "Are audit/process metrics green while real end-user output or safety remains zero or worsening?",
            "Does administration consume the budget meant for actual delivery?",
        ],
        "route_groups": [
            ["performative compliance", "security theater", "box-ticking", "yes minister", "could have been an email", "形式主义"],
            ["metrics green", "checkboxes", "zero patients", "paperwork", "audit", "空转"],
        ],
    },
    "B47": {
        "name": "Cobra Effect / Perverse Incentives",
        "summary": "Paying rewards per counted problem or proxy metric induces actors to manufacture or sustain the exact problem the incentive was designed to eliminate.",
        "required_evidence": [
            "Does a bounty or KPI pay directly per reported problem unit or proxy count (like lines of code)?",
            "Did problem creation, ticket splitting, or bloat increase after the incentive launched?",
        ],
        "route_groups": [
            ["cobra effect", "perverse incentive", "rat tail", "bounty per", "lines of code", "眼镜蛇效应"],
            ["breed", "fabricate", "split tickets", "bloat", "fake accounts", "制造问题"],
        ],
    },
    "B48": {
        "name": "Washington Monument Syndrome",
        "summary": "When facing budget cuts or accountability pressure, an agency deliberately cuts its most visible public-facing service first to provoke backlash and force budget restoration.",
        "required_evidence": [
            "Did the agency cut its highest-visibility public service rather than low-impact administrative overhead?",
            "Was the cut timed to pressure decision-makers into restoring funding?",
        ],
        "route_groups": [
            ["washington monument", "firemen first", "visible service", "budget cut", "weekend hours", "华盛顿纪念碑"],
            ["public outcry", "restore budget", "angry headlines", "funding was restored", "恢复预算"],
        ],
    },
    "B52": {
        "name": "Innovator's Dilemma / Kodak & Blockbuster Lock-In",
        "summary": "An incumbent protects high-margin legacy products that satisfy current top customers, starving disruptive technology it even invented until entrants overtake the market.",
        "required_evidence": [
            "Did the incumbent suppress or underfund a new technology to avoid cannibalizing existing margins?",
            "Were current flagship customers satisfied while low-end entrants improved rapidly?",
        ],
        "route_groups": [
            ["innovator's dilemma", "kodak", "blockbuster", "cannibalize", "legacy margin", "创新者窘境"],
            ["disruptive", "incumbent", "locked in", "buried it", "eat into", "自锁"],
        ],
    },
    "B62": {
        "name": "Sunk-Cost Escalation / Concorde Fallacy",
        "summary": "Past irreversible spending is cited to justify pouring additional resources into a failing project even when forward-looking alternatives clearly dominate.",
        "required_evidence": [
            "Is the prior spend already irreversible regardless of the next decision?",
            "Would the team reject the project today if evaluating only future costs and benefits?",
        ],
        "route_groups": [
            ["sunk cost", "concorde", "already spent", "already burned", "irreversible", "沉没成本"],
            ["double down", "keep funding", "refuses to cancel", "99% of gamblers", "继续加码"],
        ],
    },
}


CONFUSABLE_PAIR_DEFS: list[tuple[str, str, str, str, str, str, str]] = [
    (
        "B72", "B22",
        "Identical local copies or digital artifacts suddenly lose practical value.",
        "Local copies remain intact at unchanged volume, failing immediately when an upstream root key, DRM server, or authority is revoked and recovering if restored.",
        "Massive volume of near-identical clones ('AI slop') floods channels, collapsing value through crowding and fatigue without any upstream revocation switch.",
        "Did intact artifacts stop working because upstream root authority/auth was revoked (B72), or because mass clones flooded the channel (B22)?",
        "Did value collapse from channel oversupply and AI-slop saturation (B22), or from an upstream kill-switch revoking authority (B72)?",
    ),
    (
        "B66", "B67",
        "A critic or speaker blocks debate using an asymmetric rhetorical defense.",
        "Any denial or defense by the accused is explicitly counted as further proof of guilt, removing any possible falsification path.",
        "Speaker pushes a controversial claim (bailey), retreats to a trivial truism (motte) under pushback, and resumes the aggressive claim later.",
        "Is the target's denial itself treated as proof of guilt (B66 Kafka Trap), or is the speaker retreating to a safe truism when challenged (B67 Motte-and-Bailey)?",
        "Is the speaker oscillating between an aggressive claim and a safe truism (B67), or making denial itself count as guilt (B66)?",
    ),
    (
        "B37a", "B46",
        "One actor keeps upside while expecting not to bear downside loss.",
        "Contract or entity split keeps upfront cashflow inside while shifting refund/default liability to a shell or counterparty at unchanged risk scale.",
        "A credible external bailout or safety net ('too big to fail') induces the protected actor to expand leverage or risk-taking before loss occurs.",
        "Did liability move via static entity/contract separation (B37a), or did an expected bailout induce larger ex-ante risk-taking (B46)?",
        "Did risk exposure expand because of a safety net (B46), or was existing liability statically shifted onto a shell/supplier (B37a)?",
    ),
    (
        "B4a5", "B4a3",
        "Polite, harmless everyday phrasing replaces blunt language.",
        "Literal wording stays deniable to outsiders while specific insiders decode an actionable warning, hostility, or sanction.",
        "Openly visible bad news (layoffs, explosions, pay cuts) is merely rebranded with softer corporate euphemisms without an insider-only operational command.",
        "Are insiders decoding a hidden actionable threat behind deniable wording (B4a5), or is public bad news merely softened with PR jargon (B4a3)?",
        "Is this purely cosmetic PR softening of visible bad news (B4a3), or a coded escalation signal decoded by insiders (B4a5)?",
    ),
    (
        "B47", "B48",
        "A policy or budget intervention backfires and worsens public outcomes.",
        "Per-unit bounty or KPI induces actors to deliberately manufacture or multiply the counted problem for reward.",
        "Facing budget cuts, an agency intentionally cuts its highest-visibility public service first to provoke backlash and restore funding.",
        "Are actors manufacturing more problems to collect a per-unit reward (B47 Cobra Effect), or strategically cutting visible services to resist budget cuts (B48)?",
        "Is the agency staging high-visibility pain to reverse a budget cut (B48), or are people farming a perverse per-unit bounty (B47)?",
    ),
    (
        "B75", "B21",
        "A compelling headline statistic misleads decision-makers about true odds.",
        "Known sensitivity, false-positive rate, and low base rate mathematically force false alarms to outnumber true hits (fp > tp).",
        "Failed or non-returning observations are missing from the sample entirely, skewing inference toward visible survivors.",
        "Are false alarms mathematically swamping true hits due to low prevalence (B75), or are failed observations absent from the dataset altogether (B21)?",
        "Is the denominator missing silent failures (B21 Survivorship Bias), or are complete screening rates producing fp > tp under low base rate (B75)?",
    ),
    (
        "B76", "B74",
        "An aggregate summary statistic distorts reality across subgroups.",
        "Every stratified subgroup points in the exact same direction, yet unequal subgroup weights flip the pooled rate to the opposite direction.",
        "A single global average is used as a design target across heterogeneous individuals, fitting almost nobody without requiring a rate-direction flip.",
        "Does pooling unequal strata literally reverse a consistent within-stratum winner (B76), or does designing for a single mean misfit individual users (B74)?",
        "Is a one-size-fits-all mean misfitting individuals (B74), or are stratified win rates reversing direction when pooled (B76)?",
    ),
    (
        "B19", "B22",
        "Average quality in a market or channel deteriorates noticeably.",
        "Hidden quality asymmetry causes buyers to pay average prices, driving genuine high-quality sellers to exit.",
        "Cheap near-identical clones flood open distribution channels, crowding out originals via sheer supply saturation even when copies are visibly derivative.",
        "Are high-quality sellers exiting because buyers cannot verify quality (B19 Market for Lemons), or are visible clones flooding channels via volume saturation (B22)?",
        "Is value eroding due to volume saturation from mass clones (B22), or hidden-quality adverse selection driving good sellers out (B19)?",
    ),
    (
        "B37a", "B17b",
        "Legal names and operational reality diverge in a business structure.",
        "Evidence specifically shows upfront cashflow stays in one entity while refund or default liability is assigned to another.",
        "Evidence shows the named front entity has no real operational or financial control, acting as a nominal shell for a backstage controller.",
        "Does the evidence show payment-vs-refund split (B37a), or a backstage controller operating behind a powerless front entity (B17b)?",
        "Is the front entity merely a powerless nominal shell (B17b), or specifically a liability sink separated from upfront cash collection (B37a)?",
    ),
]


EVOLVES_DEFS: list[dict[str, Any]] = [
    # --- Core -> D7 Bridges ---
    {
        "from_id": "B22", "to_id": "B71", "prob": 0.32,
        "condition_id": "clones_replace_fresh_training_source",
        "trigger": "Mass-produced AI slop clones crowd out fresh human originals and get recursively re-ingested into the next training generation (Habsburg AI).",
        "evidence_note": "Check share of synthetic/cloned data in incoming training or content pipelines.",
        "origin": "core_to_d7_bridge",
    },
    {
        "from_id": "B46", "to_id": "B78", "prob": 0.30,
        "condition_id": "bailout_leverage_meets_absorbing_ruin",
        "trigger": "Bailout-induced leverage pushes position sizing into a multiplicative tail regime where a single shock hits an absorbing zero.",
        "evidence_note": "Check leverage ratio, margin-call liquidation threshold, and complete tail-event probabilities.",
        "origin": "core_to_d7_bridge",
    },
    {
        "from_id": "B21", "to_id": "B75", "prob": 0.25,
        "condition_id": "missing_denominator_distorts_base_rate",
        "trigger": "Ignoring silent non-events inflates perceived prevalence and leads operators to trust high-sensitivity alerts despite low true base rate.",
        "evidence_note": "Verify true population prevalence alongside screening sensitivity and false-positive rate.",
        "origin": "core_to_d7_bridge",
    },
    {
        "from_id": "B74", "to_id": "B76", "prob": 0.28,
        "condition_id": "global_mean_masks_stratum_reversal",
        "trigger": "Relying on an unstratified global average across unequal cohorts conceals opposite performance inside every individual stratum.",
        "evidence_note": "Disaggregate outcomes by confounding cohort weights before comparing overall rates.",
        "origin": "core_to_d7_bridge",
    },
    # --- D7 Outgoing & Internal Edges ---
    {
        "from_id": "B71", "to_id": "B52", "prob": 0.35,
        "condition_id": "self_cannibalization_locks_incumbent",
        "trigger": "Cutting off external fresh input collapses variance and locks the incumbent into stale legacy templates.",
        "evidence_note": "Audit external exploration share vs internal reuse metrics (extra_bridges.json B71->B52).",
        "origin": "abstract-map-v2/web_sandbox/extra_bridges.json",
    },
    {
        "from_id": "B71", "to_id": "B22", "prob": 0.35,
        "condition_id": "template_self_copying_floods_channel",
        "trigger": "Recursive self-copying drives marginal production cost toward zero and floods distribution channels with near-identical clones.",
        "evidence_note": "Measure duplicate ratio and cross-generation entropy drop (extra_bridges.json B71->B22).",
        "origin": "abstract-map-v2/web_sandbox/extra_bridges.json",
    },
    {
        "from_id": "B72", "to_id": "B17b", "prob": 0.40,
        "condition_id": "revoked_authority_exposes_nominal_shell",
        "trigger": "When upstream signing or licensing authority is withdrawn, the front-stage entity is exposed as an empty shell unable to deliver.",
        "evidence_note": "Verify whether operational credentials remain independently valid if parent withdraws consent.",
        "origin": "abstract-map-v2/web_sandbox/extra_bridges.json",
    },
    {
        "from_id": "B72", "to_id": "B31b", "prob": 0.25,
        "condition_id": "invalidated_artifacts_become_empty_theater",
        "trigger": "After upstream authority revokes validity, continuing to display intact badges or certificates turns compliance into pure theater.",
        "evidence_note": "Test live cryptographic or registry validation rather than checking static documents.",
        "origin": "abstract-map-v2/web_sandbox/extra_bridges.json",
    },
    {
        "from_id": "B74", "to_id": "B19", "prob": 0.30,
        "condition_id": "average_pricing_drives_quality_exit",
        "trigger": "Applying one average price or standard to heterogeneous quality tiers drives top performers out of the market.",
        "evidence_note": "Compare churn rates of high-tier vs low-tier participants under uniform pricing.",
        "origin": "abstract-map-v2/web_sandbox/extra_bridges.json",
    },
    {
        "from_id": "B75", "to_id": "B31b", "prob": 0.35,
        "condition_id": "false_alarm_flood_creates_audit_theater",
        "trigger": "A screening pipeline swamped by false positives pushes reviewers into rubber-stamping queues just to clear ticket backlogs.",
        "evidence_note": "Check positive predictive value (PPV) alongside actual investigation depth per alert.",
        "origin": "abstract-map-v2/web_sandbox/extra_bridges.json",
    },
    {
        "from_id": "B76", "to_id": "B67", "prob": 0.30,
        "condition_id": "pooled_vs_stratum_cherry_picking",
        "trigger": "Advocates cite the favorable pooled headline aggressively and retreat to 'we only reported official totals' when stratified data contradicts it.",
        "evidence_note": "Request both stratified and pooled tables side-by-side.",
        "origin": "abstract-map-v2/web_sandbox/extra_bridges.json",
    },
    {
        "from_id": "B78", "to_id": "B37a", "prob": 0.45,
        "condition_id": "ruin_tail_externalized_onto_counterparty",
        "trigger": "An actor facing an absorbing-zero tail risk structures entities so it keeps pre-ruin carry while shifting blow-up losses to counterparties.",
        "evidence_note": "Inspect entity isolation, collateral haircuts, and recourse clauses under tail default.",
        "origin": "abstract-map-v2/web_sandbox/extra_bridges.json",
    },
    {
        "from_id": "B78", "to_id": "B62", "prob": 0.30,
        "condition_id": "gamblers_escalation_after_drawdown",
        "trigger": "After multiplicative drawdown erodes capital, managers double down to recover prior sunk losses instead of capping exposure.",
        "evidence_note": "Check whether position size increased following consecutive losses.",
        "origin": "abstract-map-v2/web_sandbox/extra_bridges.json",
    },
    # --- Curated Core Edges ---
    {
        "from_id": "B47", "to_id": "B48", "prob": 0.36,
        "condition_id": "bounty_cancellation_provokes_visible_retaliation",
        "trigger": "When management slashes funding or cancels a gamed incentive program, entrenched operators retaliate by cutting the most visible public service first.",
        "evidence_note": "Compare overhead cuts vs frontline service cuts immediately after incentive reform (bridge_chains.json:5575).",
        "origin": "abstract-map-v2/abstract_map/data/bridge_chains.json",
    },
    {
        "from_id": "B47", "to_id": "B31b", "prob": 0.34,
        "condition_id": "gamed_kpi_becomes_compliance_theater",
        "trigger": "Perverse per-unit rewards shift effort from real outcomes to generating auditable artifacts that satisfy the scorecard.",
        "evidence_note": "Audit real end-user outcome metrics against internal KPI completion counts.",
        "origin": "abstract-map-v2/abstract_map/data/bridge_chains.json",
    },
    {
        "from_id": "B19", "to_id": "B20", "prob": 0.35,
        "condition_id": "adverse_selection_exhausts_market_trust",
        "trigger": "As high-quality sellers exit a lemons market, remaining bad actors exhaust shared buyer trust across the entire platform.",
        "evidence_note": "Track repeat buyer retention and verification escrow adoption.",
        "origin": "abstract-map-v2/abstract_map/data/bridge_chains.json",
    },
    {
        "from_id": "B21", "to_id": "B20", "prob": 0.30,
        "condition_id": "winner_illusion_triggers_crowded_commons",
        "trigger": "Visible survivor wins lure waves of late entrants into the same channel until congestion exhausts shared returns.",
        "evidence_note": "Compare entrant growth rate against median participant survival rate (bridge_chains.json CH-C2).",
        "origin": "abstract-map-v2/abstract_map/data/bridge_chains.json",
    },
    {
        "from_id": "B37a", "to_id": "B17b", "prob": 0.35,
        "condition_id": "risk_shift_spawns_nominal_shell",
        "trigger": "Entity creates thinly capitalized nominal subsidiaries or project shells to separate upfront collection from refund liability.",
        "evidence_note": "Check beneficial ownership, registered capital, and cash-sweep agreements.",
        "origin": "abstract-map-v2/abstract_map/data/bridge_chains.json",
    },
    {
        "from_id": "B37a", "to_id": "B20", "prob": 0.28,
        "condition_id": "uncompensated_defaults_drain_ecosystem_trust",
        "trigger": "Repeated uncompensated losses shifted onto suppliers or buyers cause counterparties to withdraw credit or exit the channel.",
        "evidence_note": "Check dispute history and demands for bank guarantees or escrow.",
        "origin": "abstract-map-v2/abstract_map/data/bridge_chains.json",
    },
    {
        "from_id": "B4a5", "to_id": "B72", "prob": 0.28,
        "condition_id": "ignored_coded_warning_triggers_revocation",
        "trigger": "When an insider-decoded polite warning goes unheeded, upstream authority revokes API keys, certificates, or platform access.",
        "evidence_note": "Audit dependencies on counterparty-controlled credentials immediately on coded escalation.",
        "origin": "abstract-map-v2/abstract_map/data/bridge_chains.json",
    },
    {
        "from_id": "B66", "to_id": "B4a3", "prob": 0.25,
        "condition_id": "unfalsifiable_label_masks_sanction",
        "trigger": "Once an unfalsifiable accusation silences pushback, punitive actions are rebranded in polite compliance vocabulary.",
        "evidence_note": "Separate objective conduct evidence from ideological or circular labels.",
        "origin": "abstract-map-v2/abstract_map/data/bridge_chains.json",
    },
    {
        "from_id": "B62", "to_id": "B52", "prob": 0.30,
        "condition_id": "sunk_investment_reinforces_legacy_lockin",
        "trigger": "Defending past irreversible capital expenditure prevents leadership from reallocating budget to a disruptive replacement.",
        "evidence_note": "Evaluate forward ROI strictly excluding historical write-offs.",
        "origin": "abstract-map-v2/abstract_map/data/bridge_chains.json",
    },
]


# 100% English-context meme-backed & verifiable real-world cases covering ALL 22/22 mechanisms
CASE_OVERLAYS: list[dict[str, str]] = [
    # --- B71: Habsburg AI + Nature Model Collapse ---
    {
        "card_id": "EX-01", "mechanism_id": "B71", "domain_tag": "ai_meme",
        "title": "Habsburg AI & Nature Model Collapse (Shumailov et al., 2024)",
        "raw_text": "Dubbed 'Habsburg AI' across tech Twitter/HN (coined by Jathan Sadowski) and proven in Shumailov et al. (Nature, 2024): recursively training models on their own synthetic AI slop while cutting off fresh human data causes rare tail knowledge to vanish until generations collapse into inbred gibberish.",
        "fact": "Recursive self-training on synthetic outputs without fresh human data destroyed tail diversity.",
        "trigger_condition": "Pipeline recursively consumes its own synthetic outputs while fresh external ground-truth input is cut off.",
        "outcome_or_verdict": "Model collapsed into degenerate repetition within generations.",
        "changed_clause": "Preserve verified external human ground-truth ratio and enforce hard filtering before recursive reuse.",
    },
    # --- B72: DigiNotar + Ubisoft "The Crew" Kill-Switch Meme ---
    {
        "card_id": "EX-02", "mechanism_id": "B72", "domain_tag": "cybersecurity",
        "title": "DigiNotar Root CA Revocation (2011)",
        "raw_text": "After Dutch CA DigiNotar was breached in 2011, Google, Mozilla, and Microsoft removed DigiNotar from browser root trust stores. Legitimate Dutch government certificates stayed byte-for-byte intact and cryptographically valid, yet failed across the entire web overnight.",
        "fact": "Byte-for-byte intact certificates failed instantly once upstream browser root trust was revoked.",
        "trigger_condition": "Artifacts remain intact with unchanged count, yet depend on a revocable upstream root authority.",
        "outcome_or_verdict": "Total overnight invalidation and bankruptcy despite intact local copies.",
        "changed_clause": "Audit single-point upstream trust roots and maintain tested failover signers.",
    },
    {
        "card_id": "MEME-B72-CREW", "mechanism_id": "B72", "domain_tag": "gaming_tech_meme",
        "title": "Ubisoft 'The Crew' Server Kill-Switch ('Get Comfortable Not Owning Your Games')",
        "raw_text": "Viral 2024 gaming meme: players who paid for Ubisoft's 'The Crew' still had every gigabyte intact on their discs and hard drives, but when Ubisoft pulled the central authentication server and revoked licenses, millions of intact copies turned into coasters overnight—sparking the Stop Killing Games movement.",
        "fact": "Intact local game files became unplayable bricks solely because upstream auth servers were shut off.",
        "trigger_condition": "Local copy integrity is unchanged while an upstream DRM or auth server acts as a remote kill-switch.",
        "outcome_or_verdict": "Paid copies died simultaneously without file corruption or market oversupply.",
        "changed_clause": "Require offline fallback mode or independent local verification before relying on vendor-hosted auth.",
    },
    # --- B74: USAF Zero Average Pilots + Bill Gates Walks Into a Bar ---
    {
        "card_id": "EX-04", "mechanism_id": "B74", "domain_tag": "stats_meme",
        "title": "1952 USAF Zero Average Pilots & 'Bill Gates Walks Into a Bar'",
        "raw_text": "Like the classic stats meme 'When Bill Gates walks into a bar, the average patron becomes a millionaire', Gilbert Daniels's 1952 study of 4,063 US Air Force pilots showed exactly 0 out of 4,063 fit a cockpit built for the 10-dimension 'average pilot'—designing for the global mean literally fit nobody.",
        "fact": "0 of 4,063 pilots matched the 10-dimension population average cockpit specification.",
        "trigger_condition": "A fixed one-size design targets the global mean across heterogeneous individuals.",
        "outcome_or_verdict": "Replaced fixed average cockpits with adjustable seats, pedals, and helmets.",
        "changed_clause": "Design for adjustable ranges or stratified segments instead of population averages.",
    },
    # --- B75: Harvard Medical Base-Rate Fallacy ---
    {
        "card_id": "EX-05", "mechanism_id": "B75", "domain_tag": "medicine_stats",
        "title": "The 99%-Accurate Rare Disease Trap (Harvard Medical School, NEJM 1978)",
        "raw_text": "One of the most famous Bayes traps in rationalist and data-science lore: at 1-in-1,000 prevalence, a test with 100% sensitivity and 5% false-positive rate flags ~50 healthy people for every 1 truly sick person (PPV ~1.96%), yet nearly half of surveyed Harvard clinicians guessed 95%.",
        "fact": "With 0.1% prevalence and 5% FPR, ~50 false alarms swamp 1 true positive (PPV < 2%).",
        "trigger_condition": "Low base rate combined with non-zero false-positive rate produces fp > tp.",
        "outcome_or_verdict": "High-accuracy screening still yields mostly false alarms without confirmatory testing.",
        "changed_clause": "Compute exact tp vs fp counts and require orthogonal confirmation before acting on rare-event alerts.",
    },
    # --- B76: UC Berkeley Simpson's Paradox ---
    {
        "card_id": "EX-06", "mechanism_id": "B76", "domain_tag": "statistics",
        "title": "1973 UC Berkeley Admissions Reversal (Classic Simpson's Paradox)",
        "raw_text": "The iconic data-science chart reversal: overall UC Berkeley graduate admission rates favored men (44% vs 35%), yet inside individual departments women were admitted at equal or higher rates (e.g., Dept A 82.4% vs 62.1%, Dept F 7.0% vs 5.9%) because application volumes differed sharply by department.",
        "fact": "Department-level rates favored women, yet unequal department application weights reversed the pooled headline.",
        "trigger_condition": "Subgroup win rates point one way while confounding subgroup weights flip the pooled average.",
        "outcome_or_verdict": "Pooled headline metric inverted the within-stratum conclusion.",
        "changed_clause": "Always audit stratified subgroup denominators before drawing causal claims from pooled rates.",
    },
    # --- B78: LTCM + Picking Up Pennies in Front of a Steamroller ---
    {
        "card_id": "EX-08", "mechanism_id": "B78", "domain_tag": "finance_meme",
        "title": "LTCM 1998 & 'Picking Up Pennies in Front of a Steamroller'",
        "raw_text": "Immortalized by the Wall Street meme 'picking up pennies in front of a steamroller' (and Russian Roulette): Nobel-backed LTCM ran >25x leveraged trades with positive ensemble expected returns until the 1998 Russian default hit an absorbing ruin barrier, wiping out $4.6B in months.",
        "fact": "Positive expected ensemble return coexisted with an absorbing liquidation barrier under extreme leverage.",
        "trigger_condition": "Repeated multiplicative bets carry a positive-probability absorbing zero (mult=0) or negative geometric drift.",
        "outcome_or_verdict": "Single tail event caused irreversible ruin despite winning most normal cycles.",
        "changed_clause": "Cap position sizing below absorbing liquidation thresholds and verify full probability conservation (sum=1).",
    },
    # --- B4a5: Per My Last Email / PIP Dog-Whistle Meme ---
    {
        "card_id": "MEME-B4A5-EMAIL", "mechanism_id": "B4a5", "domain_tag": "workplace_meme",
        "title": "'Per My Last Email' & 'Putting You on a PIP for Career Alignment'",
        "raw_text": "Iconic English corporate dog-whistle memes: to an outsider, 'Per my last email' or 'a Performance Improvement Plan to align your career growth' sounds polite and supportive; to any corporate insider, it decodes unmistakably as 'I already told you twice' or 'start updating your résumé—termination is 30 days away.'",
        "fact": "Literally polite corporate phrasing encodes an unmistakable adversarial warning or termination signal to insiders.",
        "trigger_condition": "Harmless deniable wording during active workplace or vendor tension signals concrete sanction to insiders.",
        "outcome_or_verdict": "Targets who read only the literal polite surface miss the window to prepare or preserve records.",
        "changed_clause": "Treat coded escalation phrases during active disputes as formal risk/preservation triggers.",
    },
    # --- B4a3: Promoting Employees to Customers / SpaceX RUD ---
    {
        "card_id": "MEME-B4A3-RUD", "mechanism_id": "B4a3", "domain_tag": "tech_corporate_meme",
        "title": "'Promoting Employees to Customers' & SpaceX 'Rapid Unscheduled Disassembly'",
        "raw_text": "Beloved English tech/corporate euphemism memes: SpaceX calling a rocket explosion a 'Rapid Unscheduled Disassembly (RUD)' and HR memos calling mass layoffs 'rightsizing' or 'graduating talent / promoting employees to customers'—openly visible bad news dressed up in polite jargon with no secret insider code.",
        "fact": "Openly visible negative events (layoffs, rocket explosions) are merely renamed with upbeat PR jargon.",
        "trigger_condition": "Already-public negative reality is softened rhetorically without encoding a secret insider command.",
        "outcome_or_verdict": "Cosmetic reframing lowers immediate outrage without changing the underlying loss.",
        "changed_clause": "Translate corporate euphemisms back into concrete headcount, cash, or defect numbers before evaluating.",
    },
    # --- B66: Kafka Trap & Salem Witch Dunking Test ---
    {
        "card_id": "GD5-05", "mechanism_id": "B66", "domain_tag": "rhetoric_meme",
        "title": "The Kafka Trap & Salem Witch Dunking Test ('If She Drowns, She's Innocent')",
        "raw_text": "Popularized by Eric S. Raymond and the Monty Python / Salem witch-trial dunking meme (float = witch, drown = innocent): a Kafka Trap frames an accusation so that denying it or asking for evidence is treated as further proof of guilt ('your defensiveness proves you're guilty'), eliminating any falsification path.",
        "fact": "The accusation counts the target's denial itself as confirming evidence.",
        "trigger_condition": "Claim has no falsification criterion and treats disagreement or defense as proof of the claim.",
        "outcome_or_verdict": "Collapses good-faith inquiry into forced confession.",
        "changed_clause": "Demand an explicit falsification condition before engaging with any accusation.",
    },
    # --- B67: Motte-and-Bailey & "It's Just a Prank, Bro!" ---
    {
        "card_id": "GD5-08", "mechanism_id": "B67", "domain_tag": "rhetoric_meme",
        "title": "Motte-and-Bailey & 'It's Just a Prank, Bro!' / 'Just Asking Questions'",
        "raw_text": "Named by philosopher Nicholas Shackel and echoed across internet memes like 'It's just a prank, bro!' and 'I'm just asking questions (JAQing off)': push an aggressive, lucrative claim (the bailey) to fans, retreat to a harmless truism (the motte) under scrutiny, then resume the extreme claim once critics leave.",
        "fact": "Speaker conflates a controversial claim with a safe truism to evade burden of proof.",
        "trigger_condition": "Bold claim shrinks to an obvious truism under challenge, then re-expands afterward.",
        "outcome_or_verdict": "Deflects criticism without substantiating the actual contested claim.",
        "changed_clause": "Pin down which exact claim (strong bailey vs weak motte) is being defended and hold it fixed.",
    },
    # --- B37a: Privatize the Gains, Socialize the Losses (WeWork LLC Shell) ---
    {
        "card_id": "MEME-B37A-WEWORK", "mechanism_id": "B37a", "domain_tag": "finance_contracts",
        "title": "'Privatize the Gains, Socialize the Losses' (Parent Brand vs Empty Lease LLC)",
        "raw_text": "Classic business/finance trope seen in sub-lease operators like WeWork's single-purpose building LLCs: the parent brand sweeps upfront fees and management margins into headquarters while isolating long-term lease or refund obligations inside thinly capitalized local LLC shells that can walk away on default.",
        "fact": "Parent swept upfront cash while thinly capitalized single-purpose LLCs alone bore refund/lease liability.",
        "trigger_condition": "Payment recipient entity differs from refund obligor entity with no parent guarantee or escrow.",
        "outcome_or_verdict": "Counterparties lost unreturned prepayments when the local shell defaulted.",
        "changed_clause": "Require joint parent guarantee or third-party escrow whenever collection != refund entity.",
    },
    # --- B46: Too Big to Fail / 2008 Bank Bailout Meme ---
    {
        "card_id": "MEME-B46-TBTF", "mechanism_id": "B46", "domain_tag": "finance_meme",
        "title": "'Too Big to Fail' (2008 Bailout Moral Hazard: Heads I Win, Tails Taxpayers Lose)",
        "raw_text": "The defining 2008 financial-crisis meme ('Heads I win, tails taxpayers bail me out'): when major institutions believed an implicit government safety net would absorb catastrophic losses, they expanded leverage and subprime risk exposure far beyond what they would have risked without a bailout backstop.",
        "fact": "Expected external bailout protection induced visibly larger ex-ante leverage and reckless risk-taking.",
        "trigger_condition": "A credible third-party backstop shields an actor from downside and precedes higher risk exposure.",
        "outcome_or_verdict": "Systemic risk ballooned before the crash because downside penalties were removed.",
        "changed_clause": "Audit whether a guarantee or safety net is incentivizing larger leverage before losses occur.",
    },
    # --- B17b: Three Kids in a Trench Coat / Shell LLC Frontman ---
    {
        "card_id": "MEME-B17B-TRENCHCOAT", "mechanism_id": "B17b", "domain_tag": "corporate_meme",
        "title": "'Three Kids in a Trench Coat' (Nominal Shell Frontman vs Backstage Controller)",
        "raw_text": "Like the 'Vincent Adultman / three kids in a trench coat' meme applied to corporate deals: a nominal front-stage contractor or brand shell signs the paperwork while holding zero staff, bank control, or decision authority—an undisclosed backstage operator actually pulls every lever.",
        "fact": "Named front-stage counterparty lacked real operational control while a backstage actor controlled funds and execution.",
        "trigger_condition": "Front entity holds the legal nameplate while an undisclosed actor directs cash and operations.",
        "outcome_or_verdict": "Enforcement against the nominal frontman failed because real control lived elsewhere.",
        "changed_clause": "Verify beneficial ownership, bank signatories, and operational control before signing.",
    },
    # --- B19: Akerlof's Market for Lemons ---
    {
        "card_id": "ST-X3", "mechanism_id": "B19", "domain_tag": "economics",
        "title": "Akerlof's Market for Lemons (1970 — Why 'a Lemon' Entered Everyday English)",
        "raw_text": "In George Akerlof's Nobel-winning used-car model, buyers cannot verify which cars are reliable ('peaches') vs defective ('lemons'), so they only offer average prices. Good sellers refuse the discount and exit, leaving only lemons—the exact reason buying an untested GPU on Craigslist collapses without escrow.",
        "fact": "Quality opacity causes average pricing that drives high-quality sellers out of the market.",
        "trigger_condition": "Sellers hold private quality information that buyers cannot cheaply verify pre-purchase.",
        "outcome_or_verdict": "Market shrinks to low-quality offerings unless warranties, escrow, or third-party inspection exist.",
        "changed_clause": "Introduce verifiable pre-purchase inspection, warranties, or escrow holdbacks.",
    },
    # --- B20: Tragedy of the Commons ---
    {
        "card_id": "ST-G1", "mechanism_id": "B20", "domain_tag": "governance_meme",
        "title": "Hardin's Tragedy of the Commons (Why Shared Pastures & Office Fridges Collapse)",
        "raw_text": "From Garrett Hardin's 1968 open pasture to the universal workplace meme of the unmonitored office fridge or spam-flooded Slack channel: every actor captures 100% of private extraction while splitting the mess across everyone, exhausting the shared commons for all.",
        "fact": "Private gain plus socialized depletion cost drives rational actors to exhaust a shared resource.",
        "trigger_condition": "Open-access shared resource lacks quota enforcement or per-user depletion pricing.",
        "outcome_or_verdict": "Collective collapse of the shared commons.",
        "changed_clause": "Assign explicit quotas, usage pricing, or accountable stewardship rights.",
    },
    # --- B21: WWII Red-Dot Bomber Plane Meme ---
    {
        "card_id": "ST-S1", "mechanism_id": "B21", "domain_tag": "internet_meme",
        "title": "The WWII Red-Dot Bomber Plane Meme (Abraham Wald, 1943)",
        "raw_text": "Arguably the #1 most-posted engineering/rationalist meme on the internet: the red-dot diagram of bullet holes on returning WWII bombers. Analysts wanted to armor the red dots; Abraham Wald proved planes hit in the blank engine/cockpit areas never came home—armor the spots with NO dots.",
        "fact": "Returning aircraft excluded the fatal engine/cockpit hits that prevented planes from coming back.",
        "trigger_condition": "Dataset includes only surviving samples while fatal failures disappear from observation.",
        "outcome_or_verdict": "Reinforcing visible hit zones would have wasted armor on non-fatal areas.",
        "changed_clause": "Explicitly enumerate unobserved failure modes and missing denominators before optimizing.",
    },
    # --- B22: AI Slop / Shrimp Jesus Flood ---
    {
        "card_id": "MEME-B22-SLOP", "mechanism_id": "B22", "domain_tag": "internet_meme",
        "title": "'AI Slop' & 'Shrimp Jesus' Flooding Feeds and Amazon Ebook Charts (2024)",
        "raw_text": "The defining 2024–2025 internet meme for industrial clone oversupply: bots flooded Facebook with thousands of bizarre 'Shrimp Jesus' AI-slop images and swamped Amazon Kindle with near-identical AI-generated copycat books, drowning out original creators through sheer channel saturation—no kill-switch needed.",
        "fact": "Mass-produced low-cost clones saturated discovery channels and collapsed organic creator visibility.",
        "trigger_condition": "Clone volume explodes across distribution channels, crowding out originals via saturation and fatigue.",
        "outcome_or_verdict": "Discovery and category trust collapsed even though every original remained intact and authorized.",
        "changed_clause": "Add provenance verification, rate limits, or curated trust graphs to filter clone floods.",
    },
    # --- B31b: Yes Minister Hospital + Security Theater / Could Have Been an Email ---
    {
        "card_id": "SP2-16", "mechanism_id": "B31b", "domain_tag": "workplace_meme",
        "title": "Yes Minister's Zero-Patient Hospital & TSA Security Theater ('This Meeting Could Have Been an Email')",
        "raw_text": "From British satire 'Yes Minister' (St. Edward's Hospital winning efficiency awards with 500 administrators and ZERO patients) to Bruce Schneier's 'Security Theater' and the workplace meme 'This meeting could have been an email': internal checklists turn 100% green while real output drops to zero.",
        "fact": "Internal compliance and hygiene scores hit 100% precisely because real service delivery was zero.",
        "trigger_condition": "Process metrics become decoupled from actual end-user delivery.",
        "outcome_or_verdict": "Perfect audit scores masking total functional failure.",
        "changed_clause": "Pair every compliance KPI with an independent end-user delivery outcome metric.",
    },
    # --- B47: Hanoi Rat Tail + Apple 1982 Bill Atkinson -2000 LOC Lore ---
    {
        "card_id": "GD2-04", "mechanism_id": "B47", "domain_tag": "policy_tech_meme",
        "title": "Hanoi Rat Tail Bounty (1902) & Apple's Bill Atkinson '-2000 Lines of Code' Form (1982)",
        "raw_text": "Classic Cobra Effect pair: in 1902 Hanoi, paying bounties per rat tail caused locals to farm rats; in Hacker News lore, when Apple management asked engineers to report weekly 'Lines of Code Written' in 1982, Lisa/Mac pioneer Bill Atkinson refactored QuickDraw to be faster and 2,000 lines shorter—and famously wrote '-2000' on the form.",
        "fact": "Paying per rat tail or per line of code rewards manufacturing problems and bloat instead of solving them.",
        "trigger_condition": "Bounty or KPI pays directly per counted symptom or proxy unit without verifying end-state quality.",
        "outcome_or_verdict": "Metric-gaming inflated counts while real outcomes worsened.",
        "changed_clause": "Tie rewards to verified end-state reduction rather than raw proxy counts.",
    },
    # --- B48: Washington Monument Syndrome ---
    {
        "card_id": "GD2-07", "mechanism_id": "B48", "domain_tag": "public_policy",
        "title": "Washington Monument Syndrome ('Firemen First' Budget-Cut Playbook, 1969)",
        "raw_text": "When Congress trimmed the National Park Service budget in 1969, NPS director George Hartzog left headquarters overhead untouched and immediately shut down the Washington Monument and Grand Canyon two days a week—sparking instant public outcry that forced lawmakers to restore full funding.",
        "fact": "Facing budget cuts, the agency closed flagship iconic sites first instead of low-visibility overhead.",
        "trigger_condition": "Accountability or budget pressure leads an agency to cut its most painful public-facing service first.",
        "outcome_or_verdict": "Public outcry forced lawmakers to restore the budget.",
        "changed_clause": "Require itemized overhead vs frontline service accounting when evaluating budget-cut impact.",
    },
    # --- B52: Kodak & Blockbuster Passing on Netflix ---
    {
        "card_id": "GD2-19", "mechanism_id": "B52", "domain_tag": "strategy_meme",
        "title": "Kodak Shelving Its Own 1975 Digital Camera & Blockbuster Passing on Netflix for $50M",
        "raw_text": "Twin Silicon Valley cautionary memes: Kodak invented the first digital camera in 1975 but buried it to protect film margins; Blockbuster laughed Netflix out of the room for $50M in 2000 to protect late-fee revenue. Both filed for bankruptcy after entrants scaled the disruptive model.",
        "fact": "Incumbents suppressed or passed on disruptive tech to avoid cannibalizing high-margin legacy revenue.",
        "trigger_condition": "Incumbent evaluates disruptive innovation by whether it cannibalizes current flagship profit.",
        "outcome_or_verdict": "Lost market leadership and filed for bankruptcy despite early access to the new paradigm.",
        "changed_clause": "Ring-fence disruptive R&D with separate P&L and customer metrics.",
    },
    # --- B62: Concorde Fallacy + 99% of Gamblers Quit Meme ---
    {
        "card_id": "GD4-20", "mechanism_id": "B62", "domain_tag": "internet_meme",
        "title": "Concorde Fallacy & '99% of Gamblers Quit Right Before They Hit Big'",
        "raw_text": "Echoed in the ironic internet meme '99% of gamblers quit right before hitting it big': long after forecasts proved the supersonic Concorde would never break even, UK and French governments kept pouring billions into it solely because billions had already been irreversibly spent.",
        "fact": "Irreversible past spending drove continued funding despite negative forward economics.",
        "trigger_condition": "Decision-makers justify new spend by pointing to past irreversible expenditure.",
        "outcome_or_verdict": "Billions more lost before commercial retirement.",
        "changed_clause": "Mandate zero-based forward-only continuation reviews with pre-committed kill thresholds.",
    },
]


def load_abstract_map_cards(source_repo: Path) -> dict[str, dict[str, Any]]:
    """Load all active cards from abstract-map-v2 (fixing system_cards.jsonl `irony` key)."""
    cards: dict[str, dict[str, Any]] = {}

    status_path = source_repo / "abstract_map" / "data" / "card_status.json"
    deprecated_ids: set[str] = set()
    pending_ids: set[str] = set()
    if status_path.is_file():
        st_doc = json.loads(status_path.read_text(encoding="utf-8-sig"))
        for cid, info in (st_doc.get("cards") or st_doc).items():
            if isinstance(info, dict):
                st = str(info.get("status") or "").lower()
                if st == "deprecated":
                    deprecated_ids.add(cid)
                elif st == "pending":
                    pending_ids.add(cid)

    for p_str in sorted(glob.glob(str(source_repo / "*.jsonl"))):
        p = Path(p_str)
        for line in p.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                c = json.loads(line)
            except Exception:
                continue
            cid = str(c.get("id") or "").strip()
            if not cid or cid in EXCLUDED_CARD_IDS or cid in deprecated_ids or cid in pending_ids:
                continue
            if str(c.get("bridge") or "").strip() == "BOUND":
                continue
            c["irony_slot"] = str(c.get("irony_slot") or c.get("irony") or "").strip()
            c["_origin_file"] = p.name
            cards[cid] = c

    extra_path = source_repo / "web_sandbox" / "extra_bridges.json"
    if extra_path.is_file():
        extra = json.loads(extra_path.read_text(encoding="utf-8-sig"))
        for cid, c in (extra.get("cards") or {}).items():
            if cid in EXCLUDED_CARD_IDS:
                continue
            item = dict(c)
            item["irony_slot"] = str(item.get("irony_slot") or item.get("irony") or "").strip()
            item["_origin_file"] = "web_sandbox/extra_bridges.json"
            cards[cid] = item

    return cards


def build_dlc_pack(source_repo: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    bridges_raw = json.loads((source_repo / "abstract_map" / "data" / "bridges.json").read_text(encoding="utf-8-sig"))
    bnames_raw = json.loads((source_repo / "audit_v1" / "bridge_names.json").read_text(encoding="utf-8-sig")).get("bridges", {})
    extra_raw = json.loads((source_repo / "web_sandbox" / "extra_bridges.json").read_text(encoding="utf-8-sig"))
    axioms_spec = json.loads((source_repo / "lean_proto" / "axioms_spec.json").read_text(encoding="utf-8-sig")).get("axioms", {})
    source_cards = load_abstract_map_cards(source_repo)

    valid_source_bridges = set(bridges_raw.keys()) | set((extra_raw.get("bridges") or {}).keys())
    mechanisms: list[dict[str, Any]] = []
    for mid, overlay in MECHANISM_OVERLAY.items():
        if mid not in valid_source_bridges:
            raise ValueError(f"Mechanism {mid} not found in abstract-map-v2 source!")
        cn_name = (
            (bnames_raw.get(mid) or {}).get("name")
            or ((extra_raw.get("bridges") or {}).get(mid) or {}).get("name")
            or mid
        )
        mechanisms.append({
            "id": mid,
            "name": overlay["name"],
            "cn_source_name": cn_name,
            "summary": overlay["summary"],
            "required_evidence": list(overlay["required_evidence"]),
            "route_groups": [list(g) for g in overlay["route_groups"]],
        })

    confusable_pairs: list[dict[str, Any]] = []
    for a, b, shared, req_a, req_b, q_ab, q_ba in CONFUSABLE_PAIR_DEFS:
        confusable_pairs.append({
            "source_id": a,
            "target_id": b,
            "shared_surface": shared,
            "source_required_evidence": req_a,
            "target_required_evidence": req_b,
            "separator_question": q_ab,
        })
        confusable_pairs.append({
            "source_id": b,
            "target_id": a,
            "shared_surface": shared,
            "source_required_evidence": req_b,
            "target_required_evidence": req_a,
            "separator_question": q_ba,
        })

    axioms: list[dict[str, Any]] = [
        {
            "id": "B75",
            "mechanism_id": "B75",
            "rule_version": "b75-v1.0",
            "name": "Base-Rate Fallacy / False-Positive Dominance",
            "verifier_kind": "quantitative_screening",
            "implemented": True,
            "lean_def": axioms_spec.get("B75", {}).get("lean_def", "AbstractMap.B75_FalsePositivesDominate"),
            "summary": "Compares exact true-positive count (tp) vs false-positive count (fp); holds when fp > tp.",
            "slots_schema": ["total", "actual_pos", "sensitivity", "fpr"],
        },
        {
            "id": "B76",
            "mechanism_id": "B76",
            "rule_version": "b76-v1.0",
            "name": "Simpson's Reversal",
            "verifier_kind": "quantitative_simpson",
            "implemented": True,
            "lean_def": axioms_spec.get("B76", {}).get("lean_def", "AbstractMap.B76_SimpsonReversal"),
            "summary": "Exact cross-multiplication check for consistent within-stratum direction reversing in pooled rates.",
            "slots_schema": ["a1", "na1", "a2", "na2", "b1", "nb1", "b2", "nb2"],
        },
        {
            "id": "B78",
            "mechanism_id": "B78",
            "rule_version": "b78-v1.0",
            "name": "Discrete Ergodicity Breaking",
            "verifier_kind": "quantitative_gamble",
            "implemented": True,
            "lean_def": axioms_spec.get("B78", {}).get("lean_def", "AbstractMap.B78_DiscreteErgodicityBreaking"),
            "summary": "Checks probability sum = 1, ensemble expectation > 1, and multiplicative time-average decay or absorbing zero.",
            "slots_schema": ["outcomes"],
        },
    ]

    anchored_memories: list[dict[str, Any]] = []
    grounded_count = 0
    for item in CASE_OVERLAYS:
        cid = item["card_id"]
        src_card = source_cards.get(cid)
        if src_card is not None:
            grounded_count += 1
            origin = f"abstract-map-v2://{src_card['_origin_file']}#{cid}"
            evidence_basis = f"Grounded in abstract-map-v2 card {cid} + paired with English cultural/tech reference."
            synthetic_flag = False
        else:
            origin = f"english-meme-canon://{cid.lower()}"
            evidence_basis = f"English tech/internet meme anchor for {item['mechanism_id']} (cultural trope / public event)."
            synthetic_flag = False

        anchored_memories.append({
            "id": cid,
            "mechanism_id": item["mechanism_id"],
            "domain_tag": item["domain_tag"],
            "title": item["title"],
            "raw_text": item["raw_text"],
            "source": origin,
            "fact": item["fact"],
            "trigger_condition": item["trigger_condition"],
            "outcome_or_verdict": item["outcome_or_verdict"],
            "changed_clause": item["changed_clause"],
            "evidence_basis": evidence_basis,
            "synthetic": synthetic_flag,
        })

    covered_mechs = {m["mechanism_id"] for m in anchored_memories}
    missing_cov = sorted(set(MECHANISM_OVERLAY.keys()) - covered_mechs)
    if missing_cov:
        raise ValueError(f"Mechanisms missing anchored case/meme coverage: {missing_cov}")

    pack_doc: dict[str, Any] = {
        "id": "analogy-smokescreen",
        "version": "1.1.0",
        "title": "Cross-Domain Structural Analogy & Smokescreen Detection DLC (English Meme-Backed)",
        "source_repo": "abstract-map-v2@44fa1bf",
        "mechanisms": mechanisms,
        "confusable_pairs": confusable_pairs,
        "evolves_to": EVOLVES_DEFS,
        "axioms": axioms,
        "synthetic_demo_memories": anchored_memories,
    }
    validate_pack(pack_doc)

    stats = {
        "source_cards_scanned": len(source_cards),
        "mechanisms": len(mechanisms),
        "mechanisms_with_memory_coverage": f"{len(covered_mechs)}/{len(mechanisms)}",
        "confusable_edges": len(confusable_pairs),
        "evolves_edges": len(EVOLVES_DEFS),
        "core_to_d7_bridges": sum(1 for e in EVOLVES_DEFS if e.get("origin") == "core_to_d7_bridge"),
        "axioms_implemented": sum(1 for a in axioms if a.get("implemented")),
        "memories_total": len(anchored_memories),
        "memories_grounded_in_abstract_map_v2": grounded_count,
        "memories_english_meme_canon": len(anchored_memories) - grounded_count,
    }
    return pack_doc, stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-repo", type=Path, default=DEFAULT_SOURCE_REPO)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_PATH)
    args = parser.parse_args()

    pack_doc, stats = build_dlc_pack(args.source_repo)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(pack_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"written": str(args.out), "stats": stats}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
