# syntax=docker/dockerfile:1
# ==========================================================
# Dockerfile do backend: UMA imagem para os DOIS processos.
#   - worker (padrão, CMD abaixo): o agente de voz que se registra no LiveKit.
#   - api: o mesmo código, trocando o comando para o uvicorn (ver compose.yaml).
# Mesmo código e mesmas dependências => uma imagem só, construída uma vez.
#
# Build (de dentro de backend/):  docker build -t agente-voz-backend .
# ==========================================================

# Versão do Python igual à do projeto (.python-version = 3.14).
ARG PYTHON_VERSION=3.14


# ---------- Estágio 1: build (instala as dependências) ----------
# "slim" = Debian enxuto com glibc. Alpine (musl) não serve: o pacote
# livekit-local-inference (detector de fim de turno + VAD) só tem wheel glibc.
FROM python:${PYTHON_VERSION}-slim AS build

# Copia só o binário do uv de uma imagem oficial com versão fixa
# (a mesma da sua máquina: uv 0.11.31). O uv não vai para a imagem final.
COPY --from=ghcr.io/astral-sh/uv:0.11.31 /uv /bin/uv

# UV_COMPILE_BYTECODE: gera os .pyc na instalação (o agente sobe mais rápido).
# UV_NO_CACHE: não guarda o cache de downloads na imagem (só ocuparia espaço).
# UV_PYTHON_DOWNLOADS=0: usa o Python da imagem, nunca baixa outro.
ENV UV_COMPILE_BYTECODE=1 \
    UV_NO_CACHE=1 \
    UV_PYTHON_DOWNLOADS=0

WORKDIR /app

# Camada 1: SÓ as dependências (sem o nosso código).
# Enquanto pyproject.toml e uv.lock não mudarem, o Docker reaproveita esta
# camada pesada, mesmo que você altere o código em src/.
# --locked: falha se o uv.lock estiver desatualizado (produção = lockfile).
# --no-dev: sem pytest/httpx. --no-install-project: ainda sem o nosso pacote.
# Sem "--mount=type=cache": o Railway exige nele um id ligado ao serviço, e
# esta imagem precisa construir igual no Railway, no LiveKit Cloud e na sua máquina.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

# Camada 2: o nosso código. Muda a cada commit, mas é leve e rápida.
COPY README.md ./
COPY src ./src
RUN uv sync --locked --no-dev

# O pacote é instalado em modo editável (aponta para /app/src); por isso o
# uv não compila o src/ acima. Compila aqui, porque na imagem final o código
# é somente leitura e o Python não conseguiria gravar os .pyc em tempo de execução.
RUN python -m compileall -q src


# ---------- Estágio 2: runtime (o que roda de verdade) ----------
# Mesma imagem base do build: o .venv aponta para /usr/local/bin/python3.14.
FROM python:${PYTHON_VERSION}-slim AS runtime

# PYTHONUNBUFFERED: logs saem na hora (sem buffer), inclusive se o processo cair.
# PATH: o .venv vem primeiro, então "python" e "uvicorn" são os do projeto.
ENV PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

# Usuário sem privilégios (nunca rodar como root).
# UID fixo e alto para não colidir com usuários do host.
ARG UID=10001
RUN groupadd --gid "${UID}" app \
    && useradd --uid "${UID}" --gid app \
       --create-home --home-dir /home/app --shell /usr/sbin/nologin app

WORKDIR /app

# Copia o .venv e o src prontos do estágio de build, em DUAS camadas:
# o .venv (~450 MB) só muda quando as dependências mudam; o src (~400 KB)
# muda a cada commit. Assim, mudar o código não reenvia o .venv inteiro.
# Sem --chown: os arquivos ficam do root e o usuário "app" só LÊ.
# Se o processo for comprometido, ele não consegue alterar o próprio código.
COPY --from=build /app/.venv /app/.venv
COPY --from=build /app/src /app/src

USER app

# Só documentação: 8000 = API (uvicorn); 8081 = health check do worker.
EXPOSE 8000 8081

# Padrão: o worker em modo produção ("start").
# - python -m livekit.agents: a CLI atual do livekit-agents 1.9 (a CLI antiga,
#   "python worker.py start", está marcada como obsoleta).
# - --log-level INFO explícito: em DEBUG o SDK registra a fala do paciente
#   (campo lk.pii.text). INFO já é o padrão do "start"; aqui fica garantido.
# Os modelos locais (fim de turno v1-mini e VAD) vêm DENTRO do wheel
# livekit-local-inference: não há "download-files" a fazer no build.
CMD ["python", "-m", "livekit.agents", "start", "src/voice_agent/voice/worker.py", "--log-level", "INFO"]
