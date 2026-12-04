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
