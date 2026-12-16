import type { ReactNode } from "react";

import type { Stats } from "@/components/admin/admin-api";
import {
  formatCents,
  formatDay,
  formatInteger,
  formatMinutes,
  formatPercent,
  formatSeconds,
} from "@/components/admin/format";

type StatCardProps = {
  label: string;
  value: string;
  children: ReactNode;
};

function StatCard({ label, value, children }: StatCardProps) {
  return (
    <div className="flex flex-col gap-1 rounded-xl border bg-card p-4 text-card-foreground">
      <h3 className="text-sm text-muted-foreground">{label}</h3>
      <p className="text-2xl font-semibold">{value}</p>
      <div className="flex flex-col gap-0.5 text-xs text-muted-foreground">{children}</div>
    </div>
  );
}

export function StatCards({ stats }: { stats: Stats }) {
  const { calls, latency, cost, tools } = stats;
  const e2e = latency.e2e_latency;

  return (
    <section aria-label="Resumo" className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
      <StatCard label="Chamadas" value={formatInteger(calls.total)}>
        <p>
          {formatInteger(calls.finished)} encerradas · {formatInteger(calls.unfinished)} sem fechar
        </p>
        {calls.text_chats > 0 && <p>{formatInteger(calls.text_chats)} delas pelo terminal (texto)</p>}
      </StatCard>

      <StatCard label="Latência por fala (mediana)" value={formatSeconds(e2e.median)}>
        {e2e.n === 0 ? (
          <p>Nenhuma fala de voz medida no período.</p>
        ) : (
          <>
            <p>
              Pior caso {formatSeconds(e2e.max)} · p90 {formatSeconds(e2e.p90)} · {formatInteger(e2e.n)}{" "}
              {e2e.n === 1 ? "fala" : "falas"}
            </p>
            <p>
              Fim de turno {formatSeconds(latency.end_of_turn_delay.median)} · LLM{" "}
              {formatSeconds(latency.llm_node_ttft.median)} · voz {formatSeconds(latency.tts_node_ttfb.median)}
            </p>
          </>
        )}
        <p>Mediana e pior caso, nunca a média.</p>
      </StatCard>

      <StatCard label="Custo por minuto" value={formatCents(cost.per_minute_cents)}>
        {cost.priced_calls === 0 ? (
          <p>Nenhuma ligação com custo no período.</p>
        ) : (
          <p>
            {formatCents(cost.total_cents)} em {formatMinutes(cost.minutes)} ({formatInteger(cost.priced_calls)}{" "}
            {cost.priced_calls === 1 ? "ligação" : "ligações"})
          </p>
        )}
        <p>Centavos de dólar (USD): fala, LLM e voz a preço de tabela, sem o LiveKit.</p>
      </StatCard>

      <StatCard label="Erro de ferramentas" value={formatPercent(tools.error_rate)}>
        {tools.calls === 0 ? (
          <p>Nenhuma ferramenta usada no período.</p>
        ) : (
          <p>
            {formatInteger(tools.errors)} de {formatInteger(tools.calls)} chamadas de ferramenta
          </p>
        )}
      </StatCard>
    </section>
  );
}

export function ToolTable({ stats }: { stats: Stats }) {
  const { by_tool } = stats.tools;

  return (
    <section aria-labelledby="tools-title" className="flex flex-col gap-3">
      <h2 id="tools-title" className="text-lg font-semibold">
        Ferramentas
      </h2>
      {by_tool.length === 0 ? (
        <p className="text-sm text-muted-foreground">Nenhuma ferramenta usada no período.</p>
      ) : (
        <div className="overflow-x-auto rounded-xl border">
          <table className="w-full text-sm">
            <thead className="bg-muted/50 text-left text-muted-foreground">
              <tr>
                <th className="px-3 py-2 font-medium">Ferramenta</th>
                <th className="px-3 py-2 text-right font-medium">Chamadas</th>
                <th className="px-3 py-2 text-right font-medium">Erros</th>
                <th className="px-3 py-2 text-right font-medium">Taxa</th>
                <th className="px-3 py-2 font-medium">Tipos de erro</th>
              </tr>
            </thead>
            <tbody>
              {by_tool.map((tool) => (
                <tr key={tool.name} className="border-t">
                  <td className="px-3 py-2 font-mono text-xs">{tool.name}</td>
                  <td className="px-3 py-2 text-right whitespace-nowrap tabular-nums">{formatInteger(tool.calls)}</td>
                  <td className="px-3 py-2 text-right whitespace-nowrap tabular-nums">{formatInteger(tool.errors)}</td>
                  <td className="px-3 py-2 text-right whitespace-nowrap tabular-nums">{formatPercent(tool.error_rate)}</td>
                  <td className="px-3 py-2 text-xs text-muted-foreground">
                    {Object.entries(tool.error_types)
                      .map(([type, count]) => `${type} (${count})`)
                      .join(", ") || "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function DailyTable({ stats }: { stats: Stats }) {
  const days = [...stats.daily].reverse();

  return (
    <section aria-labelledby="daily-title" className="flex flex-col gap-3">
      <h2 id="daily-title" className="text-lg font-semibold">
        Por dia
      </h2>
      {days.length === 0 ? (
        <p className="text-sm text-muted-foreground">Nenhuma conversa no período.</p>
      ) : (
        <div className="overflow-x-auto rounded-xl border">
          <table className="w-full text-sm">
            <thead className="bg-muted/50 text-left text-muted-foreground">
              <tr>
                <th className="px-3 py-2 font-medium">Dia</th>
                <th className="px-3 py-2 text-right font-medium">Conversas</th>
                <th className="px-3 py-2 text-right font-medium">Custo</th>
                <th className="px-3 py-2 text-right font-medium">Latência (mediana)</th>
                <th className="px-3 py-2 text-right font-medium">Ferramentas (erros)</th>
              </tr>
            </thead>
            <tbody>
              {days.map((day) => (
                <tr key={day.day} className="border-t">
                  <td className="px-3 py-2 tabular-nums">{formatDay(day.day)}</td>
                  <td className="px-3 py-2 text-right whitespace-nowrap tabular-nums">{formatInteger(day.calls)}</td>
                  <td className="px-3 py-2 text-right whitespace-nowrap tabular-nums">{formatCents(day.cost_cents)}</td>
                  <td className="px-3 py-2 text-right whitespace-nowrap tabular-nums">{formatSeconds(day.e2e_latency_median)}</td>
                  <td className="px-3 py-2 text-right whitespace-nowrap tabular-nums">
                    {formatInteger(day.tool_calls)} ({formatInteger(day.tool_errors)})
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
