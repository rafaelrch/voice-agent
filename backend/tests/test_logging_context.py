"""Testes do log estruturado do worker de voz.

Refaz o caminho de produção (`start`) sem LiveKit e sem banco: o filtro do SDK
põe os campos do `ctx.log_context_fields` na linha, o processo do job a serializa
(pickle) para o worker, e o worker a escreve com o `JsonFormatter` do SDK.
"""

import asyncio
import contextlib
import copy
import json
import logging
import pickle
from collections.abc import Iterator
from typing import Any
from uuid import UUID

import psycopg
import pytest
from livekit import rtc
from livekit.agents.cli.log import JsonFormatter
from livekit.agents.job import (
    JobAcceptArguments,
    JobContext,
    JobExecutorType,
    JobProcess,
    RunningJobInfo,
)
from livekit.protocol import agent, models

from voice_agent.voice.logging_context import (
    PatientDataFilter,
    add_conversation_id,
    start_call_logs,
)

CONVERSATION_ID = UUID("6f1c2a4e-9b7d-4c3e-8a10-2b5d7e9f0a11")
PATIENT = "Maria Souza 11 99999-0000"

logger = logging.getLogger("voice_agent.voice.recording")


class JobToWorker(logging.Handler):
    """O LogQueueHandler do job e o JsonFormatter do worker, sem o socket no meio."""

    def __init__(self) -> None:
        super().__init__()
        self.raw: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        msg = self.format(record)
        record = copy.copy(record)
        record.msg, record.args, record.exc_info = msg, None, None
        record = pickle.loads(pickle.dumps(record))
        self.raw.append(JsonFormatter().format(record))

    @property
    def lines(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.raw]


@contextlib.contextmanager
def only_handler(handler: logging.Handler) -> Iterator[None]:
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    root.handlers = [handler]
    root.setLevel(logging.INFO)
    try:
        yield
    finally:
        root.handlers = saved_handlers
        root.setLevel(saved_level)


@pytest.fixture
def ctx() -> JobContext:
    async def build() -> JobContext:
        job = agent.Job(
            id="AJ_teste",
            room=models.Room(name="TESTE-sala", sid="RM_teste"),
            agent_name="receptionist",
        )
        return JobContext(
            proc=JobProcess(
                executor_type=JobExecutorType.PROCESS, user_arguments=None, http_proxy=None
            ),
            info=RunningJobInfo(
                accept_arguments=JobAcceptArguments(name="", identity="", metadata=""),
                job=job,
                url="ws://localhost",
                token="",
                worker_id="W_teste",
                fake_job=True,
            ),
            room=rtc.Room(),
            on_connect=lambda: None,
            on_shutdown=lambda reason: None,
            inference_executor=None,
        )

    return asyncio.run(build())


@pytest.fixture
def job_logs(ctx: JobContext) -> Iterator[JobToWorker]:
    handler = JobToWorker()
    with only_handler(handler):
        ctx._on_setup()
        start_call_logs(ctx)
        yield handler


# --- conversation_id e sala ------------------------------------------------------


def test_toda_linha_da_ligacao_sai_em_json_com_sala_e_conversation_id(ctx, job_logs):
    add_conversation_id(ctx, CONVERSATION_ID)

    logger.warning("não gravei: %s", "OperationalError")
    logging.getLogger("livekit.agents").info("linha do SDK")

    for line in job_logs.lines:
        assert line["conversation_id"] == "6f1c2a4e-9b7d-4c3e-8a10-2b5d7e9f0a11"
        assert line["room"] == "TESTE-sala"
    assert [(line["level"], line["message"]) for line in job_logs.lines] == [
        ("INFO", "ligação iniciada"),
        ("WARNING", "não gravei: OperationalError"),
        ("INFO", "linha do SDK"),
    ]


def test_linha_antes_da_conversa_ja_tem_a_sala(ctx, job_logs):
    logger.info("conectando")

    assert job_logs.lines[0]["room"] == "TESTE-sala"
    assert "conversation_id" not in job_logs.lines[0]


def test_sem_gravacao_conversation_id_sai_null(ctx, job_logs):
    add_conversation_id(ctx, None)

    logger.warning("não gravei: %s", "OperationalError")

    assert [line["conversation_id"] for line in job_logs.lines] == [None, None]


def test_start_call_logs_nao_repete_o_filtro(ctx, job_logs):
    start_call_logs(ctx)

    filters = [f for f in job_logs.filters if isinstance(f, PatientDataFilter)]
    assert len(filters) == 1


# --- dado do paciente fora do log -------------------------------------------------


def test_campos_lk_pii_do_sdk_nao_chegam_no_log(ctx, job_logs):
    logging.getLogger("livekit.agents").warning(
        "ToolError while executing tool",
        extra={
            "function": "agendar",
            "lk.pii.error": PATIENT,
            "lk.pii.arguments": json.dumps({"nome": PATIENT}),
        },
    )

    line = job_logs.lines[0]
    assert line["function"] == "agendar"
    assert not [key for key in line if "pii" in key.split(".")]
    assert "Maria" not in job_logs.raw[0]


def test_excecao_sai_com_tipo_e_linhas_sem_a_mensagem(ctx, job_logs):
    try:
        raise psycopg.errors.CheckViolation(f"Failing row contains ({PATIENT})")
    except psycopg.Error:
        logging.getLogger("livekit.agents").exception("exception occurred while executing tool")

    line = job_logs.lines[0]
    assert "Maria" not in job_logs.raw[0]
    assert line["exc_info"].endswith("psycopg.errors.CheckViolation")
    assert "test_logging_context.py" in line["exc_info"]


def test_excecao_encadeada_mostra_os_dois_tipos_sem_as_mensagens(ctx, job_logs):
    try:
        try:
            raise ValueError(PATIENT)
        except ValueError as error:
            raise RuntimeError(PATIENT) from error
    except RuntimeError:
        logger.exception("falhou")

    exc_info = job_logs.lines[0]["exc_info"]
    assert "Maria" not in job_logs.raw[0]
    assert exc_info.index("ValueError") < exc_info.index("RuntimeError")
