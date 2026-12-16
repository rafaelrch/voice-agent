const API_URL = process.env.NEXT_PUBLIC_API_URL;

export type LatencyStat = {
  n: number;
  median: number | null;
  p90: number | null;
  max: number | null;
};

export type ToolStat = {
  name: string;
  calls: number;
  errors: number;
  error_rate: number | null;
  error_types: Record<string, number>;
};

export type DayStat = {
  day: string;
  calls: number;
  cost_cents: number | null;
  tool_calls: number;
  tool_errors: number;
  e2e_latency_median: number | null;
};

export type Stats = {
  period: { days: number; since: string; until: string };
  calls: { total: number; finished: number; unfinished: number; text_chats: number };
  latency: {
    unit: "s";
    e2e_latency: LatencyStat;
    end_of_turn_delay: LatencyStat;
    llm_node_ttft: LatencyStat;
    tts_node_ttfb: LatencyStat;
  };
  cost: {
    currency: "USD";
    unit: string;
    priced_calls: number;
    total_cents: number;
    minutes: number;
    per_minute_cents: number | null;
  };
  tools: { calls: number; errors: number; error_rate: number | null; by_tool: ToolStat[] };
  daily: DayStat[];
};

export type ConversationSummary = {
  id: string;
  room_name: string;
  started_at: string;
  ended_at: string | null;
  duration_s: number | null;
  cost_cents: number | null;
  message_count: number;
};

export type Message = {
  role: "user" | "assistant" | "tool";
  content: string;
  created_at: string;
};

export type Transcript = {
  id: string;
  room_name: string;
  started_at: string;
  ended_at: string | null;
  messages: Message[];
};

// "booked" e "canceled" são os únicos que o banco aceita (check na tabela appointments).
export type AppointmentStatus = "booked" | "canceled";

export type Appointment = {
  id: string;
  patient_name: string;
  patient_phone: string;
  service: string;
  starts_at: string;
  ends_at: string;
  status: AppointmentStatus;
};

export type DayAgenda = {
  day: string;
  appointments: Appointment[];
};

export type AdminErrorKind =
  | "wrong-key"
  | "read-disabled"
  | "database-down"
  | "not-found"
  | "bad-request"
  | "network"
  | "no-api-url"
  | "unexpected";

export class AdminError extends Error {
  constructor(readonly kind: AdminErrorKind) {
    super(kind);
    this.name = "AdminError";
  }
}

export const ADMIN_ERROR_MESSAGES: Record<AdminErrorKind, string> = {
  "wrong-key": "Chave de admin errada. Confira e cole de novo.",
  "read-disabled": "A leitura está desligada no servidor: a ADMIN_API_KEY não foi configurada na API.",
  "database-down": "O banco está indisponível agora. Tente de novo em instantes.",
  "not-found": "Conversa não encontrada. Ela pode ter sido apagada pela regra dos 90 dias.",
  "bad-request": "Pedido inválido para a API.",
  network:
    "Não foi possível falar com a API. Confira se ela está no ar e se este endereço está liberado no CORS (ALLOWED_ORIGINS).",
  "no-api-url": "NEXT_PUBLIC_API_URL não está definida no build do frontend.",
  unexpected: "A API respondeu com um erro inesperado. Tente de novo.",
};

async function errorKind(response: Response): Promise<AdminErrorKind> {
  switch (response.status) {
    case 401:
      return "wrong-key";
    case 404:
      return "not-found";
    case 422:
      return "bad-request";
    case 503: {
      const body: unknown = await response.json().catch(() => null);
      const detail =
        body && typeof body === "object" && "detail" in body ? String(body.detail) : "";
      return detail.startsWith("leitura desligada") ? "read-disabled" : "database-down";
    }
    default:
      return "unexpected";
  }
}

async function adminGet<T>(path: string, key: string, signal?: AbortSignal): Promise<T> {
  if (!API_URL) {
    throw new AdminError("no-api-url");
  }

  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      headers: { "X-Admin-Key": key },
      cache: "no-store",
      signal,
    });
  } catch (error) {
    if (signal?.aborted) {
      throw error;
    }
    throw new AdminError("network");
  }

  if (!response.ok) {
    throw new AdminError(await errorKind(response));
  }
  return (await response.json()) as T;
}

export function fetchStats(key: string, days: number, signal?: AbortSignal): Promise<Stats> {
  return adminGet<Stats>(`/admin/stats?days=${days}`, key, signal);
}

export async function fetchConversations(
  key: string,
  signal?: AbortSignal,
): Promise<ConversationSummary[]> {
  const body = await adminGet<{ conversations: ConversationSummary[] }>(
    "/admin/conversations?limit=50",
    key,
    signal,
  );
  return body.conversations;
}

export function fetchTranscript(key: string, id: string, signal?: AbortSignal): Promise<Transcript> {
  return adminGet<Transcript>(`/admin/conversations/${encodeURIComponent(id)}`, key, signal);
}

// day no formato AAAA-MM-DD, já no fuso da clínica. A API devolve os horários
// com o offset de Brasília e ordenados pelo início.
export function fetchAgenda(key: string, day: string, signal?: AbortSignal): Promise<DayAgenda> {
  return adminGet<DayAgenda>(`/admin/appointments?day=${encodeURIComponent(day)}`, key, signal);
}

export function toAdminError(error: unknown): AdminErrorKind {
  return error instanceof AdminError ? error.kind : "unexpected";
}
