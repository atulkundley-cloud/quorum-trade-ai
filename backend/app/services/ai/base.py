import asyncio
import json
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple
import httpx

from app.schemas.trading import AIAnalysisOutput


def resolve_openai_compatible_route(
    api_key: str,
    official_url: str,
    model_name: str,
    provider_key: str,
) -> Tuple[str, str]:
    """
    Routes official keys to their native endpoint, and automatically routes
    free-tier keys (Groq gsk_, OpenRouter sk-or-, HuggingFace hf_, Gemini AIza)
    to their OpenAI-compatible endpoints so users can test all 5 slots with free keys.
    """
    key = (api_key or "").strip()
    model = (model_name or "").strip()

    if key.startswith("gsk_"):
        groq_defaults = {
            "gemini": "llama-3.1-8b-instant",
            "deepseek": "llama-3.1-8b-instant",
            "openai": "llama-3.1-8b-instant",
            "anthropic": "llama-3.1-8b-instant",
            "meta": "llama-3.1-8b-instant",
        }
        mapped = groq_defaults.get(provider_key, "llama-3.3-70b-versatile")
        if model in ("", "default", "deepseek-chat", "gpt-4o-mini", "claude-3-5-sonnet-latest", "Llama-3.3-70B-Instruct", "gemini-2.5-flash"):
            model = mapped
        return "https://api.groq.com/openai/v1/chat/completions", model

    if key.startswith("sk-or-"):
        or_defaults = {
            "gemini": "google/gemma-3-27b-it:free",
            "deepseek": "deepseek/deepseek-chat-v3-0324:free",
            "openai": "meta-llama/llama-3.3-70b-instruct:free",
            "anthropic": "mistralai/mistral-small-3.1-24b-instruct:free",
            "meta": "meta-llama/llama-3.3-70b-instruct:free",
        }
        if model in ("", "default", "deepseek-chat", "gpt-4o-mini", "claude-3-5-sonnet-latest", "Llama-3.3-70B-Instruct", "gemini-2.5-flash"):
            model = or_defaults.get(provider_key, "meta-llama/llama-3.3-70b-instruct:free")
        return "https://openrouter.ai/api/v1/chat/completions", model

    if key.startswith("hf_"):
        if model in ("", "default", "deepseek-chat", "gpt-4o-mini", "claude-3-5-sonnet-latest", "Llama-3.3-70B-Instruct"):
            model = "meta-llama/Llama-3.3-70B-Instruct"
        return "https://router.huggingface.co/v1/chat/completions", model

    if key.startswith("csk-"):
        if model in ("", "default", "deepseek-chat", "gpt-4o-mini", "claude-3-5-sonnet-latest", "Llama-3.3-70B-Instruct", "gemini-3.5-flash-lite"):
            model = "llama-3.3-70b"
        return "https://api.cerebras.ai/v1/chat/completions", model

    if key.startswith(("ghp_", "github_pat_")):
        gh_defaults = {
            "openai": "gpt-4o-mini",
            "deepseek": "DeepSeek-R1",
            "meta": "Meta-Llama-3.3-70B-Instruct",
            "anthropic": "gpt-4o-mini",
            "gemini": "gpt-4o-mini",
        }
        if model in ("", "default", "deepseek-chat", "claude-3-5-sonnet-latest", "Llama-3.3-70B-Instruct", "gemini-3.5-flash-lite"):
            model = gh_defaults.get(provider_key, "gpt-4o-mini")
        return "https://models.inference.ai.azure.com/chat/completions", model

    if key.startswith("nvapi-"):
        nv_defaults = {
            "deepseek": "nvidia/nemotron-3.5-bolt-e4b",
            "meta": "nvidia/nemotron-3.5-bolt-e4b",
            "openai": "nvidia/nemotron-3.5-bolt-e4b",
            "anthropic": "nvidia/nemotron-3.5-bolt-e4b",
            "gemini": "nvidia/nemotron-3.5-bolt-e4b",
        }
        if model in ("", "default", "deepseek-chat", "gpt-4o-mini", "claude-3-5-sonnet-latest", "Llama-3.3-70B-Instruct", "gemini-3.5-flash-lite", "deepseek-ai/deepseek-r1"):
            model = nv_defaults.get(provider_key, "nvidia/nemotron-3.5-bolt-e4b")
        return "https://integrate.api.nvidia.com/v1/chat/completions", model

    if key.startswith("AIza") and provider_key != "gemini":
        return "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", "gemini-3.5-flash-lite"

    return official_url, model


