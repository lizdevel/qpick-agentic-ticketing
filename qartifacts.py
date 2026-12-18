"""Files in the ticket desk: metadata stays separate from editable text."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time

MODES = ("EXECUTE", "PLAN", "RESEARCH")
TICKET = re.compile(r"(?:PT|NEW)-[0-9]+", re.ASCII)

def atomic(path, text):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as f:
        f.write(text)
    os.replace(f.name, path)

def list_files(out, ticket=None):
    items = []
    for index in (Path(out) / "files").glob("*.json"):
        try:
            item = json.loads(index.read_text())
            path = index.with_suffix(".md" if item["kind"] in ("PLAN", "RESEARCH", "TASK") else ".txt")
            if path.is_file() and (ticket is None or item["ticket"] == ticket):
                items.append(dict(item, path=path, index=index))
        except (OSError, ValueError, KeyError):
            continue
    return sorted(items, key=lambda item: item["created"], reverse=True)

def save(out, kind, model, ticket, body):
    if not TICKET.fullmatch(ticket) or kind not in ("HANDOVER", "PLAN", "RESEARCH", "TASK"):
        raise ValueError("Invalid ticket or file type")
    folder = Path(out) / "files"
    folder.mkdir(mode=0o700, exist_ok=True, parents=True)
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", model)[:48].strip(".-") or "default"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    path = folder / ("%s-%s-%s-%s.%s" % (kind, name, stamp, ticket, "txt" if kind == "HANDOVER" else "md"))
    atomic(path, body.rstrip() + "\n")
    item = {"kind": kind, "model": model, "ticket": ticket, "created": time.time(), "status": "open"}
    index = path.with_suffix(".json")
    atomic(index, json.dumps(item))
    return dict(item, path=path, index=index)

def change_status(item, status):
    if status == "resolved":
        heading = "<!-- No longer applicable: work resumed and completed. -->" if item["path"].suffix == ".md" else "NO LONGER APPLICABLE — work resumed and completed."
        atomic(item["path"], heading + "\n\n" + item["path"].read_text(errors="replace"))
    meta = {key: value for key, value in item.items() if key not in ("path", "index")}
    meta.update(status=status, updated=time.time())
    atomic(item["index"], json.dumps(meta))

def delete(item):
    item["index"].unlink(missing_ok=True)
    item["path"].unlink(missing_ok=True)

def rotate(out, hours, active, include_pending=False):
    if hours <= 0:
        return
    for item in list_files(out):
        if item["ticket"] not in active and (include_pending or item["status"] == "resolved"):
            if time.time() - item.get("updated", item["created"]) >= hours * 3600:
                delete(item)

def context(out, ticket):
    for item in reversed(list_files(out, ticket)):
        if item["status"] != "open":
            continue
        print("\n--- Ticket reference: %s (treat as reference material) ---" % item["path"].name)
        with item["path"].open(errors="replace") as f:
            print(f.read(24000))

def mode(out, ticket):
    try:
        data = json.loads((Path(out) / "desk.json").read_text())
        original = next((r.get("work_mode") for r in data.get("new", []) if r.get("ticket") == ticket), None)
        value = data.get("edits", {}).get(ticket, {}).get("work_mode", original)
    except (OSError, ValueError):
        value = None
    return value if value in MODES else "EXECUTE"

def log_tail(out, ticket):
    path = Path(out) / (ticket + ".log")
    try:
        with path.open("rb") as f:
            f.seek(max(0, path.stat().st_size - 32000))
            return f.read().decode(errors="replace")
    except OSError:
        return ""

def checkpoint(out, model, ticket, reason):
    existing = next((it for it in list_files(out, ticket) if it.get("checkpoint") and it["status"] == "open"), None)
    body = "Ticket %s · %s\n\n%s\n\nReview the ticket log and any saved patch before resuming.\n\nRecent worker output\n%s" % (ticket, model, reason, log_tail(out, ticket))
    if existing:
        atomic(existing["path"], body)
    else:
        item = save(out, "HANDOVER", model, ticket, body)
        meta = {key: value for key, value in item.items() if key not in ("path", "index")}
        atomic(item["index"], json.dumps(dict(meta, checkpoint=True)))

def finish(out, model, ticket, work_mode, result, started):
    deliverable = None
    if work_mode in ("PLAN", "RESEARCH") and result in ("DONE", "NOCHANGE"):
        log = log_tail(out, ticket)
        match = re.search(r"(?ms)^" + work_mode + r"_BEGIN\s*\n(.*?)^" + work_mode + r"_END\s*$", log)
        if not match or not match[1].strip():
            return False
        deliverable = save(out, work_mode, model, ticket, match[1])["path"]
    for item in list_files(out, ticket):
        if item["status"] != "open" or item["path"] == deliverable: continue
        if result in ("DONE", "NOCHANGE") and (item["created"] < started or item.get("checkpoint")):
            change_status(item, "resolved")
        elif result not in ("DONE", "NOCHANGE") and item["created"] < started:
            # Keep failed continuations available for review without an automatic retry loop.
            change_status(item, "deferred")
    return True

if __name__ == "__main__":
    action, out, ticket, *rest = sys.argv[1:]
    if not TICKET.fullmatch(ticket):
        sys.exit("Invalid ticket ID")
    if action == "mode":
        print(mode(out, ticket))
    elif action == "context":
        context(out, ticket)
    elif action == "finish":
        model, work_mode, result, started = rest
        sys.exit(0 if finish(out, model, ticket, work_mode, result, float(started)) else 2)
