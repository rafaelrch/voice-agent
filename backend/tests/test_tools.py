"""Testes das ferramentas (tools): o cardápio (schemas.py) e o garçom (handlers.py).

Nenhum teste aqui usa banco nem OpenAI:
- As conversões (parse_day, parse_starts_at, format_slots) são puras.
- Nos handlers, trocamos o use case por uma função FALSA (monkeypatch), que
  devolve um valor pronto ou lança um erro. Assim testamos só a tradução
  texto <-> tipos Python e o tratamento de erros, que é o trabalho do handler.
- Nos casos de erro que acontecem antes do banco, passamos conn=None: se o
  código tentasse usar a conexão, o teste quebraria e mostraria o bug.

Os handlers e o run_tool são async. Em vez de instalar um plugin do pytest,
rodamos cada um com asyncio.run(), que executa uma coroutine até o fim.
"""

import asyncio
import json
from datetime import UTC, date, datetime
from uuid import UUID

import psycopg
import pytest

from voice_agent.domain.business_hours import CLINIC_TZ
from voice_agent.domain.errors import AppointmentNotFound, ServiceNotFound, SlotUnavailable
from voice_agent.tools import handlers
from voice_agent.tools.handlers import (
    HANDLERS,
    format_slots,
    parse_day,
    parse_starts_at,
    run_tool,
)
from voice_agent.tools.schemas import tools

# "Agora" fixo: todo teste vê o mesmo relógio, então o resultado nunca muda.
NOW = datetime(2026, 12, 4, 10, 0, tzinfo=CLINIC_TZ)

# Os serviços que existem no banco (supabase/seed.sql), escritos igualzinho.
SEED_SERVICES = {"consulta", "retorno", "avaliação"}


def call_tool(name: str, args: dict | str, conn=None) -> dict:
    """Atalho: roda o run_tool e já devolve a resposta como dict.

    Aceita os argumentos como dict (mais fácil de escrever no teste) ou como
    string (para testar JSON quebrado, que não dá para escrever como dict).
    """
    arguments = args if isinstance(args, str) else json.dumps(args)
    answer = asyncio.run(run_tool(conn, name, arguments, NOW))
    # run_tool tem que devolver SEMPRE string JSON. Se não for, o loads quebra aqui.
    return json.loads(answer)


# ---------------------------------------------------------------------------
# 1. O cardápio (schemas.py): regras do strict: true da OpenAI
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("tool", tools, ids=lambda tool: tool["name"])
def test_schema_segue_as_regras_do_strict(tool):
    params = tool["parameters"]

    assert tool["type"] == "function"
    assert tool["strict"] is True  # booleano, não o texto "true"
    assert params["type"] == "object"
    assert params["additionalProperties"] is False
    # strict exige que TODA propriedade esteja no required, e nada além delas.
    assert set(params["required"]) == set(params["properties"])


def test_schemas_viram_json():
    # Se algum valor não for de JSON (set, date...), o dumps lança TypeError.
    json.dumps(tools)


@pytest.mark.parametrize("tool", tools, ids=lambda tool: tool["name"])
def test_enum_de_servico_bate_com_o_banco(tool):
    service = tool["parameters"]["properties"].get("service_name")
    if service is None:
        pytest.skip("essa ferramenta não recebe serviço")
    assert set(service["enum"]) == SEED_SERVICES


def test_todo_nome_do_cardapio_tem_um_handler():
    # Se a LLM pedir uma ferramenta que está no schemas.py mas não no
    # HANDLERS, o run_tool responderia "ToolNotFound" para algo que nós
    # mesmos oferecemos. Este teste pega esse esquecimento.
    names_in_menu = {tool["name"] for tool in tools}
    assert names_in_menu == set(HANDLERS)


# ---------------------------------------------------------------------------
# 2. Conversões puras
# ---------------------------------------------------------------------------

def test_parse_day_converte_texto_em_date():
    assert parse_day("2026-12-07") == date(2026, 12, 7)


@pytest.mark.parametrize("texto", ["amanhã", "07/12/2026", ""])
def test_parse_day_recusa_formato_errado(texto):
    with pytest.raises(ValueError):
        parse_day(texto)


def test_parse_starts_at_coloca_o_fuso_da_clinica():
    result = parse_starts_at("2026-12-07T09:00")

    assert result == datetime(2026, 12, 7, 9, 0, tzinfo=CLINIC_TZ)
    assert result.tzinfo == CLINIC_TZ


def test_parse_starts_at_converte_quando_vem_com_outro_fuso():
    # 09:00 em -05:00 (ex.: Bogotá) é o mesmo instante que 11:00 em São Paulo.
    # Se a função só trocasse o fuso (replace), viraria 09:00 de São Paulo:
    # duas horas de diferença, e o paciente chegaria no horário errado.
    result = parse_starts_at("2026-12-07T09:00-05:00")

    assert result == datetime(2026, 12, 7, 11, 0, tzinfo=CLINIC_TZ)
    assert result.tzinfo == CLINIC_TZ


