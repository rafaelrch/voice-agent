"""Números do painel (/admin/stats): latência por fala, custo por minuto e erro de ferramenta.

O SQL só busca as linhas do período; a conta é feita aqui em Python, em funções
puras, porque o volume é pequeno e assim cada regra tem teste sem banco. Nada do
que sai daqui identifica paciente: a linha `tool` traz nome e telefone nos
argumentos, mas só o nome da ferramenta e o tipo do erro são lidos.

Latência: mediana e pior caso de todas as falas do período, nunca a média, nem a
mediana das medianas de cada ligação (ADR #17). Custo: em centavos de dólar, só
das ligações que têm custo e duração; conversa sem `ended_at` (que não fechou),
do terminal ou com modelo sem preço fica de fora da conta.
"""

import json
import math
import re
import statistics
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import psycopg

from voice_agent.domain.business_hours import CLINIC_TZ
from voice_agent.tools.handlers import HANDLERS

LATENCY_KEYS = ("e2e_latency", "end_of_turn_delay", "llm_node_ttft", "tts_node_ttfb")
KNOWN_TOOLS = frozenset(HANDLERS)
OTHER_TOOL = "outra"
UNEXPECTED_ERROR = "UnexpectedError"
UNREADABLE_RECORD = "UnreadableRecord"
ERROR_TYPE_PATTERN = re.compile(r"[A-Za-z]{1,40}")
CENTS_PLACES = Decimal("0.0001")

# (started_at, terminou?, duration_s, cost_cents, é do terminal?, metrics -> 'turns')
CallRow = tuple[datetime, bool, int | None, Decimal | None, bool, Any]
# (started_at da conversa, content da linha tool)
ToolRow = tuple[datetime, str]


async def fetch_call_rows(conn: psycopg.AsyncConnection, since: datetime) -> list[CallRow]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT started_at, ended_at IS NOT NULL, duration_s, cost_cents,
                   room_name = 'terminal', metrics -> 'turns'
                FROM conversations
                WHERE started_at >= %s
                ORDER BY started_at ASC;
            """,
            (since,),
        )
        return await cur.fetchall()


async def fetch_tool_rows(conn: psycopg.AsyncConnection, since: datetime) -> list[ToolRow]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT conversations.started_at, messages.content
                FROM messages
                JOIN conversations
                ON conversations.id = messages.conversation_id
                WHERE messages.role = 'tool' AND conversations.started_at >= %s
                ORDER BY messages.created_at ASC;
            """,
            (since,),
        )
        return await cur.fetchall()


def period_start(days: int, now: datetime) -> datetime:
    """Meia-noite (no fuso da clínica) do primeiro dia: days=1 é só hoje."""
    first_day = now.astimezone(CLINIC_TZ).date() - timedelta(days=days - 1)
    return datetime.combine(first_day, time.min, tzinfo=CLINIC_TZ)


def clinic_day(moment: datetime) -> date:
    return moment.astimezone(CLINIC_TZ).date()


