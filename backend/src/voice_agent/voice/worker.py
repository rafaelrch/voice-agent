import os
from textwrap import dedent
import psycopg
from datetime import datetime

from livekit import agents
from livekit.agents import AgentServer, AgentSession, Agent, inference, room_io, TurnHandlingOptions, InterruptionOptions
from livekit.plugins import deepgram, openai, elevenlabs

from voice_agent.agent.prompt import CLINIC_NAME, build_instructions
from voice_agent.domain.business_hours import CLINIC_TZ
from voice_agent.voice.logging_context import add_conversation_id, start_call_logs
from voice_agent.voice.recording import ConversationRecorder
from .tools import build_tools


OPENAI_MODEL = os.environ["OPENAI_MODEL"]
DATABASE_URL = os.environ["DATABASE_URL"]


class Receptionist(Agent):
    def __init__(self, conn: psycopg.AsyncConnection) -> None:
        super().__init__(
            instructions = build_instructions(datetime.now(CLINIC_TZ)),
            tools = build_tools(conn)
            )

server = AgentServer(num_idle_processes=1)

@server.rtc_session(agent_name="receptionist")
async def entrypoint(ctx: agents.JobContext):
    start_call_logs(ctx)

    conn = await psycopg.AsyncConnection.connect(DATABASE_URL, autocommit=True)
    ctx.add_shutdown_callback(conn.close)
    
    agent = Receptionist(conn)
    session = AgentSession(
        stt=deepgram.STT(model="nova-3", language="pt-BR", smart_format=True),
        llm=openai.responses.LLM(model=OPENAI_MODEL, store=False, reasoning={"effort": "low"}),
        tts=elevenlabs.TTS(voice_id="pFZP5JQG7iQjIQuC4Bku", model="eleven_v4_turbo", language="pt"),
        turn_handling=TurnHandlingOptions(
            turn_detection=inference.TurnDetector(version="v1-mini"),
            interruption = InterruptionOptions(mode = "vad", min_words=2),
        ),
        max_tool_steps=5
    )

    recorder = ConversationRecorder()
    await recorder.start(
        DATABASE_URL, 
        ctx.job.room.name,
    )
    add_conversation_id(ctx, recorder.conversation_id)

    session.on("conversation_item_added", recorder.on_item_added)
    session.on("function_tools_executed", recorder.on_tools_executed)
    ctx.add_shutdown_callback(lambda: recorder.close(session.usage.model_usage))

    await session.start(
        room=ctx.room,
        agent=agent,
        record=False,
        room_options=room_io.RoomOptions(delete_room_on_close=True)
    )

    await session.say(
        text = f"Olá, você ligou para a {CLINIC_NAME}. Esta conversa é registrada para o seu atendimento. Como posso ajudar?",
        allow_interruptions=False,
        add_to_chat_ctx=True
    )

    


if __name__ == "__main__":
    agents.cli.run_app(server)