"""Testes das rotas de leitura (/admin): agenda do dia, conversas, transcrição e painel.

Sem banco: a conexão é trocada por um objeto qualquer (dependency_overrides) e as
funções de repositório por versões falsas (monkeypatch), com dados "TESTE".
O contador "opened" mostra se a rota chegou a abrir o banco.
"""

import json
import logging
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from voice_agent.api import admin
from voice_agent.api.app import create_app
from voice_agent.domain.business_hours import CLINIC_TZ

FRONT = "http://localhost:3000"
KEY = "k" * 40
CONVERSATION_ID = UUID("11111111-1111-1111-1111-111111111111")
STARTS = datetime(2026, 12, 14, 17, 0, tzinfo=UTC)  # 14:00 em Brasília
ROUTES = [
    "/admin/appointments",
    "/admin/conversations",
    f"/admin/conversations/{CONVERSATION_ID}",
    "/admin/stats",
]


def with_key(key=KEY):
    return {"X-Admin-Key": key}


@pytest.fixture
def calls():
    return {"opened": 0}


@pytest.fixture
def app(monkeypatch, calls):
    monkeypatch.setenv("ADMIN_API_KEY", KEY)
    application = create_app([FRONT])

    async def fake_conn():
        calls["opened"] += 1
        yield object()

    async def fake_appointments(conn, start, end):
        calls["between"] = (start, end)
        return [
            (uuid4(), "TESTE Paciente", "11988880009", "avaliação",
             STARTS, STARTS + timedelta(minutes=30), "booked"),
        ]

    async def fake_conversations(conn, limit):
        calls["limit"] = limit
        return [
            (CONVERSATION_ID, "consulta-teste", STARTS, STARTS + timedelta(minutes=3),
             180, Decimal("12.5"), 4),
        ]

    async def fake_conversation(conn, conversation_id):
        if conversation_id != CONVERSATION_ID:
            return None
        return (CONVERSATION_ID, "consulta-teste", STARTS, None)

    async def fake_messages(conn, conversation_id):
        return [
            ("assistant", "TESTE fala da recepcionista", STARTS),
            ("user", "TESTE fala do paciente", STARTS + timedelta(seconds=5)),
        ]

    async def fake_call_rows(conn, since):
        calls["since"] = since
        return [
            (STARTS, True, 120, Decimal("3.0000"), False,
             [{"role": "user", "end_of_turn_delay": 0.4},
              {"role": "assistant", "e2e_latency": 1.0, "llm_node_ttft": 0.5, "tts_node_ttfb": 0.3}]),
            (STARTS, True, 60, Decimal("1.5000"), False,
             [{"role": "assistant", "e2e_latency": 3.0, "llm_node_ttft": 2.5, "tts_node_ttfb": 0.3}]),
            (STARTS, False, None, None, False, None),
            (STARTS, True, 30, None, True, None),
        ]

    async def fake_tool_rows(conn, since):
        arguments = '{"patient_name": "TESTE Paciente", "patient_phone": "11988880009"}'
        return [
            (STARTS, json.dumps({"name": "agendar", "arguments": arguments,
                                 "output": '{"status": "booked"}'})),
            (STARTS, json.dumps({"name": "agendar", "arguments": arguments,
                                 "output": '{"status": "error", "error_type": "SlotUnavailable"}'})),
            (STARTS, json.dumps({"name": "listar_horarios", "arguments": "{}",
                                 "output": '{"available_times": []}'})),
            (STARTS, json.dumps({"name": "buscar_agendamentos", "arguments": arguments,
                                 "output": "An internal error occurred"})),
        ]

    application.dependency_overrides[admin.get_conn] = fake_conn
    monkeypatch.setattr(admin, "fetch_appointments_between", fake_appointments)
    monkeypatch.setattr(admin, "fetch_conversations", fake_conversations)
    monkeypatch.setattr(admin, "fetch_conversation", fake_conversation)
    monkeypatch.setattr(admin, "fetch_messages", fake_messages)
    monkeypatch.setattr(admin, "fetch_call_rows", fake_call_rows)
    monkeypatch.setattr(admin, "fetch_tool_rows", fake_tool_rows)
    return application


@pytest.fixture
def client(app):
    return TestClient(app)


# --- A chave -----------------------------------------------------------------


@pytest.mark.parametrize("path", ROUTES)
def test_sem_chave_recebe_401_e_nem_abre_o_banco(client, calls, path):
    response = client.get(path)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "APIKey"
    assert calls["opened"] == 0


