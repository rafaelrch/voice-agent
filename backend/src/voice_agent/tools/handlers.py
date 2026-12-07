from datetime import date, datetime
from typing import Dict, Any
import psycopg
import json
from uuid import UUID

from ..use_cases.scheduling import book_appointment, cancel_appointment, find_appointments, list_available_slots, reschedule_appointment
from ..domain.business_hours import CLINIC_TZ
from ..domain.errors import AppointmentNotFound, ServiceNotFound, SlotUnavailable


def parse_day(day: str)-> date:

    format_day = date.fromisoformat(day)

    return format_day

def parse_starts_at(starts_at: str)-> datetime:
    parsed = datetime.fromisoformat(starts_at)

    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=CLINIC_TZ)
        
    return parsed.astimezone(CLINIC_TZ)

def format_slots(available_slots: list[datetime]) -> list[str]:

    formatted = []

    for slot in available_slots:
        formatted.append(slot.strftime("%H:%M"))

    return formatted
            

async def handle_listar_horarios(
    conn: psycopg.AsyncConnection, 
    args: Dict[str, Any], 
    now: datetime,
) -> Dict[str, Any]:

    service_name = args['service_name']
    day = parse_day(args['day'])

    slots = await list_available_slots(
        conn=conn, 
        service_name=service_name, 
        day=day, 
        now=now, 
        tz=CLINIC_TZ
        )
    return {
        "service_name": service_name,
        "day": day.strftime("%Y-%m-%d"),
        "available_times": format_slots(slots),
    }


async def handle_agendar(
    conn: psycopg.AsyncConnection,
    args: Dict[str, Any], 
    now: datetime,
) -> Dict[str, Any]:

    starts_at = parse_starts_at(args['starts_at'])

    booked_appointment_id = await book_appointment(
        conn=conn, 
        service_name=args['service_name'], 
        starts_at=starts_at, 
        patient_name=args['patient_name'], 
        patient_phone=args['patient_phone'], 
        now=now, 
        tz=CLINIC_TZ
        )


    return {
        "status": 'booked',
        "service_name": args['service_name'],
        "appointment_id": str(booked_appointment_id),
        "starts_at": starts_at.strftime("%Y-%m-%d %H:%M"),
    }


async def handle_buscar_agendamentos(
    conn: psycopg.AsyncConnection,
    args: Dict[str, Any], 
    now: datetime,
) -> Dict[str, Any]:

    found_appointments = await find_appointments(
        conn=conn,
        patient_phone=args['patient_phone'],
        now=now,
    )

    appointments = []

    for appointment_id, service_name, starts_at in found_appointments:
        local_starts_at = starts_at.astimezone(CLINIC_TZ)

        appointments.append({
            "appointment_id": str(appointment_id),  # UUID -> texto (JSON)
            "service_name": service_name,
            "starts_at": local_starts_at.strftime("%Y-%m-%d %H:%M"),
        })

    return {"appointments": appointments}


async def handle_cancelar(
    conn: psycopg.AsyncConnection,
    args: Dict[str, Any], 
    now: datetime,
) -> Dict[str, Any]:

    appointment_id = UUID(args["appointment_id"])

    await cancel_appointment(
        conn=conn, 
        appointment_id=appointment_id,
        patient_phone=args["patient_phone"],
        now=now
        )

    return {
        "status": "canceled",
        "appointment_id": str(appointment_id),
    }

async def handle_remarcar(
    conn: psycopg.AsyncConnection,
    args: Dict[str, Any], 
    now: datetime,
) -> Dict[str, Any]:

    appointment_id = UUID(args["appointment_id"])
    starts_at = parse_starts_at(args['new_starts_at'])

    new_appointment_id = await reschedule_appointment(
        conn=conn, 
        appointment_id=appointment_id,
        patient_phone=args["patient_phone"],
        new_starts_at=starts_at,
        now=now,
        tz=CLINIC_TZ
        )

    return {
        "status": "rescheduled",
        "appointment_id": str(new_appointment_id),
        "starts_at": starts_at.strftime("%Y-%m-%d %H:%M"), 
    }


HANDLERS = {
    "listar_horarios": handle_listar_horarios,
    "agendar": handle_agendar,
    "buscar_agendamentos": handle_buscar_agendamentos,
    "cancelar": handle_cancelar,
    "remarcar": handle_remarcar,
}


def _error(error_type: str, message: str, hint: str, **extra: Any) -> str:
    """Monta a resposta de erro, sempre no mesmo formato, já como string JSON.

    - message: o que deu errado.
    - hint: o que a LLM deve fazer agora. É isso que transforma um erro
      num próximo passo, em vez de a LLM travar ou inventar.
    """
    payload = {
        "status": "error",
        "error_type": error_type,
        "message": message,
        "hint": hint,
        **extra,
    }
    return json.dumps(payload, ensure_ascii=False)


async def run_tool(
    conn: psycopg.AsyncConnection,
    tool_name: str,
    arguments: str,
    now: datetime
) -> str:
    """Executa a ferramenta que a LLM pediu e devolve o resultado como string JSON.

    - tool_name: o "name" que veio no function_call da OpenAI.
    - arguments: os argumentos como a OpenAI manda, uma STRING JSON.
    - Devolve SEMPRE uma string JSON, de sucesso ou de erro conhecido.
      É essa string que volta para a LLM no function_call_output.
    """

    handler = HANDLERS.get(tool_name)

    if handler is None:
        return _error(
            "ToolNotFound",
            f"A ferramenta '{tool_name}' não existe.",
            "Use apenas as ferramentas da lista available_tools.",
            available_tools=list(HANDLERS),
        )
    

    try:
        args = json.loads(arguments)
        result = await handler(conn, args, now)
    except SlotUnavailable as error:
        return _error(
            "SlotUnavailable",
            str(error),
            "Chame listar_horarios de novo para o mesmo dia e ofereça outro horário ao paciente.",
        )
    
    except ServiceNotFound as error:
        return _error(
            "ServiceNotFound",
            str(error),
            "Use apenas um destes serviços: consulta, retorno ou avaliação.",
        )

    except AppointmentNotFound as error:
        return _error(
            "AppointmentNotFound",
            str(error),
            "Confirme o telefone com o paciente; o agendamento pode estar em outro número.",
        )

    except ValueError as error:
        # Cai aqui: data/horário fora do formato, telefone inválido
        # (normalize_phone) e JSON quebrado (JSONDecodeError é filho de ValueError).
        return _error(
            "InvalidArgument",
            str(error),
            "Corrija o argumento e tente de novo. Datas: AAAA-MM-DD. "
            "Horários: AAAA-MM-DDTHH:MM. Telefone: com DDD.",
        )
    
    return json.dumps(result, ensure_ascii=False)