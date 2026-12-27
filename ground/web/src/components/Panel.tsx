import type { CSSProperties, ReactNode } from "react";
import { DASH } from "../format";
import type { LimitState } from "../types";

interface PanelProps {
  title: string;
  note?: ReactNode;
  className?: string;
  /** Characters in the longest unit, so that the numbers beside them line up. */
  units?: number;
  children: ReactNode;
}

export function Panel({ title, note, className = "", units, children }: PanelProps) {
  return (
    <section
      className={`panel ${className}`}
      aria-label={title}
      style={units ? ({ "--units": `${units}ch` } as CSSProperties) : undefined}
    >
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
  tone?: LimitState;
  /** What the number means, on hover. */
  hint?: string;
}

/** Label on the left, value and unit on the right. An alarm colours both. */
export function Row({ label, value, unit, tone = "ok", hint }: RowProps) {
  const known = value !== DASH;
  return (
    <div className="row" title={hint}>
      <span className="label">{label}</span>
      <span className={known ? `value ${tone}` : "unknown"}>
        {value}
        {unit != null && <span className="unit">{known && unit}</span>}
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

/** A row with a track beneath it showing where the value sits. An alarm takes over all of it. */
export function RangeRow({
  at,
  range,
  normal,
  hint,
  tone = "ok",
  ...row
}: RangeRowProps) {
  const band = tone === "ok" ? normal : range;
  const [lo, hi] = range;
  const pct = (v: number) => `${Math.min(100, Math.max(0, ((v - lo) / (hi - lo)) * 100))}%`;
  return (
    <div className="range-row" title={hint}>
      <Row {...row} tone={tone} />
      {/* Drawn rather than built from boxes, which snap to pixels and come out uneven */}
      <svg className={at == null ? "track" : `track ${tone}`} aria-hidden="true">
        <line x1="1" x2="100%" y1="5" y2="5" />
        {band && (
          <line
            className="track-normal"
            x1={pct(band[0] ?? lo)}
            x2={pct(band[1] ?? hi)}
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
