"""Expediente da clínica: em quais blocos de horário ela atende, por dia da semana.

CLINIC_TZ é o fuso da clínica. Os horários de BUSINESS_HOURS são "de relógio de
parede" (sem fuso) e só viram um instante de verdade quando combinados com ele.

BUSINESS_HOURS vai do número do dia (date.weekday(): 0 = segunda ... 6 = domingo)
para a lista de blocos (abre, fecha) daquele dia, no mesmo formato que
find_available_slots recebe. Lista vazia = clínica fechada. Os 7 dias precisam
estar presentes: um dia faltando daria KeyError no meio da conversa.

No MVP o expediente fica no código (ADR #9). Quando houver vários profissionais,
ou a clínica quiser mudar o horário sem deploy, ele vira uma tabela no banco.
"""

from datetime import time
from zoneinfo import ZoneInfo


CLINIC_TZ = ZoneInfo("America/Sao_Paulo")

MORNING = (time(7, 0), time(12, 0))
AFTERNOON = (time(13, 0), time(18, 0))

BUSINESS_HOURS: dict[int, list[tuple[time, time]]] = {
    0: [MORNING, AFTERNOON], # Segunda
    1: [MORNING, AFTERNOON], # Terça
    2: [MORNING, AFTERNOON], # Quarta
    3: [MORNING, AFTERNOON], # Quinta
    4: [MORNING, AFTERNOON], # Sexta
    5: [MORNING],            # Sábado
    6: [],                   # Domingo
}
