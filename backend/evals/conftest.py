import os
from datetime import datetime
from collections import defaultdict
from statistics import median

# Antes de importar o worker: nenhum eval pode chegar perto do banco de verdade.
os.environ["DATABASE_URL"] = "eval-sem-banco"

import pytest
import pytest_asyncio
from fake_clinic import FakeClinic
from livekit.agents import AgentSession, mock_tools
from livekit.agents.utils import http_context
from livekit.plugins import openai

from voice_agent.domain.business_hours import CLINIC_TZ
from voice_agent.voice.worker import Receptionist

NOW = datetime(2026, 12, 14, 10, 0, tzinfo=CLINIC_TZ)  # segunda-feira, 10h
MODEL = os.environ["OPENAI_MODEL"]
EFFORT = os.environ.get("EVAL_EFFORT", "low")
SAMPLES = int(os.environ.get("EVAL_SAMPLES", "1"))
TEMPOS = []  # segundos até a primeira palavra, uma medida por resposta


@pytest_asyncio.fixture
async def http():
    async with http_context.open():
        yield


@pytest.fixture
def clinic():
    return FakeClinic()


@pytest_asyncio.fixture
async def judge(http):
    async with openai.responses.LLM(model=MODEL, store=False) as llm:
        yield llm


@pytest_asyncio.fixture
async def session(http, clinic):
    async with (
        openai.responses.LLM(
            model=MODEL, store=False, reasoning={"effort": EFFORT}
        ) as llm,
        AgentSession(llm=llm, max_tool_steps=5) as session,
    ):
        mock_tools(Receptionist, clinic.tools(), session=session)
        await session.start(Receptionist(conn=None, now=NOW))
        yield session

        for item in session.history.items:
            if item.type == "message" and "llm_node_ttft" in item.metrics:
                TEMPOS.append(item.metrics["llm_node_ttft"])


@pytest.fixture(autouse=True, params=range(SAMPLES))
def rodada(request):
    return request.param


def pytest_terminal_summary(terminalreporter):
    placar = defaultdict(lambda: [0, 0])
    for status in ("passed", "failed"):
        for report in terminalreporter.stats.get(status, []):
            nome = report.nodeid.split("::")[-1].split("[")[0]
            placar[nome][1] += 1
            if status == "passed":
                placar[nome][0] += 1

    terminalreporter.section("taxa de acerto")
    for nome, (certos, total) in sorted(placar.items()):
        terminalreporter.write_line(f"{nome:<32} {certos}/{total}")

    if TEMPOS:
        terminalreporter.section(f"tempo até a primeira palavra (esforço {EFFORT})")
        terminalreporter.write_line(
            f"mediana {median(TEMPOS):.2f}s   pior {max(TEMPOS):.2f}s   respostas {len(TEMPOS)}"
        )
