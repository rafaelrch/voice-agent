"""Testes do loop do agente (agent/loop.py): um turno da conversa.

Nenhum teste aqui usa a OpenAI de verdade nem o banco:
- No lugar do cliente da OpenAI entra um cliente FALSO (FakeOpenAI), com as
  respostas já escritas pelo teste, na ordem. Ele também anota o que recebeu em
  cada chamada, para o teste conferir o que o loop mandou.
- No lugar do run_tool entra uma função falsa (monkeypatch), que anota cada
  pedido e devolve um JSON pronto. O run_tool de verdade já tem os testes dele
  em test_tools.py; aqui o assunto é só o loop.

As respostas falsas imitam o formato da Responses API só no que o loop usa:
response.output (lista de itens com .type) e response.output_text.
"""

import asyncio
import json
from datetime import datetime
from types import SimpleNamespace

import pytest

from voice_agent.agent import loop
from voice_agent.agent.loop import FALLBACK_REPLY, MAX_TOOL_ROUNDS, run_turn
from voice_agent.agent.prompt import build_instructions
from voice_agent.domain.business_hours import CLINIC_TZ
from voice_agent.tools.schemas import tools

# "Agora" fixo: o prompt (que tem a data) sai igual em toda execução.
NOW = datetime(2026, 12, 4, 10, 0, tzinfo=CLINIC_TZ)
MODEL = "modelo-de-teste"
# Uma conexão falsa: o loop não usa a conexão, só repassa para o run_tool.
# Com um objeto qualquer, dá para conferir que chegou o MESMO objeto lá.
CONN = object()


# ---------------------------------------------------------------------------
# Peças falsas
# ---------------------------------------------------------------------------

def message(text: str) -> SimpleNamespace:
    """Uma resposta da OpenAI só com texto (um item "message")."""
    return SimpleNamespace(output=[SimpleNamespace(type="message")], output_text=text)


def function_call(name: str, args: dict, call_id: str) -> SimpleNamespace:
    """Um item de pedido de ferramenta, como vem em response.output."""
    return SimpleNamespace(
        type="function_call",
        name=name,
        arguments=json.dumps(args),  # na API real os argumentos vêm como string JSON
        call_id=call_id,
    )


def calls(*items: SimpleNamespace) -> SimpleNamespace:
    """Uma resposta da OpenAI só com pedidos (um ou mais), sem texto."""
    return SimpleNamespace(output=list(items), output_text="")


class FakeOpenAI:
    """Finge ser o AsyncOpenAI.

    O loop chama client.responses.create(...), então este objeto tem um
    atributo .responses com um create dentro. Cada chamada devolve a próxima
    resposta da fila e anota o que recebeu em .received.

    Se o loop chamar mais vezes do que o teste preparou, o teste quebra: é assim
    que pegamos um loop que não para quando deveria.

    Um item da fila pode ser uma exceção em vez de uma resposta: aí esta chamada
    "cai", como a OpenAI caindo no meio de um turno.
    """

    def __init__(self, *answers: SimpleNamespace | Exception):
        self.queue = list(answers)
        self.received = []  # um dict por chamada, com os argumentos recebidos
        self.responses = SimpleNamespace(create=self._create)

    async def _create(self, **kwargs):
        # O loop modifica o history depois desta chamada (extend/append).
        # Guardamos uma CÓPIA de como ele estava neste momento, senão o teste
        # veria a lista já modificada. E guardamos também o objeto original,
        # para conferir que o loop mandou a mesma lista do chamador.
        self.received.append(
            {**kwargs, "input_snapshot": list(kwargs["input"]), "input_obj": kwargs["input"]}
        )
        if not self.queue:
            raise AssertionError("o loop chamou a OpenAI mais vezes do que o teste preparou")
        answer = self.queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def tool_calls(monkeypatch):
    """Troca o run_tool do loop por um falso e devolve a lista dos pedidos feitos.

    O loop fez "from ..tools.handlers import run_tool", então o nome run_tool
    que ele usa mora no módulo loop: é lá que trocamos.
    """
    made = []

    async def fake_run_tool(conn, tool_name, arguments, now):
        made.append({"conn": conn, "tool_name": tool_name, "arguments": arguments, "now": now})
        return json.dumps({"tool": tool_name, "ok": True})

    monkeypatch.setattr(loop, "run_tool", fake_run_tool)
    return made


