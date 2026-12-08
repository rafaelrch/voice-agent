from datetime import datetime
from typing import Any
import psycopg
import json

from voice_agent.domain.business_hours import CLINIC_TZ
from ..tools.schemas import tools
from ..tools.handlers import run_tool
from livekit.agents import function_tool, RunContext


def build_tools(
    conn: psycopg.AsyncConnection
) -> list[dict[str, Any]]:

    list_tools = []
    
    for tool in tools: 
        raw_schema = tool

        async def handler(raw_arguments: dict[str, object], context: RunContext):
            raw_arguments_text = json.dumps(raw_arguments)
            now = datetime.now(CLINIC_TZ)
            result = await run_tool(
                conn=conn,
                tool_name=context.function_call.name,
                arguments=raw_arguments_text,
                now=now
            )
            return result
        list_tools.append(function_tool(handler, raw_schema=raw_schema))
    return list_tools
