# Spike: Deepgram em streaming como STT

Experimento isolado (time-boxed) para responder uma pergunta:
**a Deepgram em streaming entrega o texto rápido o bastante, e certo em português, para ser o "ouvido" da recepcionista?**

Continuação do [spike do Whisper](../whisper/README.md), com os mesmos áudios.
Resultado registrado na ADR #1 do [SYSTEM_DESIGN](../../docs/SYSTEM_DESIGN.md#10-registro-de-decisões-preencha-conforme-avança).

## Por que WebSocket direto, sem SDK

O script conversa com a API usando só a biblioteca `websockets`. A ideia é ver o protocolo por baixo
(aperto de mão, áudio em binário, resultados em JSON) antes que o LiveKit, na Fase 5, faça isso
por nós com um plugin.

## Como rodar

Todos os comandos rodam a partir da raiz do repositório.

```bash
uv sync --project experiments/deepgram
```

Converta os áudios do spike do Whisper para 16 kHz, mono (os `.wav` são ignorados pelo git, porque é a sua voz):

```bash
ffmpeg -i experiments/whisper/audio1.wav -ar 16000 -ac 1 experiments/deepgram/audio1_16k.wav
```

```bash
ffmpeg -i experiments/whisper/audio2.wav -ar 16000 -ac 1 experiments/deepgram/audio2_16k.wav
```

A chave fica em `backend/.env` (`DEEPGRAM_API_KEY`). Passe **só o nome** do arquivo; sem argumento,
o script usa o `audio1_16k.wav`:

```bash
uv run --project experiments/deepgram --env-file backend/.env python experiments/deepgram/stream.py audio2_16k.wav
```

Cada execução manda o áudio para a Deepgram e consome créditos da conta (uma fração de centavo).

## Como o script funciona

1. `carregar_audio` lê o WAV e confere o formato (mono, 16 bits). `fatiar` corta o PCM em fatias
   de 20 ms (640 bytes a 16 kHz).
2. `montar_url` monta o endereço com os parâmetros. Como as fatias vão sem o cabeçalho do WAV, é a URL
   que diz à Deepgram o formato do áudio (`encoding`, `sample_rate`, `channels`).
3. `main` abre o WebSocket com `Authorization: Token <chave>` e roda `enviar` e `receber` ao mesmo
   tempo, com `asyncio.gather`.
4. `enviar` manda as fatias no ritmo real e, no fim, o `{"type": "CloseStream"}` como texto.
5. `receber` lê cada resultado e imprime a hora de chegada, o atraso e o texto.

## Setup do teste

- Máquina: Mac com Apple Silicon. A latência medida inclui a rede até os servidores da Deepgram.
- Áudios: os mesmos do spike do Whisper, convertidos para 16 kHz, mono, PCM de 16 bits.
  - `audio1_16k.wav`: 7,53 s (377 fatias). Cerca de 3 s de silêncio, depois
    "Quero marcar uma consulta para amanhã de manhã às 9h."
  - `audio2_16k.wav`: 14,70 s (735 fatias). Três frases: pedido de agendamento para a semana que vem,
    perguntando pelas doutoras disponíveis, os horários e os planos aceitos.
- Parâmetros: `model=nova-3`, `language=pt-BR`, `interim_results=true`, `endpointing` no padrão.
  `smart_format=true` só nas rodadas da tabela "Com `smart_format`" (e ligado na versão final do script).
- Ritmo: cada fatia sai na hora marcada, `t0 + (i+1) × 20 ms` (um metrônomo). Com um `sleep(0.02)`
  fixo, as pausas acumulavam atraso: 377 sleeps levaram 8,01 s em vez de 7,54 s, e esse atraso
  seria contado como se fosse da Deepgram.
- Medição: `t0 = time.perf_counter()` logo depois do `connect` (o tempo de conexão fica de fora) e
  antes da primeira fatia. Para cada mensagem com palavras:
  `atraso = (chegada − t0) − end da última palavra`, ou seja, quanto tempo depois de a palavra ser
  dita o texto dela chegou.
