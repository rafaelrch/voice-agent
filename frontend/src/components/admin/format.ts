const CLINIC_TIME_ZONE = "America/Sao_Paulo";

const seconds = new Intl.NumberFormat("pt-BR", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const cents = new Intl.NumberFormat("pt-BR", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 4,
});
const percent = new Intl.NumberFormat("pt-BR", {
  style: "percent",
  maximumFractionDigits: 1,
});
const integer = new Intl.NumberFormat("pt-BR");
const dateTime = new Intl.DateTimeFormat("pt-BR", {
  timeZone: CLINIC_TIME_ZONE,
  dateStyle: "short",
  timeStyle: "short",
});

const timeOfDay = new Intl.DateTimeFormat("pt-BR", {
  timeZone: CLINIC_TIME_ZONE,
  hour: "2-digit",
  minute: "2-digit",
});
// en-CA formata a data como AAAA-MM-DD, o mesmo formato do <input type="date"> e da API.
const isoDayInClinic = new Intl.DateTimeFormat("en-CA", {
  timeZone: CLINIC_TIME_ZONE,
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});
const weekday = new Intl.DateTimeFormat("pt-BR", { timeZone: "UTC", weekday: "long" });

export const EMPTY = "—";

export function formatSeconds(value: number | null): string {
  return value === null ? EMPTY : `${seconds.format(value)}\u00a0s`;
}

export function formatCents(value: number | null): string {
  return value === null ? EMPTY : `${cents.format(value)}\u00a0¢`;
}

export function formatPercent(value: number | null): string {
  return value === null ? EMPTY : percent.format(value);
}

export function formatInteger(value: number): string {
  return integer.format(value);
}

export function formatMinutes(value: number): string {
  return `${seconds.format(value)}\u00a0min`;
}

export function formatDateTime(iso: string): string {
  return dateTime.format(new Date(iso));
}

export function formatDuration(totalSeconds: number | null): string {
  if (totalSeconds === null) {
    return EMPTY;
  }
  const minutes = Math.floor(totalSeconds / 60);
  const rest = totalSeconds % 60;
  return minutes === 0 ? `${rest} s` : `${minutes} min ${rest} s`;
}

export function formatDay(isoDay: string): string {
  const [year, month, day] = isoDay.split("-");
  return `${day}/${month}/${year}`;
}

export function formatTime(iso: string): string {
  return timeOfDay.format(new Date(iso));
}

// "Hoje" é o dia em Brasília, não o do navegador: à noite o dia em UTC já virou.
export function todayInClinic(): string {
  return isoDayInClinic.format(new Date());
}

// Conta em UTC só para somar dias no calendário, sem horário de verão no meio.
export function shiftDay(isoDay: string, delta: number): string {
  const date = new Date(`${isoDay}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + delta);
  return date.toISOString().slice(0, 10);
}

export function formatWeekday(isoDay: string): string {
  return weekday.format(new Date(`${isoDay}T00:00:00Z`));
}

// Só formata o que parece um número brasileiro com DDD (10 ou 11 dígitos);
// qualquer outra coisa aparece como foi gravada.
export function formatPhone(phone: string): string {
  const digits = phone.replace(/\D/g, "");
  if (digits.length !== 10 && digits.length !== 11) {
    return phone;
  }
  const area = digits.slice(0, 2);
  const local = digits.slice(2);
  const split = local.length - 4;
  return `(${area}) ${local.slice(0, split)}-${local.slice(split)}`;
}
