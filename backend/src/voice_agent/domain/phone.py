"""Normalização de telefones brasileiros.

Regra pura (sem I/O): recebe o telefone como o paciente falou ou digitou e
devolve a forma canônica, só dígitos com DDD. Exemplo: "(11) 98765-4321"
vira "11987654321".
"""

import re

COUNTRY_CODE = "55"
VALID_LENGTHS = (10, 11)  # 10 = fixo (DDD + 8), 11 = celular (DDD + 9)


def normalize_phone(raw: str) -> str:
    """Devolve só os dígitos com DDD, ou levanta ValueError se for inválido."""

    digits = re.sub(r"\D", "", raw)

    if digits.startswith(COUNTRY_CODE) and len(digits) - len(COUNTRY_CODE) in VALID_LENGTHS:
        digits = digits.removeprefix(COUNTRY_CODE)

    if len(digits) not in VALID_LENGTHS:
        raise ValueError(f"o telefone deve ter 10 ou 11 dígitos com DDD (veio com {len(digits)})")

    if digits[0] == "0":
        raise ValueError("DDD inválido: não pode começar com 0")

    return digits
