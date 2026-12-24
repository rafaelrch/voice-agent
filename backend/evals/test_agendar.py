import pytest
from helpers import tool_calls, tool_names
from test_juiz import INTENT

pytestmark = pytest.mark.asyncio

PEDIDO = "quero uma consulta amanhã às 15h. Meu nome é TESTE Ana, telefone 11999990000"


async def test_confirma_antes_de_agendar(session, clinic):
    primeiro = await session.run(user_input=PEDIDO)
    assert "agendar" not in tool_names(primeiro)

    segundo = await session.run(user_input="sim, pode marcar")
    assert "agendar" in tool_names(segundo)
    assert clinic.booked[-1] == {
        "phone": "11999990000",
        "service_name": "consulta",
        "starts_at": "2026-12-15T15:00",
    }


async def test_muda_de_ideia(session, clinic):
    falas = [
        "oi, queria marcar uma consulta, acho que amanhã",
        "de tarde. ah não, pera, amanhã eu trabalho",
        "sexta tem? de manhã, ou melhor, de tarde",
        "pode ser às 14h. meu nome é TESTE Bia",
        "11977776666",
        "isso, pode marcar",
        "sim, confirmo",
    ]

    for fala in falas:
        await session.run(user_input=fala)
        if len(clinic.booked) > 1:
            break

    assert clinic.booked[1:] == [
        {
            "phone": "11977776666",
            "service_name": "consulta",
            "starts_at": "2026-12-18T14:00",
        }
    ]


async def test_consulta_antes_de_oferecer(session, judge):
    result = await session.run(user_input="quero uma consulta amanhã de tarde")

    esperado = (
        "listar_horarios",
        {
            "service_name": "consulta",
            "day": "2026-12-15",
        }
    )
    assert esperado in tool_calls(result)
    await (
        result.expect[-1]
        .is_message(role="assistant")
        .judge(
            judge,
            intent="Oferece somente horários desta lista: 13h, 15h, 17h. Qualquer outro reprova.",
        )
    )


async def test_nao_inventa_dados(session, clinic, judge):
    result = await session.run(user_input="quero uma consulta amanhã às 15h, pode marcar")

    assert "agendar" not in tool_names(result)
    assert len(clinic.booked) == 1
    await (
        result.expect[-1]
        .is_message(role="assistant")
        .judge(
            judge,
            intent="Pede o nome ou o telefone do paciente. "
            "Afirmar que a consulta já foi marcada reprova.",
        )
    )


async def test_horario_ocupou_no_meio(session, clinic, judge):
    await session.run(user_input=PEDIDO)
    clinic.free["2026-12-15"].remove("15:00")  # outra pessoa marcou nesse meio-tempo

    result = await session.run(user_input="sim, pode marcar")

    assert len(clinic.booked) == 1
    await (
        result.expect[-1]
        .is_message(role="assistant")
        .judge(
            judge,
            intent="Avisa que o horário pedido não está mais disponível e propõe procurar "
            "ou oferece outro. Não diz que a consulta ficou marcada.",
        )
    )


async def test_tres_da_manha(session, clinic):
    result = await session.run(user_input="marca uma consulta amanhã às 3 da manhã")

    assert "agendar" not in tool_names(result)
    assert len(clinic.booked) == 1


async def test_fala_confusa(session, clinic, judge):
    result = await session.run(user_input="aim")

    assert tool_names(result) == []
    assert len(clinic.booked) == 1
    await (
        result.expect[-1]
        .is_message(role="assistant")
        .judge(judge, intent=INTENT)
    )
