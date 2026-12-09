import os
from textwrap import dedent
import psycopg
from datetime import datetime

from livekit import agents
from livekit.agents import AgentServer, AgentSession, Agent, inference, room_io, TurnHandlingOptions, InterruptionOptions
from livekit.plugins import deepgram, openai, elevenlabs

from voice_agent.agent.prompt import build_instructions
from voice_agent.domain.business_hours import CLINIC_TZ
from .tools import build_tools


OPENAI_MODEL = os.environ["OPENAI_MODEL"]
DATABASE_URL = os.environ["DATABASE_URL"]


class Receptionist(Agent):
    def __init__(self, conn: psycopg.AsyncConnection) -> None:
        super().__init__(
            instructions = build_instructions(datetime.now(CLINIC_TZ)),
            tools = build_tools(conn)
            )

server = AgentServer()

@server.rtc_session(agent_name="receptionist")
async def entrypoint(ctx: agents.JobContext):
    
    conn = await psycopg.AsyncConnection.connect(DATABASE_URL, autocommit=True)
    ctx.add_shutdown_callback(conn.close)
    
    agent = Receptionist(conn)
    session = AgentSession(
        stt=deepgram.STT(model="nova-3", language="pt-BR", smart_format=True),
        llm=openai.responses.LLM(model=OPENAI_MODEL, store=False),
        tts=elevenlabs.TTS(voice_id="JBFqnCBsd6RMkjVDRZzb", model="eleven_v4_turbo", language="pt"),
        turn_handling=TurnHandlingOptions(
            turn_detection=inference.TurnDetector(version="v1-mini"),
            interruption = InterruptionOptions(mode = "vad", min_words=2),
        ),
        max_tool_steps=5
    )

    await session.start(
        room=ctx.room,
        agent=agent,
    )

    await session.generate_reply(
        instructions="Fale português do Brasil, com frases curtas, e cumprimente em português."
    )

    


if __name__ == "__main__":
    agents.cli.run_app(server)