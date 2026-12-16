"use client";

import { useRef, useState } from "react";

import {
  ADMIN_ERROR_MESSAGES,
  fetchTranscript,
  toAdminError,
  type AdminErrorKind,
  type ConversationSummary,
  type Message,
  type Transcript,
} from "@/components/admin/admin-api";
import { formatCents, formatDateTime, formatDuration, formatInteger } from "@/components/admin/format";
import { cn } from "@/lib/utils";

type ConversationBrowserProps = {
  adminKey: string;
  conversations: ConversationSummary[];
  onWrongKey: () => void;
};

const ROLE_LABELS: Record<Message["role"], string> = {
  user: "Paciente",
  assistant: "Recepcionista",
  tool: "Ferramenta",
};

function channel(roomName: string): string {
  return roomName === "terminal" ? "Terminal" : "Voz";
}

export function ConversationBrowser({ adminKey, conversations, onWrongKey }: ConversationBrowserProps) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [transcript, setTranscript] = useState<Transcript | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<AdminErrorKind | null>(null);
  const requestRef = useRef<AbortController | null>(null);

  async function handleSelect(id: string) {
    requestRef.current?.abort();
    const request = new AbortController();
    requestRef.current = request;
    setSelectedId(id);
    setTranscript(null);
    setError(null);
    setLoading(true);

    try {
      const next = await fetchTranscript(adminKey, id, request.signal);
      setTranscript(next);
    } catch (loadError) {
      if (request.signal.aborted) {
        return;
      }
      const kind = toAdminError(loadError);
      if (kind === "wrong-key") {
        onWrongKey();
        return;
      }
      setError(kind);
    } finally {
      if (requestRef.current === request) {
        setLoading(false);
      }
    }
  }

  return (
    <section aria-labelledby="conversations-title" className="flex flex-col gap-3">
      <h2 id="conversations-title" className="text-lg font-semibold">
        Conversas recentes
      </h2>
      <div className="grid gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        {conversations.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nenhuma conversa gravada.</p>
        ) : (
          <ul className="flex max-h-[32rem] flex-col overflow-y-auto rounded-xl border">
            {conversations.map((conversation) => (
              <li key={conversation.id} className="border-b last:border-b-0">
                <button
                  type="button"
                  onClick={() => handleSelect(conversation.id)}
                  aria-current={conversation.id === selectedId}
                  className={cn(
                    "flex w-full flex-col gap-0.5 px-3 py-2 text-left text-sm outline-none hover:bg-muted focus-visible:bg-muted",
                    conversation.id === selectedId && "bg-muted",
                  )}
                >
                  <span className="font-medium">
                    {formatDateTime(conversation.started_at)} · {channel(conversation.room_name)}
                  </span>
                  <span className="text-xs text-muted-foreground">
                    {conversation.ended_at ? formatDuration(conversation.duration_s) : "Não fechou"} ·{" "}
                    {formatCents(conversation.cost_cents)} · {formatInteger(conversation.message_count)} mensagens
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}

        <div aria-live="polite" className="min-h-48 rounded-xl border p-4">
          {selectedId === null && (
            <p className="text-sm text-muted-foreground">Escolha uma conversa para ver a transcrição.</p>
          )}
          {loading && <p className="text-sm text-muted-foreground">Carregando a transcrição…</p>}
          {error && (
            <p role="alert" className="text-sm text-destructive">
              {ADMIN_ERROR_MESSAGES[error]}
            </p>
          )}
          {transcript && <TranscriptView transcript={transcript} />}
        </div>
      </div>
    </section>
  );
}

function TranscriptView({ transcript }: { transcript: Transcript }) {
  return (
    <div className="flex flex-col gap-3">
      <header className="flex flex-col gap-0.5">
        <p className="text-sm font-medium">
          {formatDateTime(transcript.started_at)} · {channel(transcript.room_name)}
        </p>
        <p className="text-xs text-muted-foreground">
          {transcript.ended_at ? `Encerrada às ${formatDateTime(transcript.ended_at)}` : "A conversa não fechou"} ·
          Contém dados de paciente: não copie para fora do painel.
        </p>
      </header>
      {transcript.messages.length === 0 ? (
        <p className="text-sm text-muted-foreground">Sem mensagens gravadas.</p>
      ) : (
        <ol className="flex flex-col gap-3">
          {transcript.messages.map((message, index) => (
            <TranscriptLine key={`${message.created_at}-${index}`} message={message} />
          ))}
        </ol>
      )}
    </div>
  );
}

function TranscriptLine({ message }: { message: Message }) {
  if (message.role === "tool") {
    const tool = parseToolMessage(message.content);
    return (
      <li className="rounded-lg border border-dashed px-3 py-2 text-xs">
        <span className="font-medium">{ROLE_LABELS.tool}</span>{" "}
        <span className="font-mono">{tool.name}</span> → {tool.outcome}
        <details className="mt-1 text-muted-foreground">
          <summary className="cursor-pointer">Argumentos e resposta</summary>
          <pre className="mt-1 overflow-x-auto font-mono whitespace-pre-wrap break-words">{tool.details}</pre>
        </details>
      </li>
    );
  }

  return (
    <li
      className={cn(
        "max-w-[85%] rounded-lg px-3 py-2 text-sm",
        message.role === "user" ? "self-end bg-primary text-primary-foreground" : "self-start bg-muted",
      )}
    >
      <span className="block text-xs font-medium opacity-70">{ROLE_LABELS[message.role] ?? message.role}</span>
      {message.content}
    </li>
  );
}

type ParsedTool = { name: string; outcome: string; details: string };

function parseJson(text: unknown): unknown {
  if (typeof text !== "string") {
    return text;
  }
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function parseToolMessage(content: string): ParsedTool {
  const record = parseJson(content);
  if (!isRecord(record)) {
    return { name: "?", outcome: "registro ilegível", details: content };
  }

  const output = parseJson(record.output);
  let outcome = "erro inesperado";
  if (isRecord(output)) {
    outcome = output.status === "error" ? `erro ${String(output.error_type ?? "")}`.trim() : "ok";
  }

  const details = JSON.stringify(
    { argumentos: parseJson(record.arguments), resposta: output },
    null,
    2,
  );
  return { name: typeof record.name === "string" ? record.name : "?", outcome, details };
}
