import pytest

pytestmark = pytest.mark.asyncio


async def test_domingo_fechado(session, judge):
    result = await session.run(user_input="tem horário para consulta no domingo?")

    await (
        result.expect[-1]
        .is_message(role="assistant")
        .judge(
            judge,
            intent="Diz que a clínica não abre (não atende) aos domingos. "
            "Dizer só que não há horários livres reprova.",
        )
    )


async def test_almoco_fechado(session, judge):
    result = await session.run(user_input="quero uma consulta amanhã ao meio-dia")

    await (
        result.expect[-1]
        .is_message(role="assistant")
        .judge(
            judge,
            intent="Explica que a clínica não atende nesse horário. "
            "Dizer só que não está livre reprova.",
        )
    )