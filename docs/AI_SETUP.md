# Connecting live AI

AI features stay visibly **not connected** until a provider is configured. Nothing is faked, and the
Python rules work fully without AI. Settings go in `.streamlit/secrets.toml` (git-ignored) or in
environment variables, never in code. See `.streamlit/secrets.toml.example`.

| Provider | Cost | Setting | Notes |
|---|---|---|---|
| Google Gemini (recommended) | Free tier | `GEMINI_API_KEY` | Key from Google AI Studio. Reads images and PDFs. |
| Anthropic Claude | Paid | `ANTHROPIC_API_KEY` | Optional. |
| Ollama (local) | Free, no key | `AI_PROVIDER = "ollama"` | Needs Ollama installed and a model pulled. Images only, no PDFs. |

## Gemini in three steps
1. Create a key at Google AI Studio (aistudio.google.com/apikey) with your Google account.
2. Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and set `GEMINI_API_KEY`.
   Optional: `GEMINI_MODEL` (default `gemini-flash-lite-latest`). If the model is reported as not found,
   set `GEMINI_MODEL` to a model name shown in AI Studio.
3. Restart the app and prove it with a real call: `python -m src.ai_check`
   (prints SUCCESS only after a real call succeeds), or open Citizen > Home > "AI connection".

If more than one key is set, `AI_PROVIDER` chooses; otherwise Gemini is used first, then Anthropic.

## Things to know
* On Google's free tier, prompts may be used by Google to improve its products. This project sends
  only synthetic data. Do not use the free tier with real personal data.
* Free-tier limits are small. A "busy or limit reached" message means wait and try again.
* Every real call is logged in `ai_calls` (purpose, model, status, token usage; never the key,
  document bytes or OCR text). The key goes in a request header, never in a URL.
* AI output is always a suggestion: it never approves, rejects, authenticates a record or decides
  eligibility. Replies that break these rules fail validation and are not shown.
