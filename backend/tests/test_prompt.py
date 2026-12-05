"""Testes das instruções da recepcionista (agent/prompt.py).

Funções puras: sem banco, sem API, sem relógio real. O "agora" é sempre
passado pelo teste, então o resultado nunca muda.
"""

from datetime import UTC, datetime

import pytest

from voice_agent.agent.prompt import build_instructions, format_now
from voice_agent.domain.business_hours import CLINIC_TZ

FRIDAY = datetime(2026, 12, 4, 14, 32, tzinfo=CLINIC_TZ)


def test_format_now_escreve_dia_data_e_hora():
    assert format_now(FRIDAY) == "sexta-feira, 04/12/2026, 14:32"


@pytest.mark.parametrize(
    ("now", "expected_day"),
    [
        # Os extremos da lista WEEKDAYS: é onde um erro de uma posição aparece.
        (datetime(2026, 12, 7, 9, 0, tzinfo=CLINIC_TZ), "segunda-feira"),   # weekday() == 0
        (datetime(2026, 12, 13, 9, 0, tzinfo=CLINIC_TZ), "domingo"),        # weekday() == 6
    ],
)
def test_format_now_acerta_os_extremos_da_semana(now, expected_day):
    assert format_now(now).startswith(f"{expected_day}, ")


def test_instrucoes_tem_a_data_de_agora_e_a_regra_de_emergencia():
    text = build_instructions(FRIDAY)

    assert "sexta-feira, 04/12/2026, 14:32" in text
    assert "192" in text  # SAMU: a regra que não pode sumir do prompt


def test_instrucoes_usam_o_horario_de_brasilia_mesmo_com_now_em_utc():
    # 17:32 em UTC é 14:32 em São Paulo (UTC-3).
    text = build_instructions(datetime(2026, 12, 4, 17, 32, tzinfo=UTC))

    assert "14:32" in text
    assert "17:32" not in text


def test_instrucoes_comecam_sem_espacos_nem_linha_vazia():
    # Indentação do código dentro das aspas triplas vira texto (e tokens).
    text = build_instructions(FRIDAY)

    assert text.startswith("Você é")
    assert "\n " not in text  # nenhuma linha começa com espaço
