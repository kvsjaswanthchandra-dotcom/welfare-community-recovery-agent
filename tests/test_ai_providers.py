"""AI provider choice and the Gemini / Ollama adapters. No network: HTTP is faked."""

import io
import json
import urllib.error

import pytest

from src import ai_providers as prov, ai_service as ai, database
from src.seed import seed


@pytest.fixture
def settings(monkeypatch):
    values: dict[str, str] = {}
    monkeypatch.setattr(ai, "_secret", lambda name: values.get(name))
    return values


@pytest.fixture
def db():
    connection = database.connect(":memory:")
    database.create_tables(connection)
    seed(connection)
    yield connection
    connection.close()


class FakeHTTP:
    """Stands in for urllib.request.urlopen and records what was sent."""

    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.requests = reply, error, []

    def __call__(self, request, timeout):
        self.requests.append(request)
        if self.error:
            raise self.error
        return io.BytesIO(json.dumps(self.reply).encode())


def gemini_reply(text, finish="STOP"):
    return {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": finish}],
            "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 5}}


def test_no_settings_means_not_connected(settings):
    assert ai.get_provider() is None and not ai.is_connected()
    assert "GEMINI_API_KEY" in ai.HOW_TO_CONNECT


def test_provider_is_chosen_from_the_key_present(settings):
    settings["ANTHROPIC_API_KEY"] = "sk-ant-x"
    assert ai.get_provider() == "anthropic" and ai.get_model() == ai.DEFAULT_MODEL
    settings["GEMINI_API_KEY"] = "g-key"
    assert ai.get_provider() == "gemini" and ai.get_api_key() == "g-key"
    assert ai.get_model() == "gemini-flash-lite-latest"
    settings["GEMINI_MODEL"] = "gemini-custom"
    assert ai.get_model() == "gemini-custom"
    settings["AI_PROVIDER"] = "anthropic"  # an explicit choice wins
    assert ai.get_provider() == "anthropic" and ai.get_api_key() == "sk-ant-x"


def test_ollama_needs_no_key_but_must_be_chosen(settings):
    assert ai.get_provider() is None
    settings["AI_PROVIDER"] = "ollama"
    assert ai.is_connected() and ai.get_model() == "llama3.2"
    assert "no key" in ai.key_source()


def test_gemini_request_keeps_the_key_out_of_the_url_and_sends_documents():
    http = FakeHTTP(gemini_reply('{"ok": true}'))
    client = prov.GeminiClient("secret-key", opener=http)
    reply = client.messages.create(model="gemini-x", max_tokens=100, system="Be brief.", messages=[{
        "role": "user", "content": [
            {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": "JVBE"}},
            {"type": "text", "text": "Read it."}]}])
    request = http.requests[0]
    assert "secret-key" not in request.full_url and request.get_header("X-goog-api-key") == "secret-key"
    body = json.loads(request.data)
    assert body["system_instruction"]["parts"][0]["text"] == "Be brief."
    assert body["contents"][0]["parts"][0] == {"inline_data": {"mime_type": "application/pdf", "data": "JVBE"}}
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert reply.stop_reason == "end_turn" and reply.content[0].text == '{"ok": true}'
    assert reply.usage.input_tokens == 12 and reply.usage.output_tokens == 5


@pytest.mark.parametrize("data, stop", [
    (gemini_reply("{}", "MAX_TOKENS"), "max_tokens"),
    (gemini_reply("", "SAFETY"), "refusal"),
    ({"promptFeedback": {"blockReason": "SAFETY"}}, "refusal"),
    ({"candidates": []}, "refusal"),
])
def test_gemini_stop_reasons_map_to_the_shared_handling(data, stop):
    reply = prov.GeminiClient("k", opener=FakeHTTP(data)).messages.create(
        model="m", max_tokens=10, system="s", messages=[{"role": "user", "content": "hi"}])
    assert reply.stop_reason == stop


def _http_error(code, body=""):
    return urllib.error.HTTPError("https://x", code, "err", {}, io.BytesIO(body.encode()))


@pytest.mark.parametrize("error, kind", [
    (_http_error(400, '{"error": {"details": [{"reason": "API_KEY_INVALID"}]}}'), "auth"),
    (_http_error(403, "free tier is not available"), "forbidden"),
    (_http_error(404), "not_found"),
    (_http_error(429), "rate_limit"),
    (_http_error(500), "status"),
    (_http_error(503, "overloaded"), "unavailable"),
    (urllib.error.URLError("no route"), "connection"),
    (TimeoutError(), "timeout"),
])
def test_http_problems_become_provider_errors(error, kind):
    with pytest.raises(prov.ProviderError) as caught:
        prov.GeminiClient("k", opener=FakeHTTP(error=error)).messages.create(
            model="m", max_tokens=10, system="s", messages=[{"role": "user", "content": "hi"}])
    assert caught.value.kind == kind


def test_full_gemini_call_is_validated_and_logged(settings, db, monkeypatch):
    settings["GEMINI_API_KEY"] = "g-key"
    http = FakeHTTP(gemini_reply('{"ok": true}'))
    monkeypatch.setattr(ai, "_make_client", lambda provider, key: prov.GeminiClient(key, opener=http))
    result = ai.test_connection(db, None)
    assert result["status"] == "OK" and result["model"] == "gemini-flash-lite-latest"
    row = db.execute("SELECT model_name, status, input_json, output_json FROM ai_calls ORDER BY ai_call_id DESC").fetchone()
    assert row["status"] == "OK" and "g-key" not in (row["input_json"] + (row["output_json"] or ""))


def test_gemini_reply_that_breaks_the_rules_is_rejected(settings, db, monkeypatch):
    settings["GEMINI_API_KEY"] = "g-key"
    http = FakeHTTP(gemini_reply("not json at all"))
    monkeypatch.setattr(ai, "_make_client", lambda provider, key: prov.GeminiClient(key, opener=http))
    assert ai.test_connection(db, None)["status"] == "INVALID_OUTPUT"


def test_gemini_failure_is_reported_in_plain_words_and_logged(settings, db, monkeypatch):
    settings["GEMINI_API_KEY"] = "g-key"
    http = FakeHTTP(error=_http_error(403, "free tier is not available for this project"))
    monkeypatch.setattr(ai, "_make_client", lambda provider, key: prov.GeminiClient(key, opener=http))
    result = ai.test_connection(db, None)
    assert result["status"] == "ERROR" and "free tier" in result["message"]
    assert db.execute("SELECT status FROM ai_calls ORDER BY ai_call_id DESC").fetchone()[0] == "ERROR"


def test_ollama_request_shape():
    http = FakeHTTP({"message": {"content": '{"ok": true}'}, "done_reason": "stop",
                     "prompt_eval_count": 3, "eval_count": 2})
    reply = prov.OllamaClient("http://localhost:11434/", opener=http).messages.create(
        model="llama3.2", max_tokens=50, system="sys", messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "iVBO"}},
            {"type": "text", "text": "hello"}]}])
    body = json.loads(http.requests[0].data)
    assert http.requests[0].full_url == "http://localhost:11434/api/chat"
    assert body["format"] == "json" and body["messages"][1]["images"] == ["iVBO"]
    assert reply.content[0].text == '{"ok": true}' and reply.usage.output_tokens == 2
