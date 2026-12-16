"""Testes das contas do painel (db/stats.py), sem banco.

As linhas imitam o que o SQL devolve: CallRow = (started_at, terminou?, duration_s,
cost_cents, é do terminal?, turns) e ToolRow = (started_at, content da linha tool).
"""

import json
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from voice_agent.db.stats import (
    OTHER_TOOL,
    UNEXPECTED_ERROR,
    UNREADABLE_RECORD,
    build_stats,
    classify_tool_call,
    daily_series,
    latency_stat,
    period_start,
    summarize_calls,
    summarize_cost,
    summarize_latency,
    summarize_tools,
    turn_values,
)
from voice_agent.domain.business_hours import CLINIC_TZ

STARTS = datetime(2026, 12, 14, 17, 0, tzinfo=UTC)  # 14:00 em Brasília


def call(ended=True, duration_s=60, cost=Decimal("1"), terminal=False, turns=None, started=STARTS):
    return (started, ended, duration_s, cost, terminal, turns)


def tool(name, output, arguments='{"patient_name": "TESTE Paciente"}', started=STARTS):
    content = json.dumps({"name": name, "arguments": arguments, "output": output})
    return (started, content)


def ok(**fields):
    return json.dumps({"status": "booked", **fields})


def error(error_type):
    return json.dumps({"status": "error", "error_type": error_type, "message": "TESTE"})


# --- Período -----------------------------------------------------------------


def test_um_dia_e_so_hoje_no_fuso_da_clinica():
    late_night = datetime(2026, 12, 15, 2, 0, tzinfo=UTC)  # 23:00 do dia 14 em Brasília

    assert period_start(1, late_night) == datetime(2026, 12, 14, 0, 0, tzinfo=CLINIC_TZ)


def test_trinta_dias_contam_hoje_e_os_29_anteriores():
    now = datetime(2026, 12, 14, 15, 0, tzinfo=CLINIC_TZ)

    assert period_start(30, now) == datetime(2026, 11, 15, 0, 0, tzinfo=CLINIC_TZ)


# --- Latência ----------------------------------------------------------------


def test_latencia_sem_falas_vem_vazia():
    assert latency_stat([]) == {"n": 0, "median": None, "p90": None, "max": None}


def test_latencia_de_uma_fala_so():
    assert latency_stat([1.2344]) == {"n": 1, "median": 1.234, "p90": 1.234, "max": 1.234}


def test_mediana_e_pior_caso_e_nao_a_media():
    values = [0.9, 0.9, 0.9, 0.9, 0.9, 4.0]  # o exemplo da ADR #17: média de 1,42

    stat = latency_stat(values)

    assert stat["median"] == 0.9
    assert stat["max"] == 4.0
    assert stat["p90"] == 2.45  # posição 4,5 de 0..5: entre 0,9 e 4,0
    assert stat["n"] == 6


def test_valores_estranhos_nas_falas_sao_ignorados():
    turns = [
        {"e2e_latency": 1.0},
        {"e2e_latency": True},
        {"e2e_latency": None},
        {"e2e_latency": "2.0"},
        {"e2e_latency": float("nan")},
        {"e2e_latency": 2},
        "não é fala",
        {"end_of_turn_delay": 0.3},
    ]

    assert turn_values(turns, "e2e_latency") == [1.0, 2.0]
    assert turn_values(None, "e2e_latency") == []
    assert turn_values({"e2e_latency": 1.0}, "e2e_latency") == []


def test_latencia_junta_as_falas_de_todas_as_ligacoes():
    rows = [
        call(turns=[{"e2e_latency": 1.0}, {"e2e_latency": 1.0}, {"e2e_latency": 1.0}]),
        call(turns=[{"e2e_latency": 5.0}]),
        call(terminal=True, turns=None),
    ]

    latency = summarize_latency(rows)

    # Mediana das medianas daria 3,0; a das falas é 1,0.
    assert latency["e2e_latency"]["median"] == 1.0
    assert latency["e2e_latency"]["max"] == 5.0
    assert latency["e2e_latency"]["n"] == 4
    assert latency["unit"] == "s"
    assert latency["llm_node_ttft"]["n"] == 0


# --- Chamadas ----------------------------------------------------------------


def test_contagem_de_chamadas():
    rows = [call(), call(), call(ended=False, duration_s=None, cost=None), call(terminal=True, cost=None)]

    assert summarize_calls(rows) == {"total": 4, "finished": 3, "unfinished": 1, "text_chats": 1}


# --- Custo -------------------------------------------------------------------


def test_custo_por_minuto_e_a_soma_do_custo_sobre_a_soma_dos_minutos():
    rows = [
        call(duration_s=120, cost=Decimal("3.0000")),
        call(duration_s=60, cost=Decimal("1.5000")),
        call(ended=False, duration_s=None, cost=None),
        call(terminal=True, duration_s=30, cost=None),
        call(duration_s=0, cost=Decimal("9")),
    ]

    cost = summarize_cost(rows)

    assert cost == {
        "currency": "USD",
        "unit": "centavos de dólar",
        "priced_calls": 2,
        "total_cents": 4.5,
        "minutes": 3.0,
        "per_minute_cents": 1.5,
    }