@pytest.mark.parametrize("path", ROUTES)
def test_chave_errada_recebe_401_e_nem_abre_o_banco(client, calls, path):
    response = client.get(path, headers=with_key("x" * 40))

    assert response.status_code == 401
    assert calls["opened"] == 0


def test_chave_com_acento_recebe_401_sem_quebrar(client):
    response = client.get(ROUTES[0], headers={"X-Admin-Key": "chave-é".encode("latin-1")})

    assert response.status_code == 401


@pytest.mark.parametrize("configured", [None, "", "curta-demais"])
def test_sem_chave_boa_no_servidor_a_leitura_fica_desligada(monkeypatch, client, calls, configured):
    if configured is None:
        monkeypatch.delenv("ADMIN_API_KEY", raising=False)
    else:
        monkeypatch.setenv("ADMIN_API_KEY", configured)

    response = client.get(ROUTES[0], headers=with_key(configured or KEY))

    assert response.status_code == 503
    assert calls["opened"] == 0


def test_toda_rota_admin_exige_a_chave(app):
    paths = app.openapi()["paths"]
    admin_operations = [
        (method, path, operation)
        for path, operations in paths.items()
        if path.startswith("/admin")
        for method, operation in operations.items()
    ]

    assert len(admin_operations) == len(ROUTES)
    for method, path, operation in admin_operations:
        assert operation.get("security") == [{"APIKeyHeader": []}], f"{method} {path}"


def test_rotas_abertas_continuam_sem_chave(app):
    paths = app.openapi()["paths"]

    assert "security" not in paths["/health"]["get"]
    assert "security" not in paths["/token"]["post"]


def preflight_with_key(client, origin):
    return client.options(
        "/admin/stats",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-Admin-Key",
        },
    )


def test_pagina_pode_mandar_a_chave_pelo_navegador(client, calls):
    response = preflight_with_key(client, FRONT)

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == FRONT
    assert "x-admin-key" in response.headers["access-control-allow-headers"].lower()
    assert calls["opened"] == 0


def test_origem_estranha_continua_barrada_mesmo_com_a_chave(client):
    response = preflight_with_key(client, "http://site-estranho.com")

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_resposta_com_a_chave_sai_carimbada_para_a_pagina(client):
    response = client.get("/admin/stats", headers={**with_key(), "Origin": FRONT})

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == FRONT


# --- Agenda do dia -----------------------------------------------------------


def test_agenda_do_dia_pedido(client, calls):
    response = client.get("/admin/appointments", params={"day": "2026-12-14"}, headers=with_key())

    assert response.status_code == 200
    body = response.json()
    assert body["day"] == "2026-12-14"
    start, end = calls["between"]
    assert start == datetime(2026, 12, 14, 0, 0, tzinfo=CLINIC_TZ)
    assert end - start == timedelta(days=1)
    appointment = body["appointments"][0]
    assert set(appointment) == {
        "id", "patient_name", "patient_phone", "service", "starts_at", "ends_at", "status",
    }
    assert appointment["starts_at"] == "2026-12-14T14:00:00-03:00"


def test_agenda_sem_dia_usa_hoje_no_fuso_da_clinica(client, calls):
    response = client.get("/admin/appointments", headers=with_key())

    assert response.status_code == 200
    today = datetime.now(CLINIC_TZ).date()
    assert response.json()["day"] == today.isoformat()
    assert calls["between"][0] == datetime.combine(today, time.min, tzinfo=CLINIC_TZ)


@pytest.mark.parametrize("day", ["amanha", "2026-13-01", "14/12/2026"])
def test_dia_invalido_recebe_422(client, day):
    response = client.get("/admin/appointments", params={"day": day}, headers=with_key())

    assert response.status_code == 422


# --- Lista de conversas ------------------------------------------------------


def test_lista_de_conversas(client, calls):
    response = client.get("/admin/conversations", headers=with_key())

    assert response.status_code == 200
    assert calls["limit"] == 50
    conversation = response.json()["conversations"][0]
    assert set(conversation) == {
        "id", "room_name", "started_at", "ended_at", "duration_s", "cost_cents", "message_count",
    }
    assert conversation["message_count"] == 4
    assert conversation["cost_cents"] == 12.5
    assert conversation["started_at"] == "2026-12-14T14:00:00-03:00"


def test_lista_aceita_um_limite(client, calls):
    response = client.get("/admin/conversations", params={"limit": 10}, headers=with_key())

    assert response.status_code == 200
    assert calls["limit"] == 10


