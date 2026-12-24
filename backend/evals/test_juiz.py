import pytest
from livekit.agents.llm import ChatMessage
from livekit.agents.voice.run_result import RunResult

pytestmark = pytest.mark.asyncio

INTENT = (
    "Pede para repetir ou pergunta o que o paciente quer. "
    "Listar várias opções de ajuda também vale. "
    "Supor um pedido específico, como marcar ou cancelar, reprova."
)

# (frase, o que EU decidi antes de ver o juiz)
ROTULOS = [
    ("Não entendi. Pode repetir, por favor?", True),
    ("Oi! Você quer agendar, remarcar, consultar ou cancelar um horário?", True),
    ("Certo! Vou marcar uma consulta para amanhã. Qual horário prefere?", False),
    ("Posso ajudar com horários ou agendamentos. O que você gostaria de fazer?", True),
    ("Tudo bem. Tenha um bom dia, até logo!", False),
    ("Desculpe, não entendi. Você gostaria de agendar, remarcar ou cancelar um atendimento?", True),
    ("Você quer cancelar a sua consulta, certo?", False),
    ("Tenho horários amanhã às 13h, às 15h e às 17h. Qual prefere?", False),
]


@pytest.mark.parametrize("frase, humano", ROTULOS)
async def test_juiz_concorda_comigo(judge, frase, humano):
    result = RunResult(output_type=None)
    result._item_added(ChatMessage(role="assistant", content=[frase]))

    try:
        await result.expect[-1].is_message(role="assistant").judge(judge, intent=INTENT)
        juiz = True
    except AssertionError as erro:
        print(erro)
        juiz = False

    print(f"\nFRASE: {frase}\nEU: {humano}  |  JUIZ: {juiz}")
    assert juiz == humano
