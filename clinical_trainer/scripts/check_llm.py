"""Diagnose the OpenRouter connection:  python -m scripts.check_llm
Calls each configured model directly and prints the real HTTP status and error text."""
import httpx

from app.config import settings

print("Key set:", bool(settings.openrouter_api_key), "| key starts with:", settings.openrouter_api_key[:8] or "(empty)")
for model in dict.fromkeys([settings.model_id, settings.fallback_model_id]):
    print(f"\n--- {model}")
    try:
        r = httpx.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={"Authorization": f"Bearer {settings.openrouter_api_key}"},
            json={"model": model, "messages": [{"role": "user", "content": "Reply with the single word: ok"}], "max_tokens": 20},
            timeout=60,
        )
        print("HTTP", r.status_code)
        print(r.text[:600])
    except Exception as e:
        print("FAILED:", type(e).__name__, e)
