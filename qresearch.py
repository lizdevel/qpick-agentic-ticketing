"""Explicit, bounded research requests. Responses stay on the ticket desk."""
from decimal import Decimal, InvalidOperation
import json
import re
import urllib.error
import urllib.request

import qcredentials

PROVIDERS = {
    "perplexity": ("https://api.perplexity.ai/v1/agent", "PERPLEXITY_API_KEY", ("fast", "low", "medium", "high")),
    "lumo": ("https://lumo-api.proton.me/v1/chat/completions", "LUMO_API_KEY", ("lumo-lite", "lumo-max")),
    "ollama": ("http://127.0.0.1:11434/v1/chat/completions", "OLLAMA_API_KEY", ("qwen3", "gemma3", "llama3.2")),
    "lmstudio": ("http://127.0.0.1:1234/v1/chat/completions", "LM_STUDIO_API_KEY", ()),
    "codex": ("https://api.openai.com/v1/chat/completions", "OPENAI_API_KEY", ()),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", "GEMINI_API_KEY", ()),
}

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def estimate(provider, prompt, settings, tokens):
    if provider in ("ollama", "lmstudio"):
        return Decimal(0)
    def number(key):
        try:
            val = Decimal(settings.get(key, ""))
        except (InvalidOperation, TypeError):
            raise ValueError("Configure " + key.replace("_", " ") + " first") from None
        if not val.is_finite() or val < 0:
            raise ValueError("Invalid " + key.replace("_", " "))
        return val
    cost = ((len(prompt.encode()) + 128) * number("input_rate") + tokens * number("output_rate")) / 1_000_000
    cost += number("request_fee")
    if not settings.get("provider_cap") or number("cap") <= 0 or cost > number("cap"):
        raise ValueError("A provider hard cap and a request budget that covers the estimate are required")
    return cost

def request(provider, model, query, settings, tokens):
    endpoint, variable, _ = PROVIDERS[provider]
    estimate(provider, query, settings, tokens)
    local = provider in ("ollama", "lmstudio")
    token = "" if local else qcredentials.load(provider, settings.get("key_env", variable))
    if not local and not token:
        raise ValueError("No API key configured for " + provider)
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if provider == "perplexity":
        payload = {"input": query, "max_output_tokens": tokens}
        if model in PROVIDERS[provider][2]:
            payload["effort"] = model
        else:
            payload["model"] = model
            payload["tools"] = [{"type": "web_search"}]
    else:
        payload = {"model": model, "messages": [{"role": "user", "content": query}], "max_tokens": tokens}
    if local:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    else:
        opener = urllib.request.build_opener(NoRedirect())
    req = urllib.request.Request(endpoint, json.dumps(payload).encode(), headers=headers, method="POST")
    try:
        with opener.open(req, timeout=180) as reply:
            result = json.loads(reply.read(2_000_000))
    except urllib.error.HTTPError as error:
        raise ValueError("Provider returned HTTP %d" % error.code) from None
    if provider == "perplexity":
        output = result.get("output", [])
        answer = "\n\n".join(part["text"] for item in output if item.get("type") == "message"
                            for part in item.get("content", []) if part.get("type") == "output_text")
        sources = [entry["url"] for item in output if item.get("type") == "search_results"
                   for entry in item.get("results", []) if re.match(r"^https?://", entry.get("url", ""))]
        if sources: answer += "\n\n## Sources\n\n" + "\n".join("- " + url for url in dict.fromkeys(sources))
    else:
        answer = result["choices"][0]["message"]["content"]
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("The provider returned no text")
    return answer, result
