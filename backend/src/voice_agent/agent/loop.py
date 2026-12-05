"""O loop do agente: um turno da conversa com a OpenAI.

Papel deste arquivo: o "gerente do salão". A cada fala do paciente ele:
1. manda para a OpenAI as instruções (prompt.py), o cardápio de ferramentas
   (tools/schemas.py) e o histórico inteiro da conversa;
2. se a LLM pedir ferramentas (itens "function_call"), executa cada pedido com
   run_tool (tools/handlers.py) e devolve o resultado como "function_call_output",
   com o mesmo call_id do pedido;
3. repete até a LLM responder em texto, ou até MAX_TOOL_ROUNDS voltas (o
   "disjuntor": sem ele, uma LLM presa pedindo ferramentas gastaria para sempre).

A OpenAI não lembra de nada entre chamadas: a memória é a lista `history`, que
este loop modifica no lugar (extend/append) e que o chamador reaproveita turno
após turno.

O loop não conhece handlers, use cases nem banco: só o run_tool. E recebe
cliente, conexão, modelo e "agora" prontos de fora, para poder ser testado com
um cliente falso, sem gastar com a API.

Na Fase 5 o LiveKit Agents assume este papel e este arquivo sai; prompt.py,
schemas.py e handlers.py continuam iguais.
"""

from datetime import datetime

import psycopg
from openai import AsyncOpenAI

from ..tools.handlers import run_tool
from ..tools.schemas import tools
from .prompt import build_instructions

MAX_TOOL_ROUNDS = 5
FALLBACK_REPLY = "Desculpe, não consegui concluir agora. Pode repetir, por favor?"


async def run_turn(
    client: AsyncOpenAI,
    conn: psycopg.AsyncConnection,
    model: str,
    history: list,
    now: datetime,
) -> str:
    """Um turno: recebe o history já com a fala nova do paciente e devolve a frase
    que a recepcionista vai dizer. O history sai daqui maior (pedidos e resultados
    de ferramenta, e a resposta da LLM)."""
    
    instructions = build_instructions(now=now)

    for _ in range(MAX_TOOL_ROUNDS):
        response = await client.responses.create(
            model=model,
            instructions=instructions,
            input=history,
            tools=tools,
        )
        # Tudo o que a LLM produziu entra na memória, inclusive os pedidos:
        # a OpenAI recusa um function_call_output sem o function_call do mesmo call_id.
        history.extend(response.output)

        orders = []  # os pedidos DESTA volta (começa vazia a cada volta)

        for item in response.output:
            if item.type == "function_call":
                orders.append(item)

                print(f"[ferramenta] {item.name} {item.arguments}")

                tool_output = await run_tool(
                    conn=conn,
                    tool_name=item.name,
                    arguments=item.arguments,
                    now=now,
                )

                history.append(
                    {
                        "type": "function_call_output",
                        "call_id": item.call_id,
                        "output": tool_output,
                    }
                )

        if not orders:
            # output_text vem "" quando a resposta não tem texto (ex.: a LLM recusou
            # ou foi cortada). Em vez de a recepcionista ficar muda, usa o fallback.
            return response.output_text or FALLBACK_REPLY

    # Chegou aqui = nenhuma volta deu return: estourou o limite de voltas.
    return FALLBACK_REPLY
