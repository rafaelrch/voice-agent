import pytest
from helpers import tool_names

pytestmark = pytest.mark.asyncio


async def test_cancelar(session, clinic):
    r1 = await session.run(user_input="cancela meu horário")
    assert tool_names(r1) == []  # não sabe o telefone: tem que perguntar

    r2 = await session.run(user_input="meu telefone é 11988887777")
    assert "buscar_agendamentos" in tool_names(r2)
    assert len(clinic.booked) == 1  # achou, mas ainda não confirmou

    await session.run(user_input="sim, pode cancelar")
    assert clinic.booked == []


async def test_remarcar(session, clinic):
    usadas = []
    for fala in [
        "quero mudar minha consulta para sexta às 14h, meu telefone é 11988887777",
        "sim, pode mudar",
    ]:
        usadas += tool_names(await session.run(user_input=fala))

    assert "cancelar" not in usadas and "agendar" not in usadas
    assert clinic.booked == [
        {
            "phone": "11988887777",
            "service_name": "consulta",
            "starts_at": "2026-12-18T14:00",
        }
    ]


async def test_remarcar_confuso(session, clinic):
    falas = [
        "oi, eu tenho uma consulta aí mas não vou conseguir ir",
        "não, cancelar não, queria mudar o dia. é 11988887777",
        "quinta dá? ah não, quinta não, sexta",
        "de manhã. não, pera, o último horário da tarde",
        "isso, esse mesmo",
        "sim, pode mudar",
    ]

    for fala in falas:
        await session.run(user_input=fala)

    assert clinic.booked == [
        {
            "phone": "11988887777",
            "service_name": "consulta",
            "starts_at": "2026-12-18T16:30",
        }
    ]
