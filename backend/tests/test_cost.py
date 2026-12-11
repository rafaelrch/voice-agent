"""Testes da calculadora de custo da ligação (o taxímetro).

O uso é montado à mão, sem sessão, e os preços da maioria dos testes são
inventados e redondos, para a conta caber de cabeça. Só os dois últimos
testes usam a tabela real.
"""

import logging
from datetime import date
from decimal import Decimal

import pytest
from livekit.agents.metrics import (
    EOTModelUsage,
    InterruptionModelUsage,
    LLMModelUsage,
    STTModelUsage,
    TTSModelUsage,
)

from voice_agent.voice.cost import (
    PRICES,
    PRICES_AS_OF,
    LLMPrice,
    STTPrice,
    TTSPrice,
    compute_cost_cents,
)

# --- Tabela inventada, reutilizada pelos testes -------------------------------

LLM_PRICE = LLMPrice(
    input_per_million=Decimal("1.00"),
    cached_input_per_million=Decimal("0.10"),
    cache_write_per_million=Decimal("1.25"),
    output_per_million=Decimal("4.00"),
)

FAKE_PRICES = {
    ("llm-co", "llm-1"): LLM_PRICE,
    ("llm-co", "llm-2"): LLM_PRICE,
    ("stt-co", "stt-1"): STTPrice(per_minute=Decimal("0.006")),
    ("tts-co", "tts-1"): TTSPrice(per_thousand_chars=Decimal("0.05")),
}


def llm(model: str = "llm-1", **tokens) -> LLMModelUsage:
    """Atalho: uso de LLM da tabela inventada."""
    return LLMModelUsage(provider="llm-co", model=model, **tokens)


def stt(seconds: float) -> STTModelUsage:
    """Atalho: uso de STT da tabela inventada."""
    return STTModelUsage(provider="stt-co", model="stt-1", audio_duration=seconds)


def tts(characters: int, seconds: float = 0.0) -> TTSModelUsage:
    """Atalho: uso de TTS da tabela inventada."""
    return TTSModelUsage(
        provider="tts-co", model="tts-1", characters_count=characters, audio_duration=seconds
    )


# --- Conta de cada provedor ---------------------------------------------------


def test_lista_vazia_custa_zero():
    assert compute_cost_cents([], FAKE_PRICES) == Decimal("0")


def test_tokens_de_entrada_sem_cache():
    # 1M × US$ 1,00 por 1M = US$ 1,00
    assert compute_cost_cents([llm(input_tokens=1_000_000)], FAKE_PRICES) == Decimal("100")


def test_tokens_de_saida():
    # 250 mil × US$ 4,00 por 1M = US$ 1,00
    assert compute_cost_cents([llm(output_tokens=250_000)], FAKE_PRICES) == Decimal("100")


def test_raciocinio_ja_esta_dentro_da_saida():
    usage = llm(output_tokens=250_000, output_reasoning_tokens=200_000)
    assert compute_cost_cents([usage], FAKE_PRICES) == Decimal("100")


def test_cache_lido_e_escrito_sao_pedacos_da_entrada():
    usage = llm(
        input_tokens=1_000_000,
        input_cached_tokens=600_000,
        input_cache_creation_tokens=100_000,
    )
    # 300 mil × 1,00 + 600 mil × 0,10 + 100 mil × 1,25, por 1M = US$ 0,485
    assert compute_cost_cents([usage], FAKE_PRICES) == Decimal("48.5")


def test_stt_cobra_pelos_segundos_de_audio():
    # 90 s = 1,5 min × US$ 0,006 = US$ 0,009
    assert compute_cost_cents([stt(90.0)], FAKE_PRICES) == Decimal("0.9")


def test_tts_cobra_por_caractere_e_ignora_a_duracao():
    # 1500 × US$ 0,05 por mil = US$ 0,075
    assert compute_cost_cents([tts(1500, seconds=60.0)], FAKE_PRICES) == Decimal("7.5")


