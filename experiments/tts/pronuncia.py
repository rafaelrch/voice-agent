# Gera um arquivo por frase para OUVIR como a voz lê horários e telefones.
# Achado #2 da Fase 3: na confirmação, a recepcionista leu o telefone como um
# bloco só de 11 dígitos. Aqui não medimos tempo: a pergunta é "soa certo?",
# não "é rápido?".
#
# Rodar a partir da raiz:
#   uv run --project experiments/tts --env-file backend/.env python experiments/tts/pronuncia.py
# Ouvir todas em sequência:
#   for f in experiments/tts/pron_*.wav; do echo $f; afplay $f; done

import os
import sys

import httpx

from tts import PASTA_DO_SCRIPT, TAXA, montar_corpo, montar_url, salvar_wav, sintetizar, voice

FRASES = [
    # Horário: o formato que o prompt já pede, e o que a LLM poderia escapar para.
    ("hora_h", "Sua consulta ficou para segunda, dia 7, às 14h30."),
    ("hora_pontos", "Sua consulta ficou para segunda, dia 7, às 14:30."),
    # Telefone: o bloco do achado #2, o formato escrito e dígito por dígito.
    ("tel_bloco", "Seu telefone é 11987654321, certo?"),
    ("tel_formatado", "Seu telefone é (11) 98765-4321, certo?"),
    ("tel_digitos", "Seu telefone é 1 1, 9 8 7 6 5, 4 3 2 1, certo?"),
]


def main():
    if len(sys.argv) > 1:
        modelo = sys.argv[1]
    else:
        modelo = "eleven_v4_turbo"

    headers = {"xi-api-key": os.environ["ELEVEN_API_KEY"]}
    url = montar_url(voice, False)

    # Mostra quantos caracteres o teste vai gastar do plano antes de gastar.
    total = sum(len(frase) for _, frase in FRASES)
    print(f"modelo: {modelo} | {len(FRASES)} frases, {total} caracteres")

    with httpx.Client() as cliente:
        for nome, frase in FRASES:
            # A sintetizar devolve (áudio, tempo). O tempo não interessa aqui:
            # o `_` é o nome convencional de "recebo, mas não vou usar".
            pcm, _ = sintetizar(cliente, url, headers, montar_corpo(frase, modelo))
            caminho = PASTA_DO_SCRIPT / f"pron_{nome}.wav"
            salvar_wav(pcm, TAXA, caminho)
            print(f"{caminho.name:<22} {frase}")


if __name__ == "__main__":
    main()
