# -*- coding: utf-8 -*-
"""Service facade wiring store.py, admission.py, recall.py, and verify.py behind /add and /search."""
from __future__ import annotations

from typing import Any

from .admission import admit_memory
from .llm_client import OpenAICompatClient
from .packs import load_pack
from .recall import route_candidate_mechanism, search_memory
from .store import RelateMemoryStore
from .vectors import TextEmbedder
from .verify import verify_rule


class StructMemService:
    def __init__(
        self,
        db_path: str = ":memory:",
        user_id: str = "default",
        include_synthetic_demo: bool = False,
        llm: OpenAICompatClient | None = None,
        embedder: TextEmbedder | None = None,
        run_lean: bool = False,
        mechanism_pack: str | None = None,
    ) -> None:
        seed = load_pack(mechanism_pack) if mechanism_pack else None
        self.store = RelateMemoryStore(db_path=db_path, user_id=user_id)
        try:
            self.store.init_from_seed(seed, include_synthetic_demo=include_synthetic_demo)
        except Exception:
            self.store.close()
            raise
        self.llm = llm
        self.embedder = embedder
        self.run_lean = run_lean
        if self.embedder is not None:
            self.store.index_mechanism_vectors(self.embedder)

    def close(self) -> None:
        self.store.close()

    def add(self, payload: dict[str, Any]) -> dict[str, Any]:
        data = dict(payload)
        if not data.get("mechanism_id") and not data.get("allow_out_of_graph"):
            hint_text = " ".join(
                str(data.get(k) or "") for k in ("title", "fact", "trigger_condition", "raw_text")
            ).strip()
            if hint_text:
                routed = route_candidate_mechanism(self.store, hint_text, llm=self.llm)
                if routed.get("mechanism_id"):
                    data["mechanism_id"] = routed["mechanism_id"]
        return admit_memory(self.store, data, llm=self.llm)

    def search(
        self,
        query: str,
        mechanism_id: str | None = None,
        axiom_inputs: dict[str, Any] | None = None,
        input_source: str = "request://search",
        target_tier: str = "strong",
        max_next_hops: int = 3,
        condition_evidence: dict[str, Any] | None = None,
        axiom_id: str | None = None,
    ) -> dict[str, Any]:
        return search_memory(
            store=self.store,
            query=query,
            mechanism_id=mechanism_id,
            axiom_inputs=axiom_inputs,
            input_source=input_source,
            target_tier=target_tier,
            max_next_hops=max_next_hops,
            llm=self.llm,
            embedder=self.embedder,
            run_lean=self.run_lean,
            condition_evidence=condition_evidence,
            axiom_id=axiom_id,
        )

    def verify(self, rule_id: str, slots: dict[str, Any] | None, input_source: str = "request://verify") -> dict[str, Any]:
        return verify_rule(self.store, rule_id, slots, input_source, self.run_lean)
