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
