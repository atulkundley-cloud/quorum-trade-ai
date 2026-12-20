from app.services.ai.base import BaseAIProvider, post_openai_compatible, resolve_openai_compatible_route


class DeepSeekProvider(BaseAIProvider):
    provider_key = "deepseek"

    async def _call_api(self, prompt: str) -> str:
        url, model = resolve_openai_compatible_route(
            self.api_key, "https://api.deepseek.com/chat/completions", self.model_name, self.provider_key
        )
        return await post_openai_compatible(
            url, self.api_key, model, self.temperature, prompt, self.timeout_seconds, "DeepSeek"
        )
