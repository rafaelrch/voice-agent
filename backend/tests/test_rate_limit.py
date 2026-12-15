"""Testes do limitador de pedidos (janela deslizante com registro).

O relógio é falso: o teste empurra o ponteiro em vez de esperar.
"""

import time

import pytest

from voice_agent.api.rate_limit import SlidingWindowLimiter

WINDOW = 600


def attempt(limiter: SlidingWindowLimiter, key: str) -> int:
    wait = limiter.retry_after(key)
    if wait == 0:
        limiter.record(key)
    return wait


@pytest.fixture
def limiter(clock):
    return SlidingWindowLimiter(limit=3, window_seconds=WINDOW, clock=clock)


# --- Contagem ----------------------------------------------------------------


def test_aceita_ate_o_limite_e_recusa_o_seguinte(limiter):
    assert [attempt(limiter, "ip-a") for _ in range(3)] == [0, 0, 0]
    assert attempt(limiter, "ip-a") > 0


def test_olhar_nao_gasta_vaga(limiter):
    for _ in range(10):
        assert limiter.retry_after("ip-a") == 0

    assert [attempt(limiter, "ip-a") for _ in range(3)] == [0, 0, 0]


def test_chaves_diferentes_nao_se_misturam(limiter):
    for _ in range(3):
        attempt(limiter, "ip-a")

    assert limiter.retry_after("ip-a") > 0
    assert limiter.retry_after("ip-b") == 0


# --- Retry-After -------------------------------------------------------------


def test_retry_after_e_o_tempo_ate_a_vaga_mais_antiga_sair(limiter, clock):
    attempt(limiter, "ip-a")
    clock.advance(120)
    attempt(limiter, "ip-a")
    clock.advance(300)
    attempt(limiter, "ip-a")
    clock.advance(60)

    assert limiter.retry_after("ip-a") == 120


def test_retry_after_arredonda_para_cima(clock):
    limiter = SlidingWindowLimiter(limit=1, window_seconds=WINDOW, clock=clock)
    attempt(limiter, "ip-a")
    clock.advance(480.6)

    assert limiter.retry_after("ip-a") == 120


# --- A janela anda -----------------------------------------------------------


def test_volta_a_aceitar_quando_a_vaga_mais_antiga_sai(clock):
    limiter = SlidingWindowLimiter(limit=1, window_seconds=WINDOW, clock=clock)
    attempt(limiter, "ip-a")

    clock.advance(WINDOW - 1)
    assert limiter.retry_after("ip-a") == 1

    clock.advance(1)
    assert limiter.retry_after("ip-a") == 0


def test_a_janela_desliza_em_vez_de_zerar(clock):
    limiter = SlidingWindowLimiter(limit=2, window_seconds=WINDOW, clock=clock)
    attempt(limiter, "ip-a")
    clock.advance(500)
    attempt(limiter, "ip-a")
    clock.advance(100)

    assert attempt(limiter, "ip-a") == 0

    clock.advance(50)
    assert limiter.retry_after("ip-a") == 450


# --- Memória -----------------------------------------------------------------


def test_chave_vazia_e_apagada(limiter, clock):
    attempt(limiter, "ip-a")
    clock.advance(WINDOW)

    assert limiter.retry_after("ip-a") == 0
    assert "ip-a" not in limiter._timestamps


def test_anotar_limpa_quem_nao_voltou(limiter, clock):
    attempt(limiter, "ip-a")
    clock.advance(WINDOW)
    attempt(limiter, "ip-b")

    assert list(limiter._timestamps) == ["ip-b"]


# --- Configuração ------------------------------------------------------------


@pytest.mark.parametrize(
    ("limit", "window_seconds"),
    [
        pytest.param(0, WINDOW, id="limite-zero"),
        pytest.param(3, 0, id="janela-zero"),
        pytest.param(3, -1, id="janela-negativa"),
    ],
)
def test_configuracao_invalida_e_recusada(limit, window_seconds):
    with pytest.raises(ValueError):
        SlidingWindowLimiter(limit=limit, window_seconds=window_seconds)


def test_relogio_padrao_nao_volta_para_tras():
    limiter = SlidingWindowLimiter(limit=1, window_seconds=WINDOW)

    assert limiter.clock is time.monotonic
