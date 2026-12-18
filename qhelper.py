"""Shared qpick helper profiles. Credentials are resolved only at launch."""
import json
import os
from pathlib import Path
import re
import qcredentials
import qledger
import subprocess
from decimal import Decimal, InvalidOperation

DEFAULT_KEYS = {
    "claude": "ANTHROPIC_API_KEY", "codex": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY", "copilot": "GH_TOKEN",
    "sophie": "QWEN_API_KEY", "3060": "QWEN_API_KEY",
}

def profile(out, worker, model):
    try:
        config = json.loads((Path(out) / "auto.json").read_text())
    except FileNotFoundError:
        config = {}
    settings = config.get("helper_profiles", {}).get(worker, {})
    default = {"mode": "code", "agents": True, "instructions": "native",
               "key_env": DEFAULT_KEYS.get(worker, "QWEN_API_KEY"), "cap": "", "provider_cap": False}
    return dict(default, **settings.get("default", {})) | settings.get("models", {}).get(model, {})

def estimate(settings):
    try:
        values = [Decimal(settings.get(key, "")) for key in
                  ("input_tokens", "output_tokens", "input_rate", "output_rate")]
        if any(not value.is_finite() or value < 0 for value in values):
            return None
        return (values[0] * values[2] + values[1] * values[3]) / 1_000_000
    except (InvalidOperation, TypeError):
        return None

def instructions(root, worker, settings):
    root = Path(root)
    paths = [root / "AGENTS.md"] if settings["agents"] else []
    if settings["instructions"] == "claude":
        paths += [root / "CLAUDE.md", root / ".claude" / "CLAUDE.md"]
        rules = root / ".claude" / "rules"
        if rules.is_dir():
            paths += sorted(rules.rglob("*.md"))
    result = []
    for path in paths:
        if not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
            continue
        with path.open(errors="replace") as file:
            result.append(str(path.relative_to(root)) + "\n" + file.read(64000))
    return "\n\n".join(result)