async def post_openai_compatible(
    url: str,
    api_key: str,
    model: str,
    temperature: float,
    prompt: str,
    timeout_seconds: int,
    provider_label: str,
) -> str:
    """Shared OpenAI-compatible chat completion helper with automatic Groq model fallback on 404."""
    key = api_key.strip()
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }

    async def _send(target_model: str) -> httpx.Response:
        payload = {
            "model": target_model,
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": "You are a quantitative Spot crypto analyst. Output valid JSON only."},
                {"role": "user", "content": prompt},
            ],
            "response_format": {"type": "json_object"},
        }
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            return await client.post(url, headers=headers, json=payload)

    resp = await _send(model)
    is_model_err = resp.status_code == 404 or (
        resp.status_code == 400 and ("model_decommissioned" in resp.text or "model_not_found" in resp.text)
    )
    if is_model_err and ("api.groq.com" in url or "integrate.api.nvidia.com" in url):
        models_url = (
            "https://api.groq.com/openai/v1/models"
            if "api.groq.com" in url
            else "https://integrate.api.nvidia.com/v1/models"
        )
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            m_resp = await client.get(models_url, headers=headers)
            if m_resp.status_code == 200:
                models = [
                    m["id"]
                    for m in m_resp.json().get("data", [])
                    if isinstance(m.get("id"), str)
                    and "whisper" not in m["id"].lower()
                    and "guard" not in m["id"].lower()
                    and "tts" not in m["id"].lower()
                    and "safeguard" not in m["id"].lower()
                    and "embed" not in m["id"].lower()
                    and "rerank" not in m["id"].lower()
                ]
                if models:
                    preferred_list = [
                        m for m in models
                        if any(k in m.lower() for k in ("nemotron-3.5-bolt", "llama-3.3-70b", "deepseek", "minimax", "kimi"))
                    ] + models
                    for cand in preferred_list[:3]:
                        resp = await _send(cand)
                        if resp.status_code < 400:
                            break

    if resp.status_code >= 400:
        raise RuntimeError(f"{provider_label} ({url}) HTTP {resp.status_code}: {resp.text[:300]}")
    data = resp.json()
    if "choices" in data:
        return data["choices"][0]["message"]["content"]
    return data["completion_message"]["content"]["text"]


@dataclass
class ProviderCallResult:
    provider_key: str
    model_name: str
    status: str  # OK | ERROR | TIMEOUT | INVALID
    output: Optional[AIAnalysisOutput]
    response_time_ms: float
    error_message: Optional[str] = None


def build_market_prompt(snapshot: Dict[str, Any]) -> str:
    """Build a deterministic, structured prompt for all enabled AI models."""
    custom_instr = str(snapshot.get("custom_instructions") or "").strip()
    instr_block = (
        f"USER CUSTOM TRADING INSTRUCTIONS (follow these rules unless they violate Spot-only or risk safety):\n{custom_instr}\n\n"
        if custom_instr
        else ""
    )
    clean_snapshot = {k: v for k, v in snapshot.items() if k != "custom_instructions"}
    asset_class = str(snapshot.get("asset_class") or "CRYPTO").upper()
    market_label = (
        "Forex currency pair"
        if asset_class == "FOREX"
        else ("Commodity instrument" if asset_class == "COMMODITY" else "Spot crypto")
    )
    return (
        f"You are an independent institutional quantitative analyst for {market_label} trading.\n"
        "Analyze ONLY the provided market snapshot. Do not assume leverage.\n"
        "If conditions are unclear, mixed, or risky, return NO_TRADE.\n\n"
        f"{instr_block}"
        f"MARKET SNAPSHOT JSON:\n{json.dumps(clean_snapshot, indent=2, default=str)}\n\n"
        "Return ONLY valid JSON (no markdown fences) matching this exact schema:\n"
        "{\n"
        f'  "trading_pair": "{snapshot.get("symbol", "BTCUSDT")}",\n'
        '  "decision": "BUY" | "SELL" | "NO_TRADE",\n'
        '  "confidence": <number 0-100>,\n'
        '  "market_trend": "BULLISH" | "BEARISH" | "SIDEWAYS",\n'
        '  "technical_analysis": "<concise summary>",\n'
        '  "entry_price": <number or null>,\n'
        '  "suggested_stop_loss": <number or null>,\n'
        '  "suggested_take_profit": <number or null>,\n'
        '  "risk_to_reward_ratio": <number or null>,\n'
        '  "supporting_reasons": ["<reason1>", "<reason2>"],\n'
        '  "reasons_to_avoid": ["<risk1>", "<risk2>"],\n'
        f'  "market_data_timestamp": "{snapshot.get("market_data_timestamp")}",\n'
        f'  "analysis_timestamp": "{datetime.now(timezone.utc).isoformat()}"\n'
        "}\n"
    )


