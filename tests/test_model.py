"""Use only synthetic secrets, temporary directories and a loopback HTTP server."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop"))
import model_api as model
from preferences import defaults
from service import UserError
from vault import CredentialStore, VaultError


class Contracts(unittest.TestCase):
    def test_normalize_and_validate(self):
        for base in (
            "https://example.org",
            "https://example.org/v1/",
            "https://example.org/v1/chat/completions",
        ):
            config = model.configure(base, "synthetic-key", "vendor/model-v3")
            self.assertEqual(config.url, "https://example.org/v1/chat/completions")
            self.assertNotIn("synthetic-key", repr(config))
        self.assertEqual(
            model.configure("http://[::1]:9000/custom", "", "m").url,
            "http://[::1]:9000/custom/chat/completions",
        )
        for base in (
            "http://example.org",
            "https://user:secret@example.org",
            "file:///tmp",
            "https://x/#a",
            "http://127.0.0.1.example.org",
            "https://host/path?k=v",
            "https://host:99999",
            "https://h\\x",
        ):
            with self.subTest(base=base), self.assertRaises(UserError):
                model.configure(base, "example", "m")
        for key, name in (("", "m"), ("api key", "m"), ("key", ""), ("key", "m\nabc")):
            with self.assertRaises(UserError):
                model.configure("https://example.org", key, name)

    def test_strict_actions(self):
        state = defaults()
        for record in (
            {"action": "purchase"},
            {"action": "live", "changes": {"url": "http://host"}},
            {"action": "edit", "changes": {"count": True}},
            {"action": "answer", "changes": {"count": 2}},
            {"action": "live", "changes": {"limit": 0.11}},
            {"action": "edit", "changes": {"budget": -3}},
            {"action": "live", "changes": {"pools": ["未知"]}},
            {"action": "select", "target": "备选0"},
            {"action": "edit", "changes": {"mode": "gold", "pools": ["死手"]}},
            {"action": "demo", "script": "hello"},
        ):
            with self.subTest(record=record), self.assertRaises(UserError):
                model.decode(json.dumps({"reply": "ok", **record}), state)
            self.assertEqual(state, defaults())
        for bad in ("{bad", r'{"reply":"\ud800"}', "[1]", '{"reply":"test","changes":[]}', ""):
            with self.assertRaises(UserError):
                model.decode(bad, state)

    def test_followup_and_plain_text(self):
        name, op, values = model.decode(
            '{"reply":"按预算调整","action":"live","changes":{"mode":"gold","budget":1300,"limit":0.128,"pools":["鲍伊"],"fee":0.85}}',
            defaults(),
        )
        self.assertEqual((op, values["limit"], values["fee"]), ("live", "0.128", "0.85"))
        self.assertEqual(values["pools"]["gold"], ["死手", "二代", "三代", "鲍伊"])
        self.assertEqual(model.decode("可以，先比较亏损概率。", values)[1], "answer")
        self.assertEqual(
            model.decode('{"reply":"看看这组","action":"select","target":"备选2"}', values)[1], "备选2"
        )
        self.assertEqual(len(model.messages([{"role": "user", "content": "test"}] * 20, "now", {})), 14)

    def test_deny_secrets_and_non_schema_data(self):
        config = model.configure("https://example.org", "my-fake-model-key", "m")
        for text in (
            "my-fake-model-key",
            "abc-demo-partner",
            "sk-abcdefgh",
            "fake-private",
            "Bearer abc123",
            "密钥",
        ):
            self.assertFalse(model.safe_message(text, config, "abc-demo-partner", "fake-private"))
        self.assertTrue(model.safe_message("预算先按两千算", config, "abc-demo-partner", "fake-private"))
        values = defaults()
        values["budget"] = "random-secret"
        self.assertNotIn("random-secret", json.dumps(model.safe_settings(values)))

    @unittest.skipUnless(sys.platform == "win32", "DPAPI")
    def test_dpapi_independent_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model.dpapi"
            config = model.configure(
                "https://example.invalid/api", "my-fake-key", "private-model", False
            )
            file = model.ModelStore(path)
            file.save(config)
            self.assertEqual(file.load(), config)
            for k in ("private-model", "example.invalid", "my-fake-key"):
                self.assertNotIn(k.encode(), path.read_bytes())
            with self.assertRaises(VaultError):
                CredentialStore(path).load()
            file.forget()
            self.assertFalse(path.exists())


class Echo(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append((self.path, self.headers.get("Authorization"), data))
        self.send_response(self.server.status_code)
        if self.server.status_code == 302:
            self.send_header("Location", "/redirect")
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(
            json.dumps({"choices": [{"message": {"content": self.server.answer}}]}).encode()
        )


@unittest.skipUnless(importlib.util.find_spec("requests"), "requests")
class Loopback(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Echo)
        self.server.calls = []
        self.server.status_code = 200
        self.server.answer = "OK"
        threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        ).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        self.config = model.configure(self.url, "dummy-model-only", "model-a")

    def test_wire_format_and_block_redirects(self):
        response = model.request(self.config, [{"role": "user", "content": "你好"}])
        self.assertEqual(response, "OK")
        path, auth, data = self.server.calls[-1]
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(auth, "Bearer dummy-model-only")
        self.assertEqual(
            data,
            {"model": "model-a", "messages": [{"role": "user", "content": "你好"}], "stream": False},
        )
        self.server.answer = "dummy-model-only"
        for status in (200, 302, 401, 403, 404, 429, 500):
            self.server.status_code = status
            with self.assertRaises(UserError) as cm:
                model.request(self.config, [])
            self.assertNotIn("dummy-model-only", str(cm.exception))
        self.assertEqual(len(self.server.calls), 8)

    def test_unauthenticated_local_service(self):
        config = model.configure(self.url, "", "model-a")
        self.server.answer = [{"type": "text", "text": "回复"}]
        self.assertEqual(model.request(config, []), "回复")
        self.assertIsNone(self.server.calls[-1][1])

    def spin(self, seconds=0.25):
        start = time.monotonic()
        while time.monotonic() - start < seconds or self.window.running or self.window.chat.ai.busy:
            self.window.root.update()
            self.assertLess(time.monotonic() - start, 15)
            time.sleep(0.01)

    def send(self, text):
        self.window.chat.input.insert("1.0", text)
        self.window.chat.submit()
        self.spin()

    @unittest.skipUnless(
        sys.platform == "win32" and importlib.util.find_spec("tkinter"), "Windows desktop"
    )
    def test_dialog_test_save_restart_dialogue_confirm_and_forget(self):
        import app, model_ui

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        store = CredentialStore(Path(temp.name) / "credentials.dpapi")
        self.window = app.create(store)
        self.addCleanup(lambda: self.window.close())
        self.spin(0.5)
        dialog = model_ui.Settings(self.window.chat.ai)
        dialog.url.set(self.url)
        dialog.name.set(self.config.model)
        dialog.key.set(self.config.key)
        self.assertTrue(dialog.key_entry["show"])
        dialog.test_btn.invoke()
        self.spin(0.6)
        self.assertIn("连接成功", dialog.status["text"])
        self.assertEqual(
            self.server.calls[-1][2]["messages"], [{"role": "user", "content": "请只回复 OK"}]
        )
        dialog.save_btn.invoke()
        self.assertTrue(self.window.chat.ai.enabled)
        self.window.close()
        self.window = app.create(store)
        self.spin(0.5)
        self.assertEqual(len(self.server.calls), 1)
        a = self.window
        ai = a.chat.ai
        self.assertEqual(ai.config, self.config)
        a.partner.set("fake-eco-user")
        a.private.set("fake-eco-private")
        a.rows[0]["inputs"][0]["id"] = "private-asset"
        self.server.answer = '{"reply":"先试一千五","action":"live","changes":{"budget":1500}}'
        self.send("能按每炉一千五的预算找几组吗")
        self.assertIsNotNone(ai.proposal)
        self.assertEqual(a.budget.get(), "2000")
        self.server.answer = '{"reply":"改为两炉","action":"live","changes":{"count":2,"budget":1500}}'
        self.send("刚才那预算，两炉就行")
        msg = self.server.calls[-1][2]["messages"]
        self.assertIn("上一条待确认建议", msg[0]["content"])
        self.assertEqual([m["role"] for m in msg], ["system", "user", "assistant", "user"])
        for value in ("fake-eco-user", "fake-eco-private", "dummy-model-only", "private-asset"):
            self.assertNotIn(value, json.dumps(msg))
        with patch.object(
            app.api, "launch_job", side_effect=lambda q, *args: q.put(("error", "fake offline"))
        ) as worker:
            ai.confirm(True)
            self.spin()
            worker.assert_called_once()
            self.assertEqual(worker.call_args.args[4]["budget"], 1500)
            self.assertEqual(worker.call_args.args[4]["count"], 2)
            self.assertFalse(worker.call_args.args[-1])
        self.server.answer = '{"reply":"改为八百","action":"edit","changes":{"budget":800}}'
        self.send("调到八百")
        self.assertEqual(a.budget.get(), "800")
        self.send("fake-eco-private")
        self.assertEqual(len(self.server.calls), 4)
        a.chat.clear()
        self.assertFalse(ai.history)
        a.chat.input.insert("1.0", "改为九百")
        a.chat.submit()
        ai.stop()
        self.spin(0.35)
        self.assertFalse(ai.history)
        dialog = model_ui.Settings(ai)
        dialog.url.set("https://example.invalid/")
        self.assertFalse(dialog.key.get())
        dialog.destroy()
        dialog = model_ui.Settings(ai)
        dialog.enabled.set(False)
        dialog.save()
        self.assertFalse(ai.enabled)
        before = len(self.server.calls)
        self.send("预算700")
        self.assertEqual(a.budget.get(), "700")
        self.assertEqual(before, len(self.server.calls))
        model_ui.Settings(ai).forget()
        self.assertIsNone(ai.config)
        self.assertFalse(ai.store.path.exists())
        self.assertNotIn("dummy-model-only", a.preferences.path.read_text(encoding="utf8"))