def test_custo_arredonda_uma_vez_com_quatro_casas():
    cost = summarize_cost([call(duration_s=99, cost=Decimal("2.7330"))])

    assert cost["per_minute_cents"] == 1.6564  # 2,733 × 60 / 99 = 1,65636...
    assert cost["minutes"] == 1.65


def test_sem_ligacao_com_custo_nao_inventa_numero():
    cost = summarize_cost([call(ended=False, duration_s=None, cost=None)])

    assert cost["priced_calls"] == 0
    assert cost["total_cents"] == 0.0
    assert cost["per_minute_cents"] is None


# --- Ferramentas -------------------------------------------------------------


def test_ferramenta_que_deu_certo():
    assert classify_tool_call(tool("agendar", ok())[1]) == ("agendar", None)


def test_erro_conhecido_do_run_tool():
    assert classify_tool_call(tool("agendar", error("SlotUnavailable"))[1]) == ("agendar", "SlotUnavailable")


def test_saida_que_nao_e_json_e_erro_inesperado():
    # Na voz, uma exceção inesperada vira este texto fixo do LiveKit.
    content = tool("cancelar", "An internal error occurred")[1]

    assert classify_tool_call(content) == ("cancelar", UNEXPECTED_ERROR)


def test_saida_ja_em_objeto_tambem_e_lida():
    content = json.dumps({"name": "remarcar", "arguments": "{}", "output": {"status": "rescheduled"}})

    assert classify_tool_call(content) == ("remarcar", None)


@pytest.mark.parametrize("name", ["ferramenta_inventada", None, ["agendar"], {"a": 1}])
def test_nome_fora_da_lista_vira_outra(name):
    content = json.dumps({"name": name, "arguments": "{}", "output": ok()})

    assert classify_tool_call(content) == (OTHER_TOOL, None)


@pytest.mark.parametrize("error_type", ["TESTE Paciente 11988880009", "", 42, None])
def test_tipo_de_erro_estranho_nao_vaza(error_type):
    output = json.dumps({"status": "error", "error_type": error_type})

    assert classify_tool_call(tool("agendar", output)[1]) == ("agendar", UNEXPECTED_ERROR)


@pytest.mark.parametrize("content", ["não é json", "[1, 2]", "null", ""])
def test_linha_ilegivel(content):
    assert classify_tool_call(content) == (OTHER_TOOL, UNREADABLE_RECORD)


def test_taxa_de_erro_no_total_e_por_ferramenta():
    rows = [
        tool("agendar", ok()),
        tool("agendar", error("SlotUnavailable")),
        tool("agendar", error("SlotUnavailable")),
        tool("agendar", error("InvalidArgument")),
        tool("listar_horarios", ok()),
    ]

    tools = summarize_tools(rows)

    assert tools["calls"] == 5
    assert tools["errors"] == 3
    assert tools["error_rate"] == 0.6
    assert tools["by_tool"] == [
        {
            "name": "agendar",
            "calls": 4,
            "errors": 3,
            "error_rate": 0.75,
            "error_types": {"SlotUnavailable": 2, "InvalidArgument": 1},
        },
        {"name": "listar_horarios", "calls": 1, "errors": 0, "error_rate": 0.0, "error_types": {}},
    ]


def test_sem_ferramenta_a_taxa_fica_vazia():
    assert summarize_tools([]) == {"calls": 0, "errors": 0, "error_rate": None, "by_tool": []}


# --- Série por dia -----------------------------------------------------------


def test_serie_por_dia_usa_o_dia_da_clinica():
    late_night = datetime(2026, 12, 15, 1, 0, tzinfo=UTC)  # 22:00 do dia 14 em Brasília
    next_day = datetime(2026, 12, 15, 13, 0, tzinfo=UTC)
    calls = [
        call(duration_s=60, cost=Decimal("1.25"), turns=[{"e2e_latency": 2.0}]),
        call(started=late_night, duration_s=60, cost=Decimal("0.75"), turns=[{"e2e_latency": 1.0}]),
        call(started=next_day, ended=False, duration_s=None, cost=None),
    ]
    tools = [tool("agendar", ok()), tool("agendar", error("SlotUnavailable"), started=late_night)]

    series = daily_series(calls, tools)

    assert series == [
        {
            "day": date(2026, 12, 14),
            "calls": 2,
            "cost_cents": 2.0,
            "tool_calls": 2,
            "tool_errors": 1,
            "e2e_latency_median": 1.5,
        },
        {
            "day": date(2026, 12, 15),
            "calls": 1,
            "cost_cents": None,
            "tool_calls": 0,
            "tool_errors": 0,
            "e2e_latency_median": None,
        },
    ]


# --- Tudo junto --------------------------------------------------------------


def test_nada_do_paciente_sai_no_resultado():
    calls = [call(turns=[{"role": "assistant", "e2e_latency": 1.0}])]
    tools = [
        tool(
            "agendar",
            json.dumps({"status": "booked", "patient_name": "TESTE Paciente"}),
            arguments='{"patient_name": "TESTE Paciente", "patient_phone": "11988880009"}',
        )
    ]

    result = build_stats(calls, tools)

    assert set(result) == {"calls", "latency", "cost", "tools", "daily"}
    text = json.dumps(result, default=str)
    assert "TESTE" not in text
    assert "11988880009" not in text
