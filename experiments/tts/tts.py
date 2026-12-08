import os
import sys
from elevenlabs.client import ElevenLabs
from elevenlabs.play import play
import time 
import requests
from pathlib import Path
import wave
import httpx

PASTA_DO_SCRIPT = Path(__file__).parent
# Amostras por segundo do áudio que pedimos. Precisa bater com o
# output_format=pcm_16000 da URL: se um mudar, o outro muda junto.
TAXA = 16000

voice= "JBFqnCBsd6RMkjVDRZzb"

def montar_url(voice_id: str, streaming: bool) -> str:
    if streaming:
        return f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/stream?output_format=pcm_16000"
    else:
        return f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=pcm_16000"


def montar_corpo(texto: str, modelo: str) -> dict:
    return {
        "text": texto,
        "model_id": modelo,
        "language_code": "pt"
    }


def sintetizar(
    cliente,
    url: str,
    cabecalho: dict,
    corpo: dict
) -> tuple[bytes, float]:
    t0 = time.perf_counter()

    response = cliente.post(url, json=corpo, headers=cabecalho)

    if response.status_code == 200:
        t0_end = time.perf_counter() - t0
        # (O print de "sucesso" saiu: com rodadas, ele apareceria a cada pedido
        # e embaralharia a linha de resultado. Se não deu erro, deu certo.)
        return response.content, t0_end
    else:
        print(f"Erro {response.status_code}")
        raise SystemExit(1)


def sintetizar_streaming(
    cliente,
    url: str,
    cabecalho: dict,
    corpo: dict
) -> tuple[bytes, float, float]:

    t0 = time.perf_counter()
    pedacos_list = []
    ttfb = None

    with cliente.stream("POST", url, json=corpo, headers=cabecalho) as response:
        if response.status_code != 200:
            print(f"Erro {response.status_code}")
            raise SystemExit(1)

        for pedaco in response.iter_bytes():
            if ttfb is None:
                ttfb = time.perf_counter() - t0  # primeiro pedaço: o TTFB
            pedacos_list.append(pedaco)

        t0_total = time.perf_counter() - t0

    return b"".join(pedacos_list), ttfb, t0_total


def salvar_wav(pcm: bytes, taxa: int, caminho: Path) -> None:
    with wave.open(str(caminho), "wb") as wav_file:
        wav_file.setnchannels(1)       # 1 canal
        wav_file.setsampwidth(2)       # 2 bytes por amostra
        wav_file.setframerate(taxa)    # Taxa de amostragem
        wav_file.writeframes(pcm)      # Grava os bytes brutos do PCM
    

def main():
    if len(sys.argv) > 1:
        modelo = sys.argv[1]
    else:
        modelo = "eleven_flash_v2_5"

    api_key = os.environ["ELEVEN_API_KEY"]
    # Só a chave. O Content-Type o httpx preenche sozinho quando o post usa json=.
    headers = {"xi-api-key": api_key}

    texto = "Olá, aqui é a recepcionista da clínica. Como posso ajudar?"
    url1 = montar_url(voice, False)  # versão 1: o balde
    url2 = montar_url(voice, True)   # versão 2: a torneira
    corpo = montar_corpo(texto, modelo)
    print(f"modelo: {modelo} | texto: {len(texto)} caracteres")

    with httpx.Client() as cliente:
        # Aquecimento: o primeiro pedido paga a abertura da conexão (achar o
        # servidor e combinar a criptografia). Ele roda, mas o resultado é
        # jogado fora: daqui em diante, as duas versões encontram a linha aberta.
        # "Oi." para gastar o mínimo de caracteres.
        sintetizar(cliente, url1, headers, montar_corpo("Oi.", modelo))

        # 3 rodadas: uma só não diz nada (o mesmo pedido já deu 1,49 s e 3,10 s).
        for rodada in range(1, 4):
            pcm1, tempo1 = sintetizar(cliente, url1, headers, corpo)
            pcm2, ttfb2, total2 = sintetizar_streaming(cliente, url2, headers, corpo)

            # Uma linha por rodada, para dar para comparar de olho e copiar
            # para a tabela do README. As durações dos dois áudios saem
            # separadas porque o mesmo texto não gera sempre o mesmo áudio.
            duracao1 = len(pcm1) / (TAXA * 2)
            duracao2 = len(pcm2) / (TAXA * 2)
            print(
                f"rodada {rodada} | sem stream: total {tempo1:.2f}s"
                f" | com stream: TTFB {ttfb2:.2f}s, total {total2:.2f}s"
                f" | áudio {duracao1:.2f}s e {duracao2:.2f}s"
            )

    # Depois do `for`, pcm1 e pcm2 guardam os áudios da ÚLTIMA rodada:
    # só eles são salvos, para não encher a pasta de arquivos.
    salvar_wav(pcm1, TAXA, PASTA_DO_SCRIPT / "saida_sem_stream.wav")
    salvar_wav(pcm2, TAXA, PASTA_DO_SCRIPT / "saida_com_stream.wav")
    print("áudios da última rodada salvos em experiments/tts/")


if __name__ == "__main__":
    main()
