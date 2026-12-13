"""Non-Anthropic AI providers, shaped like the small part of the Anthropic client ai_service uses.

ai_service calls client.messages.create(model=, max_tokens=, system=, messages=[...]) and reads
response.stop_reason, response.content[*].text and response.usage. Each adapter here offers exactly
that, so validation, safety checks and logging in ai_service stay the same for every provider.

Providers
  gemini  Google Gemini API (Google AI Studio key, has a free tier). Key: GEMINI_API_KEY.
  ollama  A local Ollama server (free, no key, nothing leaves the computer). OLLAMA_HOST.

Only the standard library is used for HTTP, so no new package is needed. Keys go in a request
header, never in the URL, and are never logged.
"""

import json
import socket
import urllib.error
import urllib.request
from types import SimpleNamespace

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_OLLAMA_HOST = "http://localhost:11434"


class ProviderError(Exception):
    """kind: auth | rate_limit | unavailable | timeout | connection | not_found | forbidden | status."""

    def __init__(self, kind: str, status_code: int | None = None, detail: str = ""):
        super().__init__(f"{kind} ({status_code}): {detail}"[:300])
        self.kind, self.status_code, self.detail = kind, status_code, detail


def _response(text: str, stop_reason: str, input_tokens, output_tokens):
    return SimpleNamespace(stop_reason=stop_reason, _request_id=None,
                           content=[SimpleNamespace(type="text", text=text)],
                           usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens))


def _post(url: str, body: dict, headers: dict, timeout: float, opener=urllib.request.urlopen) -> dict:
    request = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", **headers})
    try:
        with opener(request, timeout=timeout) as reply:
            return json.loads(reply.read().decode("utf-8"))
    except urllib.error.HTTPError as problem:
        text = ""
        try:
            text = problem.read().decode("utf-8", "replace")[:500]
        except Exception:  # noqa: BLE001
            pass
        code = problem.code
        if code == 400 and ("API_KEY_INVALID" in text or "API key not valid" in text):
            raise ProviderError("auth", code, "invalid key") from None
        kind = {401: "auth", 403: "forbidden", 404: "not_found", 429: "rate_limit",
                503: "unavailable"}.get(code, "status")
        raise ProviderError(kind, code, text) from None
    except (TimeoutError, socket.timeout):
        raise ProviderError("timeout") from None
    except urllib.error.URLError as problem:
        if isinstance(problem.reason, (TimeoutError, socket.timeout)):
            raise ProviderError("timeout") from None
        raise ProviderError("connection", None, str(problem.reason)[:200]) from None


def _blocks(content) -> list[dict]:
    """Anthropic-style content (a string or a list of blocks) -> a plain list of blocks."""
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return list(content)


# --- Gemini ----------------------------------------------------------------------------------


class _GeminiMessages:
    def __init__(self, key: str, timeout: float, opener):
        self._key, self._timeout, self._opener = key, timeout, opener

    def create(self, *, model: str, max_tokens: int, system: str, messages: list, **_ignored):
        parts = []
        for block in _blocks(messages[-1]["content"]):
            if block["type"] == "text":
                parts.append({"text": block["text"]})
            elif block["type"] in ("image", "document"):
                source = block["source"]
                parts.append({"inline_data": {"mime_type": source["media_type"], "data": source["data"]}})
        body = {"system_instruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"maxOutputTokens": max_tokens, "responseMimeType": "application/json"}}
        data = _post(GEMINI_URL.format(model=model), body, {"x-goog-api-key": self._key},
                     self._timeout, self._opener)
        usage = data.get("usageMetadata") or {}
        tokens = usage.get("promptTokenCount"), usage.get("candidatesTokenCount")
        if (data.get("promptFeedback") or {}).get("blockReason"):
            return _response("", "refusal", *tokens)
        candidates = data.get("candidates") or []
        if not candidates:
            return _response("", "refusal", *tokens)
        first = candidates[0]
        text = "".join(p.get("text", "") for p in (first.get("content") or {}).get("parts", [])
                       if not p.get("thought"))
        finish = first.get("finishReason", "STOP")
        stop = {"STOP": "end_turn", "MAX_TOKENS": "max_tokens"}.get(finish, "refusal")
        return _response(text, stop, *tokens)


class GeminiClient:
    def __init__(self, api_key: str, timeout: float = 90.0, opener=urllib.request.urlopen):
        self.messages = _GeminiMessages(api_key, timeout, opener)


# --- Ollama (local) ----------------------------------------------------------------------------


class _OllamaMessages:
    def __init__(self, host: str, timeout: float, opener):
        self._host, self._timeout, self._opener = host.rstrip("/"), timeout, opener

    def create(self, *, model: str, max_tokens: int, system: str, messages: list, **_ignored):
        texts, images = [], []
        for block in _blocks(messages[-1]["content"]):
            if block["type"] == "text":
                texts.append(block["text"])
            elif block["type"] == "image":
                images.append(block["source"]["data"])
            # PDFs cannot be sent to Ollama; the OCR text in the facts is used instead.
        user = {"role": "user", "content": "\n\n".join(texts)}
        if images:
            user["images"] = images
        body = {"model": model, "stream": False, "format": "json",
                "options": {"num_predict": max_tokens},
                "messages": [{"role": "system", "content": system}, user]}
        data = _post(f"{self._host}/api/chat", body, {}, self._timeout, self._opener)
        stop = "max_tokens" if data.get("done_reason") == "length" else "end_turn"
        return _response((data.get("message") or {}).get("content", ""), stop,
                         data.get("prompt_eval_count"), data.get("eval_count"))


class OllamaClient:
    def __init__(self, host: str = DEFAULT_OLLAMA_HOST, timeout: float = 180.0, opener=urllib.request.urlopen):
        self.messages = _OllamaMessages(host, timeout, opener)
