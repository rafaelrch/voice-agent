"""Campos de cada ligação no log do worker e o filtro que tira dado do paciente.

Os campos vão pelo `ctx.log_context_fields` do SDK, que os põe em toda linha do
processo do job. Em produção (`start`) cada linha sai como um objeto JSON.
"""

import logging
import traceback
from uuid import UUID

from livekit.agents import JobContext
from livekit.agents.telemetry.pii import is_pii_attribute

logger = logging.getLogger(__name__)


class PatientDataFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        for key in [key for key in record.__dict__ if is_pii_attribute(key)]:
            del record.__dict__[key]
        if record.exc_info and record.exc_info[1] is not None:
            record.exc_text = traceback_without_messages(record.exc_info[1])
            record.exc_info = None
        return True


def traceback_without_messages(error: BaseException) -> str:
    chain: list[BaseException] = []
    current: BaseException | None = error
    while current is not None and current not in chain:
        chain.append(current)
        current = current.__cause__ or (
            None if current.__suppress_context__ else current.__context__
        )
    blocks = [
        "".join(traceback.format_tb(exc.__traceback__)) + _type_name(exc)
        for exc in reversed(chain)
    ]
    return "Traceback (mensagens omitidas):\n" + "\n".join(blocks)


def _type_name(error: BaseException) -> str:
    cls = type(error)
    if cls.__module__ == "builtins":
        return cls.__qualname__
    return f"{cls.__module__}.{cls.__qualname__}"


_patient_data_filter = PatientDataFilter()


def start_call_logs(ctx: JobContext) -> None:
    for handler in logging.getLogger().handlers:
        if _patient_data_filter not in handler.filters:
            handler.addFilter(_patient_data_filter)
    ctx.log_context_fields["room"] = ctx.job.room.name


def add_conversation_id(ctx: JobContext, conversation_id: UUID | None) -> None:
    ctx.log_context_fields["conversation_id"] = (
        str(conversation_id) if conversation_id is not None else None
    )
    logger.info("ligação iniciada")
