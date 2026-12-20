"""Groq LLM wrapper with retry + robust JSON parsing."""
import json
import re
import time

from .config import settings

_client = None


def _groq():
    global _client
    if _client is None:
        if not settings.groq_api_key:
            raise RuntimeError("GROQ_API_KEY is not set")
        from groq import Groq

        _client = Groq(api_key=settings.groq_api_key)
    return _client


def chat(messages: list, temperature: float = 0.1, json_mode: bool = False, max_tokens: int = 1500) -> str:
    kwargs = {"response_format": {"type": "json_object"}} if json_mode else {}
    for attempt in range(4):
        try:
            resp = _groq().chat.completions.create(
                model=settings.groq_model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                **kwargs,
            )
            return resp.choices[0].message.content or ""
        except Exception:
            if attempt == 3:
                raise
            time.sleep(2 ** (attempt + 1))  # rate limits on free tier


def parse_json(text: str) -> dict:
    try:
        return json.loads(text)
    except Exception:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                pass
    return {}


def json_chat(system: str, user: str, max_tokens: int = 1500) -> dict:
    out = chat(
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        json_mode=True,
        max_tokens=max_tokens,
    )
    return parse_json(out)
