"""O "cardápio" de ferramentas que a LLM enxerga (formato da Responses API da OpenAI).

A LLM não lê o nosso código: ela decide QUAL ferramenta chamar, QUANDO e com
QUAIS argumentos só lendo os textos daqui. Por isso cada descrição responde:
1. o que a ferramenta faz;
2. quando usar;
3. o que precisa acontecer antes (ou quando NÃO usar);
4. o que volta e o que fazer com isso.

Esses textos vão em TODA chamada à API (custam tokens): completos, sem enrolar.
Os "name" daqui têm que ser idênticos às chaves de HANDLERS em handlers.py.
"""

# Os serviços que existem no banco (supabase/seed.sql), escritos igualzinho.
# O enum impede a LLM de mandar "Consulta" ou "consulta médica".
SERVICES = ["consulta", "retorno", "avaliação"]

# Textos repetidos em mais de uma ferramenta ficam numa constante só:
# se mudar, muda em todas.
SERVICE_DESCRIPTION = (
    "Tipo de atendimento. consulta: atendimento normal. "
    "retorno: volta depois de uma consulta já feita, por exemplo para mostrar exames. "
    "avaliação: primeira avaliação do paciente. "
    "Se não ficar claro qual o paciente quer, pergunte antes de chamar."
)

PHONE_DESCRIPTION = (
    "Telefone do paciente com DDD, só números (ex.: 11987654321). "
    "Se o paciente ainda não disse, pergunte; nunca invente."
)

# Usados em cancelar e remarcar: as duas mexem num agendamento que já existe,
# então o horário e o telefone vêm de uma chamada anterior a buscar_agendamentos.
CURRENT_STARTS_AT_DESCRIPTION = (
    "Dia e horário atuais do agendamento, no formato AAAA-MM-DDTHH:MM, "
    "exatamente como vieram no starts_at de buscar_agendamentos "
    "(ex.: 2026-12-11T13:00)."
)

SAME_PHONE_DESCRIPTION = (
    "O mesmo telefone usado em buscar_agendamentos, com DDD, só números."
)