def test_format_slots_devolve_so_a_hora_em_texto():
    slots = [
        datetime(2026, 12, 7, 9, 0, tzinfo=CLINIC_TZ),
        datetime(2026, 12, 7, 9, 30, tzinfo=CLINIC_TZ),
    ]
    assert format_slots(slots) == ["09:00", "09:30"]


def test_format_slots_lista_vazia():
    assert format_slots([]) == []


# ---------------------------------------------------------------------------
# 3. Handlers, com o use case trocado por uma função falsa
# ---------------------------------------------------------------------------

def test_listar_horarios_devolve_dict_com_texto(monkeypatch):
    async def fake_list_available_slots(**kwargs):
        # Confere que o handler entregou TIPOS PYTHON para o use case.
        assert kwargs["day"] == date(2026, 12, 7)
        assert kwargs["tz"] == CLINIC_TZ
        return [datetime(2026, 12, 7, 9, 0, tzinfo=CLINIC_TZ)]

    # Troca o nome "list_available_slots" DENTRO do módulo handlers.
    # O monkeypatch desfaz a troca sozinho quando o teste termina.
    monkeypatch.setattr(handlers, "list_available_slots", fake_list_available_slots)

    answer = call_tool("listar_horarios", {"service_name": "consulta", "day": "2026-12-07"})

    # Um dict com nomes, para a LLM saber o que é cada coisa.
    assert isinstance(answer, dict)
    assert "09:00" in json.dumps(answer)


def test_agendar_devolve_o_horario_e_nao_o_id(monkeypatch):
    booked_id = UUID("12345678-1234-5678-1234-567812345678")

    async def fake_book_appointment(**kwargs):
        assert kwargs["starts_at"] == datetime(2026, 12, 7, 9, 0, tzinfo=CLINIC_TZ)
        return booked_id

    monkeypatch.setattr(handlers, "book_appointment", fake_book_appointment)

    answer = call_tool(
        "agendar",
        {
            "service_name": "consulta",
            "starts_at": "2026-12-07T09:00",
            "patient_name": "TESTE Ana",
            "patient_phone": "11987654321",
        },
    )

    # ADR #11: a LLM não vê id nenhum.
    assert answer == {
        "status": "booked",
        "service_name": "consulta",
        "starts_at": "2026-12-07T09:00",
    }


# ---------------------------------------------------------------------------
# 4. run_tool: nunca lança exceção conhecida, sempre devolve JSON
# ---------------------------------------------------------------------------

def test_ferramenta_inexistente_vira_erro():
    answer = call_tool("voar", {})

    assert answer["status"] == "error"
    assert answer["error_type"] == "ToolNotFound"
    assert "listar_horarios" in answer["available_tools"]


def test_json_quebrado_vira_erro():
    answer = call_tool("listar_horarios", "{isso não é json")

    assert answer["status"] == "error"
    assert answer["error_type"] == "InvalidArgument"


def test_data_invalida_vira_erro_sem_tocar_no_banco():
    # conn=None: o parse_day falha antes de qualquer acesso ao banco.
    answer = call_tool("listar_horarios", {"service_name": "consulta", "day": "amanhã"})

    assert answer["status"] == "error"
    assert answer["error_type"] == "InvalidArgument"


def test_horario_ocupado_vira_erro_com_dica(monkeypatch):
    async def fake_book_appointment(**kwargs):
        raise SlotUnavailable("alguém pegou esse horário agora")

    monkeypatch.setattr(handlers, "book_appointment", fake_book_appointment)

    answer = call_tool(
        "agendar",
        {
            "service_name": "consulta",
            "starts_at": "2026-12-07T09:00",
            "patient_name": "TESTE Ana",
            "patient_phone": "11987654321",
        },
    )

    assert answer["error_type"] == "SlotUnavailable"
    assert "listar_horarios" in answer["hint"]  # a dica diz o próximo passo


def test_erro_do_banco_vira_erro_sem_a_mensagem_do_postgres(monkeypatch, caplog):
    # A mensagem de um erro do Postgres traz a linha recusada, com nome e
    # telefone do paciente. Ela não pode voltar para a LLM nem ir para o log.
    async def fake_book_appointment(**kwargs):
        raise psycopg.errors.CheckViolation("Failing row contains (TESTE Ana, 11987654321)")

    monkeypatch.setattr(handlers, "book_appointment", fake_book_appointment)

    with caplog.at_level("WARNING"):
        answer = call_tool(
            "agendar",
            {
                "service_name": "consulta",
                "starts_at": "2026-12-07T09:00",
                "patient_name": "TESTE Ana",
                "patient_phone": "11987654321",
            },
        )

    assert answer["error_type"] == "DatabaseError"
    assert "TESTE Ana" not in json.dumps(answer, ensure_ascii=False)
    assert "CheckViolation" in caplog.text
    assert "TESTE Ana" not in caplog.text


