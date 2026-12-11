import asyncio
import os
import statistics
import time
from datetime import datetime

from livekit.agents.llm import ChatContext
from livekit.agents.utils import http_context
from livekit.plugins import openai

from voice_agent.agent.prompt import build_instructions
from voice_agent.domain.business_hours import CLINIC_TZ
from voice_agent.voice.tools import build_tools

MODEL = os.environ["OPENAI_MODEL"]
ROUNDS = 5
HISTORY = [
    ("assistant", "Olá, você ligou para a clínica. Esta conversa é registrada para o seu atendimento. Como posso ajudar?"),
    ("user", "Quais horários vocês têm livres na segunda-feira, dia 14, de manhã?"),
    ("assistant", "Para qual serviço: consulta, retorno ou avaliação?"),
    ("user", "Consulta."),
    ("assistant", "Na segunda, dia 14, tenho às 8h, 8h30, 9h e 10h. Algum desses serve?"),
]
QUESTION = "Quanto tempo dura uma consulta?"
CONFIGS = {
    "websocket, effort padrão": {},
    "websocket, effort low": {"reasoning": {"effort": "low"}},
    "websocket, effort none": {"reasoning": {"effort": "none"}},
    "http, effort padrão": {"use_websocket": False},
    "http, effort none": {"use_websocket": False, "reasoning": {"effort": "none"}},
}


def montar_contexto() -> ChatContext:
    ctx = ChatContext.empty()
    ctx.add_message(role="system", content=build_instructions(datetime.now(CLINIC_TZ)))
    for role, text in HISTORY:
        ctx.add_message(role=role, content=text)
    ctx.add_message(role="user", content=QUESTION)
    return ctx


async def uma_chamada(llm, tools) -> tuple[float, int | None]:
    inicio = time.perf_counter()
    primeiro = None
    raciocinio = None
    async with llm.chat(chat_ctx=montar_contexto(), tools=tools) as stream:
        async for chunk in stream:
            if primeiro is None and chunk.delta and (chunk.delta.content or chunk.delta.tool_calls):
                primeiro = time.perf_counter() - inicio
            if chunk.usage:
                raciocinio = chunk.usage.reasoning_tokens
    return primeiro, raciocinio


async def medir() -> None:
    tools = build_tools(None)
    for nome, kwargs in CONFIGS.items():
        llm = openai.responses.LLM(model=MODEL, store=False, **kwargs)
        try:
            aquecimento, _ = await uma_chamada(llm, tools)
            rodadas = [await uma_chamada(llm, tools) for _ in range(ROUNDS)]
        except Exception as erro:
            print(f"{nome:26} -> erro {type(erro).__name__}")
            continue
        finally:
            await llm.aclose()
        tempos = [r[0] for r in rodadas]
        print(
            f"{nome:26} -> 1ª chamada {aquecimento:.2f} s | depois: mediana "
            f"{statistics.median(tempos):.2f} s (min {min(tempos):.2f}, max {max(tempos):.2f}) "
            f"| raciocínio: {[r[1] for r in rodadas]}"
        )


async def main() -> None:
    async with http_context._new_session_ctx()():
        await medir()


if __name__ == "__main__":
    asyncio.run(main())
