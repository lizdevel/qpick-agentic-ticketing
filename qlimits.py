"""Apply qpick's usage ceilings to provider-reported quota windows."""
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import tempfile
import time

def read(path):
    try:
        return json.loads(Path(path).read_text())
    except (FileNotFoundError, ValueError):
        return {}

def temp_caps_path(out):
    return Path(out) / "temp_caps.json"

def read_temp_caps(out):
    data = read(temp_caps_path(out))
    return data if isinstance(data, dict) else {}

def save_temp_caps(out, data):
    path = temp_caps_path(out)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".temp_caps-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w") as handle:
            json.dump(data, handle, indent=2)
            handle.write("\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise

def set_temp_cap(out, grp, new_cap, old_cap, window="weekly"):
    data = read_temp_caps(out)
    clamped = max(1, min(100, int(new_cap)))
    data[grp] = {
        "temp_cap": clamped,
        "old_cap": int(old_cap),
        "window": window,
        "set_at": time.time(),
    }
    save_temp_caps(out, data)
    return clamped

def clear_temp_cap(out, grp):
    data = read_temp_caps(out)
    if grp in data:
        del data[grp]
        save_temp_caps(out, data)

def group(worker, model):
    return "agyclaude" if worker == "gemini" and model.startswith(("claude-", "gpt-")) else worker

def reset_timestamp(value):
    try:
        if isinstance(value, str) and not value.isdecimal():
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        return float(value or 0)
    except (ValueError, TypeError):
        return 0

def _hold_reason(root, worker, now):
    hold_file = root / ("quota-hold." + worker)
    if not hold_file.is_file():
        return ""
    try:
        raw = hold_file.read_text().strip()
        until = float(raw) if raw else (hold_file.stat().st_mtime + 3600)
    except ValueError:
        # Older runners saved a diagnostic instead of an expiry timestamp.
        until = hold_file.stat().st_mtime + 3600 if hold_file.exists() else 0
    except OSError:
        until = now + 3600
    if until > now:
        return "%s out of credits / usage limit · paused until %s" % (worker, time.strftime("%H:%M", time.localtime(until)))
    hold_file.unlink(missing_ok=True)
    return ""

def check(out, worker, model, config=None, usage=None):
    root = Path(out)
    now = time.time()
    held = _hold_reason(root, worker, now)
    if held:
        return held, True
    config = read(root / "auto.json") if config is None else config
    usage = read(root / "quota-snapshot.json") if usage is None else usage
    settings = config.get("usage_limits", {})
    worker_settings = settings.get(worker, {})
    model_settings = worker_settings.get("models", {}).get(model, {})
    grp = group(worker, model)
    observed = usage.get(grp, {})
    ov = read_temp_caps(out).get(grp)
    now = time.time()
    for window, data in observed.items():
        if window == "5h" and worker == "claude" and config.get("claude_plan", "ultra") == "ultra":
            continue
        if window == "fable" and model != "default" and "fable" not in model.lower():
            continue
        if reset_timestamp(data.get("reset")) > 0 and reset_timestamp(data.get("reset")) <= now:
            continue
        used = data.get("used")
        if not isinstance(used, (float, int)):
            continue
        if used >= 100:
            if ov:
                clear_temp_cap(out, grp)
            return "%s %s at 100%% · waits for reset" % (worker, window), True
        base_cap = min(worker_settings.get("cap", 90), model_settings.get("cap", 90))
        effective_cap = max(base_cap, ov["temp_cap"]) if (ov and isinstance(ov.get("temp_cap"), (int, float))) else base_cap
        if used >= effective_cap and max(worker_settings.get("override_until", 0), model_settings.get("override_until", 0)) <= now:
            return "%s %s at %.1f%% · limit %d%%" % (worker, window, used, int(effective_cap)), False
    return "", False

def soft_cap_info(out, worker, model="default", config=None, usage=None):
    root = Path(out)
    now = time.time()
    if _hold_reason(root, worker, now):
        return None
    config = read(root / "auto.json") if config is None else config
    usage = read(root / "quota-snapshot.json") if usage is None else usage
    settings = config.get("usage_limits", {})
    worker_settings = settings.get(worker, {})
    model_settings = worker_settings.get("models", {}).get(model, {})
    grp = group(worker, model)
    observed = usage.get(grp, {})
    ov = read_temp_caps(out).get(grp)
    soft = None
    for window, data in observed.items():
        if window == "5h" and worker == "claude" and config.get("claude_plan", "ultra") == "ultra":
            continue
        if window == "fable" and model != "default" and "fable" not in model.lower():
            continue
        if reset_timestamp(data.get("reset")) > 0 and reset_timestamp(data.get("reset")) <= now:
            continue
        used = data.get("used")
        if not isinstance(used, (float, int)):
            continue
        if used >= 100:
            if ov:
                clear_temp_cap(out, grp)
            return None
        base_cap = min(worker_settings.get("cap", 90), model_settings.get("cap", 90))
        effective_cap = max(base_cap, ov["temp_cap"]) if (ov and isinstance(ov.get("temp_cap"), (int, float))) else base_cap
        if used >= effective_cap and max(worker_settings.get("override_until", 0), model_settings.get("override_until", 0)) <= now and soft is None:
            soft = {
                "worker": worker,
                "group": grp,
                "window": window,
                "used": float(used),
                "cap": int(effective_cap),
                "base_cap": int(base_cap),
                "remaining": max(0.0, 100.0 - float(used)),
                "max_raise": max(0, 100 - int(effective_cap)),
            }
    return soft

def selected_model(out, worker, ticket=None):
    try:
        name = ticket + ".route" if ticket else "use." + worker
        return (Path(out) / name).read_text().split()[0]
    except (OSError, IndexError):
        return "default"

if __name__ == "__main__":
    _, out, worker, *tickets = sys.argv
    reason, _ = check(out, worker, selected_model(out, worker, tickets[0] if tickets else None))
    if reason:
        print(reason)
        sys.exit(1)