def turn(client, history: list, tool_log: list | None = None) -> str:
    """Atalho: roda um turno com os valores fixos dos testes.

    tool_log é opcional, como no run_turn: os testes que não ligam para o
    registro das ferramentas continuam chamando turn(client, history).
    """
    return asyncio.run(run_turn(client, CONN, MODEL, history, NOW, tool_log=tool_log))


# ---------------------------------------------------------------------------
# 1. Resposta direta em texto
# ---------------------------------------------------------------------------

def test_resposta_em_texto_encerra_o_turno_em_uma_volta(tool_calls):
    client = FakeOpenAI(message("Olá! Como posso ajudar?"))
    history = [{"role": "user", "content": "oi"}]

    reply = turn(client, history)

    assert reply == "Olá! Como posso ajudar?"
    assert len(client.received) == 1          # uma volta só
    assert tool_calls == []                 # nenhuma ferramenta executada
    # A resposta da OpenAI também entra na memória.
    assert len(history) == 2
    assert history[1].type == "message"


def test_manda_instructions_history_e_tools_para_a_openai(tool_calls):
    client = FakeOpenAI(message("Olá!"))
    history = [{"role": "user", "content": "oi"}]

    turn(client, history)

    sent = client.received[0]
    assert sent["model"] == MODEL
    assert sent["instructions"] == build_instructions(NOW)
    assert sent["tools"] is tools           # o cardápio do schemas.py, inteiro
    # A MESMA lista do chamador (não uma cópia): é ela que guarda a memória.
    assert sent["input_obj"] is history


# ---------------------------------------------------------------------------
# 2. Pedido de ferramenta, depois texto
# ---------------------------------------------------------------------------

def test_executa_o_pedido_e_devolve_o_resultado_com_o_mesmo_call_id(tool_calls):
    args = {"service_name": "consulta", "day": "2026-12-07"}
    request = function_call("listar_horarios", args, "call_A1")
    client = FakeOpenAI(calls(request), message("Na segunda tenho às 9h."))
    history = [{"role": "user", "content": "Tem consulta na segunda?"}]

    reply = turn(client, history)

    assert reply == "Na segunda tenho às 9h."
    assert len(client.received) == 2          # volta 1: pedido; volta 2: texto

    # O run_tool recebeu o pedido como veio, e a conexão e o agora do chamador.
    assert tool_calls == [
        {"conn": CONN, "tool_name": "listar_horarios", "arguments": json.dumps(args), "now": NOW}
    ]

    # Ordem no history: fala, pedido, resultado (mesmo call_id), resposta.
    assert len(history) == 4
    assert history[1] is request
    assert history[2] == {
        "type": "function_call_output",
        "call_id": "call_A1",
        "output": json.dumps({"tool": "listar_horarios", "ok": True}),
    }
    assert history[3].type == "message"


def test_a_volta_2_ja_enxerga_o_pedido_e_o_resultado(tool_calls):
    request = function_call("listar_horarios", {"service_name": "consulta", "day": "2026-12-07"}, "call_A1")
    client = FakeOpenAI(calls(request), message("Na segunda tenho às 9h."))
    history = [{"role": "user", "content": "Tem consulta na segunda?"}]

    turn(client, history)

    first, second = client.received
    assert len(first["input_snapshot"]) == 1     # só a fala
    assert len(second["input_snapshot"]) == 3    # fala, pedido, resultado
    # O pedido vem ANTES do resultado: a API recusa um resultado sem o pedido.
    assert second["input_snapshot"][1] is request
    assert second["input_snapshot"][2]["call_id"] == "call_A1"
    # As instruções são montadas uma vez por turno: iguais nas duas voltas.
    assert first["instructions"] == second["instructions"]


