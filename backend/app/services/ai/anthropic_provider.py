import httpx
from app.services.ai.base import BaseAIProvider, post_openai_compatible, resolve_openai_compatible_route


class AnthropicProvider(BaseAIProvider):
    provider_key = "anthropic"

    async def _call_api(self, prompt: str) -> str:
        url, model = resolve_openai_compatible_route(
            self.api_key, "https://api.anthropic.com/v1/messages", self.model_name, self.provider_key
        )
        if url != "https://api.anthropic.com/v1/messages":
            return await post_openai_compatible(
                url, self.api_key, model, self.temperature, prompt, self.timeout_seconds, "Anthropic-compat"
            )

        headers = {
            "x-api-key": self.api_key.strip(),
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        payload = {
            "model": model,
            "max_tokens": 1024,
            "temperature": self.temperature,
            "system": "You are a quantitative Spot crypto analyst. Output valid JSON only.",
            "messages": [{"role": "user", "content": prompt}],
        }
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.post(url, headers=headers, json=payload)
            if resp.status_code >= 400:
                raise RuntimeError(f"Anthropic HTTP {resp.status_code}: {resp.text[:300]}")
            return resp.json()["content"][0]["text"]
