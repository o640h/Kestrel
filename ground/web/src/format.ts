// Text formatting and unit scaling only. Every number arrives worked out from the server.

export const DASH = "—";
const MINUS = "−";

type Num = number | null | undefined;

export function num(value: Num, digits = 1, scale = 1): string {
  if (value == null) return DASH;
  const text = (value * scale).toFixed(digits);
  // "-0.0" is just rounding noise
  return Number(text) === 0 ? text.replace("-", "") : text.replace("-", MINUS);
}

export function signed(value: Num, digits = 1, scale = 1): string {
  if (value == null) return DASH;
  const text = num(value, digits, scale);
  return value * scale > 0 && Number(text) !== 0 ? `+${text}` : text;
}

export function clock(utcS: Num, seconds = true): string {
  if (utcS == null) return seconds ? "--:--:--" : "--:--";
  return new Date(utcS * 1000).toISOString().slice(11, seconds ? 19 : 16);
}

/** Mission elapsed time: 0d 04:12:08. */
export function met(s: Num): string {
  if (s == null) return "-d --:--:--";
  const t = Math.max(0, Math.floor(s));
  const days = Math.floor(t / 86_400);
  const h = Math.floor((t % 86_400) / 3_600);
  const m = Math.floor((t % 3_600) / 60);
  return `${days}d ${pad(h)}:${pad(m)}:${pad(t % 60)}`;
}

/** Countdown clock: 02:30, or 1:14:05 past an hour. */
export function countdown(s: Num): string {
  if (s == null) return DASH;
  const t = Math.max(0, Math.round(s));
  const rest = `${pad(Math.floor(t / 60) % 60)}:${pad(t % 60)}`;
  return t < 3600 ? rest : `${Math.floor(t / 3600)}:${rest}`;
}

/** Short duration: 42s, 8m 05s, 2h 14m. */
export function duration(s: Num): string {
  if (s == null) return DASH;
  const t = Math.max(0, Math.round(s));
  if (t < 60) return `${t}s`;
  if (t < 3600) return `${Math.floor(t / 60)}m ${pad(t % 60)}s`;
  return `${Math.floor(t / 3600)}h ${pad(Math.floor((t % 3600) / 60))}m`;
}

const pad = (n: number) => String(n).padStart(2, "0");
