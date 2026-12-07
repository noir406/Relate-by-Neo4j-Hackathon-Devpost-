import io
import json
from pathlib import Path
import unittest

from server import make_handler
from structmem.api import StructMemService


class Wire:
    def __init__(self, request):
        self.request = io.BytesIO(request)
        self.response = bytearray()

    def makefile(self, *_):
        return self.request

    def sendall(self, data):
        self.response.extend(data)


class PrepaymentHTTPTests(unittest.TestCase):
    def test_invalid_post_payloads_return_json_400(self):
        store = StructMemService(mechanism_pack="project-decisions")
        self.addCleanup(store.close)
        handler = make_handler(store)

        def post(path, raw, length=None):
            length = len(raw) if length is None else length
            header = f"POST {path} HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\nContent-Length: {length}\r\n\r\n"
            wire = Wire(header.encode() + raw)
            handler(wire, ("127.0.0.1", 0), None)
            headers, body = bytes(wire.response).split(b"\r\n\r\n", 1)
            self.assertIn(b"Content-Type: application/json", headers)
            return int(headers.split()[1]), json.loads(body)

        for value in ("oops", {}, [], False, 1.5, -1):
            with self.subTest(value=value):
                body = json.dumps({"query": "", "max_next_hops": value}).encode()
                status, result = post("/search", body)
                self.assertEqual(status, 400)
                self.assertIn("max_next_hops", result["error"])
        for path, raw, length in (
            ("/search", b"{}", "-1"),
            ("/search", b"{}", "oops"),
            ("/search", b"\xfe", None),
            ("/search", b"[]", None),
            ("/search", b'{"axiom_inputs":[1]}', None),
            ("/verify", b'{"slots":[1]}', None),
            ("/add", b"null", None),
        ):
            with self.subTest(path=path, body=raw, length=length):
                status, result = post(path, raw, length)
                self.assertEqual(status, 400)
                self.assertIn("error", result)
        for hops, expected in ((0, 0), ("2", 2)):
            body = json.dumps({"query": "Check B37a", "mechanism_id": "B37a", "max_next_hops": hops}).encode()
            status, result = post("/search", body)
            self.assertEqual(status, 200)
            self.assertEqual(len(result["conditional_next_steps"]), expected)

    def test_example_review_and_evolution_gate(self):
        with_store = StructMemService(mechanism_pack="project-decisions", include_synthetic_demo=True)
        self.addCleanup(with_store.close)
        handler = make_handler(with_store)

        def request(path, payload=None):
            raw = json.dumps(payload).encode() if payload is not None else b""
            method = "POST" if payload is not None else "GET"
            wire = Wire(f"{method} {path} HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\nContent-Length: {len(raw)}\r\n\r\n".encode() + raw)
            handler(wire, ("127.0.0.1", 0), None)
            headers, body = bytes(wire.response).split(b"\r\n\r\n", 1)
            self.assertIn(b"200 OK", headers)
            return body

        self.assertIn(b"Run example", request("/"))
        example = request("/review_prepayment/example").decode()
        hit = json.loads(request("/review_prepayment", {"text": example}))
        self.assertEqual(hit["assessment"], "transferred")
        self.assertEqual(set(hit["facts"]), {"payment", "delivery", "refund", "backstop"})
        self.assertTrue(all(f["quote"] in example for f in hit["facts"].values()))
        self.assertTrue(hit["counterexamples"] and hit["confusable_paths"] and hit["questions"])
        self.assertTrue(any(p["next_checks"] for p in hit["evolution_paths"]))
        self.assertIn("pd-lease", hit["past_memories"][0]["source"])
        for text, expected in (
            ("收款方：甲方；交付方：甲方；退款方：甲方。", "retained"),
            ("收款方：甲方；交付方：甲方。", "insufficient"),
        ):
            review = json.loads(request("/review_prepayment", {"text": text}))
            self.assertEqual(review["assessment"], expected)
            self.assertEqual(review["evolution_paths"], [])
            self.assertTrue(review["counterexamples"] and review["confusable_paths"])
