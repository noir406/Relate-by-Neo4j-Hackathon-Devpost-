# -*- coding: utf-8 -*-
"""Service facade wiring store.py, admission.py, recall.py, and verify.py behind /add and /search."""
from __future__ import annotations

from typing import Any

from .admission import admit_memory
from .llm_client import OpenAICompatClient
from .recall import route_candidate_mechanism, search_memory
from .store import RelateMemoryStore
from .verify import verify_b75


class StructMemService:
    def __init__(
        self,
        db_path: str = ":memory:",
        user_id: str = "default",
        include_synthetic_demo: bool = False,
        llm: OpenAICompatClient | None = None,
        run_lean: bool = False,
    ) -> None:
        self.store = RelateMemoryStore(db_path=db_path, user_id=user_id)
        self.store.init_from_seed(include_synthetic_demo=include_synthetic_demo)
        self.llm = llm
        self.run_lean = run_lean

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
            run_lean=self.run_lean,
        )

    def verify(self, rule_id: str, slots: dict[str, Any] | None, input_source: str = "request://verify") -> dict[str, Any]:
        if rule_id == "B75":
            return verify_b75(slots=slots, input_source=input_source, store=self.store, run_lean=self.run_lean)
        return {
            "rule_id": rule_id,
            "status": "NOT_IMPLEMENTED",
            "reason": f"Rule '{rule_id}' is declared in the public seed graph; Milestone 1 implements B75 first.",
            "input_source": input_source,
            "lean_verified": False,
            "lean_witness": None,
        }