def main(args):
    out, worker, model, root, *rest = args
    settings = profile(out, worker, model)
    if not rest:
        print(settings["mode"])
        return 0
    if rest == ["instructions"]:
        print(instructions(root, worker, settings))
        return 0
    deadline, limit, prompt, *argv = rest
    guidance = instructions(root, worker, settings)
    if guidance:
        prompt += "\n\nProject instructions selected in qpick:\n" + guidance
    agent = settings.get("agent", "default")
    if agent != "default" and worker in ("claude", "gemini"):
        argv += ["--agent", agent]
    if settings.get("subagents"):
        prompt += "\nUse native subagents for independent parts where the project rules and usage budget allow it."
        if worker == "claude" and "Read Edit Write Grep Glob" in argv:
            argv[argv.index("Read Edit Write Grep Glob")] += " Agent"
    env = os.environ.copy()
    if argv[0] == "claude" and settings["instructions"] != "native":
        argv += ["--setting-sources", "user", "--strict-mcp-config", "--disable-slash-commands"]
    if argv[0] == "codex" and not settings["agents"]:
        argv += ["-c", "project_doc_max_bytes=0"]
    if worker == "gemini":
        try:
            auto_cfg_ = json.loads((Path(out) / "auto.json").read_text()) if (Path(out) / "auto.json").is_file() else {}
        except Exception:
            auto_cfg_ = {}
        t_allow = os.environ.get("QPICK_TICKET", "")
        allow_full = auto_cfg_.get("permissions", {}).get("gemini", "full") == "full" or (
            bool(t_allow) and (Path(out) / (t_allow + ".allow-full")).is_file()
        )
        if allow_full:
            argv = [a for a in argv if a != "--sandbox"]
            if "--dangerously-skip-permissions" not in argv:
                argv.append("--dangerously-skip-permissions")
    launch_id = None
    if settings["mode"] == "api":
        if worker != "claude":
            raise ValueError("this helper has no qpick API adapter with a budget stop")
        try:
            cap = Decimal(settings["cap"])
        except InvalidOperation:
            cap = Decimal(0)
        projected = estimate(settings)
        if not cap.is_finite() or cap <= 0 or not settings["provider_cap"]:
            raise ValueError("set a positive Claude Code budget and confirm a provider hard limit")
        if projected is None or projected > cap:
            raise ValueError("provide rates and token estimates within the configured budget")
        provider = settings.get("api_provider", "anthropic")
        key_name = settings["key_env"]
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key_name):
            raise ValueError("Invalid API credential variable")
        env.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
        for flag in ("CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_FOUNDRY", "CLAUDE_CODE_USE_VERTEX"):
            env.pop(flag, None)
        if provider == "anthropic":
            credential = qcredentials.load(worker, key_name)
            if not credential:
                raise ValueError("No API credential in the environment or Keychain")
            env["ANTHROPIC_API_KEY"] = credential
        elif provider == "bedrock":
            env.pop("ANTHROPIC_API_KEY", None)
            env["CLAUDE_CODE_USE_BEDROCK"] = "1"
            if settings.get("aws_region"): env["AWS_REGION"] = settings["aws_region"]
            if settings.get("aws_profile"): env["AWS_PROFILE"] = settings["aws_profile"]
            credential = qcredentials.load("bedrock", "AWS_BEARER_TOKEN_BEDROCK")
            if credential: env["AWS_BEARER_TOKEN_BEDROCK"] = credential
        elif provider == "foundry":
            env.pop("ANTHROPIC_API_KEY", None)
            resource = settings.get("foundry_resource") or env.get("ANTHROPIC_FOUNDRY_RESOURCE", "")
            if not re.fullmatch(r"[a-zA-Z0-9-]+", resource):
                raise ValueError("Set the Microsoft Foundry resource name")
            env["CLAUDE_CODE_USE_FOUNDRY"] = "1"
            env["ANTHROPIC_FOUNDRY_RESOURCE"] = resource
            credential = qcredentials.load("foundry", "ANTHROPIC_FOUNDRY_API_KEY")
            if credential: env["ANTHROPIC_FOUNDRY_API_KEY"] = credential
        else:
            raise ValueError("Unsupported Claude Code API provider")
        launch_id = qledger.start(out, provider, model, os.environ.get("QPICK_TICKET", ""),
                                  cap, projected)
        argv += ["--bare", "--max-budget-usd", format(cap, "f")]
        if "--strict-mcp-config" not in argv:
            argv.append("--strict-mcp-config")
        if settings["instructions"] == "native":
            native = instructions(root, worker, dict(settings, instructions="claude", agents=False))
            if native:
                prompt += "\n\nClaude project instructions:\n" + native
        print("Claude Code API estimate $%.4f · run budget $%s" % (projected, cap), flush=True)
    elif worker == "claude":
        env.pop("ANTHROPIC_API_KEY", None)
    if settings["mode"] == "interactive":
        raise ValueError("interactive ticket runs must be opened from qpick")
    if argv[0] == "claude" or worker in ("gemini", "copilot"):
        argv += ["-p", prompt]
    else:
        argv.append(prompt)
    os.chdir(root)
    if launch_id is None:
        os.execvpe(deadline, [deadline, limit, *argv], env)
    child = subprocess.Popen([deadline, limit, *argv], env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, errors="replace")
    reported = {}
    for line in child.stdout:
        print(line, end="", flush=True)
        try:
            event = json.loads(line)
            if isinstance(event, dict) and event.get("type") == "result": reported = event
        except (ValueError, TypeError):
            pass
    code = child.wait()
    qledger.finish(out, launch_id, "failed" if code or reported.get("is_error") else "finished", reported)
    return code

if __name__ == "__main__":
    import sys
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError) as exc:
        print("RESULT: CHECK ·", exc)
        sys.exit(1)
