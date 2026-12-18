"""Explicit user-approved network sharing from qpick."""
from pathlib import Path
import re
import subprocess
import urllib.parse
import urllib.request

import qcredentials
from qresearch import NoRedirect

def post(url, values):
    opener = urllib.request.build_opener(NoRedirect())
    request = urllib.request.Request(url, urllib.parse.urlencode(values).encode())
    with opener.open(request, timeout=30) as reply:
        result = reply.read(4096).decode().strip()
    if not re.fullmatch(r"https://[^\s]+", result):
        raise ValueError("The service did not return a share link")
    return result

def shorten(url):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Use a web link without credentials")
    if parsed.hostname.lower().startswith(("login.", "auth.")) or re.search(r"(?:token|key|session|code|password)=", parsed.query, re.I):
        raise ValueError("Sign-in links and links with credentials cannot be shortened")
    return post("https://is.gd/create.php", {"format": "simple", "url": url})

def paste(body, visibility, title):
    developer = qcredentials.load("pastebin", "PASTEBIN_DEV_KEY")
    user = qcredentials.load("pastebin-user", "PASTEBIN_USER_KEY")
    if not developer or (visibility == "2" and not user):
        raise ValueError("Configure the Pastebin developer key and the user key for private pastes")
    return post("https://pastebin.com/api/api_post.php",
                {"api_option": "paste", "api_dev_key": developer, "api_user_key": user,
                 "api_paste_private": visibility, "api_paste_code": body,
                 "api_paste_expire_date": "1D", "api_paste_name": title})

def upload(path):
    path = Path(path).expanduser().resolve()
    if not path.is_file() or path.stat().st_size > 4_000_000_000:
        raise ValueError("Choose a regular file under 4 GB")
    # Pass an already opened file as stdin so curl never interprets its local path as form syntax.
    filename = re.sub(r"[^A-Za-z0-9_.-]", "_", path.name)[:150] or "file"
    with path.open("rb") as source:
        reply = subprocess.run(["curl", "--fail", "--silent", "--show-error", "--max-time", "600",
                                "-F", "file=@-;filename=" + filename, "https://temp.sh/upload"],
                               stdin=source, capture_output=True, text=True, check=True)
    url = reply.stdout.strip()
    if not re.fullmatch(r"https://temp\.sh/[^\s]+", url):
        raise ValueError("Temp.sh did not return a share link")
    return url

def redact(text):
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text)
    text = re.sub(r"(?i)(?:https://login\.tailscale\.com/\S+|\b(?:sk-|ghp_|gho_|github_pat_)[A-Za-z0-9_-]{12,})", "[REDACTED]", text)
    return re.sub(r"(?im)^([^\n=]*(?:api[_ -]?key|password|passphrase|authorization|secret|token)\s*[=:])[^\n]+", r"\1 [REDACTED]", text)
