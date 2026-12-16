"use client";

import { useEffect, useEffectEvent, useState } from "react";

import {
  ADMIN_ERROR_MESSAGES,
  fetchAgenda,
  toAdminError,
  type AdminErrorKind,
  type Appointment,
  type DayAgenda,
} from "@/components/admin/admin-api";
import {
  formatDay,
  formatInteger,
  formatPhone,
  formatTime,
  formatWeekday,
  shiftDay,
  todayInClinic,
} from "@/components/admin/format";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

type AgendaProps = {
  adminKey: string;
  // Muda quando o painel clica em "Atualizar": a agenda busca o mesmo dia de novo.
  refreshToken: number;
  onWrongKey: () => void;
};

const STATUS_LABELS: Record<string, string> = {
  booked: "Agendado",
  canceled: "Cancelado",
};

const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;

// Guarda a resposta junto com o pedido que a gerou. "Carregando" é derivado de
// a resposta ser de outro pedido, assim o efeito não precisa mexer no estado antes do fetch.
type Result = { request: string; agenda: DayAgenda | null; error: AdminErrorKind | null };

export function Agenda({ adminKey, refreshToken, onWrongKey }: AgendaProps) {
  const [day, setDay] = useState(todayInClinic);
  const [result, setResult] = useState<Result | null>(null);
  const request = `${day}|${refreshToken}`;
  const loading = result?.request !== request;
  // useEffectEvent: chama sempre o onWrongKey mais recente sem refazer a busca
  // quando o painel recria a função.
  const handleWrongKey = useEffectEvent(onWrongKey);

  useEffect(() => {
    // Trocar de dia ou sair da tela cancela o pedido anterior: a resposta velha
    // nunca sobrescreve a do dia que está na tela.
    const controller = new AbortController();
    fetchAgenda(adminKey, day, controller.signal)
      .then((agenda) => setResult({ request, agenda, error: null }))
      .catch((loadError: unknown) => {
        if (controller.signal.aborted) {
          return;
        }
        const kind = toAdminError(loadError);
        if (kind === "wrong-key") {
          handleWrongKey();
          return;
        }
        setResult({ request, agenda: null, error: kind });
      });
    return () => controller.abort();
  }, [adminKey, day, request]);

  function handleDateChange(value: string) {
    // O campo fica vazio quando a pessoa apaga a data; aí mantém o dia anterior.
    if (ISO_DAY.test(value)) {
      setDay(value);
    }
  }

  const today = todayInClinic();
  // Enquanto carrega, mantém a tabela anterior na tela (sem piscar) só se for do mesmo dia.
  const agenda = result?.agenda && result.agenda.day === day ? result.agenda : null;

  return (
    <section aria-labelledby="agenda-title" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="agenda-title" className="text-lg font-semibold">
            Agenda do dia
          </h2>
          <p className="text-sm text-muted-foreground">
            <span className="capitalize">{formatWeekday(day)}</span>, {formatDay(day)}
            {day === today && " · hoje"}
            {agenda && ` · ${summary(agenda.appointments)}`}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" onClick={() => setDay(shiftDay(day, -1))} aria-label="Dia anterior">
            ‹
          </Button>
          <label htmlFor="agenda-day" className="sr-only">
            Dia
          </label>
          <input
            id="agenda-day"
            type="date"
            value={day}
            onChange={(event) => handleDateChange(event.target.value)}
            className="h-8 rounded-lg border bg-background px-2 text-sm"
          />
          <Button variant="outline" onClick={() => setDay(shiftDay(day, 1))} aria-label="Próximo dia">
            ›
          </Button>
          <Button variant="ghost" onClick={() => setDay(today)} disabled={day === today}>
            Hoje
          </Button>
        </div>
      </div>

      <div aria-live="polite" aria-busy={loading}>
        {!loading && result?.error && (
          <p role="alert" className="text-sm text-destructive">
            {ADMIN_ERROR_MESSAGES[result.error]}
          </p>
        )}
        {loading && !agenda && <p className="text-sm text-muted-foreground">Carregando a agenda…</p>}
        {agenda &&
          (agenda.appointments.length === 0 ? (
            <p className="text-sm text-muted-foreground">Nenhum agendamento neste dia.</p>
          ) : (
            <AppointmentTable appointments={agenda.appointments} />
          ))}
      </div>
    </section>
  );
}

function summary(appointments: Appointment[]): string {
  const canceled = appointments.filter((appointment) => appointment.status === "canceled").length;
  const booked = appointments.length - canceled;
  const parts = [`${formatInteger(booked)} ${booked === 1 ? "agendado" : "agendados"}`];
  if (canceled > 0) {
    parts.push(`${formatInteger(canceled)} ${canceled === 1 ? "cancelado" : "cancelados"}`);
  }
  return parts.join(" · ");
}

function AppointmentTable({ appointments }: { appointments: Appointment[] }) {
  return (
    <div className="overflow-x-auto rounded-xl border">
      <table className="w-full text-sm">
        <thead className="bg-muted/50 text-left text-muted-foreground">
          <tr>
            <th className="px-3 py-2 font-medium">Horário</th>
            <th className="px-3 py-2 font-medium">Serviço</th>
            <th className="px-3 py-2 font-medium">Paciente</th>
            <th className="px-3 py-2 font-medium">Telefone</th>
            <th className="px-3 py-2 font-medium">Status</th>
          </tr>
        </thead>
        <tbody>
          {appointments.map((appointment) => {
            const canceled = appointment.status === "canceled";
            return (
              <tr key={appointment.id} className={cn("border-t", canceled && "text-muted-foreground")}>
                <td className={cn("px-3 py-2 whitespace-nowrap tabular-nums", canceled && "line-through")}>
                  {formatTime(appointment.starts_at)}–{formatTime(appointment.ends_at)}
                </td>
                <td className="px-3 py-2">{appointment.service}</td>
                <td className="px-3 py-2">{appointment.patient_name}</td>
                <td className="px-3 py-2 whitespace-nowrap tabular-nums">{formatPhone(appointment.patient_phone)}</td>
                <td className="px-3 py-2">
                  <span
                    className={cn(
                      "inline-flex rounded-full px-2 py-0.5 text-xs font-medium",
                      canceled ? "bg-muted text-muted-foreground" : "bg-primary/10 text-primary",
                    )}
                  >
                    {STATUS_LABELS[appointment.status] ?? appointment.status}
                  </span>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