def test_dois_pedidos_na_mesma_volta_geram_dois_resultados(tool_calls):
    monday = function_call("listar_horarios", {"service_name": "consulta", "day": "2026-12-07"}, "call_seg")
    friday = function_call("listar_horarios", {"service_name": "consulta", "day": "2026-12-11"}, "call_sex")
    client = FakeOpenAI(calls(monday, friday), message("Tenho na segunda e na sexta."))
    history = [{"role": "user", "content": "Tem consulta na segunda ou na sexta?"}]

    turn(client, history)

    assert len(tool_calls) == 2
    assert len(client.received) == 2          # os dois pedidos foram na MESMA volta
    # Cada resultado leva a ficha do seu pedido.
    outputs = [item for item in history if isinstance(item, dict) and item.get("type") == "function_call_output"]
    assert [o["call_id"] for o in outputs] == ["call_seg", "call_sex"]


# ---------------------------------------------------------------------------
# 3. Saídas de emergência
# ---------------------------------------------------------------------------

def test_llm_presa_pedindo_ferramenta_para_no_limite_e_devolve_o_fallback(tool_calls):
    # Uma resposta com pedido para CADA volta permitida. Se o loop tentasse uma
    # volta a mais, o FakeOpenAI quebraria o teste.
    stuck = [
        calls(function_call("listar_horarios", {"service_name": "consulta", "day": "2026-12-07"}, f"call_{n}"))
        for n in range(MAX_TOOL_ROUNDS)
    ]
    client = FakeOpenAI(*stuck)
    history = [{"role": "user", "content": "Tem consulta na segunda?"}]

    reply = turn(client, history)

    assert reply == FALLBACK_REPLY
    assert len(client.received) == MAX_TOOL_ROUNDS
    assert len(tool_calls) == MAX_TOOL_ROUNDS


def test_resposta_sem_texto_devolve_o_fallback(tool_calls):
    # Sem pedido e sem texto: a LLM recusou ou a resposta foi cortada.
    client = FakeOpenAI(message(""))

    reply = turn(client, [{"role": "user", "content": "oi"}])

    assert reply == FALLBACK_REPLY          # nunca uma recepcionista muda


# ---------------------------------------------------------------------------
# 4. Memória entre turnos
# ---------------------------------------------------------------------------

def test_o_segundo_turno_manda_a_conversa_do_primeiro(tool_calls):
    client = FakeOpenAI(message("Olá! Como posso ajudar?"), message("Claro, para qual dia?"))
    history = []

    # Turno 1 (o chat.py acrescenta a fala antes de chamar o run_turn).
    history.append({"role": "user", "content": "oi"})
    turn(client, history)
    # Turno 2, com a MESMA lista.
    history.append({"role": "user", "content": "Quero marcar uma consulta."})
    turn(client, history)

    second_turn_input = client.received[1]["input_snapshot"]
    # fala 1, resposta 1, fala 2: a OpenAI "lembra" porque recebe tudo de novo.
    assert len(second_turn_input) == 3
    assert second_turn_input[0]["content"] == "oi"
    assert second_turn_input[1].type == "message"
    assert second_turn_input[2]["content"] == "Quero marcar uma consulta."


# ---------------------------------------------------------------------------
# 5. O tool_log: o registro das ferramentas para o banco (PR 4)
# ---------------------------------------------------------------------------
# O chat entrega uma lista vazia a cada turno; o loop anota nela cada ferramenta
# executada, e o chat grava depois na tabela messages. O loop continua sem
# conhecer o banco: ele só escreve numa lista que recebeu.

# O que o run_tool falso da fixture tool_calls devolve para cada ferramenta.
def fake_output(tool_name: str) -> str:
    return json.dumps({"tool": tool_name, "ok": True})


def test_tool_log_anota_nome_argumentos_e_resultado(tool_calls):
    args = {
        "service_name": "consulta",
        "starts_at": "2026-12-10T13:00",
        "patient_name": "TESTE Ana",
        "patient_phone": "11999990000",
    }
    client = FakeOpenAI(calls(function_call("agendar", args, "call_1")), message("Pronto, marcado."))
    tool_log = []

    turn(client, [{"role": "user", "content": "sim, pode marcar"}], tool_log)

    # == na lista inteira: pega uma entrada a menos (a lista não foi preenchida),
    # uma a mais, ou uma chave com o valor errado.
    assert tool_log == [
        {
            "name": "agendar",
            "arguments": json.dumps(args),  # a STRING, como veio da OpenAI
            "output": fake_output("agendar"),  # o que o run_tool devolveu
        }
    ]


