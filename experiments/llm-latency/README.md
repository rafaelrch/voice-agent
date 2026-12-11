# Spike: tempo até o primeiro token da LLM

Experimento isolado (time-boxed) para responder uma pergunta:
**por que a LLM demorou de 1,0 a 2,7 s até o primeiro token na ligação do passo 7 da Fase 5, e quanto o
esforço de raciocínio (`reasoning.effort`) e o transporte (websocket ou HTTP) mudam isso?**

Resultado registrado nas ADRs #17 e #18 do [SYSTEM_DESIGN](../../docs/SYSTEM_DESIGN.md#10-registro-de-decisões-preencha-conforme-avança).

## O que o script mede

Ele chama a LLM **pelo mesmo plugin do worker** (`openai.responses.LLM`, com `store=False`), com o
prompt real (`build_instructions`), as ferramentas reais (`build_tools`) e um histórico de 5 falas.
A pergunta final é "Quanto tempo dura uma consulta?", que foi a resposta mais lenta da ligação, sem
ferramenta. Nenhuma ferramenta é executada: o script só mede quando chega o primeiro pedaço da resposta,
seja texto ou chamada de ferramenta.

Para cada configuração, faz uma chamada de aquecimento, medida à parte porque ela abre a conexão, e
depois 5 rodadas. Também anota os tokens de raciocínio de cada rodada.

Fica de fora tudo que só existe na voz: STT, detector de fim de turno, TTS e o resto da `AgentSession`.
Por isso, a diferença entre este número e o `llm_node_ttft` da ligação é o que o pipeline de voz soma.

## Como rodar

A partir da raiz do repositório. O script usa o ambiente do `backend/`, porque importa o prompt e as
ferramentas:

```bash
uv run --project backend --env-file backend/.env python experiments/llm-latency/latencia_llm.py
```

São 30 chamadas ao `OPENAI_MODEL`, com cerca de 2 mil tokens de entrada cada, quase todos lidos do
cache: menos de um centavo de dólar por execução.

## Resultados (10/12/2026, `gpt-6-luna`)

| Configuração | 1ª chamada | Mediana das 5 | Pior | Tokens de raciocínio |
|---|---|---|---|---|
| websocket, effort padrão (o worker até o passo 7) | 1,48 s | 0,72 s | 0,78 s | 42 a 61 |
| websocket, `low` | 1,21 s | 0,42 s | 0,52 s | 0 |
| websocket, `none` | 1,03 s | 0,37 s | 0,41 s | 0 |
| http, effort padrão | 1,70 s | 0,81 s | 2,22 s | 48 a 265 |
| http, `none` | 0,53 s | 0,47 s | 0,74 s | 0 |

O que os números dizem:

- **O raciocínio custa uns 0,3 s na mediana e causa os picos.** A rodada com 265 tokens de raciocínio
  levou 2,22 s. Com `low` ou `none`, essas perguntas simples saíram sem raciocínio.
- **`low` e `none` ficaram quase iguais aqui.** A diferença é que o `low` ainda pode raciocinar numa
  pergunta difícil, e o `none` nunca raciocina.
- **O `gpt-6-luna` recusa `effort="minimal"`** (HTTP 400, `unsupported_value`). Visto numa primeira
  versão do spike, chamando a API direto.
- **A primeira chamada é mais lenta**, porque abre a conexão: de 1,0 a 1,7 s. Numa rodada anterior, a
  primeira chamada pelo websocket levou 7,7 s. Na ligação, a primeira resposta teve `llm_node_ttft` de
  1,68 s, o que combina com esse custo de abrir a conexão.
- **Fora da voz, a LLM responde em ~0,4 a 0,7 s.** Na ligação com o effort padrão, as respostas seguintes
  levaram de 0,9 a 2,7 s, porque numa conversa real ela raciocinou mais que aqui (512 tokens de
  raciocínio na ligação). Com `low`, a ligação de medida teve 0,41 s de mediana e 33 tokens de
  raciocínio no total (ADR #18).
