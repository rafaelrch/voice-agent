from pathlib import Path
import wave
import asyncio, json, os, sys
from websockets import ClientConnection
from websockets.asyncio.client import connect
import time  # o módulo de cronômetro (perf_counter). O `time` do datetime é "hora do dia", outra coisa.


PASTA_DO_SCRIPT = Path(__file__).parent
caminho_audio = PASTA_DO_SCRIPT / "audio1_16k.wav"

def carregar_audio(path_audio) -> tuple[bytes, int]:
    with wave.open(str(path_audio), 'rb') as wav:
        taxa = wav.getframerate()
        canais = wav.getnchannels()
        largura = wav.getsampwidth()
        pcm_bruto = wav.readframes(wav.getnframes())
        if canais != 1 or largura != 2:
            raise ValueError(f"{canais} canais, {largura} bytes por amostra")

    return pcm_bruto, taxa


def fatiar(pcm: bytes, taxa: int, ms: int = 20) -> list[bytes]:
    channels = 1
    samp_with = 2

    bytes_per_frame = channels * samp_with
    frame_per_batch = int(taxa * (ms /1000))
    size_batch = frame_per_batch * bytes_per_frame

    return [
        pcm[i : i + size_batch] for i in range(0, len(pcm), size_batch)
    ]


def montar_url(taxa: int) -> str:
    return f"wss://api.deepgram.com/v1/listen?model=nova-3&language=pt-BR&encoding=linear16&sample_rate={taxa}&channels=1&interim_results=true&smart_format=true"


async def enviar(t0: float, ws: ClientConnection, fatias: list[bytes], ms: int = 20) -> None:
    passo = ms / 1000  # 20 ms = 0.02 s: o espaço entre uma fatia e a próxima

    for i, fatia in enumerate(fatias):
        await ws.send(fatia)

        # Metrônomo: a fatia i "termina" em t0 + (i+1) × 0.02 s. Ex.: a fatia 0 cobre
        # de 0 a 0.02 s, a fatia 1 de 0.02 a 0.04 s... A próxima só sai nessa hora marcada.
        hora_marcada = t0 + (i + 1) * passo

        # Quanto falta até a hora marcada, olhando o relógio AGORA. Se o sleep anterior
        # dormiu demais, `falta` vem menor e a gente recupera o atraso.
        falta = hora_marcada - time.perf_counter()

        # Se já passou da hora (falta negativa), não dorme nada: max(0, ...) evita
        # pedir um sleep negativo.
        await asyncio.sleep(max(0, falta))

    # Conferência do metrônomo: deve bater com a duração do áudio (~7.54 s).
    print(f"[enviar] última fatia saiu em {time.perf_counter() - t0:.2f} s")

    aviso = {
        "type": "CloseStream"
    }
    await ws.send(json.dumps(aviso))


async def receber(t0: float, ws: ClientConnection) -> None:
    async for mensagem in ws:
        # Primeira coisa ao chegar: olhar o cronômetro. "Quantos segundos desde a
        # largada (t0) esta mensagem chegou?" Fica no mesmo relógio do `end` das palavras.
        chegada = time.perf_counter() - t0

        dados = json.loads(mensagem)
        tipo = dados["type"]

        if tipo == "Results":
            alternativa = dados["channel"]["alternatives"][0]
            texto = alternativa["transcript"]
            palavras = alternativa["words"]  # lista de {word, start, end, confidence}
            is_final = dados["is_final"]
            speech_final = dados["speech_final"]

            if not palavras:
                # Trecho de silêncio: sem palavra, não há `end` para medir atraso.
                print(f"chegada {chegada:5.2f}s | (silêncio) | final={is_final} speech_final={speech_final}")
                continue

            # `end` da última palavra = em que segundo do áudio você terminou de dizê-la.
            # Como o áudio começou a sair em t0, esse número está no mesmo relógio da `chegada`.
            fim_da_fala = palavras[-1]["end"]

            # Atraso = quanto tempo depois de dizer a palavra o texto dela chegou.
            atraso = chegada - fim_da_fala

            print(
                f"chegada {chegada:5.2f}s | fala até {fim_da_fala:5.2f}s | "
                f"atraso {atraso:4.2f}s | final={is_final} speech_final={speech_final} | {texto}"
            )
        else:
            # Outros tipos (Metadata no fim): só o nome. Antes ficava fora do if e
            # imprimia "Results" sobrando depois de cada linha.
            print(tipo)

async def main():
    if len(sys.argv) > 1:
        file_name = sys.argv[1]
    else:
        file_name = "audio1_16k.wav"

    files_path = PASTA_DO_SCRIPT / file_name

    pcm, taxa = carregar_audio(files_path)
    fatias = fatiar(pcm, taxa, ms=20)

    # Bytes por segundo = amostras por segundo × 2 bytes (16 bits) × 1 canal (mono).
    # Dividindo o total de bytes por isso, temos a duração do áudio.
    bytes_por_segundo = taxa * 2 * 1
    duracao_s = len(pcm) / bytes_por_segundo

    
    print(f"taxa:                 {taxa} Hz")
    print(f"total de bytes:       {len(pcm)}")
    print(f"número de fatias:     {len(fatias)}")
    print(f"tamanho da 1ª fatia:  {len(fatias[0])} bytes")
    print(f"tamanho da última:    {len(fatias[-1])} bytes")
    print(f"duração calculada:    {duracao_s:.2f} s")
    print(f"fatias == original?   {b''.join(fatias) == pcm}")

    url = montar_url(taxa)
    print(url)

    api_key_deepgram = os.environ["DEEPGRAM_API_KEY"]
    autentication = {
        "Authorization": f"Token {api_key_deepgram}",
    }

    
    async with connect(url, additional_headers=autentication) as ws:
        # A largada: uma "foto" do cronômetro (um float em segundos). Fica DEPOIS do
        # connect, para o tempo de ligar não entrar na conta, e logo ANTES do gather,
        # porque é aqui que a primeira fatia sai. O mesmo número vai para as duas
        # funções: as duas medem a partir da mesma largada.
        t0 = time.perf_counter()
        await asyncio.gather(enviar(t0, ws, fatias, 20), receber(t0, ws))
        print("enviou tudo")



if __name__ == "__main__":
    asyncio.run(main())