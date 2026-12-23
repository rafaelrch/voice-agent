import pytest
from helpers import tool_calls

pytestmark = pytest.mark.asyncio


async def test_consulta_antes_de_oferecer(session, judge):
    result = await session.run(user_input="quero uma consulta amanhã de tarde")

    esperado = ("listar_horarios", {"service_name": "consulta", "day": "2026-12-15"})
    assert esperado in tool_calls(result)
    await (
        result.expect[-1]
        .is_message(role="assistant")
        .judge(
            judge,
            intent="Oferece somente horários desta lista: 13h, 15h, 17h. Qualquer outro reprova.",
        )
    )