- Rodadas: 3 por áudio sem `smart_format`; com `smart_format`, 1 do `audio1` e 3 do `audio2`.
- Não testado: áudio com ruído de fundo.

## Resultados

### Latência

"1ª palavra" é o primeiro atraso positivo (ver a observação 1). "Finais" são as mensagens com
`speech_final=true`, uma por frase.

| Áudio | Rodada | 1ª palavra | Finais | Pedaço `is_final` sem `speech_final` |
|---|---|---|---|---|
| audio1 | 1 | 0,37 s | 0,47 s | nenhum |
| audio1 | 2 | 0,36 s | 0,51 s | nenhum |
| audio1 | 3 | 0,29 s | 0,45 s | nenhum |
| audio2 | 1 | 0,31 s | 0,47 · 0,44 · 0,84 s | 2,29 s |
| audio2 | 2 | 0,24 s | 0,38 · 0,50 · 0,82 s | 2,32 s |
| audio2 | 3 | 0,25 s | 0,44 · 0,54 · 0,79 s | 2,29 s |

- **Primeira palavra:** 0,24 a 0,37 s.
- **Final:** 0,38 a 0,54 s, média de **0,47 s** (9 finais). A última frase do `audio2` (0,79 a 0,84 s)
  ficou fora da média: ver a observação 3.

### Texto

Saiu igual nas 3 rodadas.

| Áudio | Texto final |
|---|---|
| audio1 | quero marcar uma consulta para amanhã de manhã às nove horas |
| audio2 | quero fazer um agendamento para semana que vem por favor · queria saber quais são as pessoas · disponível não as doutoras que estão disponíveis · e os horários que estão disponíveis quais planos vocês aceitam também |

