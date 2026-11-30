# Spike: Whisper local como STT

Experimento isolado (time-boxed) para responder uma pergunta:
**o Whisper rodando local serve como o "ouvido" da recepcionista numa conversa em tempo real?**

Baseado no Passo 01 do guia (vídeo "OpenAI Whisper Demo").
Resultado registrado na ADR #1 do [SYSTEM_DESIGN](../../docs/SYSTEM_DESIGN.md#10-registro-de-decisões-preencha-conforme-avança).

## Por que um projeto separado

O `openai-whisper` puxa o PyTorch (centenas de MB). Com um `pyproject.toml` próprio, essa
dependência fica só aqui e não infla o backend nem a imagem Docker de produção.

## Como rodar

```bash
uv sync
```

Grave dois áudios curtos (os `.wav` são ignorados pelo git, porque é a sua voz):

```bash
ffmpeg -f avfoundation -i ":0" -t 8 audio1.wav
```

```bash
ffmpeg -f avfoundation -i ":0" -t 15 audio2.wav
```

Abra o `spike.ipynb` no VS Code com o kernel do `.venv` desta pasta.

## Setup do teste

- Máquina: Mac com Apple Silicon, só CPU (`fp16=False`).
- `audio1.wav`: 7,5 s. Frase: "Quero marcar uma consulta para amanhã de manhã às 9h."
- `audio2.wav`: 14,7 s. Pedido de agendamento para a semana que vem, perguntando
  pelas doutoras disponíveis, os horários e os planos aceitos.
- Medido só o `model.transcribe()`, com `time.perf_counter()`, sem `language` (detecção automática).
  O download e o `load_model` ficaram fora da medição.

## Resultados

| Modelo | Áudio | Tempo | Qualidade |
|---|---|---|---|
| tiny | 7,5 s | 0,39 s | "consulta" virou "com suta" |
| base | 7,5 s | 0,81 s | **"amanhã" virou "a manhã": a data se perdeu** |
| small | 7,5 s | 1,45 s | perfeita |
| tiny | 14,7 s | 0,59 s | vários erros ("para o favor", "na edultura") |
| base | 14,7 s | 0,75 s | um erro pequeno ("douturas") |
| small | 14,7 s | 2,19 s | perfeita, com pontuação |

Medição única por combinação, então há ruído (o `base` mediu menos no áudio longo que no curto).

## O que aprendi

1. **O tempo não dobra quando o áudio dobra.** O encoder sempre processa uma janela fixa de 30 s
   (`pad_or_trim` completa com silêncio), e esse custo é fixo. Só o decoder cresce, com o número
   de palavras. Por isso o áudio 2x maior levou cerca de 1,5x o tempo.
2. **O erro grave não é o mais feio.** "com suta" a LLM entende; "a manhã" no lugar de "amanhã"
   vira agendamento no dia errado. O que importa é acertar **entidades**: datas, horários e nomes.
   Isso vira caso de teste nos evals.
3. **A primeira medição engana.** A primeira execução incluiu 53 s de download do modelo `small`
   (461 MB). Medir uma coisa só, e repetir, é o que separa dado de impressão.

## Conclusão

O Whisper `small` tem a qualidade necessária, mas funciona em lote: só começa a transcrever
**depois** que o paciente termina de falar, e leva de 1,5 a 2,2 s nesta máquina (num servidor
em CPU, atendendo várias ligações, seria mais). Numa conversa, a pausa natural entre falas é de
cerca de 200 a 300 ms, e o orçamento total do agente (STT + LLM + TTS) é de cerca de 1 s.

**Decisão:** usar um STT com streaming (Deepgram, a confirmar na Fase 4), que transcreve
enquanto a pessoa fala. O Whisper fica como referência de estudo, não como o ouvido do agente.
