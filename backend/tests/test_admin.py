"""Testes das rotas de leitura (/admin): agenda do dia, conversas e transcrição.

Sem banco: a conexão é trocada por um objeto qualquer (dependency_overrides) e as
funções de repositório por versões falsas (monkeypatch), com dados "TESTE".
O contador "opened" mostra se a rota chegou a abrir o banco.
"""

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

    application.dependency_overrides[admin.get_conn] = fake_conn
    monkeypatch.setattr(admin, "fetch_appointments_between", fake_appointments)
    monkeypatch.setattr(admin, "fetch_conversations", fake_conversations)
    monkeypatch.setattr(admin, "fetch_conversation", fake_conversation)
    monkeypatch.setattr(admin, "fetch_messages", fake_messages)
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


def test_navegador_nao_pode_mandar_a_chave(client):
    response = client.options(
        "/admin/conversations",
        headers={
            "Origin": FRONT,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-Admin-Key",
        },
    )

    assert response.status_code == 400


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
