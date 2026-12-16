"use client";

import { useRef, useState, type FormEvent } from "react";

import {
  ADMIN_ERROR_MESSAGES,
  fetchConversations,
  fetchStats,
  toAdminError,
  type AdminErrorKind,
  type ConversationSummary,
  type Stats,
} from "@/components/admin/admin-api";
import { Agenda } from "@/components/admin/agenda";
import { ConversationBrowser } from "@/components/admin/conversation-browser";
import { DailyTable, StatCards, ToolTable } from "@/components/admin/stats-overview";
import { Button } from "@/components/ui/button";

const PERIODS = [7, 30, 90];
const DEFAULT_PERIOD = 30;

// A chave fica só neste estado do React: nada de localStorage, sessionStorage ou
// cookie. Recarregar a página ou clicar em "Sair" esquece a chave.
export function AdminPanel() {
  const [adminKey, setAdminKey] = useState<string | null>(null);
  const [days, setDays] = useState(DEFAULT_PERIOD);
  const [stats, setStats] = useState<Stats | null>(null);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<AdminErrorKind | null>(null);
  // A agenda busca os próprios dados (tem o seletor de dia); este contador só
  // avisa que o "Atualizar" foi clicado.
  const [agendaRefresh, setAgendaRefresh] = useState(0);
  const requestRef = useRef<AbortController | null>(null);

  function forget(reason: AdminErrorKind | null) {
    requestRef.current?.abort();
    setAdminKey(null);
    setStats(null);
    setConversations([]);
    setLoading(false);
    setError(reason);
  }

  async function load(key: string, period: number) {
    requestRef.current?.abort();
    const request = new AbortController();
    requestRef.current = request;
    setLoading(true);
    setError(null);

    try {
      const [nextStats, nextConversations] = await Promise.all([
        fetchStats(key, period, request.signal),
        fetchConversations(key, request.signal),
      ]);
      setAdminKey(key);
      setStats(nextStats);
      setConversations(nextConversations);
    } catch (loadError) {
      if (request.signal.aborted) {
        return;
      }
      const kind = toAdminError(loadError);
      if (kind === "wrong-key") {
        forget(kind);
        return;
      }
      setError(kind);
    } finally {
      if (requestRef.current === request) {
        setLoading(false);
      }
    }
  }

  function handlePeriodChange(period: number) {
    setDays(period);
    if (adminKey) {
      void load(adminKey, period);
    }
  }

  function handleRefresh(key: string) {
    setAgendaRefresh((count) => count + 1);
    void load(key, days);
  }

  if (adminKey === null || stats === null) {
    return <KeyForm loading={loading} error={error} onSubmit={(key) => load(key, days)} />;
  }

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-8 px-6 py-10">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">Painel da recepcionista</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Números dos últimos {days} dias, contando hoje (horário de Brasília). Os números não trazem
            dado de paciente; as transcrições trazem.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <label htmlFor="period" className="text-sm text-muted-foreground">
            Período
          </label>
          <select
            id="period"
            value={days}
            onChange={(event) => handlePeriodChange(Number(event.target.value))}
            disabled={loading}
            className="h-8 rounded-lg border bg-background px-2 text-sm"
          >
            {PERIODS.map((period) => (
              <option key={period} value={period}>
                {period} dias
              </option>
            ))}
          </select>
          <Button variant="outline" onClick={() => handleRefresh(adminKey)} disabled={loading}>
            {loading ? "Atualizando…" : "Atualizar"}
          </Button>
          <Button variant="ghost" onClick={() => forget(null)}>
            Sair
          </Button>
        </div>
      </header>

      {error && (
        <p role="alert" className="text-sm text-destructive">
          {ADMIN_ERROR_MESSAGES[error]}
        </p>
      )}

      <Agenda adminKey={adminKey} refreshToken={agendaRefresh} onWrongKey={() => forget("wrong-key")} />
      <StatCards stats={stats} />
      <div className="grid gap-8 lg:grid-cols-2">
        <ToolTable stats={stats} />
        <DailyTable stats={stats} />
      </div>
      <ConversationBrowser
        adminKey={adminKey}
        conversations={conversations}
        onWrongKey={() => forget("wrong-key")}
      />
    </div>
  );
}

type KeyFormProps = {
  loading: boolean;
  error: AdminErrorKind | null;
  onSubmit: (key: string) => void;
};

function KeyForm({ loading, error, onSubmit }: KeyFormProps) {
  const [value, setValue] = useState("");

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const key = value.trim();
    if (key) {
      onSubmit(key);
    }
  }

  // Sem "name" no campo e com method="post": se o formulário for enviado antes de o
  // JavaScript carregar, a chave não vai parar na URL nem no histórico.
  return (
    <div className="mx-auto flex w-full max-w-sm flex-col gap-6 px-6 py-16">
      <header className="text-center">
        <h1 className="text-2xl font-semibold">Painel da recepcionista</h1>
        <p className="mt-2 text-sm text-muted-foreground">
          Cole a chave de admin para ver os números e as conversas. Ela fica só nesta aba e some ao
          recarregar a página.
        </p>
      </header>
      <form method="post" onSubmit={handleSubmit} className="flex flex-col gap-3">
        <label htmlFor="admin-key" className="text-sm font-medium">
          Chave de admin
        </label>
        <input
          id="admin-key"
          type="password"
          autoComplete="off"
          spellCheck={false}
          value={value}
          onChange={(event) => setValue(event.target.value)}
          aria-invalid={error === "wrong-key"}
          aria-describedby={error ? "admin-key-error" : undefined}
          className="h-9 rounded-lg border bg-background px-3 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 aria-invalid:border-destructive"
        />
        {error && (
          <p id="admin-key-error" role="alert" className="text-sm text-destructive">
            {ADMIN_ERROR_MESSAGES[error]}
          </p>
        )}
        <Button type="submit" size="lg" disabled={loading || value.trim() === ""}>
          {loading ? "Entrando…" : "Entrar"}
        </Button>
      </form>
    </div>
  );
}
