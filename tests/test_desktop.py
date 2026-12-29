"""Offline desktop adapter tests. No GUI, network or local credentials needed."""

import importlib.util
import queue
import sys
import threading
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop"))
import service


class DesktopTests(unittest.TestCase):
    def config(self, **overrides):
        args = dict(
            budget="2000", count="1", fee="0.75", sort="收益率优先", mix="2", max_glove="0.14999"
        )
        args.update(overrides)
        return service.settings(**args)

    def test_percent_and_budget(self):
        settings = self.config()
        self.assertEqual(settings["fee"], Decimal("0.0075"))
        self.assertEqual(settings["budget"], 2000)
        self.assertEqual(settings["sort"], "roi")
        for field, value in [
            ("budget", "0"),
            ("budget", "20.123"),
            ("fee", "100"),
            ("fee", "NaN"),
            ("max_glove", "0.15"),
            ("max_glove", "0.06"),
        ]:
            with self.subTest(field=field, value=value), self.assertRaises(service.UserError):
                self.config(**{field: value})

    def test_demo_never_uses_credentials(self):
        with patch.object(service, "make_client") as factory:
            for mode, n in (("pink", 10), ("gold", 5)):
                q = queue.Queue()
                service.launch_job(
                    q, threading.Event(), mode, [], self.config(), "private-test-id", "hidden-demo", True
                )
                status, report = q.get_nowait()
                self.assertEqual(status, "result")
                self.assertEqual(report["source"], "synthetic demo")
                self.assertEqual(len(report["plan"][0]["inputs"]), n)
                self.assertNotIn("private-test-id", str(report))
                self.assertNotIn("hidden-demo", service.page(report))
            factory.assert_not_called()

    def test_bad_key_not_echoed(self):
        q = queue.Queue()
        with patch.object(service, "make_client", side_effect=ValueError("private-test-data")):
            service.launch_job(
                q, threading.Event(), "pink", ["蛇噬"], self.config(), "demo", "private-test-data", False
            )
        status, reason = q.get_nowait()
        self.assertEqual(status, "error")
        self.assertNotIn("private-test-data", reason)
        self.assertIn("RSA", reason)

    def test_cancelled_before_fetch(self):
        cancel = threading.Event()
        cancel.set()
        fetch = Mock()
        with self.assertRaises(service.Cancelled):
            service.run_live(fetch, "pink", ["蛇噬"], self.config(), cancel, Mock())
        fetch.assert_not_called()

    def test_rejected_key_stops_immediately(self):
        fetch = Mock(side_effect=RuntimeError("ECO rejected the request."))
        with self.assertRaisesRegex(service.UserError, "ECO"):
            service.run_live(fetch, "pink", ["蛇噬"], self.config(), threading.Event(), Mock())
        self.assertEqual(fetch.call_count, 1)

    @unittest.skipUnless(
        importlib.util.find_spec("cryptography") and importlib.util.find_spec("requests"),
        "Optional ECO packages",
    )
    def test_explicit_key_can_sign_without_transmitting_it(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        import base64

        rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        for encoding in (serialization.Encoding.PEM, serialization.Encoding.DER):
            data = rsa_key.private_bytes(
                encoding, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
            )
            raw = data if encoding is serialization.Encoding.PEM else base64.b64encode(data)
            client = service.credentials("demo", raw.decode("ascii"))
            with patch("requests.post") as post:
                post.return_value.status_code = 200
                post.return_value.json.return_value = {"ResultCode": 0, "ResultData": {"ok": True}}
                self.assertTrue(client({"GameId": "730"})["ok"])
                self.assertEqual(
                    post.call_args.args[0], "https://openapi.ecosteam.cn/Api/Market/SellGoodsList"
                )
                self.assertEqual(
                    set(post.call_args.kwargs["json"]), {"GameId", "Timestamp", "PartnerId", "Sign"}
                )
                self.assertNotIn(raw.decode("ascii"), str(post.call_args.kwargs))


if __name__ == "__main__":
    unittest.main()
