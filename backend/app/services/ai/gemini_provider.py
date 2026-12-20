import httpx
from app.services.ai.base import BaseAIProvider, post_openai_compatible, resolve_openai_compatible_route


class GeminiProvider(BaseAIProvider):
    provider_key = "gemini"

    async def _call_api(self, prompt: str) -> str:
        key = self.api_key.strip()
        url, model = resolve_openai_compatible_route(
            key, "https://generativelanguage.googleapis.com", self.model_name, self.provider_key
        )
        if url != "https://generativelanguage.googleapis.com":
            return await post_openai_compatible(
                url, key, model, self.temperature, prompt, self.timeout_seconds, "Gemini-compat"
            )

        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": self.temperature,
                "responseMimeType": "application/json",
            },
        }

        async def _send_native(target_model: str) -> httpx.Response:
            native_url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{target_model}:generateContent?key={key}"
            )
            return await client.post(native_url, json=payload)

        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await _send_native(model)
            if resp.status_code == 404:
                # Try gemini-3.5-flash-lite first, then query available generateContent models
                resp = await _send_native("gemini-3.5-flash-lite")
                if resp.status_code == 404:
                    m_resp = await client.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={key}")
                    if m_resp.status_code == 200:
                        for m in m_resp.json().get("models", []):
                            if "generateContent" in m.get("supportedGenerationMethods", []) and "gemini" in m.get("name", ""):
                                fallback_model = m["name"].replace("models/", "")
                                resp = await _send_native(fallback_model)
                                if resp.status_code < 400:
                                    break
            if resp.status_code >= 400:
                raise RuntimeError(f"Gemini HTTP {resp.status_code}: {resp.text[:300]}")
            return resp.json()["candidates"][0]["content"]["parts"][0]["text"]
