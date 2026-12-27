import { useEffect, useMemo, useRef } from "react";
import { DASH, num, signed } from "../format";
import type { History, LimitKey, SeriesKey, Snapshot } from "../types";
import { useSize } from "../useLayout";

/** Frames further apart than this were not received: leave a hole rather than draw across it. */
export const GAP_S = 90;
const AXIS_W = 40;

export interface Series {
  key: SeriesKey;
  title: string;
  unit: string;
  digits: number;
  /** Show a plus sign, where the direction is the point. */
  signed?: boolean;
  /** The limit watched on this quantity, which colours the chart while crossed. */
  limit?: LimitKey;
  scale?: number;
  /** Narrowest axis worth drawing, so a flat line does not zoom in on noise. */
  minSpan: number;
  /** Highest value that means anything, such as a full battery. */
  top?: number;
  /** Lowest value that means anything, such as an empty recorder. */
  bottom?: number;
}

const temperature = (key: SeriesKey, limit: LimitKey, title: string): Series => ({
  key,
  limit,
  title: `${title} Temperature`,
  unit: "°C",
  digits: 2,
  minSpan: 2,
});

export const SERIES = {
  battery: {
    key: "battery_soc",
    limit: "battery_soc",
    title: "Battery Charge",
    unit: "%",
    digits: 2,
    scale: 100,
    minSpan: 4,
    top: 100,
    bottom: 0,
  },
  arrays: { key: "array_power_w", title: "Arrays", unit: "W", digits: 1, minSpan: 50, bottom: 0 },
  load: { key: "load_power_w", title: "Load", unit: "W", digits: 1, minSpan: 40, bottom: 0 },
  net: {
    key: "net_power_w",
    title: "Net Power",
    unit: "W",
    digits: 1,
    signed: true,
    minSpan: 50,
  },
  altitude: { key: "alt_m", title: "Altitude", unit: "km", digits: 2, scale: 1e-3, minSpan: 5 },
  recorder: {
    key: "recorder_fill",
    title: "Recorder",
    unit: "%",
    digits: 1,
    scale: 100,
    minSpan: 10,
    top: 100,
    bottom: 0,
  },
  panel: temperature("panel_temp_c", "panel", "Panel"),
  bus: temperature("bus_temp_c", "bus", "Bus"),
  batteryTemp: temperature("battery_temp_c", "battery", "Battery"),
  tank: temperature("tank_temp_c", "tank", "Tank"),
} satisfies Record<string, Series>;

/** Index of the sample nearest to `t`, or -1 if the closest one is across a gap. */
export function nearest(times: number[], t: number): number {
  let lo = 0;
  let hi = times.length - 1;
  if (hi < 0) return -1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (times[mid]! < t) lo = mid + 1;
    else hi = mid;
  }
  if (lo > 0 && t - times[lo - 1]! < times[lo]! - t) lo -= 1;
  return Math.abs(times[lo]! - t) <= GAP_S / 2 ? lo : -1;
}

/** Axis ends on round numbers around the data. */
function niceRange(
  min: number,
  max: number,
  minSpan: number,
  top = Infinity,
  bottom = -Infinity,
): [number, number] {
  const slack = Math.max(0, minSpan - (max - min)) / 2;
  // Slack that would pass one end of the scale goes to the other side instead
  const over = Math.max(0, max + slack - top);
  const under = Math.max(0, bottom - (min - slack));
  const a = min - slack - over + under;
  const b = max + slack - over + under;
  const raw = (b - a) / 4;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? raw;
  return [Math.floor(a / step) * step, Math.ceil(b / step) * step];
}

interface Paths {
  line: string;
  eclipse: string;
  range: [number, number];
}

