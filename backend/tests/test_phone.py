"""Testes da normalização de telefone.

A regra: aceitar o telefone do jeito que o paciente falar ou digitar e
guardar sempre a mesma forma, só dígitos com DDD (ex.: "11987654321").
Assim, no futuro, buscar agendamentos pelo telefone é um simples "=".

Função pura: sem banco e sem rede, então os testes rodam em milissegundos.
"""

import pytest

from voice_agent.domain.phone import normalize_phone

# --- Válidos: entrada -> saída esperada --------------------------------------
#


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        pytest.param("11987654321", "11987654321", id="celular-so-digitos"),
        pytest.param("(11) 98765-4321", "11987654321", id="celular-formatado"),
        pytest.param("11 9 8765 4321", "11987654321", id="celular-com-espacos"),
        pytest.param("+55 11 98765-4321", "11987654321", id="com-55-e-mais"),
        pytest.param("5511987654321", "11987654321", id="com-55-colado"),
        pytest.param("(11) 3456-7890", "1134567890", id="fixo-formatado"),
        pytest.param("+55 11 3456-7890", "1134567890", id="fixo-com-55"),
        # DDD 55 existe (Santa Maria/RS). Com 11 dígitos, o "55" é o DDD,
        # não o código do país, então NÃO pode ser removido.
        pytest.param("(55) 99876-5432", "55998765432", id="ddd-55-celular"),
        pytest.param("(55) 3456-7890", "5534567890", id="ddd-55-fixo"),
    ],
)
def test_valid_phone(raw: str, expected: str) -> None:
    assert normalize_phone(raw) == expected


# --- Inválidos: tamanho errado -----------------------------------------------


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param("", id="vazio"),
        pytest.param("98765-4321", id="sem-ddd"),
        pytest.param("119876543210", id="12-digitos-sem-55"),
        pytest.param("55119876543210", id="14-digitos-com-55"),
        pytest.param("(11) 98765-43210", id="digito-a-mais-formatado"),
        pytest.param("telefone", id="so-letras"),
    ],
)
def test_invalid_length(raw: str) -> None:
    with pytest.raises(ValueError, match="10 ou 11 dígitos"):
        normalize_phone(raw)


# --- Inválidos: DDD ----------------------------------------------------------


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param("01987654321", id="ddd-com-zero"),
        # O DDD só aparece DEPOIS de tirar o 55: aqui o "0" é o 3º dígito
        # da entrada, mas o 1º do número nacional.
        pytest.param("+55 01 98765-4321", id="ddd-com-zero-apos-55"),
    ],
)
def test_invalid_area_code(raw: str) -> None:
    with pytest.raises(ValueError, match="DDD"):
        normalize_phone(raw)
