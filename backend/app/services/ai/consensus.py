import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.services.ai.anthropic_provider import AnthropicProvider
from app.services.ai.base import BaseAIProvider, ProviderCallResult
from app.services.ai.deepseek_provider import DeepSeekProvider
from app.services.ai.gemini_provider import GeminiProvider
from app.services.ai.meta_provider import MetaAIProvider
from app.services.ai.openai_provider import OpenAIProvider

REQUIRED_PROVIDERS = ("gemini", "deepseek", "openai", "anthropic", "meta")

PROVIDER_CLASS_MAP = {
    "gemini": GeminiProvider,
    "deepseek": DeepSeekProvider,
    "openai": OpenAIProvider,
    "anthropic": AnthropicProvider,
    "meta": MetaAIProvider,
}


@dataclass
class ConsensusResult:
    final_decision: str  # BUY | SELL | NO_TRADE
    unanimous: bool
    agreement_count: int
    approved_for_risk: bool
    rejection_reason: Optional[str]
    decisions_by_provider: Dict[str, str]
    results: Dict[str, ProviderCallResult]


class UnanimousConsensusEngine:
    """
    Enforces strict 4/4 unanimous AI agreement.
    - No majority voting.
    - No weighted voting.
    - Any missing, disabled, timed-out, invalid, low-confidence, or disagreeing AI -> NO_TRADE.
    """

    @staticmethod
    def build_provider(
        provider_key: str,
        api_key: str,
        model_name: str,
        timeout_seconds: int = 15,
        max_retries: int = 1,
        temperature: float = 0.1,
    ) -> BaseAIProvider:
        cls = PROVIDER_CLASS_MAP.get(provider_key)
        if not cls:
            raise ValueError(f"Unsupported AI provider: {provider_key}")
        return cls(
            api_key=api_key,
            model_name=model_name,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
            temperature=temperature,
        )

    @staticmethod
    def evaluate(
        results: Dict[str, ProviderCallResult],
        min_confidence: float = 70.0,
        snapshot_symbol: Optional[str] = None,
        max_stale_seconds: int = 90,
        snapshot_timestamp: Optional[datetime] = None,
        enabled_providers: Optional[tuple[str, ...]] = None,
    ) -> ConsensusResult:
        target_providers = enabled_providers if enabled_providers is not None else REQUIRED_PROVIDERS
        if not target_providers:
            return ConsensusResult(
                final_decision="NO_TRADE",
                unanimous=False,
                agreement_count=0,
                approved_for_risk=False,
                rejection_reason="No AI providers are enabled.",
                decisions_by_provider={},
                results=results,
            )

        decisions: Dict[str, str] = {}

        # 1. Data freshness check
        if snapshot_timestamp is not None:
            now = datetime.now(timezone.utc)
            ts = snapshot_timestamp if snapshot_timestamp.tzinfo else snapshot_timestamp.replace(tzinfo=timezone.utc)
            age = (now - ts).total_seconds()
            if age > max_stale_seconds:
                for p in target_providers:
                    res = results.get(p)
                    decisions[p] = res.output.decision if (res and res.output) else "NO_TRADE"
                return ConsensusResult(
                    final_decision="NO_TRADE",
                    unanimous=False,
                    agreement_count=0,
                    approved_for_risk=False,
                    rejection_reason=f"Market snapshot is stale ({age:.1f}s > {max_stale_seconds}s).",
                    decisions_by_provider=decisions,
                    results=results,
                )

        # 2. Verify all enabled providers responded with OK
        failures: List[str] = []
        low_conf: List[str] = []
        for key in target_providers:
            res = results.get(key)
            if res is None:
                decisions[key] = "NO_TRADE"
                failures.append(f"{key}: missing/unconfigured")
                continue
            if res.status != "OK" or res.output is None:
                decisions[key] = "NO_TRADE"
                failures.append(f"{key}: {res.status} ({res.error_message or 'no output'})")
                continue
            if snapshot_symbol and res.output.trading_pair.upper() != snapshot_symbol.upper():
                decisions[key] = "NO_TRADE"
                failures.append(f"{key}: mismatched symbol {res.output.trading_pair}")
                continue
            decisions[key] = res.output.decision
            if res.output.decision in ("BUY", "SELL") and res.output.confidence < min_confidence:
                low_conf.append(f"{key} ({res.output.confidence:.1f}% < {min_confidence:.1f}%)")

        total_req = len(target_providers)
        if failures:
            return ConsensusResult(
                final_decision="NO_TRADE",
                unanimous=False,
                agreement_count=0,
                approved_for_risk=False,
                rejection_reason=f"Unanimous mode requires all {total_req} enabled AI(s) healthy: {'; '.join(failures)}",
                decisions_by_provider=decisions,
                results=results,
            )

        decision_values = [decisions[k] for k in target_providers]

        # 3. Check N/N agreement on BUY or SELL
        if all(d == "BUY" for d in decision_values):
            if low_conf:
                return ConsensusResult(
                    final_decision="NO_TRADE",
                    unanimous=False,
                    agreement_count=total_req,
                    approved_for_risk=False,
                    rejection_reason=f"{total_req}/{total_req} BUY rejected due to low confidence: {', '.join(low_conf)}",
                    decisions_by_provider=decisions,
                    results=results,
                )
            return ConsensusResult(
                final_decision="BUY",
                unanimous=True,
                agreement_count=total_req,
                approved_for_risk=True,
                rejection_reason=None,
                decisions_by_provider=decisions,
                results=results,
            )

        if all(d == "SELL" for d in decision_values):
            if low_conf:
                return ConsensusResult(
                    final_decision="NO_TRADE",
                    unanimous=False,
                    agreement_count=total_req,
                    approved_for_risk=False,
                    rejection_reason=f"{total_req}/{total_req} SELL rejected due to low confidence: {', '.join(low_conf)}",
                    decisions_by_provider=decisions,
                    results=results,
                )
            return ConsensusResult(
                final_decision="SELL",
                unanimous=True,
                agreement_count=total_req,
                approved_for_risk=True,
                rejection_reason=None,
                decisions_by_provider=decisions,
                results=results,
            )

        # 4. Disagreement or NO_TRADE -> reject
        buy_count = decision_values.count("BUY")
        sell_count = decision_values.count("SELL")
        no_trade_count = decision_values.count("NO_TRADE")
        max_agree = max(buy_count, sell_count, no_trade_count)

        summary_parts = [f"{k}={decisions[k]}" for k in target_providers]
        return ConsensusResult(
            final_decision="NO_TRADE",
            unanimous=False,
            agreement_count=max_agree,
            approved_for_risk=False,
            rejection_reason=f"No unanimous {total_req}/{total_req} consensus ({', '.join(summary_parts)}).",
            decisions_by_provider=decisions,
            results=results,
        )

    async def run_parallel_analysis(
        self,
        providers: Dict[str, BaseAIProvider],
        snapshot: Dict[str, Any],
        min_confidence: float = 70.0,
        max_stale_seconds: int = 90,
        snapshot_timestamp: Optional[datetime] = None,
        enabled_providers: Optional[tuple[str, ...]] = None,
    ) -> ConsensusResult:
        target_providers = enabled_providers if enabled_providers is not None else REQUIRED_PROVIDERS
        tasks = {}
        for key in target_providers:
            if key in providers:
                tasks[key] = asyncio.create_task(providers[key].analyze(snapshot))

        results: Dict[str, ProviderCallResult] = {}
        if tasks:
            done = await asyncio.gather(*tasks.values(), return_exceptions=True)
            for key, res in zip(tasks.keys(), done):
                if isinstance(res, Exception):
                    results[key] = ProviderCallResult(
                        provider_key=key,
                        model_name=providers[key].model_name,
                        status="ERROR",
                        output=None,
                        response_time_ms=0.0,
                        error_message=str(res),
                    )
                else:
                    results[key] = res

        return self.evaluate(
            results=results,
            min_confidence=min_confidence,
            snapshot_symbol=snapshot.get("symbol"),
            max_stale_seconds=max_stale_seconds,
            snapshot_timestamp=snapshot_timestamp,
            enabled_providers=target_providers,
        )
