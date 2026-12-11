import asyncio
import json
import logging
from collections.abc import Coroutine, Sequence
from typing import Any
from uuid import UUID

import psycopg
from livekit.agents import ConversationItemAddedEvent, FunctionToolsExecutedEvent
from livekit.agents.metrics import ModelUsage

from ..db.conversations import add_message, create_conversation, finish_conversation
from .call_metrics import build_metrics, turn_metrics
from .cost import PRICES, compute_cost_cents

logger = logging.getLogger(__name__)


class ConversationRecorder:
    def __init__(self) -> None:
        self.conn: psycopg.AsyncConnection | None = None
        self.conversation_id: UUID | None = None
        self.pending: set[asyncio.Task] = set()
        self.turns: list[dict[str, Any]] = []

    async def start(self, database_url: str, room_name: str) -> None:
        try:
            self.conn = await psycopg.AsyncConnection.connect(database_url, autocommit=True)
            self.conversation_id = await create_conversation(self.conn, room_name)
        except psycopg.Error as error:
            logger.warning("gravação desligada nesta ligação: %s", type(error).__name__)
            if self.conn is not None:
                await self.conn.close()
                self.conn = None

    async def _save(self, coro: Coroutine[Any, Any, None]) -> None:
        try:
            await coro
        except psycopg.Error as error:
            logger.warning("não gravei: %s", type(error).__name__)

    def _schedule(self, coro: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(self._save(coro))
        self.pending.add(task)
        task.add_done_callback(self.pending.discard)

    def on_item_added(self, ev: ConversationItemAddedEvent) -> None:
        if self.conversation_id is None:
            return
        item = ev.item
        if item.type != "message" or item.role not in ("user", "assistant"):
            return
        turn = turn_metrics(item.role, item.metrics)
        if turn is not None:
            self.turns.append(turn)
        text = item.text_content
        if not text:
            return
        self._schedule(add_message(self.conn, self.conversation_id, item.role, text))

    def on_tools_executed(self, ev: FunctionToolsExecutedEvent) -> None:
        if self.conversation_id is None:
            return
        for call, output in ev.zipped():
            content = json.dumps(
                {"name": call.name, "arguments": call.arguments, "output": output.output},
                ensure_ascii=False,
            )
            self._schedule(add_message(self.conn, self.conversation_id, "tool", content))

    async def close(self, model_usage: Sequence[ModelUsage]) -> None:
        if self.conversation_id is None:
            return
        await asyncio.gather(*self.pending)
        cost_cents = compute_cost_cents(model_usage, PRICES)
        metrics = build_metrics(self.turns, model_usage)
        await self._save(
            finish_conversation(self.conn, self.conversation_id, cost_cents, metrics)
        )
        await self.conn.close()
