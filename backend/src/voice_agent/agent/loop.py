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

O registro das ferramentas (PR 4): o chamador pode entregar uma lista
`tool_log`, e o loop anota nela cada ferramenta executada (nome, argumentos e
resultado). Quem grava isso no banco, na tabela messages, é o chamador; o loop
continua sem conhecer o banco. É uma lista entregue ANTES do turno, e não um
valor de retorno, porque se a OpenAI cair no meio do turno o run_turn estoura
sem chegar ao return, e o que já foi executado (um agendar, por exemplo, que já
gravou na agenda) precisa continuar anotado para o registro contar a verdade.

LGPD: as chamadas vão com store=False, então a OpenAI não guarda as respostas.
Não faz falta: o history inteiro vai em toda chamada.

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
    tool_log: list | None = None
) -> str:
    """Um turno: recebe o history já com a fala nova do paciente e devolve a frase
    que a recepcionista vai dizer. O history sai daqui maior (pedidos e resultados
    de ferramenta, e a resposta da LLM).

    tool_log é opcional. Se vier uma lista (o chamador cria uma nova a cada
    turno), o loop acrescenta nela, no lugar, como faz com o history, um dict por
    ferramenta executada:
        {"name": "agendar",
         "arguments": '{"service_name": "consulta", ...}',  # a string que veio da OpenAI
         "output": '{"status": "booked", ...}'}              # a string que o run_tool devolveu
    Os dois valores ficam como strings, sem conversão: um argumento com JSON
    inválido é anotado do jeito que chegou, e o registro nunca quebra justamente
    na hora em que algo deu errado."""
    
    instructions = build_instructions(now=now)

    for _ in range(MAX_TOOL_ROUNDS):
        response = await client.responses.create(
            model=model,
            instructions=instructions,
            input=history,
            tools=tools,
            store=False,  # LGPD: a OpenAI não guarda esta resposta (ver o docstring do módulo)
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

                # Anota logo depois de executar, e não no fim do turno: se a volta
                # seguinte cair, o que já rodou continua na lista do chamador.
                if tool_log is not None:
                    tool_log.append(
                        {
                            "name": item.name,
                            "arguments": item.arguments,
                            "output": tool_output,
                        }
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