def extract_json_payload(raw_text: str) -> Dict[str, Any]:
    text = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence_match:
        text = fence_match.group(1)
    else:
        brace_match = re.search(r"(\{.*\})", text, re.DOTALL)
        if brace_match:
            text = brace_match.group(1)
    return json.loads(text)


class BaseAIProvider(ABC):
    provider_key: str = ""

    def __init__(
        self,
        api_key: str,
        model_name: str,
        timeout_seconds: int = 15,
        max_retries: int = 1,
        temperature: float = 0.1,
    ) -> None:
        self.api_key = api_key
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.temperature = temperature

    @abstractmethod
    async def _call_api(self, prompt: str) -> str:
        """Execute raw HTTP call to the AI provider and return the text response."""

    async def test_connection(self) -> Dict[str, Any]:
        """Lightweight connectivity & credential check."""
        start = time.perf_counter()
        try:
            raw = await asyncio.wait_for(
                self._call_api('Reply with valid JSON only: {"status": "ok"}'),
                timeout=self.timeout_seconds,
            )
            latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
            return {"ok": bool(raw), "latency_ms": latency_ms, "error": None}
        except Exception as exc:
            latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
            err_msg = f"{type(exc).__name__}: {exc}" if str(exc) else f"{type(exc).__name__} (request timed out after {self.timeout_seconds}s)"
            return {"ok": False, "latency_ms": latency_ms, "error": err_msg}

    async def analyze(self, snapshot: Dict[str, Any]) -> ProviderCallResult:
        if not self.api_key:
            return ProviderCallResult(
                provider_key=self.provider_key,
                model_name=self.model_name,
                status="ERROR",
                output=None,
                response_time_ms=0.0,
                error_message="API key not configured.",
            )

        prompt = build_market_prompt(snapshot)
        last_error: Optional[str] = None
        start = time.perf_counter()

        for attempt in range(self.max_retries + 1):
            try:
                raw_text = await asyncio.wait_for(
                    self._call_api(prompt),
                    timeout=self.timeout_seconds,
                )
                elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
                data = extract_json_payload(raw_text)
                data.setdefault("trading_pair", snapshot.get("symbol", "BTCUSDT"))
                data.setdefault("market_data_timestamp", snapshot.get("market_data_timestamp"))
                data.setdefault("analysis_timestamp", datetime.now(timezone.utc).isoformat())
                parsed = AIAnalysisOutput.model_validate(data)
                return ProviderCallResult(
                    provider_key=self.provider_key,
                    model_name=self.model_name,
                    status="OK",
                    output=parsed,
                    response_time_ms=elapsed_ms,
                )
            except asyncio.TimeoutError:
                last_error = f"Timed out after {self.timeout_seconds}s (attempt {attempt + 1})"
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {exc}"

        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        status = "TIMEOUT" if last_error and "Timed out" in last_error else "INVALID"
        return ProviderCallResult(
            provider_key=self.provider_key,
            model_name=self.model_name,
            status=status,
            output=None,
            response_time_ms=elapsed_ms,
            error_message=last_error,
        )
