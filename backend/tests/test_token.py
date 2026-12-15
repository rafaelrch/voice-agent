"""Testes do crachá do LiveKit (token), da rota POST /token e do limite de pedidos dela.

Chave, segredo e endereço são falsos: nada aqui fala com o LiveKit de verdade.
"""

import asyncio
import base64
import json
from pathlib import Path

import pytest
from fastapi import HTTPException, Request
from fastapi.testclient import TestClient
from livekit import api

from voice_agent.api.app import create_app
from voice_agent.api.rate_limit import SlidingWindowLimiter
from voice_agent.api.token import (
    AGENT_NAME,
    IP_LIMIT,
    IP_WINDOW_SECONDS,
    build_participant_token,
    limit_token_requests,
    new_participant_identity,
    new_room_name,
)

FRONT = "http://localhost:3000"
FAKE_URL = "wss://exemplo-falso.livekit.cloud"
FAKE_KEY = "chave-falsa"
FAKE_SECRET = "segredo-falso-de-teste-com-32-chars"
WORKER = Path(__file__).parents[1] / "src" / "voice_agent" / "voice" / "worker.py"


def verify(token, secret=FAKE_SECRET):
    return api.TokenVerifier(api_key=FAKE_KEY, api_secret=secret).verify(token)


def jwt_payload(token):
    middle = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(middle + "=" * (-len(middle) % 4)))


@pytest.fixture
def token():
    return build_participant_token(
        api_key=FAKE_KEY,
        api_secret=FAKE_SECRET,
        room_name="consulta-teste",
        identity="paciente-teste",
    )


@pytest.fixture
def livekit_env(monkeypatch):
    monkeypatch.setenv("LIVEKIT_URL", FAKE_URL)
    monkeypatch.setenv("LIVEKIT_API_KEY", FAKE_KEY)
    monkeypatch.setenv("LIVEKIT_API_SECRET", FAKE_SECRET)


@pytest.fixture
def client(livekit_env):
    return TestClient(create_app([FRONT]))


# --- Sorteios ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("draw", "prefix"),
    [
        pytest.param(new_room_name, "consulta-", id="sala"),
        pytest.param(new_participant_identity, "paciente-", id="identidade"),
    ],
)
def test_sorteio_tem_prefixo_e_nao_se_repete(draw, prefix):
    names = [draw() for _ in range(100)]

    assert all(name.startswith(prefix) and len(name) == len(prefix) + 12 for name in names)
    assert len(set(names)) == 100


# --- O crachá ----------------------------------------------------------------


def test_cracha_abre_so_a_sala_pedida_com_a_identidade_pedida(token):
    claims = verify(token)

    assert claims.video.room_join is True
    assert claims.video.room == "consulta-teste"
    assert claims.identity == "paciente-teste"


def test_cracha_permite_ouvir_e_falar_so_pelo_microfone(token):
    claims = verify(token)

    assert claims.video.can_subscribe is True
    assert claims.video.can_publish is True
    assert claims.video.can_publish_sources == ["microphone"]


def test_cracha_nao_tem_poderes_de_administrador(token):
    video = verify(token).video

    assert not (video.room_create or video.room_list or video.room_record or video.room_admin)


def test_cracha_vale_cinco_minutos(token):
    payload = jwt_payload(token)

    assert payload["exp"] - payload["nbf"] == 5 * 60


def test_cracha_chama_a_recepcionista(token):
    agents = verify(token).room_config.agents

    assert [agent.agent_name for agent in agents] == [AGENT_NAME]


def test_agente_do_cracha_e_o_mesmo_que_o_worker_atende():
    assert f'agent_name="{AGENT_NAME}"' in WORKER.read_text()


def test_cracha_conferido_com_outro_segredo_e_recusado(token):
    with pytest.raises(Exception):
        verify(token, secret="outro-segredo-qualquer-com-32-chars")


# --- A rota POST /token ------------------------------------------------------


def test_pedido_vazio_recebe_cracha(client):
    response = client.post("/token", json={})
    body = response.json()

    assert response.status_code == 201
    assert set(body) == {"server_url", "participant_token"}
    assert body["server_url"] == FAKE_URL
    assert verify(body["participant_token"]).video.room.startswith("consulta-")


def test_pedido_sem_corpo_tambem_recebe_cracha(client):
    response = client.post("/token")

    assert response.status_code == 201


def test_cada_pedido_ganha_uma_sala_nova(client):
    first = client.post("/token", json={}).json()["participant_token"]
    second = client.post("/token", json={}).json()["participant_token"]

    assert verify(first).video.room != verify(second).video.room


