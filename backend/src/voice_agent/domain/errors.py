class ServiceNotFound(ValueError):
    """Esse serviço não foi encontrado ou está desativado"""


class SlotUnavailable(Exception):
    """Esse horário específico não está disponível"""


class AppointmentNotFound(ValueError):
    """Agendamento não encontrado"""