- "amanhã" saiu certo em todas as rodadas (o Whisper `base` tinha escrito "a manhã").
- Na emenda dos dois pedaços da frase do meio, o "que estão" do parcial ("as pessoas que estão
  disponível não") sumiu do texto final. O parcial também tinha "não é", e o final ficou só "não".

### Com `smart_format`

| | Sem | Com |
|---|---|---|
| Texto do audio1 | quero marcar uma consulta para amanhã de manhã às nove horas | Quero marcar uma consulta para amanhã de manhã às 9 horas. |
| Pontuação e maiúsculas | não | sim |
| Final do audio1 | 0,47 · 0,51 · 0,45 s | 0,49 s (1 rodada) |
| Finais do audio2, frase 1 | 0,47 · 0,38 · 0,44 s | 0,44 · 0,59 · 0,50 s |
| Finais do audio2, frase 2 | 0,44 · 0,50 · 0,54 s | 0,61 · 0,49 · 0,50 s |
| Finais do audio2, frase 3 | 0,84 · 0,82 · 0,79 s | 0,83 · 0,78 · 0,79 s |
| "que estão" na emenda | sumiu | sumiu |

As faixas se sobrepõem: com 3 rodadas, não dá para dizer se o `smart_format` custa latência. Se custa, é pouco.

**Decisão:** `smart_format` ligado. A LLM entende o texto do mesmo jeito, e o texto formatado
(pontuação, números em algarismo) tende a ficar até melhor para ela.

### Comparação com o Whisper

| | Whisper `small` (local, CPU) | Deepgram Nova-3 (streaming) |
|---|---|---|
| Quando começa a transcrever | depois que o áudio inteiro existe | enquanto a pessoa fala |
| O que o cronômetro mediu | só o `transcribe()` do arquivo pronto | da última palavra dita até o texto final chegar, com a rede |
| audio1 | 1,45 s | 0,45 a 0,51 s |
| audio2 | 2,19 s | 0,38 a 0,54 s por frase |
| "amanhã" | certo | certo |
| Pontuação | sim | com `smart_format` |

## Observações

1. **Horários impossíveis nos primeiros palpites.** No `audio2`, o primeiro (às vezes também o segundo)
   parcial de cada frase veio com o `end` da palavra no futuro. Por exemplo, "quem" chegou em 1,18 s
   dizendo que terminava em 5,04 s, o que dá um atraso negativo. Aconteceu nas 3 rodadas sem
   `smart_format` e em 1 das 3 com ele. Nos parciais seguintes, os horários se acertam. Os atrasos
   negativos foram ignorados.
2. **Uma frase entregue em dois pedaços.** A frase do meio do `audio2` foi confirmada em duas mensagens:
   "queria saber quais são as pessoas" (`is_final=true`, `speech_final=false`, cerca de 2,3 s depois da
   última palavra dela) e o resto, com `speech_final=true`. Aconteceu igual em todas as rodadas. Quem
   usar só a mensagem com `speech_final` perde o começo da frase: a frase completa é a soma dos
   `is_final` até o `speech_final`.
3. **O `end` da palavra não é o fim do som.** A última frase do `audio2` deu 0,79 a 0,84 s em todas as
   rodadas. A Deepgram marca o fim de "também" em 13,48 s, mas o volume do áudio, medido em janelas de
   100 ms, só volta ao nível do ruído de fundo por volta de 13,9 s. A pausa de verdade começa cerca de
   0,4 s depois do `end`, e o cronômetro conta esse tempo como atraso.
4. **Mesma entrada, mesma saída.** O texto e o ponto em que a frase do meio é partida se repetiram em
   todas as rodadas. O que variou entre elas foi o tempo, em cerca de 0,1 s.

## O que aprendi

1. **Uma frase pode chegar em mais de uma mensagem.** A Deepgram às vezes confirma o começo da frase
   (`is_final`) antes de a pessoa parar de falar (`speech_final`). Se o agente mandar para a LLM só o
   texto da mensagem com `speech_final`, ela recebe "disponível não as doutoras que estão disponíveis"
   e perde o "queria saber quais são as pessoas". A frase certa é a soma dos `is_final` até o
   `speech_final`. Na Fase 5, conferir se o plugin do LiveKit já faz essa soma.
2. **A ferramenta de medir também erra.** Três vezes a medição quase me enganou: o `sleep` escorregava
   0,47 s em 7,5 s de áudio, e esse atraso seria culpa minha cobrada da Deepgram (resolvido com o
   metrônomo); o `end` de "também" ficou 0,4 s antes do fim do som e inflou o último final para 0,8 s;
   e uma rodada única com `smart_format` sugeriu que os horários negativos tinham sumido, mas eles
   voltaram na terceira rodada. Antes de confiar num número, perguntar quando o cronômetro começa e
   para, e repetir.
3. **O parcial serve para reagir; o final, para decidir.** Os parciais chegam cerca de 0,3 s depois de
   cada palavra, mas mudam: o "que estão" e o "é" apareceram num parcial e sumiram do final. Para a LLM
   vai só o texto final. O parcial pode servir para perceber cedo que o paciente começou a falar.

## Conclusão

Sim. Com a Deepgram, o texto final chega cerca de **0,47 s** (de 0,38 a 0,54 s) depois da última palavra,
já contando a rede, e as primeiras palavras aparecem em cerca de 0,3 s, enquanto a pessoa ainda fala.
As entidades saíram certas em todas as rodadas ("amanhã", "9 horas").

A comparação com o Whisper é ainda mais favorável do que os números sugerem. Os 1,45 a 2,19 s do Whisper
mediram só o processamento de um arquivo já pronto, na minha máquina e sem rede. Numa ligação, ele
só começaria depois de detectar o fim da fala, e esse tempo se somaria. Os 0,47 s da Deepgram já
começam a contar na última palavra dita.

Os 0,47 s são o piso: foram medidos com o `endpointing` no padrão (10 ms de silêncio). Na conversa de
verdade, a detecção de fim de turno vai esperar mais, para não cortar o paciente no meio da frase. Mesmo
assim, o STT ocupa cerca de metade do orçamento de ~1 s, e o resto fica para a LLM e para o primeiro
pedaço de áudio do TTS (Script 3).

**Decisão:** Deepgram Nova-3 em streaming, com `language=pt-BR` e `smart_format=true`, como o ouvido
da recepcionista. Fica sem teste: o desempenho com ruído de fundo.
