"""Apply qpick's usage ceilings to provider-reported quota windows."""
from datetime import datetime
import json
from pathlib import Path
import sys
import time

def read(path):
    try:
        return json.loads(Path(path).read_text())
    except (FileNotFoundError, ValueError):
        return {}

def group(worker, model):
    return "agyclaude" if worker == "gemini" and model.startswith(("claude-", "gpt-")) else worker

def reset_timestamp(value):
    try:
        if isinstance(value, str) and not value.isdecimal():
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        return float(value or 0)
    except (ValueError, TypeError):
        return 0

def check(out, worker, model, config=None, usage=None):
    root = Path(out)
    now = time.time()
    hold_file = root / ("quota-hold." + worker)
    if hold_file.is_file():
        try:
            raw = hold_file.read_text().strip()
            until = float(raw) if raw else (hold_file.stat().st_mtime + 3600)
        except ValueError:
            # Older runners saved a diagnostic instead of an expiry timestamp.
            until = hold_file.stat().st_mtime + 3600 if hold_file.exists() else 0
        except OSError:
            until = now + 3600
        if until > now:
            return "%s out of credits / usage limit · paused until %s" % (worker, time.strftime("%H:%M", time.localtime(until))), True
        hold_file.unlink(missing_ok=True)
    config = read(root / "auto.json") if config is None else config
    usage = read(root / "quota-snapshot.json") if usage is None else usage
    settings = config.get("usage_limits", {})
    worker_settings = settings.get(worker, {})
    model_settings = worker_settings.get("models", {}).get(model, {})
    observed = usage.get(group(worker, model), {})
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
            return "%s %s at 100%% · waits for reset" % (worker, window), True
        cap = min(worker_settings.get("cap", 90), model_settings.get("cap", 90))
        if used >= cap and max(worker_settings.get("override_until", 0), model_settings.get("override_until", 0)) <= now:
            return "%s %s at %.1f%% · limit %d%%" % (worker, window, used, cap), False
    return "", False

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
