"""Use temporary paths and synthetic data only. No user profile credentials or ECO requests."""

import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

DESKTOP = Path(__file__).resolve().parents[1] / "desktop"
sys.path.insert(0, str(DESKTOP))
import vault
from vault import CredentialStore, VaultError


@unittest.skipUnless(sys.platform == "win32", "Windows DPAPI")
class VaultTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.path = self.base / "测试账号" / "credentials.dpapi"
        self.store = CredentialStore(self.path)

    def test_default_path_is_local_to_user(self):
        with patch.dict(os.environ, LOCALAPPDATA=str(self.base)):
            self.assertEqual(CredentialStore().path, self.base / "ECO-lianjinlao" / "credentials.dpapi")
        with patch.dict(os.environ, LOCALAPPDATA=""):
            with self.assertRaises(VaultError):
                CredentialStore().load()

    def test_encrypted_round_trip_and_restart(self):
        self.assertIsNone(self.store.load())
        self.assertFalse(self.path.parent.exists())
        self.store.save("demo-partner-01", "synthetic-test-secret")
        ciphertext = self.path.read_bytes()
        self.assertNotIn(b"demo-partner-01", ciphertext)
        self.assertNotIn(b"synthetic-test-secret", ciphertext)
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                "from vault import CredentialStore;import sys;"
                "assert CredentialStore(sys.argv[1]).load() == ('demo-partner-01','synthetic-test-secret')",
                str(self.path),
            ],
            cwd=DESKTOP,
            check=True,
            timeout=15,
        )
        self.store.save("demo-02", "updated")
        self.assertEqual(self.store.load(), ("demo-02", "updated"))
        self.store.forget()
        self.store.forget()
        self.assertFalse(self.path.exists())

    def test_unreadable_files_are_preserved(self):
        self.store.save("demo", "key")
        encrypted = self.path.read_bytes()
        for data in [b"", b"invalid", encrypted[:-12], b"x" * 65537, vault._dpapi(b"{}", decrypt=False)]:
            self.path.write_bytes(data)
            with self.assertRaises(VaultError):
                self.store.load()
            self.assertEqual(self.path.read_bytes(), data)

    def test_no_plaintext_fallback(self):
        with patch.object(vault, "_dpapi", side_effect=VaultError()):
            with self.assertRaises(VaultError):
                self.store.save("demo", "should-not-be-saved")
        self.assertFalse(self.path.parent.exists())

    def test_failed_replace_preserves_previous_and_removes_temp(self):
        self.store.save("demo", "old")

        def fail(source, dest):
            self.assertNotIn(b"new-secret-test", Path(source).read_bytes())
            raise PermissionError()

        with patch.object(os, "replace", side_effect=fail):
            with self.assertRaises(VaultError):
                self.store.save("demo", "new-secret-test")
        self.assertEqual(self.store.load(), ("demo", "old"))
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    @unittest.skipUnless(
        all(importlib.util.find_spec(x) for x in ("tkinter", "requests", "cryptography")),
        "Windows GUI and optional ECO packages",
    )
    def test_remember_restart_and_forget_in_gui(self):
        import app
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        secret = app.clean_key(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ).decode("ascii")
        )
        with patch(
            "socket.socket.connect", side_effect=AssertionError("Unexpected network request")
        ) as connect:
            window = app.create(self.store)
            try:
                window.partner.set("synthetic-user")
                window.private.set(secret)
                self.assertFalse(self.path.exists())
                window.save_btn.invoke()
                self.assertTrue(self.path.exists())
                window.private.set("invalid-demo-secret")
                window.save_btn.invoke()
                self.assertNotIn("invalid-demo-secret", window.auth_note["text"])
                self.assertIn("未保存", window.auth_note["text"])
                window.clear()
                self.assertTrue(self.path.exists())
            finally:
                window.close()

            window = app.create(CredentialStore(self.path))
            try:
                self.assertEqual(window.partner.get(), "synthetic-user")
                self.assertTrue(window.private.get() == secret)
                self.assertTrue(window.key_entry.input["show"])
                with patch.object(window.store, "forget", side_effect=VaultError()):
                    window.forget_btn.invoke()
                self.assertIn("删除失败", window.auth_note["text"])
                self.assertTrue(self.path.exists())
                window.forget_btn.invoke()
                self.assertFalse(self.path.exists())
                self.assertFalse(window.private.get() or window.partner.get())
            finally:
                window.close()
            connect.assert_not_called()
