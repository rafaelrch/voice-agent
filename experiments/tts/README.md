# Spike: ElevenLabs como TTS

Experimento isolado (time-boxed) para responder uma pergunta:
**a ElevenLabs começa a falar rápido o bastante, e pronuncia direito horários e telefones, para ser a "boca" da recepcionista?**

É o espelho do [spike da Deepgram](../deepgram/README.md): lá, áudio entrava e texto saía; aqui, texto entra e áudio sai.
Resultado registrado na ADR #3 do [SYSTEM_DESIGN](../../docs/SYSTEM_DESIGN.md#10-registro-de-decisões-preencha-conforme-avança).

## Por que HTTP direto, sem SDK

O script chama a API com `httpx`: um POST com a chave no cabeçalho `xi-api-key` e o texto em JSON, e a
resposta é o áudio. O SDK oficial (`elevenlabs`) está instalado no projeto, mas não é usado. No SDK,
`convert` e `stream` devolvem geradores: chamar o método não envia nada, e o pedido só sai quando o
primeiro pedaço é lido. Com HTTP direto fica claro onde o cronômetro começa e para. Na Fase 5, o plugin
do LiveKit faz essa parte.

## Como rodar

Todos os comandos rodam a partir da raiz do repositório.

```bash
uv sync --project experiments/tts
```

A chave fica em `backend/.env`, com o nome `ELEVEN_API_KEY` (não `ELEVENLABS_API_KEY`).

Latência: as duas versões, com e sem streaming, em 3 rodadas. Passe o modelo; sem argumento, o script
usa o `eleven_flash_v2_5`:

```bash
uv run --project experiments/tts --env-file backend/.env python experiments/tts/tts.py eleven_v4_turbo
```

Pronúncia: um WAV por frase. Sem argumento, usa o `eleven_v4_turbo`:

```bash
uv run --project experiments/tts --env-file backend/.env python experiments/tts/pronuncia.py
```

```bash
for f in experiments/tts/pron_*.wav; do echo $f; afplay $f; done
```

Cada execução gasta caracteres do plano: cerca de 350 o `tts.py` (aquecimento + 3 rodadas × 2 versões
× 58 caracteres) e 216 o `pronuncia.py`. Os `.wav` gerados ficam fora do git.

## Como o script funciona

1. `montar_url` monta o endereço: `/v1/text-to-speech/<voz>` (sem streaming) ou `.../stream` (com
   streaming), sempre com `?output_format=pcm_16000`. O padrão da API é MP3; com PCM cru dá para
   calcular a duração pelos bytes (`bytes / 32000`) e salvar o WAV com o módulo `wave`.
2. `montar_corpo` monta o JSON: `text`, `model_id` e `language_code="pt"` (ISO 639-1, duas letras; a
   Deepgram usa `pt-BR`). O `model_id` vai sempre: sem ele, a API usa o `eleven_multilingual_v2`, mais
   lento, e não dá erro.
3. `sintetizar` (sem streaming) faz o `post` e espera o áudio inteiro. Só existe um tempo, o total.
4. `sintetizar_streaming` abre `cliente.stream("POST", ...)` e percorre `iter_bytes()`. O `with` termina
   de abrir quando chega o status; a espera pelo áudio acontece a cada volta do `for`. O tempo do
   primeiro pedaço é o TTFB; o do último, o total.
5. `salvar_wav` faz o caminho inverso do `carregar_audio` da Deepgram: põe o cabeçalho (1 canal,
   2 bytes, 16 kHz) na frente do PCM.
6. `main` lê o modelo do `sys.argv`, faz um pedido de aquecimento ("Oi.", descartado) e roda 3 rodadas
   das duas versões na mesma conexão, com uma linha de resultado por rodada.
7. `pronuncia.py` importa essas funções do `tts.py` e gera um WAV por frase, sem medir tempo.

## Setup do teste

- Máquina: Mac com Apple Silicon. A latência medida inclui a rede até os servidores da ElevenLabs.
- Voz: "George" (`JBFqnCBsd6RMkjVDRZzb`), uma das vozes padrão. A primeira voz escolhida, da biblioteca
  da comunidade, foi recusada com `400 free_users_not_allowed`: o plano gratuito não usa essas vozes
  pela API.
- Texto: "Olá, aqui é a recepcionista da clínica. Como posso ajudar?" (58 caracteres).
- Formato: `pcm_16000` (16 kHz, mono, 16 bits).
- Modelos: `eleven_flash_v2_5` e `eleven_v4_turbo`. A documentação anuncia ~100 ms para os dois, como
  mediana do modelo, sem rede e sem a aplicação.
- Conexão: um `httpx.Client` só, aquecido com um pedido descartado antes das rodadas (ver a
  observação 1).
