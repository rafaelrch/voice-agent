import os
from textwrap import dedent
import psycopg
from datetime import datetime

from livekit import agents
from livekit.agents import AgentServer, AgentSession, Agent, inference, room_io, tts, TurnHandlingOptions, InterruptionOptions
from livekit.plugins import deepgram, fishaudio, openai

from voice_agent.agent.prompt import CLINIC_NAME, build_instructions
from voice_agent.domain.business_hours import CLINIC_TZ
from voice_agent.voice.logging_context import add_conversation_id, start_call_logs
from voice_agent.voice.recording import ConversationRecorder
from .tools import build_tools


OPENAI_MODEL = os.environ["OPENAI_MODEL"]
DATABASE_URL = os.environ["DATABASE_URL"]

# Voz feminina em português da biblioteca da Fish Audio ("voz feminina", calma e
# profissional). O modelo "-free" não gasta crédito de API (ADR #3).
FISH_VOICE_ID = "43cb828c735a4ef680599f4409e94004"


def build_tts() -> tts.FallbackAdapter:
    """Voz da recepcionista: Fish Audio, com a OpenAI de reserva.

    Em 16/12/2026 a cota da ElevenLabs acabou no meio de uma ligação e ela ficou
    muda: o texto saía da LLM, mas nenhum áudio. O FallbackAdapter tenta a
    primeira voz da lista; se ela falhar ANTES de tocar áudio (cota, chave,
    rede), ele passa para a próxima sozinho, na mesma frase. Se falhar no meio
    da frase, ele não troca (repetiria o que o paciente já ouviu): a frase
    acaba ali e a próxima já sai pela reserva.
    """
    return tts.FallbackAdapter(
        [
            fishaudio.TTS(model="s2.1-pro-free", voice_id=FISH_VOICE_ID),
            openai.TTS(
                model="gpt-4o-mini-tts",
                voice="coral",
                instructions="Fale em português do Brasil, como uma recepcionista simpática e calma.",
            ),
        ]
    )


class Receptionist(Agent):
    def __init__(self, conn: psycopg.AsyncConnection | None, now: datetime | None = None) -> None:
        super().__init__(
            instructions = build_instructions(now or datetime.now(CLINIC_TZ)),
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
        tts=build_tts(),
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