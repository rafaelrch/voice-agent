"""Testes da regra de horários livres.

Cada teste monta um cenário à mão (expediente, agenda, "agora") e confere o
resultado. Sem banco e sem relógio real: por isso rodam em milissegundos e
dão sempre o mesmo resultado.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from voice_agent.domain.availability import find_available_slots

# --- Cenário base, reutilizado pelos testes ---------------------------------

TZ = ZoneInfo("America/Sao_Paulo")
DAY = date(2099, 1, 5)  # uma segunda-feira distante, longe de "hoje"
WEEKDAY_HOURS = [(time(8, 0), time(12, 0)), (time(13, 0), time(18, 0))]  # almoço 12-13
CONSULTA = timedelta(minutes=30)
AVALIACAO = timedelta(minutes=40)
NIGHT_BEFORE = datetime(2099, 1, 4, 20, 0, tzinfo=TZ)  # "agora" = véspera, nada passou


def at(hour: int, minute: int = 0) -> datetime:
    """Atalho: um horário no dia do teste, no fuso da clínica."""
    return datetime(DAY.year, DAY.month, DAY.day, hour, minute, tzinfo=TZ)


def slots(booked=(), duration=CONSULTA, now=NIGHT_BEFORE, hours=WEEKDAY_HOURS):
    """Atalho: chama a função só mudando o que o teste quer mudar."""
    return find_available_slots(
        day=DAY,
        business_hours=list(hours),
        booked=list(booked),
        duration=duration,
        now=now,
        tz=TZ,
    )


# --- Os casos ----------------------------------------------------------------


def test_dia_vazio_oferece_toda_a_grade_menos_o_almoco():
    result = slots()

    morning = [at(h, m) for h in range(8, 12) for m in (0, 30)]  # 08:00 ... 11:30
    afternoon = [at(h, m) for h in range(13, 18) for m in (0, 30)]  # 13:00 ... 17:30
    assert result == morning + afternoon
    assert at(12, 0) not in result  # almoço


def test_agendamento_tira_o_horario_mas_vizinhos_encostados_continuam():
    result = slots(booked=[(at(10, 0), at(10, 30))])

    assert at(10, 0) not in result
    assert at(9, 30) in result  # termina 10:00, encosta: pode
    assert at(10, 30) in result  # começa 10:30, encosta: pode


def test_agendamento_fora_da_grade_bloqueia_os_dois_vizinhos():
    result = slots(booked=[(at(10, 15), at(10, 45))])

    assert at(10, 0) not in result  # 10:00-10:30 cruza 10:15
    assert at(10, 30) not in result  # 10:30-11:00 cruza até 10:45
    assert at(9, 30) in result
    assert at(11, 0) in result


def test_servico_longo_nao_invade_almoco_nem_fechamento():
    result = slots(duration=AVALIACAO)

    assert at(11, 0) in result  # 11:00-11:40 cabe
    assert at(11, 30) not in result  # 11:30-12:10 invadiria o almoço
    assert at(17, 0) in result  # 17:00-17:40 cabe
    assert at(17, 30) not in result  # 17:30-18:10 passaria do fechamento


def test_clinica_fechada_nao_tem_horario():
    assert slots(hours=[]) == []


def test_hoje_so_oferece_horarios_que_ainda_nao_passaram():
    result = slots(now=at(14, 10))

    assert result[0] == at(14, 30)
    assert all(slot > at(14, 10) for slot in result)


def test_dia_no_passado_nao_tem_horario():
    the_day_after = datetime(2099, 1, 6, 9, 0, tzinfo=TZ)
    assert slots(now=the_day_after) == []


def test_dia_lotado_nao_tem_horario():
    full_day = [(at(8, 0), at(12, 0)), (at(13, 0), at(18, 0))]
    assert slots(booked=full_day) == []


def test_agendamento_vindo_do_banco_em_utc_e_comparado_certo():
    # O Postgres devolve timestamptz em UTC. 13:00 UTC = 10:00 em Brasília (-03).
    from_db = (
        datetime(2099, 1, 5, 13, 0, tzinfo=UTC),
        datetime(2099, 1, 5, 13, 30, tzinfo=UTC),
    )
    result = slots(booked=[from_db])

    assert at(10, 0) not in result
    assert at(9, 30) in result


def test_now_sem_fuso_e_recusado():
    naive_now = datetime(2099, 1, 4, 20, 0)  # sem tzinfo
    with pytest.raises(ValueError):
        slots(now=naive_now)