- Medição: `t0 = time.perf_counter()` logo antes de cada pedido. Sem streaming, até o `post` voltar com
  o áudio inteiro. Com streaming, o TTFB no primeiro pedaço do `iter_bytes()` e o total no último.
- Rodadas: 2 execuções por modelo, 3 rodadas cada (6 por modelo). Em cada rodada, a versão sem
  streaming roda primeiro.
- Não testado: texto chegando aos pedaços (o WebSocket de entrada, que é como a LLM vai mandar o texto
  na Fase 5); outras vozes; preços, porque a recepcionista só cuida da agenda.

## Resultados

### Latência

Em segundos. "Áudio" é a duração do que saiu nas duas versões (sem / com streaming).

| Modelo | Execução | Rodada | Sem stream: total | Stream: TTFB | Stream: total | Áudio |
|---|---|---|---|---|---|---|
| Flash v2.5 | A | 1 | 0,90 | 0,45 | 1,33 | 3,53 / 3,81 |
| | | 2 | 0,95 | 0,86 | 1,41 | 3,81 / 3,76 |
| | | 3 | 1,04 | 0,90 | 1,66 | 3,81 / 3,81 |
| | B | 1 | 1,24 | 0,46 | 3,49 | 3,81 / 3,81 |
| | | 2 | 8,80 | 0,47 | 1,98 | 3,85 / 3,72 |
| | | 3 | 5,17 | 2,91 | 5,87 | 3,67 / 3,72 |
| v4 Turbo | A | 1 | 2,79 | 1,01 | 1,26 | 4,08 / 4,08 |
| | | 2 | 3,07 | 0,56 | 1,64 | 3,92 / 4,24 |
| | | 3 | 2,73 | 0,37 | 1,68 | 3,92 / 4,00 |
| | B | 1 | 1,71 | 0,52 | 1,31 | 4,00 / 3,92 |
| | | 2 | 1,31 | 0,53 | 1,21 | 4,24 / 3,92 |
| | | 3 | 1,44 | 0,40 | 1,04 | 4,16 / 4,00 |

Mediana das 6 rodadas, com a faixa (menor–maior) entre parênteses:

| Modelo | Sem stream: total | Stream: TTFB | Stream: total |
|---|---|---|---|
| Flash v2.5 | 1,14 (0,90–8,80) | 0,67 (0,45–2,91) | 1,82 (1,33–5,87) |
| v4 Turbo | 2,22 (1,31–3,07) | **0,53 (0,37–1,01)** | 1,29 (1,04–1,68) |

Mediana, e não média, porque o 8,80 s puxaria a média e esconderia a rodada típica. Os piores casos
aparecem na faixa.

- Em todas as 12 rodadas, o primeiro pedaço com streaming chegou antes do áudio inteiro sem streaming.
- O v4 Turbo é o mais lento sem streaming e o mais rápido para começar com streaming.

### O áudio chega mais rápido do que é tocado

Depois do primeiro pedaço, o resto do áudio (total − TTFB) levou de 0,25 a 3,03 s para chegar, e cada
áudio dura de 3,72 a 4,24 s. Em todas as rodadas o resto chegou antes de a fala terminar. Os casos mais
apertados foram no Flash: 3,03 s para 3,81 s de áudio e 2,96 s para 3,72 s. A conta é do total: o
script não registra a hora de cada pedaço, então não prova que nenhum pedaço atrasou no meio.

### Pronúncia

Com o `eleven_v4_turbo`, avaliada de ouvido, com 1 áudio por frase.

| Arquivo | Frase | Resultado |
|---|---|---|
| `pron_hora_h` | Sua consulta ficou para segunda, dia 7, às 14h30. | igual à de `14:30` |
| `pron_hora_pontos` | Sua consulta ficou para segunda, dia 7, às 14:30. | igual à de `14h30` |
| `pron_tel_bloco` | Seu telefone é 11987654321, certo? | **a melhor das três** |
| `pron_tel_formatado` | Seu telefone é (11) 98765-4321, certo? | pior que o bloco |
| `pron_tel_digitos` | Seu telefone é 1 1, 9 8 7 6 5, 4 3 2 1, certo? | pior que o bloco |

O achado #2 da Fase 3 (na confirmação, a recepcionista escreve o telefone como um bloco de 11 dígitos)
não precisa de regra nova no prompt: o bloco é justamente o que soa melhor. A regra de horário que já
existe ("às 9h", e não "09:00") continua, porque deixa o texto natural também no chat.

**Decisão:** `eleven_v4_turbo` com streaming. Tem o melhor TTFB, na mediana e no pior caso, e a voz soou
melhor. Sem streaming ele é o mais lento, então o streaming é obrigatório.

## Observações

