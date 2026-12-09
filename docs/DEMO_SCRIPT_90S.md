# 90-Second Devpost Walkthrough

Start the app before recording. After installing the dependencies, this sequence runs offline and requires no API key.

```bash
python server.py --port 8765 --db :memory: --demo-packs
```

Open http://127.0.0.1:8765 and select **Contract and memory tools**. The three examples in this walkthrough use English contract text and English review labels.

## 0–25 seconds · Follow the money

Select **Run example**. Point to the separate payee and refund obligor, their original quotes, and **Entity Split**. The document is a synthetic purchase agreement.

> "Before releasing an advance, a buyer needs to know who gets the money and who owes a refund. Here, those are two different companies."

## 25–60 seconds · Show what to request next

Select **Partial Contract**. Show **Evidence Missing** and the first item under **What to verify next**, **B37a → B38**. Click the edge to show its two conditions, **New receipts paid earlier obligations** and **Refunds depend on continued receipts**. Point to the separate evidence request for each condition. **B37a → B17b** remains a separate pending check.

> "The schedule puts old and new projects in the same ledger. Relate asks for the records that link individual receipts to refunds. Until a reviewer has that evidence, the trigger stays open."

## 60–80 seconds · Show the safe control

Select **Real US SEC clause (Retained)**. Show the original supply agreement quotes, **Liability Retained**, and the withdrawal of the evolution checks.

> "Here the cited clauses put payment and refund responsibility on the same supplier. The checklist now focuses on the refund terms."

## 80–90 seconds · Show the local graph

Return to **Mechanism graph**. Show the local Relate store and the mechanism pack selector. Close on the repository quickstart.

For a terminal check, run `python review_contract.py data/demo_prepayment_en_partial.txt --lang en --json`. The response has `assessment: insufficient` and lists `B37a → B38` before `B37a → B17b` in `evidence_checks`. Run `python demo_project_pack.py` to reproduce partial confirmation, the same-edge conflict with both source quotes, and the B78 counterfactual with a replacement source.