function buildPaths(
  history: History,
  window: [number, number],
  { key, scale = 1, minSpan, top: ceiling, bottom: floor }: Series,
  width: number,
  height: number,
  prevRange: [number, number] | null,
): Paths | null {
  const times = history.utc_s;
  const values = history[key];
  const [t0, t1] = window;
  let min = Infinity;
  let max = -Infinity;
  for (let i = 0; i < times.length; i++) {
    const v = values[i];
    if (v == null || times[i]! < t0 || times[i]! > t1) continue;
    min = Math.min(min, v * scale);
    max = Math.max(max, v * scale);
  }
  if (min > max) return null;

  const ideal = niceRange(min, max, minSpan, ceiling, floor);
  // Hysteresis: keep the current y-axis if all data still fits and it isn't >50% oversized
  const range: [number, number] =
    prevRange &&
    min >= prevRange[0] &&
    max <= prevRange[1] &&
    prevRange[1] - prevRange[0] <= (ideal[1] - ideal[0]) * 1.5
      ? prevRange
      : ideal;
  const top = 6;
  const bottom = height - 16;
  const base = height - 3;
  const x = (t: number) => ((t - t0) / (t1 - t0)) * width;
  const y = (v: number) => bottom - ((v - range[0]) / (range[1] - range[0])) * (bottom - top);

  let line = "";
  let eclipse = "";
  let prev = -Infinity;
  for (let i = 0; i < times.length; i++) {
    const t = times[i]!;
    const v = values[i];
    if (t < t0 || t > t1) continue;
    if (v == null) {
      prev = -Infinity;
      continue;
    }
    const px = x(t).toFixed(1);
    const py = y(v * scale).toFixed(1);
    const joined = t - prev <= GAP_S;
    // A lone point draws as a dot thanks to its round line cap
    line += joined ? `L${px} ${py}` : `M${px} ${py}L${px} ${py}`;
    if (joined) {
      if (history.in_eclipse[i]) eclipse += `M${x(prev).toFixed(1)} ${base}L${px} ${base}`;
    }
    prev = t;
  }
  return { line, eclipse, range };
}

interface ChartProps {
  series: Series;
  snapshot: Snapshot | null;
  /** Time under the pointer, shared between charts. */
  hover?: number | null;
  /** How far across the plot the pointer is, 0 to 1. */
  onHover?: (across: number | null) => void;
}

export function Chart({ series, snapshot, hover = null, onHover }: ChartProps) {
  const box = useRef<HTMLDivElement>(null);
  const lastRange = useRef<[number, number] | null>(null);
  const { width, height } = useSize(box);
  const plotW = width - AXIS_W;
  const history = snapshot?.history;
  const window = snapshot?.window ?? null;

  const paths = useMemo(
    () =>
      history && window && plotW > 20 && height > 30
        ? buildPaths(history, window, series, plotW, height, lastRange.current)
        : null,
    [history, window, series, plotW, height],
  );

  useEffect(() => {
    lastRange.current = paths?.range ?? null;
  }, [paths]);

  const values = history?.[series.key];
  const index = history
    ? hover == null
      ? history.utc_s.length - 1
      : nearest(history.utc_s, hover)
    : -1;
  const shown = index >= 0 ? values?.[index] : null;
  const text = (series.signed ? signed : num)(shown, series.digits, series.scale);
  const tone = snapshot?.limits.find((l) => l.key === series.limit)?.state ?? "ok";
  const hoverX =
    hover != null && window ? ((hover - window[0]) / (window[1] - window[0])) * plotW : null;
  const axisDigits = paths && paths.range[1] - paths.range[0] < 4 ? 1 : 0;

  return (
    <div className={`chart ${tone}`}>
      <div className="chart-head">
        <h2>{series.title}</h2>
        <span className={shown == null ? "unknown" : `value ${tone}`}>
          {text}
          {shown != null && <span className="unit">{series.unit}</span>}
        </span>
      </div>
      <div
        className="chart-plot"
        ref={box}
        onPointerMove={
          onHover && window
            ? (e) => {
                const x = e.clientX - e.currentTarget.getBoundingClientRect().left;
                const f = x / plotW;
                onHover(f >= 0 && f <= 1 ? f : null);
              }
            : undefined
        }
        onPointerLeave={onHover ? () => onHover(null) : undefined}
      >
        {paths ? (
          <svg
            width={width}
            height={height}
            role="img"
            aria-label={`${series.title} over the last three orbits`}
          >
            <path className="chart-track" d={`M1 ${height - 3}H${plotW - 1}`} />
            <path className="chart-eclipse" d={paths.eclipse} />
            <text x={width} y={10} textAnchor="end">
              {paths.range[1].toFixed(axisDigits).replace("-", "−")}
            </text>
            <text x={width} y={height - 11} textAnchor="end">
              {paths.range[0].toFixed(axisDigits).replace("-", "−")}
            </text>
            {hoverX != null && <path className="chart-cursor" d={`M${hoverX} 0V${height - 6}`} />}
            <path className="chart-line" d={paths.line} />
          </svg>
        ) : (
          <span className="empty">{snapshot ? "No Data" : ""}</span>
        )}
      </div>
    </div>
  );
}

/** A chart whose subject is not simulated or not downlinked yet. */
export function EmptyChart({ title }: { title: string }) {
  return (
    <div className="chart unmodelled">
      <div className="chart-head">
        <h2>{title}</h2>
        <span className="unknown">{DASH}</span>
      </div>
      <div className="chart-plot" />
    </div>
  );
}

export function ChartPanel(props: ChartProps) {
  return (
    <section className="panel chart-panel" aria-label={props.series.title}>
      <Chart {...props} />
    </section>
  );
}
