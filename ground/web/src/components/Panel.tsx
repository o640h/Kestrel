import type { ReactNode } from "react";
import { DASH } from "../format";
import type { LimitState } from "../types";

interface PanelProps {
  title: string;
  note?: ReactNode;
  className?: string;
  children: ReactNode;
}

export function Panel({ title, note, className = "", children }: PanelProps) {
  return (
    <section className={`panel ${className}`} aria-label={title}>
      <header className="panel-head">
        <h2>{title}</h2>
        {note != null && <span className="note">{note}</span>}
      </header>
      {children}
    </section>
  );
}

interface RowProps {
  label: string;
  value: string;
  unit?: string;
  tone?: LimitState | "accent";
  /** What the number means, on hover. */
  hint?: string;
}

/** Label on the left, value and unit on the right. A coloured value colours its unit too. */
export function Row({ label, value, unit, tone = "ok", hint }: RowProps) {
  const known = value !== DASH;
  const suffix = known && unit ? ` ${unit}` : "";
  return (
    <div className="row" title={hint}>
      <span className="label">{label}</span>
      <span className="unit">
        <span className={known ? `value ${tone}` : "unknown"}>
          {value}
          {tone !== "ok" && suffix}
        </span>
        {tone === "ok" && suffix}
      </span>
    </div>
  );
}

interface RangeRowProps extends RowProps {
  at: number | null | undefined;
  /** Ends of the track. */
  range: [number, number];
  /** Part of the track drawn as normal. */
  normal?: [number | null, number | null];
}

/** A row with a track beneath it showing where the value sits, in the same colour as the number. */
export function RangeRow({
  at,
  range: [lo, hi],
  normal,
  hint,
  tone = "ok",
  ...row
}: RangeRowProps) {
  const colour = tone === "ok" ? "accent" : tone;
  const pct = (v: number) => `${Math.min(100, Math.max(0, ((v - lo) / (hi - lo)) * 100))}%`;
  return (
    <div className="range-row" title={hint}>
      <Row {...row} tone={colour} />
      {/* Drawn rather than built from boxes, which snap to pixels and come out uneven */}
      <svg className={at == null ? "track" : `track ${colour}`} aria-hidden="true">
        <line x1="1" x2="100%" y1="5" y2="5" />
        {normal && (
          <line
            className="track-normal"
            x1={pct(normal[0] ?? lo)}
            x2={pct(normal[1] ?? hi)}
            y1="5"
            y2="5"
          />
        )}
        {at != null && (
          <>
            <circle className="track-halo" style={{ cx: pct(at) }} cy="5" r="6" />
            <circle className="track-dot" style={{ cx: pct(at) }} cy="5" r="3.6" />
          </>
        )}
      </svg>
    </div>
  );
}
