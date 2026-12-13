"""Testes do crachá do LiveKit (token) e da rota POST /token.

Chave, segredo e endereço são falsos: nada aqui fala com o LiveKit de verdade.
"""

import base64
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from livekit import api

from voice_agent.api.app import create_app
from voice_agent.api.token import (
    AGENT_NAME,
    build_participant_token,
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
def client(monkeypatch):
    monkeypatch.setenv("LIVEKIT_URL", FAKE_URL)
    monkeypatch.setenv("LIVEKIT_API_KEY", FAKE_KEY)
    monkeypatch.setenv("LIVEKIT_API_SECRET", FAKE_SECRET)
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