def test_servico_nao_encontrado_nao_cai_no_erro_generico(monkeypatch):
    # ServiceNotFound é filho de ValueError. Se o "except ValueError" viesse
    # antes no run_tool, este erro viraria "InvalidArgument" e a dica
    # específica se perderia. Este teste protege a ORDEM dos except.
    async def fake_list_available_slots(**kwargs):
        raise ServiceNotFound("serviço 'massagem' não encontrado")

    monkeypatch.setattr(handlers, "list_available_slots", fake_list_available_slots)

    answer = call_tool("listar_horarios", {"service_name": "consulta", "day": "2026-12-07"})

    assert answer["error_type"] == "ServiceNotFound"


# ---------------------------------------------------------------------------
# 5. buscar_agendamentos e cancelar
# ---------------------------------------------------------------------------

PHONE = "11987654321"
APPOINTMENT_ID = UUID("12345678-1234-5678-1234-567812345678")


def test_buscar_devolve_uma_ficha_por_agendamento_no_horario_da_clinica(monkeypatch):
    async def fake_find_appointments(**kwargs):
        # Imita o banco: tuplas (id, serviço, starts_at) com o horário em UTC,
        # que é como o Postgres do Supabase devolve (sessão em TimeZone=UTC).
        return [
            (APPOINTMENT_ID, "consulta", datetime(2026, 12, 7, 12, 0, tzinfo=UTC)),
            (UUID(int=2), "retorno", datetime(2026, 12, 8, 17, 30, tzinfo=UTC)),
        ]

    monkeypatch.setattr(handlers, "find_appointments", fake_find_appointments)

    answer = call_tool("buscar_agendamentos", {"patient_phone": PHONE})

    # Uma LISTA de fichas, cada uma com serviço e horário juntos, sem id (ADR #11).
    assert answer["appointments"] == [
        {
            "service_name": "consulta",
            "starts_at": "2026-12-07T09:00",  # 12:00 UTC = 09:00 em São Paulo
        },
        {
            "service_name": "retorno",
            "starts_at": "2026-12-08T14:30",  # 17:30 UTC = 14:30 em São Paulo
        },
    ]


def test_buscar_sem_agendamentos_devolve_lista_vazia(monkeypatch):
    async def fake_find_appointments(**kwargs):
        return []

    monkeypatch.setattr(handlers, "find_appointments", fake_find_appointments)

    answer = call_tool("buscar_agendamentos", {"patient_phone": PHONE})

    # Não ter agendamento não é erro: é uma resposta que a LLM conta ao paciente.
    assert answer == {"appointments": []}


def test_buscar_nao_devolve_o_telefone(monkeypatch):
    async def fake_find_appointments(**kwargs):
        return [(APPOINTMENT_ID, "consulta", datetime(2026, 12, 7, 12, 0, tzinfo=UTC))]

    monkeypatch.setattr(handlers, "find_appointments", fake_find_appointments)

    answer = call_tool("buscar_agendamentos", {"patient_phone": PHONE})

    # LGPD: a LLM já tem o telefone; a resposta não precisa repetir dado pessoal.
    assert PHONE not in json.dumps(answer)


def test_cancelar_entrega_um_datetime_para_o_use_case(monkeypatch):
    received = {}

    async def fake_cancel_appointment(**kwargs):
        received.update(kwargs)  # guarda o que o handler mandou, para conferir
        return None  # o use case real devolve None quando cancela

    monkeypatch.setattr(handlers, "cancel_appointment", fake_cancel_appointment)

    answer = call_tool(
        "cancelar",
        {"starts_at": "2026-12-07T09:00", "patient_phone": PHONE},
    )

    assert received["starts_at"] == datetime(2026, 12, 7, 9, 0, tzinfo=CLINIC_TZ)
    assert answer == {"status": "canceled", "starts_at": "2026-12-07T09:00"}


def test_starts_at_de_buscar_serve_direto_no_cancelar(monkeypatch):
    # O contrato da ADR #11: o texto que sai de buscar_agendamentos, copiado
    # sem mudança, chega ao use case como o MESMO instante que está no banco.
    in_db = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    received = {}

    async def fake_find_appointments(**kwargs):
        return [(APPOINTMENT_ID, "consulta", in_db)]

    async def fake_cancel_appointment(**kwargs):
        received.update(kwargs)

    monkeypatch.setattr(handlers, "find_appointments", fake_find_appointments)
    monkeypatch.setattr(handlers, "cancel_appointment", fake_cancel_appointment)

    found = call_tool("buscar_agendamentos", {"patient_phone": PHONE})
    copied = found["appointments"][0]["starts_at"]
    call_tool("cancelar", {"starts_at": copied, "patient_phone": PHONE})

    assert received["starts_at"] == in_db


