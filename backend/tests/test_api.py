"""Testes da API base: rota de saúde e CORS.

Sem banco e sem rede: o TestClient chama o app direto na memória.
"""

import pytest
from fastapi.testclient import TestClient

from voice_agent.api.app import create_app, load_allowed_origins

FRONT = "http://localhost:3000"
STRANGER = "http://site-estranho.com"


@pytest.fixture
def client():
    return TestClient(create_app([FRONT]))


def preflight(client, origin, method="POST"):
    return client.options(
        "/health",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": "Content-Type",
        },
    )


# --- Rota de saúde -----------------------------------------------------------


def test_health_responde_ok(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


# --- CORS: pergunta prévia ---------------------------------------------------


def test_pergunta_previa_da_pagina_recebe_o_carimbo(client):
    response = preflight(client, FRONT)

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == FRONT


def test_pergunta_previa_de_origem_estranha_e_barrada(client):
    response = preflight(client, STRANGER)

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_pergunta_previa_com_metodo_nao_liberado_e_barrada(client):
    response = preflight(client, FRONT, method="DELETE")

    assert response.status_code == 400


# --- CORS: carimbo na resposta de verdade ------------------------------------


def test_resposta_para_a_pagina_sai_carimbada(client):
    response = client.get("/health", headers={"Origin": FRONT})

    assert response.headers["access-control-allow-origin"] == FRONT


def test_resposta_para_origem_estranha_sai_sem_carimbo(client):
    response = client.get("/health", headers={"Origin": STRANGER})

    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


# --- Lista de origens vinda do ambiente --------------------------------------


def test_origens_do_env_chegam_limpas(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", " http://localhost:3000 , ,http://localhost:3001 ")

    assert load_allowed_origins() == ["http://localhost:3000", "http://localhost:3001"]


def test_env_ausente_impede_a_api_de_subir(monkeypatch):
    monkeypatch.delenv("ALLOWED_ORIGINS", raising=False)

    with pytest.raises(RuntimeError):
        load_allowed_origins()


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param("", id="vazio"),
        pytest.param(" , ", id="so-virgula"),
        pytest.param("*", id="asterisco"),
        pytest.param("http://localhost:3000,*", id="asterisco-no-meio"),
    ],
)
def test_env_invalido_impede_a_api_de_subir(monkeypatch, raw):
    monkeypatch.setenv("ALLOWED_ORIGINS", raw)

    with pytest.raises(RuntimeError):
        load_allowed_origins()


def test_create_app_sem_lista_usa_o_env(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", "http://localhost:4000")
    client = TestClient(create_app())

    response = preflight(client, "http://localhost:4000")

    assert response.headers["access-control-allow-origin"] == "http://localhost:4000"
