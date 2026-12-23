import json


def tool_calls(result) -> list[tuple[str, dict]]:
    """O que o agente FEZ neste turno: [(ferramenta, argumentos), ...]"""
    return [
        (event.item.name, json.loads(event.item.arguments))
        for event in result.events
        if event.type == "function_call"
    ]


def tool_names(result) -> list[str]:
    return [name for name, _ in tool_calls(result)]