def test_tool_log_e_a_mesma_lista_do_chamador(tool_calls):
    # O chat lê a lista DELE depois do turno. Se o loop trocasse o nome por
    # outro objeto (tool_log = ...), o chat continuaria com a lista vazia.
    client = FakeOpenAI(calls(function_call("listar_horarios", {"day": "2026-12-07"}, "call_1")), message("Tenho às 9h."))
    tool_log = []
    original = tool_log

    turn(client, [{"role": "user", "content": "Tem horário na segunda?"}], tool_log)

    assert tool_log is original
    assert len(original) == 1


def test_tool_log_dois_pedidos_na_mesma_volta_na_ordem(tool_calls):
    monday = function_call("listar_horarios", {"day": "2026-12-07"}, "call_seg")
    friday = function_call("listar_horarios", {"day": "2026-12-11"}, "call_sex")
    client = FakeOpenAI(calls(monday, friday), message("Tenho na segunda e na sexta."))
    tool_log = []

    turn(client, [{"role": "user", "content": "Segunda ou sexta?"}], tool_log)

    assert [entry["arguments"] for entry in tool_log] == [monday.arguments, friday.arguments]


def test_tool_log_guarda_argumento_quebrado_como_veio(tool_calls):
    # A LLM pode mandar um JSON inválido (o run_tool responde InvalidArgument).
    # O loop não tenta converter: anota a string do jeito que chegou, então o
    # registro nunca quebra justamente na hora em que algo deu errado.
    broken = SimpleNamespace(type="function_call", name="agendar", arguments="{isso não é json", call_id="call_1")
    client = FakeOpenAI(calls(broken), message("Pode repetir o horário?"))
    tool_log = []

    turn(client, [{"role": "user", "content": "marca às 9"}], tool_log)

    assert tool_log[0]["arguments"] == "{isso não é json"


def test_tool_log_no_limite_de_voltas_anota_todas(tool_calls):
    stuck = [
        calls(function_call("listar_horarios", {"day": "2026-12-07"}, f"call_{n}"))
        for n in range(MAX_TOOL_ROUNDS)
    ]
    client = FakeOpenAI(*stuck)
    tool_log = []

    reply = turn(client, [{"role": "user", "content": "Tem consulta na segunda?"}], tool_log)

    # O turno termina no fallback, mas tudo o que rodou foi anotado.
    assert reply == FALLBACK_REPLY
    assert len(tool_log) == MAX_TOOL_ROUNDS


def test_tool_log_sobrevive_a_um_erro_no_meio_do_turno(tool_calls):
    # O motivo de o tool_log ser uma lista entregue ANTES, e não um return:
    # volta 1 executa o agendar (no banco de verdade, o agendamento já estaria
    # gravado); volta 2 a OpenAI cai. O run_turn estoura e nunca chega ao
    # return, mas a lista do chamador já tem a ferramenta, e o chat consegue
    # gravar no registro o que de fato aconteceu.
    args = {"service_name": "consulta", "starts_at": "2026-12-10T13:00"}
    client = FakeOpenAI(calls(function_call("agendar", args, "call_1")), RuntimeError("a OpenAI caiu"))
    tool_log = []

    with pytest.raises(RuntimeError):
        turn(client, [{"role": "user", "content": "sim, pode marcar"}], tool_log)

    assert tool_log == [{"name": "agendar", "arguments": json.dumps(args), "output": fake_output("agendar")}]


def test_loop_pede_para_a_openai_nao_guardar_a_resposta(tool_calls):
    # LGPD (decisão 5): o histórico vai inteiro a cada chamada, então a OpenAI
    # não precisa guardar nada. store=False em TODA chamada, não só na primeira.
    client = FakeOpenAI(calls(function_call("listar_horarios", {"day": "2026-12-07"}, "call_1")), message("Tenho às 9h."))

    turn(client, [{"role": "user", "content": "Tem horário na segunda?"}])

    assert [call["store"] for call in client.received] == [False, False]