def latency_stat(values: Sequence[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0, "median": None, "p90": None, "max": None}
    return {
        "n": len(values),
        "median": round(statistics.median(values), 3),
        "p90": round(statistics.quantiles(values, n=10, method="inclusive")[8], 3),
        "max": round(max(values), 3),
    }


def turn_values(turns: Any, key: str) -> list[float]:
    if not isinstance(turns, list):
        return []
    values = []
    for turn in turns:
        if not isinstance(turn, Mapping):
            continue
        value = turn.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            values.append(float(value))
    return values


def summarize_latency(rows: Iterable[CallRow]) -> dict[str, Any]:
    collected: dict[str, list[float]] = {key: [] for key in LATENCY_KEYS}
    for *_, turns in rows:
        for key in LATENCY_KEYS:
            collected[key].extend(turn_values(turns, key))
    return {"unit": "s", **{key: latency_stat(values) for key, values in collected.items()}}


def summarize_calls(rows: Sequence[CallRow]) -> dict[str, int]:
    finished = sum(1 for _, ended, *_ in rows if ended)
    return {
        "total": len(rows),
        "finished": finished,
        "unfinished": len(rows) - finished,
        "text_chats": sum(1 for row in rows if row[4]),
    }


def is_priced(row: CallRow) -> bool:
    _, _, duration_s, cost_cents, _, _ = row
    return cost_cents is not None and duration_s is not None and duration_s > 0


def to_cents(value: Decimal) -> float:
    return float(value.quantize(CENTS_PLACES, rounding=ROUND_HALF_UP))


def summarize_cost(rows: Iterable[CallRow]) -> dict[str, Any]:
    priced = [row for row in rows if is_priced(row)]
    total_cents = sum((row[3] for row in priced), Decimal(0))
    total_seconds = sum(row[2] for row in priced)
    per_minute = total_cents * 60 / total_seconds if total_seconds else None
    return {
        "currency": "USD",
        "unit": "centavos de dólar",
        "priced_calls": len(priced),
        "total_cents": to_cents(total_cents),
        "minutes": round(total_seconds / 60, 2),
        "per_minute_cents": to_cents(per_minute) if per_minute is not None else None,
    }


def classify_tool_call(content: str) -> tuple[str, str | None]:
    """Lê uma linha `tool` (ADR #12) e devolve (ferramenta, tipo do erro ou None).

    Erro é o `{"status": "error", ...}` que o run_tool devolve, ou uma saída que não
    é JSON: na voz, o LiveKit troca uma exceção inesperada por um texto fixo.
    """
    try:
        record = json.loads(content)
    except (TypeError, ValueError):
        return OTHER_TOOL, UNREADABLE_RECORD
    if not isinstance(record, dict):
        return OTHER_TOOL, UNREADABLE_RECORD

    name = record.get("name")
    name = name if isinstance(name, str) and name in KNOWN_TOOLS else OTHER_TOOL

    output = record.get("output")
    if isinstance(output, str):
        try:
            output = json.loads(output)
        except ValueError:
            return name, UNEXPECTED_ERROR
    if not isinstance(output, dict):
        return name, UNEXPECTED_ERROR
    if output.get("status") != "error":
        return name, None

    error_type = output.get("error_type")
    if isinstance(error_type, str) and ERROR_TYPE_PATTERN.fullmatch(error_type):
        return name, error_type
    return name, UNEXPECTED_ERROR


def error_rate(errors: int, calls: int) -> float | None:
    return round(errors / calls, 4) if calls else None


def summarize_tools(rows: Iterable[ToolRow]) -> dict[str, Any]:
    calls: Counter[str] = Counter()
    error_types: defaultdict[str, Counter[str]] = defaultdict(Counter)
    for _, content in rows:
        name, error_type = classify_tool_call(content)
        calls[name] += 1
        if error_type is not None:
            error_types[name][error_type] += 1

    by_tool = []
    for name in sorted(calls):
        errors = sum(error_types[name].values())
        by_tool.append(
            {
                "name": name,
                "calls": calls[name],
                "errors": errors,
                "error_rate": error_rate(errors, calls[name]),
                "error_types": dict(error_types[name].most_common()),
            }
        )
    total_calls = sum(calls.values())
    total_errors = sum(tool["errors"] for tool in by_tool)
    return {
        "calls": total_calls,
        "errors": total_errors,
        "error_rate": error_rate(total_errors, total_calls),
        "by_tool": by_tool,
    }


def daily_series(call_rows: Iterable[CallRow], tool_rows: Iterable[ToolRow]) -> list[dict[str, Any]]:
    days: defaultdict[date, dict[str, Any]] = defaultdict(
        lambda: {
            "calls": 0,
            "priced": 0,
            "cost": Decimal(0),
            "tool_calls": 0,
            "tool_errors": 0,
            "e2e": [],
        }
    )
    for row in call_rows:
        day = days[clinic_day(row[0])]
        day["calls"] += 1
        if is_priced(row):
            day["priced"] += 1
            day["cost"] += row[3]
        day["e2e"].extend(turn_values(row[5], "e2e_latency"))
    for started_at, content in tool_rows:
        day = days[clinic_day(started_at)]
        day["tool_calls"] += 1
        if classify_tool_call(content)[1] is not None:
            day["tool_errors"] += 1

    return [
        {
            "day": day,
            "calls": numbers["calls"],
            "cost_cents": to_cents(numbers["cost"]) if numbers["priced"] else None,
            "tool_calls": numbers["tool_calls"],
            "tool_errors": numbers["tool_errors"],
            "e2e_latency_median": latency_stat(numbers["e2e"])["median"],
        }
        for day, numbers in sorted(days.items())
    ]


def build_stats(call_rows: Sequence[CallRow], tool_rows: Sequence[ToolRow]) -> dict[str, Any]:
    return {
        "calls": summarize_calls(call_rows),
        "latency": summarize_latency(call_rows),
        "cost": summarize_cost(call_rows),
        "tools": summarize_tools(tool_rows),
        "daily": daily_series(call_rows, tool_rows),
    }