def test_ligacao_com_os_tres_soma_tudo_em_decimal():
    usage = [llm(input_tokens=10_000, output_tokens=2_000), stt(60.0), tts(1000)]
    # LLM US$ 0,018 + STT US$ 0,006 + TTS US$ 0,05 = US$ 0,074
    cost = compute_cost_cents(usage, FAKE_PRICES)
    assert cost == Decimal("7.4")
    assert isinstance(cost, Decimal)


# --- Arredondamento -----------------------------------------------------------


@pytest.mark.parametrize(
    ("cached_tokens", "expected"),
    [(4, Decimal("0")), (5, Decimal("0.0001"))],
)
def test_arredonda_para_quatro_casas_com_meio_para_cima(cached_tokens, expected):
    # 4 tokens × US$ 0,10 por 1M = 0,00004 centavo; 5 tokens = 0,00005 centavo
    usage = llm(input_tokens=cached_tokens, input_cached_tokens=cached_tokens)
    assert compute_cost_cents([usage], FAKE_PRICES) == expected


def test_arredonda_so_no_fim():
    usage = [
        llm("llm-1", input_tokens=4, input_cached_tokens=4),
        llm("llm-2", input_tokens=4, input_cached_tokens=4),
    ]
    # 0,00004 + 0,00004 = 0,00008 centavo, que vira 0,0001 (arredondando antes, daria 0)
    assert compute_cost_cents(usage, FAKE_PRICES) == Decimal("0.0001")


# --- Modelo sem preço ---------------------------------------------------------


def test_modelo_fora_da_tabela_devolve_none_e_avisa(caplog):
    usage = [stt(60.0), LLMModelUsage(provider="llm-co", model="llm-novo", input_tokens=10)]
    with caplog.at_level(logging.WARNING):
        assert compute_cost_cents(usage, FAKE_PRICES) is None
    assert "llm-co" in caplog.text
    assert "llm-novo" in caplog.text


def test_preco_do_tipo_errado_conta_como_fora_da_tabela():
    prices = {("llm-co", "llm-1"): STTPrice(per_minute=Decimal("0.006"))}
    assert compute_cost_cents([llm(input_tokens=10)], prices) is None


@pytest.mark.parametrize(
    "usage",
    [
        EOTModelUsage(provider="livekit", model="turn-detector-v1", total_requests=3),
        InterruptionModelUsage(provider="livekit", model="adaptive", total_requests=3),
    ],
)
def test_uso_do_livekit_inference_nao_tem_preco(usage):
    assert compute_cost_cents([stt(60.0), usage], FAKE_PRICES) is None


# --- Tabela real --------------------------------------------------------------


def test_tabela_real_tem_os_modelos_do_worker():
    assert PRICES_AS_OF == date(2026, 12, 10)
    assert isinstance(PRICES[("Deepgram", "nova-3")], STTPrice)
    assert isinstance(PRICES[("api.openai.com", "gpt-6-luna")], LLMPrice)
    assert isinstance(PRICES[("ElevenLabs", "eleven_v4_turbo")], TTSPrice)


def test_ligacao_realista_com_a_tabela_real():
    usage = [
        STTModelUsage(provider="Deepgram", model="nova-3", audio_duration=120.0),
        LLMModelUsage(
            provider="api.openai.com",
            model="gpt-6-luna",
            input_tokens=20_000,
            input_cached_tokens=15_000,
            input_cache_creation_tokens=4_000,
            output_tokens=500,
        ),
        TTSModelUsage(provider="ElevenLabs", model="eleven_v4_turbo", characters_count=800),
    ]
    # STT: 2 min × 0,0048 = US$ 0,0096
    # LLM: 1000 × 0,10 + 15000 × 0,01 + 4000 × 0,125 + 500 × 0,50, por 1M = US$ 0,001
    # TTS: 800 × 0,04 por mil = US$ 0,032
    assert compute_cost_cents(usage, PRICES) == Decimal("4.26")
