import json
import unittest
from unittest.mock import Mock

from structmem.api import StructMemService
from structmem.prepayment import ASK, FIELDS, extract_facts, review_prepayment


class EnglishContractExtractionTests(unittest.TestCase):
    def test_english_model_prompt_and_verbatim_quote(self):
        text = 'This agreement is by and between Northwind LLC ("Vendor") and Summit Ltd ("Client").\n'
        text += 'The Product Price is payable to Vendor. Vendor shall manufacture the goods.'
        llm = Mock()
        rows = {field: [] for field in FIELDS}
        rows['payment'] = [{'value': 'Northwind LLC', 'quote': 'The Product Price is payable to Vendor.'}]
        rows['delivery'] = [{'value': 'Vendor', 'quote': '供应商应制造货物。'}]
        llm.chat.return_value = (json.dumps(rows), 0, 0)
        facts = extract_facts(text, llm)
        system = llm.chat.call_args.args[0][0]['content']
        self.assertIn('Never translate', system)
        self.assertIn('milestone payment', system)
        self.assertEqual(facts['payment']['value'], 'Northwind LLC')
        self.assertEqual(facts['payment']['sources'], ['deepseek'])
        self.assertEqual(facts['delivery']['value'], 'Northwind LLC')
        self.assertEqual(facts['delivery']['sources'], ['pattern'])

    def test_passive_payee_resolves_collection_agent_and_actual_refunder(self):
        text = (
            'This agreement is by and between Ridge Tools LLC ("Vendor") and Harbor Works Inc. ("Client").\n'
            'The deposit is paid to Collection Agent for the benefit of Vendor.\n'
            'Vendor shall supply the goods. Vendor shall refund the deposit upon non-delivery.'
        )
        facts = extract_facts(text)
        self.assertEqual((facts['payment']['value'], facts['payment']['state']), ('Collection Agent', 'agent'))
        self.assertEqual(facts['delivery']['value'], 'Ridge Tools LLC')
        self.assertEqual(facts['refund']['value'], 'Ridge Tools LLC')

    def test_partial_excerpt_keeps_observed_refund_and_asks_for_delivery(self):
        text = (
            'The advance is payable to the Contractor. The Contractor shall repay the unliquidated advance.\n'
            'The advance shall be secured by a lien in favor of the Government.'
        )
        service = StructMemService(mechanism_pack='project-decisions')
        self.addCleanup(service.close)
        outcome = review_prepayment(service.store, text)
        self.assertEqual(outcome['assessment'], 'insufficient')
        self.assertEqual(outcome['facts']['delivery']['state'], 'missing')
        self.assertEqual(outcome['facts']['refund']['value'], 'The Contractor')
        self.assertEqual(outcome['facts']['backstop']['state'], 'covered')
        self.assertIn(ASK['delivery'], outcome['questions'])
        self.assertNotIn(ASK['refund'], outcome['questions'])
        self.assertNotIn(ASK['backstop'], outcome['questions'])

    def test_backstop_is_directional_in_both_paths(self):
        covered = (
            'The advance is held in escrow until delivery or returned to Buyer if delivery fails.',
            'The special account may be drawn only by checks countersigned by the Purchaser.',
            'The advance payment security is in favor of the Buyer.',
        )
        excluded = (
            'The Buyer shall provide a letter of credit in favor of Carrier.',
            'An advance payment guarantee is payable to Seller to cover the purchase price.',
            'Seller provides a performance guarantee for timely delivery.',
            'For the deposit, Seller opens a special account with its bank.',
        )
        for expected, quotes in ((True, covered), (False, excluded)):
            for quote in quotes:
                with self.subTest(quote=quote):
                    llm = Mock()
                    rows = {field: [] for field in FIELDS}
                    rows['backstop'] = [{'value': quote, 'quote': quote}]
                    llm.chat.return_value = (json.dumps(rows), 0, 0)
                    self.assertEqual(extract_facts(quote)['backstop']['state'] == 'covered', expected)
                    self.assertEqual(extract_facts(quote, llm)['backstop']['state'] == 'covered', expected)

    def test_pending_english_guarantee_does_not_override_split_liability(self):
        text = (
            'Payment recipient: Ridgeway Holdings Ltd\n'
            'The Seller shall deliver the equipment.\n'
            'The Seller shall refund the advance payment.\n'
        )
        pending = (
            'Seller plans to provide an advance payment refund guarantee after signing, subject to bank approval.',
            'Seller intends to obtain an advance payment refund guarantee after signing.',
            'The Seller intends to issue an advance payment guarantee upon board approval.',
            'Seller may provide an advance payment refund guarantee.',
            'An advance payment refund guarantee is subject to prior bank approval.',
            'An advance payment guarantee will be issued upon board approval.',
            'An advance payment refund guarantee has not been issued.',
        )
        issued = 'The bank has issued an advance payment refund guarantee in favor of the Buyer.'
        no_guarantee = 'No advance payment refund guarantee is provided.'
        service = StructMemService(mechanism_pack='project-decisions')
        self.addCleanup(service.close)
        cases = (
            (pending, 'unclear', 'transferred'),
            ((issued,), 'covered', 'backstopped'),
            ((no_guarantee,), 'none', 'transferred'),
        )
        for quotes, state, assessment in cases:
            for quote in quotes:
                for mode in ('offline', 'model_quote'):
                    with self.subTest(quote=quote, mode=mode):
                        llm = None
                        if mode == 'model_quote':
                            llm = Mock()
                            rows = {field: [] for field in FIELDS}
                            rows['backstop'] = [{'value': quote, 'quote': quote}]
                            llm.chat.return_value = (json.dumps(rows), 0, 0)
                        result = review_prepayment(service.store, text + quote, llm)
                        self.assertEqual(result['facts']['backstop']['state'], state)
                        self.assertEqual(result['facts']['backstop']['quote'], quote)
                        self.assertEqual(result['assessment'], assessment)

    def test_english_party_headers_share_one_line_without_merging_names(self):
        seller = 'Acme Machines LLC'
        buyer = 'Globex Corp'
        clauses = (
            f'Payment recipient: {seller}\n'
            'The Seller shall deliver the equipment.\n'
            'The Seller shall refund the advance payment.\n'
        )
        service = StructMemService(mechanism_pack='project-decisions')
        self.addCleanup(service.close)
        for separator in ('. ', '.\n', '; '):
            with self.subTest(separator=separator):
                text = f'Seller (supplier): {seller}{separator}Buyer: {buyer}.\n' + clauses
                result = review_prepayment(service.store, text)
                self.assertEqual(result['assessment'], 'retained')
                self.assertEqual(result['facts']['delivery']['value'], seller)
                self.assertEqual(result['facts']['refund']['value'], seller)
                secured = text + f'The bank issued an advance payment refund guarantee in favor of {buyer}.'
                self.assertEqual(extract_facts(secured)['backstop']['state'], 'covered')

    def test_guarantee_beneficiary_is_not_the_advance_payee(self):
        text = (
            'Payment recipient: Ridgeway Holdings Ltd\n'
            'An advance payment guarantee has been issued and is payable to Buyer.'
        )
        facts = extract_facts(text)
        self.assertEqual(facts['payment']['value'], 'Ridgeway Holdings Ltd')
        self.assertEqual(facts['backstop']['state'], 'covered')

    def test_expired_or_excluded_guarantee_cannot_cover_the_advance(self):
        base = (
            "Payment recipient: Ridgeway Holdings Ltd\n"
            "Delivery party: Ridgeway Equipment Ltd\n"
            "Refund obligor: Ridgeway Equipment Ltd\n"
        )
        statement = "The bank has issued an advance payment refund guarantee in favor of the Buyer."
        service = StructMemService(mechanism_pack="project-decisions")
        self.addCleanup(service.close)
        for quote, expected in (
            (statement, "backstopped"),
            (statement + " The guarantee has not expired.", "backstopped"),
            ("The advance payment guarantee in favor of the Buyer has expired.", "transferred"),
            (statement + " The guarantee excludes the advance under this contract.", "transferred"),
        ):
            for model_mode in (False, True):
                with self.subTest(quote=quote, model_mode=model_mode):
                    model = Mock() if model_mode else None
                    if model:
                        rows = {field: [] for field in FIELDS}
                        cited = statement if statement in quote else quote
                        rows["backstop"] = [{"value": cited, "quote": cited}]
                        model.chat.return_value = (json.dumps(rows), 0, 0)
                    result = review_prepayment(service.store, base + quote, model)
                    self.assertEqual(result["assessment"], expected)
                    self.assertIn(result["facts"]["backstop"]["quote"], base + quote)

    def test_model_cannot_use_delivery_as_refund_evidence(self):
        delivery = "Delivery party: Ridgeway Equipment Ltd"
        refund = "Refund obligor: Holdings Ltd"
        rows = {field: [] for field in FIELDS}
        rows["refund"] = [{"value": "Ridgeway Equipment Ltd", "quote": delivery}]
        model = Mock()
        model.chat.return_value = (json.dumps(rows), 0, False)
        service = StructMemService(mechanism_pack="project-decisions")
        self.addCleanup(service.close)
        result = review_prepayment(service.store, "\n".join(("Payment recipient: Ridgeway Equipment Ltd", delivery, refund)), model)
        self.assertEqual(result["assessment"], "transferred")
        self.assertEqual(result["facts"]["refund"]["quote"], refund)
        self.assertEqual(result["facts"]["refund"]["sources"], ["pattern"])

    def test_valid_model_quote_does_not_hide_a_conflicting_refund_clause(self):
        clauses = ["Refund obligor: Equipment Ltd", "Refund obligor: Holdings Ltd"]
        model = Mock()
        rows = {field: [] for field in FIELDS}
        rows["refund"] = [{"value": "Equipment Ltd", "quote": clauses[0]}]
        model.chat.return_value = (json.dumps(rows), 0, False)
        fact = extract_facts("\n".join(clauses), model)["refund"]
        self.assertEqual(fact["state"], "unclear")
        self.assertEqual(fact["conflicting_quotes"], clauses)
