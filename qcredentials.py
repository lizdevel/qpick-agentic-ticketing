"""Store qpick API credentials across macOS Keychain, Linux Secret Service/file, and Windows."""
import ctypes as c
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

SERVICE = b"qpick.api"
NOT_FOUND = -25300


def _cred_store_path():
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return base / "qpick" / "credentials.json"


def _read_store():
    path = _cred_store_path()
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, ValueError, OSError):
        return {}


def _write_store(data):
    path = _cred_store_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    try:
        tmp.chmod(0o600)
    except OSError:
        pass
    tmp.replace(path)


def _linux_backend():
    try:
        import qproject
        pref = qproject.read().get("linux_credentials", "auto")
    except Exception:
        pref = "auto"
    if pref == "file":
        return "file"
    if shutil.which("secret-tool"):
        return "secret-tool"
    return "file"


def _security():
    return c.CDLL("/System/Library/Frameworks/Security.framework/Security")


def save(account, secret):
    if sys.platform != "darwin":
        if sys.platform.startswith("linux") and _linux_backend() == "secret-tool":
            res = subprocess.run(
                ["secret-tool", "store", "--label=QPick " + account, "service", SERVICE.decode(), "account", account],
                input=secret, text=True, capture_output=True, timeout=15,
            )
            if res.returncode == 0:
                return
        data = _read_store()
        data[account] = secret
        _write_store(data)
        return

    sec = _security()
    key = account.encode()
    password = secret.encode()
    item = c.c_void_p()
    find = sec.SecKeychainFindGenericPassword
    find.argtypes = [c.c_void_p, c.c_uint32, c.c_char_p, c.c_uint32, c.c_char_p,
                     c.c_void_p, c.c_void_p, c.POINTER(c.c_void_p)]
    status = find(None, len(SERVICE), SERVICE, len(key), key, None, None, c.byref(item))
    if status == NOT_FOUND:
        add = sec.SecKeychainAddGenericPassword
        add.argtypes = [c.c_void_p, c.c_uint32, c.c_char_p, c.c_uint32, c.c_char_p,
                        c.c_uint32, c.c_char_p, c.c_void_p]
        status = add(None, len(SERVICE), SERVICE, len(key), key, len(password), password, None)
    elif status == 0:
        try:
            modify = sec.SecKeychainItemModifyAttributesAndData
            modify.argtypes = [c.c_void_p, c.c_void_p, c.c_uint32, c.c_char_p]
            status = modify(item, None, len(password), password)
        finally:
            core = c.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
            core.CFRelease.argtypes = [c.c_void_p]
            core.CFRelease(item)
    if status:
        raise OSError("Keychain returned error %d" % status)


def load(account, variable):
    if os.environ.get(variable):
        return os.environ[variable]
    if sys.platform != "darwin":
        if sys.platform.startswith("linux") and _linux_backend() == "secret-tool":
            try:
                res = subprocess.run(
                    ["secret-tool", "lookup", "service", SERVICE.decode(), "account", account],
                    capture_output=True, text=True, timeout=15,
                )
                if res.returncode == 0 and res.stdout:
                    return res.stdout.rstrip("\r\n")
            except (OSError, subprocess.TimeoutExpired):
                pass
        return str(_read_store().get(account, ""))

    try:
        result = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", SERVICE.decode(),
                                 "-a", account, "-w"], capture_output=True, text=True, timeout=15)
        return result.stdout.rstrip("\r\n") if result.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def delete(account):
    if sys.platform != "darwin":
        if sys.platform.startswith("linux") and _linux_backend() == "secret-tool":
            subprocess.run(
                ["secret-tool", "clear", "service", SERVICE.decode(), "account", account],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        data = _read_store()
        if account in data:
            del data[account]
            _write_store(data)
        return

    result = subprocess.run(["/usr/bin/security", "delete-generic-password", "-s", SERVICE.decode(),
                             "-a", account], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if result.returncode not in (0, 44):
        raise OSError("Keychain could not remove this credential")
