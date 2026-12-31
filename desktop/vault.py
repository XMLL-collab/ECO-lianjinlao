"""Opt-in credential storage using Windows DPAPI, scoped to the current user."""

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import sys
import tempfile

_MAX_BYTES = 65536
_CRYPTPROTECT_UI_FORBIDDEN = 1


class VaultError(Exception):
    """Storage failures must not expose a path, plaintext or a native error to Tk."""


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi(data, *, decrypt):
    if sys.platform != "win32" or not 0 < len(data) <= _MAX_BYTES:
        raise VaultError()
    crypt = ctypes.WinDLL("crypt32.dll", use_last_error=True)
    release = ctypes.WinDLL("kernel32.dll").LocalFree
    release.argtypes = [ctypes.c_void_p]
    release.restype = ctypes.c_void_p
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    blob_ptr = ctypes.POINTER(_Blob)
    fn.argtypes = [
        blob_ptr,
        ctypes.POINTER(wintypes.LPWSTR) if decrypt else wintypes.LPCWSTR,
        blob_ptr,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        blob_ptr,
    ]
    fn.restype = wintypes.BOOL
    buf = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    src = _Blob(len(buf), buf)
    dst = _Blob()
    try:
        # No CRYPTPROTECT_LOCAL_MACHINE. Only the current profile should unlock it.
        if not fn(
            ctypes.byref(src), None, None, None, None, _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(dst)
        ):
            raise VaultError()
        if not dst.pbData or not 0 < dst.cbData <= _MAX_BYTES:
            raise VaultError()
        return ctypes.string_at(dst.pbData, dst.cbData)
    finally:
        ctypes.memset(buf, 0, len(buf))
        if dst.pbData:
            ctypes.memset(dst.pbData, 0, dst.cbData)
            release(dst.pbData)


class EncryptedFile:
    """One purpose-specific DPAPI record. Only ciphertext reaches disk."""

    filename = "credentials.dpapi"
    kind = "eco-credentials-v1"

    def __init__(self, path=None):
        self._path = path

    @property
    def path(self):
        if self._path is not None:
            return Path(self._path)
        base = Path(os.environ.get("LOCALAPPDATA", ""))
        if sys.platform != "win32" or not base.is_absolute():
            raise VaultError()
        return base / "ECO-lianjinlao" / self.filename

    def read_record(self):
        try:
            with self.path.open("rb") as f:
                encrypted = f.read(_MAX_BYTES + 1)
        except FileNotFoundError:
            return None
        except OSError:
            raise VaultError() from None
        try:
            record = json.loads(_dpapi(encrypted, decrypt=True))
            if not isinstance(record, dict) or record.get("format") != self.kind:
                raise VaultError()
            return record
        except (KeyError, OSError, ValueError, RecursionError):
            raise VaultError() from None

    def write_record(self, **values):
        path = self.path
        try:
            data = json.dumps({"format": self.kind, **values})
            encrypted = _dpapi(data.encode("utf-8"), decrypt=False)
            path.parent.mkdir(parents=True, exist_ok=True)
            # Encrypt first. The temporary file must also contain only ciphertext.
            temp = tempfile.NamedTemporaryFile(dir=path.parent, suffix=".dpapi", delete=False)
            try:
                with temp:
                    temp.write(encrypted)
                    temp.flush()
                    os.fsync(temp.fileno())
                os.replace(temp.name, path)
            finally:
                Path(temp.name).unlink(missing_ok=True)
        except OSError:
            raise VaultError() from None

    def forget(self):
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            raise VaultError() from None


class CredentialStore(EncryptedFile):
    """Keep the original v1 ECO record compatible across upgrades."""

    def load(self):
        record = self.read_record()
        if record is None:
            return None
        pair = record.get("partner"), record.get("secret")
        if not all(isinstance(v, str) and v.strip() for v in pair):
            raise VaultError()
        return pair

    def save(self, partner, secret):
        self.write_record(partner=partner, secret=secret)
