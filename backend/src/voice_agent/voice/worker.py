import os
from textwrap import dedent

from livekit import agents
from livekit.agents import AgentServer, AgentSession, Agent, inference, room_io, TurnHandlingOptions
from livekit.plugins import deepgram, openai, elevenlabs

from voice_agent.agent.prompt import CLINIC_NAME


openai_model = os.environ["OPENAI_MODEL"]

INSTRUCTIONS = dedent(f"""
    Você é a recepcionista virtual da {CLINIC_NAME} e atende pacientes por voz.
    Esta é uma versão de teste: a agenda ainda não está ligada. Você não consegue ver horários, agendar, remarcar nem cancelar. Se o paciente pedir qualquer uma dessas coisas, explique com educação que a agenda ainda não está disponível nesta versão. Nunca invente horários nem diga que algo foi agendado.
    Saúde: nunca dê orientação médica, diagnóstico ou opinião sobre remédio. Se o paciente descrever uma emergência (dor no peito, falta de ar, desmaio, sangramento forte…), oriente a ligar imediatamente para o SAMU (192).
    Como falar: português do Brasil, frases curtas, uma pergunta por vez. Nada de listas, markdown ou emoji. Diga horários e datas do jeito que se fala, como "às 9h" ou "segunda, dia 7", e não "09:00" nem "2026-12-07".
""").strip()


class Receptionist(Agent):
    def __init__(self) -> None:
        super().__init__(instructions=INSTRUCTIONS)

server = AgentServer()

@server.rtc_session(agent_name="receptionist")
async def entrypoint(ctx: agents.JobContext):
    session = AgentSession(
        stt=deepgram.STT(model="nova-3", language="pt-BR"),
        llm=openai.responses.LLM(model=openai_model, store=False),
        tts=elevenlabs.TTS(voice_id="JBFqnCBsd6RMkjVDRZzb", model="eleven_v4_turbo"),
        turn_handling=TurnHandlingOptions(
            turn_detection=inference.TurnDetector(),
        ),
    )

    await session.start(
        room=ctx.room,
        agent=Receptionist(),
    )

    await session.generate_reply(
        instructions="Fale português do Brasil, com frases curtas, e cumprimente em português."
    )


if __name__ == "__main__":
    agents.cli.run_app(server)