def test_cancelar_com_horario_invalido_vira_erro_sem_tocar_no_banco():
    # conn=None: o parse_starts_at falha no handler, antes de chegar no use case.
    answer = call_tool("cancelar", {"starts_at": "segunda às 9h", "patient_phone": PHONE})

    assert answer["status"] == "error"
    assert answer["error_type"] == "InvalidArgument"


def test_cancelar_agendamento_que_nao_existe_vira_erro_com_dica(monkeypatch):
    async def fake_cancel_appointment(**kwargs):
        raise AppointmentNotFound("Nenhum agendamento encontrado")

    monkeypatch.setattr(handlers, "cancel_appointment", fake_cancel_appointment)

    answer = call_tool(
        "cancelar",
        {"starts_at": "2026-12-07T09:00", "patient_phone": PHONE},
    )

    # AppointmentNotFound é filho de ValueError: este teste também protege a
    # ordem dos except (não pode cair no "InvalidArgument" genérico).
    assert answer["error_type"] == "AppointmentNotFound"
    assert "buscar_agendamentos" in answer["hint"]  # a dica diz o próximo passo


# ---------------------------------------------------------------------------
# 6. remarcar
# ---------------------------------------------------------------------------

NEW_APPOINTMENT_ID = UUID("87654321-4321-8765-4321-876543218765")

# Argumentos válidos, com as chaves copiadas do schema (schemas.py), não do
# handler. Assim o teste confere o contrato que a LLM de fato enxerga: foi
# por ler "starts_at" em vez de "new_starts_at" que o handler quebrou.
REMARCAR_ARGS = {
    "starts_at": "2026-12-11T13:00",
    "patient_phone": PHONE,
    "new_starts_at": "2026-12-14T09:00",
}


def test_remarcar_entrega_dois_datetimes_e_devolve_o_horario_novo(monkeypatch):
    received = {}

    async def fake_reschedule_appointment(**kwargs):
        received.update(kwargs)  # guarda o que o handler mandou, para conferir
        return NEW_APPOINTMENT_ID  # o use case real devolve o UUID do agendamento novo

    monkeypatch.setattr(handlers, "reschedule_appointment", fake_reschedule_appointment)

    # O call_tool passa pelo run_tool inteiro, até o json.dumps do fim: um valor
    # que não vira JSON (um datetime ou um UUID cru na resposta) quebra aqui.
    answer = call_tool("remarcar", REMARCAR_ARGS)

    # O handler converteu texto -> tipos Python antes de chamar o use case.
    assert received["starts_at"] == datetime(2026, 12, 11, 13, 0, tzinfo=CLINIC_TZ)
    assert received["new_starts_at"] == datetime(2026, 12, 14, 9, 0, tzinfo=CLINIC_TZ)
    assert received["tz"] == CLINIC_TZ

    # A resposta INTEIRA com ==: pega de uma vez status errado ("canceled"),
    # o horário antigo no lugar do novo, horário fora do formato e id vazando.
    assert answer == {
        "status": "rescheduled",
        "starts_at": "2026-12-14T09:00",
    }


def test_remarcar_com_horario_invalido_vira_erro_sem_tocar_no_banco():
    # Sem monkeypatch e com conn=None: se o parse_starts_at("abc") NÃO falhasse,
    # o reschedule_appointment de verdade tentaria abrir uma transação em None e
    # o teste quebraria com AttributeError. Passar aqui prova que o erro
    # aconteceu no handler, antes de qualquer acesso ao banco.
    answer = call_tool("remarcar", {**REMARCAR_ARGS, "starts_at": "abc"})

    assert answer["status"] == "error"
    assert answer["error_type"] == "InvalidArgument"


def test_remarcar_horario_ocupado_vira_erro_com_dica(monkeypatch):
    async def fake_reschedule_appointment(**kwargs):
        # O use case real desfaz o cancelamento (rollback da transação) e deixa
        # o SlotUnavailable subir: o agendamento antigo continua marcado.
        raise SlotUnavailable("alguém pegou esse horário agora")

    monkeypatch.setattr(handlers, "reschedule_appointment", fake_reschedule_appointment)

    answer = call_tool("remarcar", REMARCAR_ARGS)

    assert answer["status"] == "error"
    assert answer["error_type"] == "SlotUnavailable"
    assert "listar_horarios" in answer["hint"]  # a dica diz o próximo passo