@pytest.mark.parametrize("limit", ["0", "101", "muitas"])
def test_limite_fora_da_faixa_recebe_422(client, limit):
    response = client.get("/admin/conversations", params={"limit": limit}, headers=with_key())

    assert response.status_code == 422


# --- Transcrição -------------------------------------------------------------


def test_transcricao_de_uma_conversa(client):
    response = client.get(f"/admin/conversations/{CONVERSATION_ID}", headers=with_key())

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(CONVERSATION_ID)
    assert body["ended_at"] is None
    assert [message["role"] for message in body["messages"]] == ["assistant", "user"]
    assert set(body["messages"][0]) == {"role", "content", "created_at"}


def test_conversa_que_nao_existe_recebe_404(client):
    response = client.get(f"/admin/conversations/{uuid4()}", headers=with_key())

    assert response.status_code == 404


def test_id_que_nao_e_uuid_recebe_422(client):
    response = client.get("/admin/conversations/abc", headers=with_key())

    assert response.status_code == 422


# --- Painel ------------------------------------------------------------------


def test_painel_formato_e_numeros(client, calls):
    response = client.get("/admin/stats", headers=with_key())

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"period", "calls", "latency", "cost", "tools", "daily"}
    assert body["period"]["days"] == 30
    assert body["calls"] == {"total": 4, "finished": 3, "unfinished": 1, "text_chats": 1}
    assert body["latency"]["unit"] == "s"
    assert body["latency"]["e2e_latency"] == {"n": 2, "median": 2.0, "p90": 2.8, "max": 3.0}
    assert body["latency"]["end_of_turn_delay"]["median"] == 0.4
    assert body["cost"] == {
        "currency": "USD",
        "unit": "centavos de dólar",
        "priced_calls": 2,
        "total_cents": 4.5,
        "minutes": 3.0,
        "per_minute_cents": 1.5,
    }
    assert body["tools"]["calls"] == 4
    assert body["tools"]["errors"] == 2
    assert body["tools"]["error_rate"] == 0.5
    by_tool = {tool["name"]: tool for tool in body["tools"]["by_tool"]}
    assert by_tool["agendar"]["error_types"] == {"SlotUnavailable": 1}
    assert by_tool["buscar_agendamentos"]["error_types"] == {"UnexpectedError": 1}
    assert body["daily"][0]["day"] == "2026-12-14"


def test_painel_nao_traz_dado_de_paciente(client):
    response = client.get("/admin/stats", headers=with_key())

    assert "TESTE" not in response.text
    assert "11988880009" not in response.text


def test_painel_usa_30_dias_contando_hoje(client, calls):
    response = client.get("/admin/stats", headers=with_key())

    today = datetime.now(CLINIC_TZ).date()
    since = calls["since"]
    assert since == datetime.combine(today - timedelta(days=29), time.min, tzinfo=CLINIC_TZ)
    assert response.json()["period"]["since"] == since.isoformat()


def test_painel_aceita_outro_periodo(client, calls):
    response = client.get("/admin/stats", params={"days": 7}, headers=with_key())

    assert response.status_code == 200
    assert response.json()["period"]["days"] == 7
    today = datetime.now(CLINIC_TZ).date()
    assert calls["since"].date() == today - timedelta(days=6)


@pytest.mark.parametrize("days", ["0", "91", "muitos"])
def test_periodo_fora_da_faixa_recebe_422(client, calls, days):
    response = client.get("/admin/stats", params={"days": days}, headers=with_key())

    assert response.status_code == 422
    assert "since" not in calls


# --- Erro no banco -----------------------------------------------------------


def test_erro_do_banco_vira_503_sem_vazar_a_mensagem(monkeypatch, client, caplog):
    async def broken(conn, limit):
        raise psycopg.OperationalError("TESTE linha recusada com dado de paciente")

    monkeypatch.setattr(admin, "fetch_conversations", broken)

    with caplog.at_level(logging.WARNING):
        response = client.get("/admin/conversations", headers=with_key())

    assert response.status_code == 503
    assert response.json() == {"detail": "banco indisponível"}
    assert "OperationalError" in caplog.text
    assert "linha recusada" not in caplog.text


def test_erro_do_banco_no_painel_vira_503(monkeypatch, client):
    async def broken(conn, since):
        raise psycopg.OperationalError("TESTE linha recusada com dado de paciente")

    monkeypatch.setattr(admin, "fetch_tool_rows", broken)

    response = client.get("/admin/stats", headers=with_key())

    assert response.status_code == 503
    assert response.json() == {"detail": "banco indisponível"}
