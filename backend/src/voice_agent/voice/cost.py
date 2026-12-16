import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from livekit.agents.metrics import LLMModelUsage, ModelUsage, STTModelUsage, TTSModelUsage

logger = logging.getLogger(__name__)

MILLION = Decimal(1_000_000)
THOUSAND = Decimal(1_000)
SECONDS_PER_MINUTE = Decimal(60)
CENTS_PER_DOLLAR = Decimal(100)
FOUR_PLACES = Decimal("0.0001")


@dataclass(frozen=True)
class LLMPrice:
    input_per_million: Decimal
    cached_input_per_million: Decimal
    cache_write_per_million: Decimal
    output_per_million: Decimal


@dataclass(frozen=True)
class STTPrice:
    per_minute: Decimal


@dataclass(frozen=True)
class TTSPrice:
    per_thousand_chars: Decimal


Price = LLMPrice | STTPrice | TTSPrice

PRICES_AS_OF = date(2026, 12, 10)

PRICES: dict[tuple[str, str], Price] = {
    ("Deepgram", "nova-3"): STTPrice(per_minute=Decimal("0.0048")),
    ("api.openai.com", "gpt-6-luna"): LLMPrice(
        input_per_million=Decimal("0.10"),
        cached_input_per_million=Decimal("0.01"),
        cache_write_per_million=Decimal("0.125"),
        output_per_million=Decimal("0.50"),
    ),
    ("ElevenLabs", "eleven_v4_turbo"): TTSPrice(per_thousand_chars=Decimal("0.04")),
    # Voz desde 16/12/2026 (worker.build_tts): a Fish no modelo grátis, a OpenAI de reserva.
    ("FishAudio", "s2.1-pro-free"): TTSPrice(per_thousand_chars=Decimal("0")),
    # Estimativa: a OpenAI cobra o gpt-4o-mini-tts por token (~US$ 0,015 por minuto
    # de fala), não por caractere. 0,015 por mil caracteres é a mesma ordem de grandeza.
    ("api.openai.com", "gpt-4o-mini-tts"): TTSPrice(per_thousand_chars=Decimal("0.015")),
}


def _llm_dollars(usage: LLMModelUsage, price: LLMPrice) -> Decimal:
    full_price_tokens = (
        usage.input_tokens - usage.input_cached_tokens - usage.input_cache_creation_tokens
    )
    return (
        full_price_tokens * price.input_per_million
        + usage.input_cached_tokens * price.cached_input_per_million
        + usage.input_cache_creation_tokens * price.cache_write_per_million
        + usage.output_tokens * price.output_per_million
    ) / MILLION


def _stt_dollars(usage: STTModelUsage, price: STTPrice) -> Decimal:
    return Decimal(str(usage.audio_duration)) * price.per_minute / SECONDS_PER_MINUTE


def _tts_dollars(usage: TTSModelUsage, price: TTSPrice) -> Decimal:
    return usage.characters_count * price.per_thousand_chars / THOUSAND


def _item_dollars(usage: ModelUsage, price: Price | None) -> Decimal | None:
    if isinstance(usage, LLMModelUsage) and isinstance(price, LLMPrice):
        return _llm_dollars(usage, price)
    if isinstance(usage, STTModelUsage) and isinstance(price, STTPrice):
        return _stt_dollars(usage, price)
    if isinstance(usage, TTSModelUsage) and isinstance(price, TTSPrice):
        return _tts_dollars(usage, price)
    return None


def compute_cost_cents(
    model_usage: Sequence[ModelUsage],
    prices: Mapping[tuple[str, str], Price],
) -> Decimal | None:
    total = Decimal(0)
    for usage in model_usage:
        dollars = _item_dollars(usage, prices.get((usage.provider, usage.model)))
        if dollars is None:
            logger.warning(
                "sem preço para %s %s/%s: custo da ligação não calculado",
                usage.type,
                usage.provider,
                usage.model,
            )
            return None
        total += dollars
    return (total * CENTS_PER_DOLLAR).quantize(FOUR_PLACES, rounding=ROUND_HALF_UP)
