"""Optional, current-user Windows DPAPI storage. Never fall back to plaintext."""
import ctypes as c
import os
from tempfile import NamedTemporaryFile
from pathlib import Path

from .github_auth import AuthError, prompt_token
from .storage import ROOT

VAULT = ROOT / "data" / "github-token.dpapi"


class Blob(c.Structure):
    _fields_ = [("size", c.c_uint32), ("data", c.c_void_p)]


def transform(raw, *, decrypt=False):
    if os.name != "nt" or not 0 < len(raw) < 16384:
        raise AuthError("Windows protected storage unavailable or invalid.")
    crypt = c.WinDLL("crypt32")
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    fn.argtypes = [c.POINTER(Blob), c.c_void_p, c.c_void_p, c.c_void_p,
                   c.c_void_p, c.c_uint32, c.POINTER(Blob)]
    fn.restype = c.c_int
    release = c.WinDLL("kernel32").LocalFree
    release.argtypes = [c.c_void_p]
    release.restype = c.c_void_p
    buf = c.create_string_buffer(raw)
    source, out = Blob(len(raw), c.addressof(buf)), Blob()
    try:
        # CRYPTPROTECT_UI_FORBIDDEN, never CRYPTPROTECT_LOCAL_MACHINE.
        if not fn(c.byref(source), None, None, None, None, 1, c.byref(out)):
            raise AuthError("Windows could not process this token. Use manual entry.")
        return c.string_at(out.data, out.size)
    finally:
        c.memset(buf, 0, len(buf))
        if out.data:
            c.memset(out.data, 0, out.size)
            release(out.data)


def remember(token, path=VAULT):
    sealed = transform(token.encode("ascii"))
    path.parent.mkdir(exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, suffix=".dpapi", delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(sealed)
            f.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def choose_token():
    if os.name == "nt" and VAULT.is_file():
        if input("Use the saved Windows-protected token? [y/N] ").strip().lower() == "y":
            return transform(VAULT.read_bytes(), decrypt=True).decode("ascii"), False
    return prompt_token(), os.name == "nt"


def forget():
    if not VAULT.is_file():
        print("No saved token.")
    elif input("Remove this project's encrypted token? Type REMOVE to confirm: ") == "REMOVE":
        VAULT.unlink()
        print("Local token removed. Stop any running GitHub session separately.")
