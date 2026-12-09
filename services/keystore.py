"""AI provider keys entered by the owner in the Setup tab.

- By default a key lives only in this server process's memory and is gone when the server stops.
- With "remember", it is also written to `ai_keys.dat` next to the database, encrypted:
  on Windows with the Data Protection API (DPAPI) for the current Windows user; on a server with
  Fernet (AES-128-CBC + HMAC-SHA256) under a key derived from the TRIKAL_SECRET_KEY environment
  variable (at least 32 characters), which never sits next to the file. Without either,
  "remember" is refused rather than stored weakly.
- A key is never returned by the API, written to logs or put in the audit trail; only whether one
  is set, where it came from and its last four characters are shown.
- An environment variable (ANTHROPIC_API_KEY) still works and is reported as such.
"""
from __future__ import annotations

import base64
import json
import os
import pathlib
import sys
import threading

PROVIDERS = {
    "anthropic": {"env": "ANTHROPIC_API_KEY", "prefix": "sk-ant-", "label": "Anthropic Claude"},
    "deepseek": {"env": "DEEPSEEK_API_KEY", "prefix": None, "label": "DeepSeek"},      # format not documented
    "openrouter": {"env": "OPENROUTER_API_KEY", "prefix": "sk-or-v1-", "label": "OpenRouter"},
    # Not an AI provider: the optional catalogue key for Book Hunter's Google Books search.
    "google_books": {"env": "GOOGLE_BOOKS_API_KEY", "prefix": "AIza", "label": "Google Books"},
}
FILE_NAME = "ai_keys.dat"


class KeyError_(ValueError):
    pass


# ---- Windows DPAPI -------------------------------------------------------------------------------

def dpapi_available() -> bool:
    return sys.platform == "win32"


def _server_secret() -> str | None:
    s = os.environ.get("TRIKAL_SECRET_KEY", "")
    return s if len(s) >= 32 else None


def remember_available() -> bool:
    return dpapi_available() or bool(_server_secret())


def _fernet():
    import hashlib
    from cryptography.fernet import Fernet
    digest = hashlib.sha256(b"trikal-ai-keystore-v1|" + _server_secret().encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _protect(data: bytes) -> bytes:
    if dpapi_available():
        return b"dpapi:" + _dpapi(data, protect=True)
    if _server_secret():
        return b"fernet:" + _fernet().encrypt(data)
    raise KeyError_("No way to encrypt the key on this system")


def _unprotect(data: bytes) -> bytes:
    if data.startswith(b"fernet:"):
        return _fernet().decrypt(data[len(b"fernet:"):])
    if data.startswith(b"dpapi:"):
        data = data[len(b"dpapi:"):]
    return _dpapi(data, protect=False)


def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    inp = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = Blob()
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    ui_forbidden = 0x01
    if protect:
        ok = crypt32.CryptProtectData(ctypes.byref(inp), ctypes.c_wchar_p("TRIKAL AI provider key"), None, None, None,
                                      ui_forbidden, ctypes.byref(out))
    else:
        ok = crypt32.CryptUnprotectData(ctypes.byref(inp), None, None, None, None, ui_forbidden, ctypes.byref(out))
    if not ok:
        raise OSError("Windows could not " + ("encrypt" if protect else "decrypt") + " the key")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


# ---- store ---------------------------------------------------------------------------------------

class KeyStore:
    def __init__(self, folder: pathlib.Path | None) -> None:
        self.path = pathlib.Path(folder) / FILE_NAME if folder else None
        self._memory: dict[str, str] = {}
        self._lock = threading.Lock()

    def _saved(self) -> dict[str, str]:
        if not self.path or not self.path.exists() or not remember_available():
            return {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return {k: _unprotect(base64.b64decode(v)).decode("utf-8") for k, v in raw.items()}
        except Exception:                 # wrong secret, other user, damaged file: treat as nothing saved
            return {}

    def _write_saved(self, keys: dict[str, str]) -> None:
        if not self.path:
            return
        if not keys:
            if self.path.exists():
                self.path.unlink()
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        enc = {k: base64.b64encode(_protect(v.encode("utf-8"))).decode("ascii") for k, v in keys.items()}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(enc), encoding="utf-8")
        tmp.replace(self.path)

    @staticmethod
    def validate(provider: str, key: str) -> str:
        if provider not in PROVIDERS:
            raise KeyError_(f"Unknown provider; supported: {sorted(PROVIDERS)}")
        key = (key or "").strip()
        prefix = PROVIDERS[provider]["prefix"]
        if (prefix and not key.startswith(prefix)) or not 20 <= len(key) <= 300 \
                or any(ch.isspace() for ch in key) or not key.isascii():
            raise KeyError_(f"That does not look like a {PROVIDERS[provider]['label']} API key"
                            + (f" (it should start with {prefix!r}, with no spaces)" if prefix else " (no spaces allowed)"))
        return key

    def set(self, provider: str, key: str, remember: bool) -> dict:
        key = self.validate(provider, key)
        if remember and not remember_available():
            raise KeyError_("Saving a key needs Windows, or TRIKAL_SECRET_KEY (32+ characters) on the server. "
                            "Leave 'remember' off; the key then lasts until the server stops.")
        with self._lock:
            self._memory[provider] = key
            saved = self._saved()
            if remember:
                saved[provider] = key
            else:
                saved.pop(provider, None)
            self._write_saved(saved)
        return self.describe(provider)

    def clear(self, provider: str) -> dict:
        with self._lock:
            self._memory.pop(provider, None)
            saved = self._saved()
            saved.pop(provider, None)
            self._write_saved(saved)
        return self.describe(provider)

    def get(self, provider: str) -> str | None:
        with self._lock:
            if provider in self._memory:
                return self._memory[provider]
            saved = self._saved().get(provider)
            if saved:
                self._memory[provider] = saved
                return saved
        return os.environ.get(PROVIDERS[provider]["env"]) or None

    def describe(self, provider: str) -> dict:
        with self._lock:
            in_memory = provider in self._memory
            saved = provider in self._saved()
        env = bool(os.environ.get(PROVIDERS[provider]["env"]))
        key = self.get(provider)
        source = (("saved on this computer (encrypted for your Windows user)" if dpapi_available() else
                   "saved on the server (encrypted with TRIKAL_SECRET_KEY)") if saved else
                  "entered in Setup (until the server stops)" if in_memory else
                  "environment variable " + PROVIDERS[provider]["env"] if env else None)
        return {"provider": provider, "set": bool(key), "source": source,
                "ends_with": key[-4:] if key else None, "remember_supported": remember_available()}


CURRENT = KeyStore(None)          # replaced by create_app with one tied to the database folder


def install(folder: pathlib.Path) -> KeyStore:
    global CURRENT
    CURRENT = KeyStore(folder)
    return CURRENT