1. **O primeiro pedido paga a conexão.** Antes de existir o aquecimento, o primeiro pedido levou de 1,49
   a 3,10 s, e o seguinte, na mesma conexão, de 0,68 a 0,76 s. Sem aquecer, quem roda primeiro sai em
   desvantagem. Numa ligação, a conexão com a ElevenLabs precisa estar aberta antes de ser necessária.
2. **Picos.** Uma execução do Flash teve 8,80 s e 5,17 s sem streaming e um TTFB de 2,91 s; a outra,
   minutos antes, ficou em ~1 s. O v4 Turbo sem streaming foi de ~2,8 s numa execução para ~1,4 s na
   outra. Daqui não dá para saber a causa (rede ou carga no servidor). Numa ligação, o pior caso é o que
   o paciente sente.
3. **Mesmo texto, áudios diferentes.** O mesmo texto saiu com 3,53 a 3,85 s no Flash e 3,92 a 4,24 s no
   v4 Turbo. Diferente da Deepgram, em que a mesma entrada deu a mesma saída, o TTS não repete a fala
   igual.
4. **O streaming garante começar antes, não terminar antes.** Na execução A do Flash, receber aos pedaços
   terminou depois (1,33 a 1,66 s) de esperar tudo (0,90 a 1,04 s). No v4 Turbo terminou antes em todas
   as rodadas.
5. **O orçamento aperta.** O STT (~0,47 s, no spike da Deepgram) mais o primeiro pedaço do TTS (~0,53 s)
   já dão ~1 s, sem contar a LLM. Na Fase 5, a LLM e o TTS vão ter que se sobrepor: o TTS começa a falar
   com o começo da resposta, sem esperar a LLM terminar.

## O que aprendi

1. **Uma execução boa não prova nada.** O mesmo pedido, sem streaming, levou 1,49 s numa execução e
   3,10 s na seguinte. Uma execução do Flash ficou toda em ~1 s, e a próxima teve 8,80 s. Por isso
   foram 6 rodadas por modelo, comparadas pela mediana (a média seria puxada pelo pico) e com a faixa
   ao lado. A faixa importa tanto quanto a mediana: numa ligação, o paciente não sente a rodada típica,
   sente a pior.
2. **De novo, o cronômetro precisava saber o que estava medindo.** Duas armadilhas desta vez. A
   primeira: o primeiro pedido paga a abertura da conexão (de 1,49 a 3,10 s, contra 0,68 a 0,76 s com a
   conexão já aberta). Sem o pedido de aquecimento, a versão que rodasse primeiro perderia sempre, e eu
   teria concluído que o streaming era 3 vezes mais rápido por um motivo que não tem nada a ver com
   streaming. A segunda: no SDK, chamar `convert(...)` não envia nada, porque o método devolve um
   gerador, e um cronômetro marcado logo depois da chamada mediria ~0 ms. É a mesma lição do `sleep` e
   do `end` de "também" no spike da Deepgram: antes de confiar num número, saber onde o relógio começa
   e onde para.
3. **Ouvir antes de mudar o prompt.** O achado #2 da Fase 3 parecia pedir uma regra nova ("escreva o
   telefone em grupos"). Ouvindo, o bloco de 11 dígitos era justamente o que o v4 Turbo lia melhor, e
   a regra teria piorado a fala. A correção certa era não corrigir, e só o teste mostrou isso.

## Conclusão

Sim, com streaming. Com o `eleven_v4_turbo`, o primeiro pedaço de áudio chega em cerca de **0,53 s**
(mediana; de 0,37 a 1,01 s), já com a rede e com a conexão aberta, e o resto do áudio chega antes de a
fala terminar. Horários e telefones soaram bem sem mudar o prompt. Sem streaming, não: o mesmo modelo
levou ~2,2 s para entregar o áudio inteiro, e a recepcionista ficaria esse tempo em silêncio.

O Flash v2.5 teve uma mediana parecida (0,67 s), mas picos de até 2,91 s até começar a falar, e a voz
do v4 Turbo soou melhor. Com 6 rodadas, os picos do Flash podem ter sido azar naquele momento, mas
nada nos números favorece o Flash.

Ficam três ressalvas para a Fase 5. A voz final em português ainda não foi escolhida, porque o plano
gratuito não usa as vozes da biblioteca pela API. O texto foi enviado inteiro de uma vez, e na ligação
ele vai chegar aos pedaços, conforme a LLM escreve. E o orçamento ficou apertado: STT (~0,47 s) mais o
primeiro pedaço do TTS (~0,53 s) já dão ~1 s antes de a LLM pensar. A Fase 5 precisa sobrepor a LLM e o
TTS e medir a latência de ponta a ponta com as métricas do LiveKit, em vez de somar spikes.

**Decisão:** ElevenLabs `eleven_v4_turbo` com streaming, como a boca da recepcionista.