@pytest.mark.parametrize(
    ("field", "value"),
    [
        pytest.param("room_name", "sala-do-vizinho", id="sala"),
        pytest.param("participant_identity", "Maria", id="identidade"),
        pytest.param("participant_name", "Maria", id="nome"),
        pytest.param("participant_metadata", "{}", id="metadata"),
        pytest.param("participant_attributes", {"a": "b"}, id="atributos"),
        pytest.param("room_config", {"agents": [{"agent_name": "outro"}]}, id="agente"),
    ],
)
def test_pedido_que_tenta_escolher_algo_e_recusado(client, field, value):
    response = client.post("/token", json={field: value})

    assert response.status_code == 422


def test_rota_so_aceita_post(client):
    assert client.get("/token").status_code == 405


def test_pagina_pode_pedir_cracha_pelo_navegador(client):
    response = client.options(
        "/token",
        headers={
            "Origin": FRONT,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == FRONT


# --- Limite de pedidos -------------------------------------------------------

IP_A = "203.0.113.1"
IP_B = "203.0.113.2"
IP_C = "203.0.113.3"


def client_from(app, ip):
    return TestClient(app, client=(ip, 50000))


def test_pedido_alem_do_limite_do_ip_recebe_429(livekit_env):
    client = client_from(create_app([FRONT]), IP_A)

    statuses = [client.post("/token").status_code for _ in range(IP_LIMIT + 1)]

    assert statuses == [201] * IP_LIMIT + [429]


def test_429_diz_em_quantos_segundos_tentar_de_novo(livekit_env, clock):
    ip_limiter = SlidingWindowLimiter(limit=IP_LIMIT, window_seconds=IP_WINDOW_SECONDS, clock=clock)
    client = client_from(create_app([FRONT], ip_limiter=ip_limiter), IP_A)
    for _ in range(IP_LIMIT):
        client.post("/token")
    clock.advance(100)

    response = client.post("/token")

    assert response.status_code == 429
    assert response.headers["retry-after"] == str(IP_WINDOW_SECONDS - 100)


def test_outro_ip_continua_passando(livekit_env):
    app = create_app([FRONT])
    blocked = client_from(app, IP_A)
    for _ in range(IP_LIMIT):
        blocked.post("/token")

    assert blocked.post("/token").status_code == 429
    assert client_from(app, IP_B).post("/token").status_code == 201


def test_trava_global_segura_todos_os_ips(livekit_env):
    app = create_app([FRONT], global_limiter=SlidingWindowLimiter(limit=2, window_seconds=3600))

    statuses = [client_from(app, ip).post("/token").status_code for ip in (IP_A, IP_B, IP_C)]

    assert statuses == [201, 201, 429]


def test_recusa_da_trava_global_nao_gasta_a_vaga_do_ip(livekit_env):
    ip_limiter = SlidingWindowLimiter(limit=2, window_seconds=600)
    app = create_app(
        [FRONT],
        ip_limiter=ip_limiter,
        global_limiter=SlidingWindowLimiter(limit=1, window_seconds=3600),
    )
    client = client_from(app, IP_A)

    assert client.post("/token").status_code == 201
    assert client.post("/token").status_code == 429
    assert ip_limiter.retry_after(IP_A) == 0


@pytest.mark.parametrize("path", ["/health", "/admin/appointments"])
def test_saude_e_admin_nao_tem_limite(livekit_env, monkeypatch, path):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    client = client_from(create_app([FRONT]), IP_A)

    statuses = {client.get(path).status_code for _ in range(IP_LIMIT * 2)}

    assert 429 not in statuses
    assert client.post("/token").status_code == 201


def test_429_nao_vaza_nada_e_o_navegador_consegue_ler(livekit_env):
    client = client_from(create_app([FRONT]), IP_A)
    for _ in range(IP_LIMIT):
        client.post("/token")

    response = client.post("/token", headers={"Origin": FRONT})

    assert response.status_code == 429
    assert set(response.json()) == {"detail"}
    assert IP_A not in response.text
    assert response.headers["access-control-allow-origin"] == FRONT


def test_pedidos_sem_ip_dividem_o_mesmo_caderno():
    app = create_app([FRONT], ip_limiter=SlidingWindowLimiter(limit=1, window_seconds=600))

    asyncio.run(limit_token_requests(Request({"type": "http", "app": app})))
    with pytest.raises(HTTPException) as refused:
        asyncio.run(limit_token_requests(Request({"type": "http", "app": app})))

    assert refused.value.status_code == 429
