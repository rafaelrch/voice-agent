"""Testes das métricas da ligação: latência por fala e o JSON de `metrics`.

As métricas de cada fala são montadas à mão, como o LiveKit entrega no
`ChatMessage.metrics`. Sem sessão e sem banco.
"""

import json
import math

from livekit.agents.metrics import LLMModelUsage, STTModelUsage

from voice_agent.voice.call_metrics import (
    build_metrics,
    latency_summary,
    summarize,
    turn_metrics,
)

# --- Uma fala ------------------------------------------------------------------


def test_fala_guarda_so_os_numeros_de_latencia_com_tres_casas():
    metrics = {
        "e2e_latency": 0.912345,
        "llm_node_ttft": 0.4,
        "started_speaking_at": 1765400000.123,
        "provider_request_ids": ["req_1"],
        "llm_metadata": {"model_name": "gpt-6-luna"},
    }
    assert turn_metrics("assistant", metrics) == {
        "role": "assistant",
        "e2e_latency": 0.912,
        "llm_node_ttft": 0.4,
    }


def test_fala_descarta_valor_infinito_ou_nan():
    metrics = {"llm_node_tps": math.inf, "llm_node_ttft": math.nan, "tts_node_ttfb": 0.3}
    assert turn_metrics("assistant", metrics) == {"role": "assistant", "tts_node_ttfb": 0.3}


def test_fala_sem_latencia_nao_vira_linha():
    assert turn_metrics("user", {}) is None
    assert turn_metrics("assistant", {"started_speaking_at": 1765400000.0}) is None


# --- Resumo --------------------------------------------------------------------


def test_resumo_mostra_mediana_e_pior_caso():
    # cinco respostas de 0,9 s e uma de 4 s (a que chamou ferramenta)
    assert summarize([0.9, 0.9, 4.0, 0.9, 0.9, 0.9]) == {"n": 6, "median": 0.9, "max": 4.0}


def test_mediana_com_quantidade_par_e_a_media_dos_dois_do_meio():
    assert summarize([1.0, 0.8]) == {"n": 2, "median": 0.9, "max": 1.0}


def test_resumo_de_lista_vazia_nao_quebra():
    assert summarize([]) == {"n": 0, "median": None, "max": None}


def test_resumo_separa_cada_metrica_das_falas():
    turns = [
        {"role": "assistant", "tts_node_ttfb": 0.5},  # o cumprimento: sem e2e
        {"role": "user", "end_of_turn_delay": 0.6, "transcription_delay": 0.3},
        {"role": "assistant", "e2e_latency": 1.2, "llm_node_ttft": 0.4, "tts_node_ttfb": 0.3},
    ]
    assert latency_summary(turns) == {
        "e2e_latency": {"n": 1, "median": 1.2, "max": 1.2},
        "end_of_turn_delay": {"n": 1, "median": 0.6, "max": 0.6},
        "llm_node_ttft": {"n": 1, "median": 0.4, "max": 0.4},
        "tts_node_ttfb": {"n": 2, "median": 0.4, "max": 0.5},
    }


def test_ligacao_sem_resposta_ao_paciente_tem_e2e_vazio():
    turns = [{"role": "assistant", "tts_node_ttfb": 0.5}]
    assert latency_summary(turns)["e2e_latency"] == {"n": 0, "median": None, "max": None}


# --- JSON de metrics -----------------------------------------------------------


def test_json_junta_data_dos_precos_uso_bruto_resumo_e_falas():
    turns = [{"role": "assistant", "e2e_latency": 0.9}]
    usage = [
        STTModelUsage(provider="Deepgram", model="nova-3", audio_duration=42.5),
        LLMModelUsage(provider="api.openai.com", model="gpt-6-luna", input_tokens=900),
    ]
    metrics = build_metrics(turns, usage)

    assert metrics["prices_as_of"] == "2026-12-10"
    assert [(u["type"], u["provider"], u["model"]) for u in metrics["usage"]] == [
        ("stt_usage", "Deepgram", "nova-3"),
        ("llm_usage", "api.openai.com", "gpt-6-luna"),
    ]
    assert metrics["usage"][0]["audio_duration"] == 42.5
    assert metrics["usage"][1]["input_tokens"] == 900
    assert metrics["latency"]["e2e_latency"] == {"n": 1, "median": 0.9, "max": 0.9}
    assert metrics["turns"] == turns


def test_json_e_aceito_pelo_postgres():
    # o jsonb do Postgres recusa NaN e Infinity, que o json do Python aceita por padrão
    turns = [turn_metrics("assistant", {"e2e_latency": 0.9, "llm_node_tps": math.inf})]
    metrics = build_metrics(turns, [])
    json.dumps(metrics, allow_nan=False)