tools = [
    {
        "type": "function",
        "name": "listar_horarios",
        "strict": True,
        "description": (
            "Lista os horários livres de um serviço em um dia. "
            "Use sempre antes de oferecer qualquer horário ao paciente; nunca ofereça "
            "um horário que não veio desta ferramenta. "
            "Devolve os horários no formato HH:MM. Se a lista vier vazia, não há vaga "
            "nesse dia: diga isso ao paciente e ofereça procurar em outro dia."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "service_name": {
                    "type": "string",
                    "enum": SERVICES,
                    "description": SERVICE_DESCRIPTION,
                },
                "day": {
                    "type": "string",
                    "description": (
                        "Dia desejado, no formato AAAA-MM-DD (ex.: 2026-12-07). "
                        "Se o paciente disser 'amanhã' ou 'segunda', calcule a data a "
                        "partir da data de hoje informada nas instruções."
                    ),
                },
            },
            "required": ["service_name", "day"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "agendar",
        "strict": True,
        "description": (
            "Marca um horário para o paciente. "
            "Só use depois de: (1) chamar listar_horarios para esse serviço e dia; "
            "(2) o paciente escolher um dos horários que vieram de lá; "
            "(3) o paciente confirmar serviço, dia, horário, nome e telefone. "
            "Devolve o horário gravado. Depois de agendar, repita "
            "para o paciente o serviço, o dia e o horário que foram gravados."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "service_name": {
                    "type": "string",
                    "enum": SERVICES,
                    "description": SERVICE_DESCRIPTION,
                },
                "starts_at": {
                    "type": "string",
                    "description": (
                        "Dia e horário escolhidos, no formato AAAA-MM-DDTHH:MM "
                        "(ex.: 2026-12-07T09:00). Tem que ser um dos horários que "
                        "listar_horarios devolveu para esse dia."
                    ),
                },
                "patient_name": {
                    "type": "string",
                    "description": (
                        "Nome do paciente, como ele disse. "
                        "Se ainda não disse, pergunte; nunca invente."
                    ),
                },
                "patient_phone": {
                    "type": "string",
                    "description": PHONE_DESCRIPTION,
                },
            },
            "required": ["service_name", "starts_at", "patient_name", "patient_phone"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "buscar_agendamentos",
        "strict": True,
        "description": (
            "Busca os agendamentos futuros de um telefone. "
            "Use quando o paciente perguntar pelos agendamentos dele e sempre antes de "
            "cancelar ou remarcar, porque é daqui que vem o starts_at que identifica "
            "o agendamento. "
            "Devolve uma lista com o serviço e o dia/horário (starts_at) de cada um. "
            "Lista vazia: não há nada marcado nesse número; confirme o telefone com o "
            "paciente."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "patient_phone": {
                    "type": "string",
                    "description": PHONE_DESCRIPTION,
                },
            },
            "required": ["patient_phone"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "cancelar",
        "strict": True,
        "description": (
            "Cancela um agendamento. "
            "Só use com um starts_at que veio de buscar_agendamentos; nunca invente. "
            "Se o paciente tiver mais de um agendamento, pergunte qual (pelo dia e serviço). "
            "Antes de chamar, confirme com o paciente, por exemplo: 'Posso cancelar a sua "
            "consulta de segunda, 07/12, às 9h?'. Depois, avise que foi cancelado. "
            # Achado do roteiro 2: para remarcar, a LLM chamou cancelar e agendar
            # na mesma rodada. Esta frase manda ela para a ferramenta certa.
            "Se o paciente quiser só trocar o dia ou o horário, não cancele: use remarcar."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "starts_at": {
                    "type": "string",
                    "description": CURRENT_STARTS_AT_DESCRIPTION,
                },
                "patient_phone": {
                    "type": "string",
                    "description": SAME_PHONE_DESCRIPTION,
                },
            },
            "required": ["starts_at", "patient_phone"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "remarcar",
        "strict": True,
        "description": (
            # 1. o que faz
            "Muda um agendamento para outro dia ou horário, mantendo o mesmo serviço, "
            "numa operação só: ou troca tudo, ou nada muda. "
            # 2. quando usar e quando não
            "Só use quando o paciente quer trocar o dia ou o horário de algo que já está "
            "marcado; nunca use cancelar e depois agendar para isso. Se ele quiser trocar "
            "o serviço, não é esta ferramenta. "
            # 3. o que precisa acontecer antes
            "Antes de chamar: (1) pegue o starts_at do agendamento em buscar_agendamentos; "
            "(2) chame listar_horarios para o serviço desse agendamento e o novo dia; "
            "(3) o paciente escolhe um dos horários que vieram de lá; "
            "(4) confirme o antigo e o novo, por exemplo: 'Posso passar a sua consulta "
            "de sexta, 11/12, às 13h, para segunda, 14/12, às 9h?'. "
            # 4. o que volta e o que fazer com isso. A LLM não lê o nosso código:
            # se ninguém contar que a transação desfaz tudo, ela pode dizer ao
            # paciente que ele ficou sem horário nenhum.
            "Devolve o novo horário gravado (starts_at): repita para o paciente "
            "o serviço, o dia e o horário novos. Se der erro de horário indisponível, "
            "o agendamento antigo continua marcado como estava: diga isso ao paciente "
            "e ofereça outro horário."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "starts_at": {
                    "type": "string",
                    "description": CURRENT_STARTS_AT_DESCRIPTION,
                },
                "patient_phone": {
                    "type": "string",
                    "description": SAME_PHONE_DESCRIPTION,
                },

                "new_starts_at": {
                    "type": "string",
                    "description": (
                        "Novo dia e horário, no formato AAAA-MM-DDTHH:MM "
                        "(ex.: 2026-12-14T09:00). Tem que ser um dos horários que "
                        "listar_horarios devolveu para o serviço desse agendamento."
                    ),
                },
            },
            "required": ["starts_at", "patient_phone", "new_starts_at"],
            "additionalProperties": False,
        },
    },
]
