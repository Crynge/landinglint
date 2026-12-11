"""Optional bring-your-own-key AI explanation. Never required.

The lint itself is complete, offline and free. This module only runs when
the user explicitly passes ``--explain`` *and* has supplied their own key
(or pointed at their own local Ollama). No key is bundled, nothing is sent
anywhere by default, and what is sent is the findings JSON — not the page
HTML. A missing key or a failed request never fails the audit.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-4o-mini"
DEFAULT_OLLAMA_MODEL = "llama3.1"
DEFAULT_OLLAMA_URL = "http://localhost:11434"

SYSTEM_PROMPT = (
    "You are a conversion rate optimisation consultant reading the output of "
    "a static HTML linter. Work only from the findings given: do not invent "
    "traffic, conversion rates, revenue, testimonials or facts about the "
    "business, and remember JavaScript-rendered content was not seen. Reply "
    "with: (1) a prioritised fix plan, highest-impact first, grouping fixes "
    "that ship together; (2) two or three headline rewrites and CTA labels "
    "if the findings call for them, clearly marked as drafts to test; "
    "(3) what to measure after shipping. Be specific and brief."
)

SKIP_NOTE = ("AI explanation skipped: no API key set (the full lint above "
             "needs none). To enable it, set LANDINGLINT_LLM_API_KEY to your "
             "own key, or run a local model with --explain --ollama.")


def _urllib_transport(url: str, headers: dict, payload: dict,
                      timeout: float) -> dict:
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8", errors="replace"))


def _prompt(results: list[dict]) -> str:
    slim = [{
        "source": r["source"],
        "score": r["score"],
        "category_scores": r["category_scores"],
        "stats": r["stats"],
        "findings": r["findings"],
    } for r in results]
    return ("Here is the landinglint output (findings only, no page HTML). "
            "Give me the fix plan.\n\n" + json.dumps(slim, indent=2))


def explain(results: list[dict], env: dict | None = None,
            ollama_url: str | None = None, transport=None,
            timeout: float = 60.0) -> tuple[str | None, str]:
    """Return (explanation or None, note). Never raises for config/network."""
    env = os.environ if env is None else env
    transport = transport or _urllib_transport
    key = env.get("LANDINGLINT_LLM_API_KEY") or env.get("OPENAI_API_KEY") or ""
    ollama_url = ollama_url or env.get("LANDINGLINT_OLLAMA_URL") or None
    model = env.get("LANDINGLINT_LLM_MODEL") or ""

    if not key and not ollama_url:
        return None, SKIP_NOTE

    try:
        if ollama_url and not key:
            url = ollama_url.rstrip("/") + "/api/chat"
            payload = {
                "model": model or DEFAULT_OLLAMA_MODEL,
                "stream": False,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": _prompt(results)},
                ],
            }
            data = transport(url, {}, payload, timeout)
            text = (data.get("message") or {}).get("content", "").strip()
            where = f"local Ollama ({payload['model']})"
        else:
            base = (env.get("LANDINGLINT_LLM_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
            url = base + "/chat/completions"
            payload = {
                "model": model or DEFAULT_MODEL,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": _prompt(results)},
                ],
            }
            data = transport(url, {"Authorization": f"Bearer {key}"},
                             payload, timeout)
            choices = data.get("choices") or []
            text = ((choices[0].get("message") or {}).get("content", "").strip()
                    if choices else "")
            where = f"your LLM key ({payload['model']} via {base})"
    except (OSError, urllib.error.URLError, ValueError, KeyError,
            IndexError, AttributeError, TypeError) as exc:
        # Deliberately no key, header or payload in this message.
        return None, (f"AI explanation unavailable ({type(exc).__name__}: {exc}). "
                      "The lint results above are complete without it.")

    if not text:
        return None, ("AI explanation unavailable: the model returned no text. "
                      "The lint results above are complete without it.")
    return text, f"Generated with {where}, from the findings only. Drafts to test, not promises."
