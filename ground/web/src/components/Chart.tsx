import { useMemo, useRef } from "react";
import { DASH } from "../format";
import type { History, SeriesKey, Snapshot } from "../types";
import { useSize } from "../useLayout";

/** Frames further apart than this were not received: leave a hole rather than draw across it. */
export const GAP_S = 90;
const AXIS_W = 40;

export interface Series {
  key: SeriesKey;
  title: string;
  unit: string;
  digits: number;
  scale?: number;
  /** Narrowest axis worth drawing, so a flat line does not zoom in on noise. */
  minSpan: number;
  /** Highest value that means anything, such as a full battery. */
  top?: number;
}

const temperature = (key: SeriesKey, title: string): Series => ({
  key,
  title: `${title} Temperature`,
  unit: "°C",
  digits: 2,
  minSpan: 2,
});

export const SERIES = {
  battery: {
    key: "battery_soc",
    title: "Battery",
    unit: "%",
    digits: 2,
    scale: 100,
    minSpan: 4,
    top: 100,
  },
  arrays: { key: "array_power_w", title: "Arrays", unit: "W", digits: 1, minSpan: 50 },
  load: { key: "load_power_w", title: "Load", unit: "W", digits: 1, minSpan: 40 },
  net: { key: "net_power_w", title: "Net Power", unit: "W", digits: 1, minSpan: 50 },
  altitude: { key: "alt_m", title: "Altitude", unit: "km", digits: 2, scale: 1e-3, minSpan: 5 },
  panel: temperature("panel_temp_c", "Panel"),
  bus: temperature("bus_temp_c", "Bus"),
  batteryTemp: temperature("battery_temp_c", "Battery"),
  tank: temperature("tank_temp_c", "Tank"),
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
function niceRange(min: number, max: number, minSpan: number, top = Infinity): [number, number] {
  const slack = Math.max(0, minSpan - (max - min)) / 2;
  // Slack that would pass the top of the scale goes underneath instead
  const over = Math.max(0, max + slack - top);
  const a = min - slack - over;
  const b = max + slack - over;
  const raw = (b - a) / 4;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? raw;
  return [Math.floor(a / step) * step, Math.ceil(b / step) * step];
}

interface Paths {
  line: string;
  eclipse: string;
  range: [number, number];
  last: { x: number; y: number } | null;
}

function buildPaths(
  history: History,
  window: [number, number],
  { key, scale = 1, minSpan, top: ceiling }: Series,
  width: number,
  height: number,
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

  const range = niceRange(min, max, minSpan, ceiling);
  const top = 6;
  const bottom = height - 16;
  const base = height - 3;
  const x = (t: number) => ((t - t0) / (t1 - t0)) * width;
  const y = (v: number) => bottom - ((v - range[0]) / (range[1] - range[0])) * (bottom - top);

  let line = "";
  let eclipse = "";
  let prev = -Infinity;
  let last: Paths["last"] = null;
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
    last = { x: x(t), y: y(v * scale) };
  }
  return { line, eclipse, range, last };
}

interface ChartProps {
  series: Series;
  snapshot: Snapshot | null;
  /** Mark the newest value with a dot. */
  dot?: boolean;
  /** Time under the pointer, shared between charts. */
  hover?: number | null;
  onHover?: (t: number | null) => void;
}

export function Chart({ series, snapshot, dot = false, hover = null, onHover }: ChartProps) {
  const box = useRef<HTMLDivElement>(null);
  const { width, height } = useSize(box);
  const plotW = width - AXIS_W;
  const history = snapshot?.history;
  const window = snapshot?.window ?? null;

  const paths = useMemo(
    () =>
      history && window && plotW > 20 && height > 30
        ? buildPaths(history, window, series, plotW, height)
        : null,
    [history, window, series, plotW, height],
  );

  const values = history?.[series.key];
  const index = history
    ? hover == null
      ? history.utc_s.length - 1
      : nearest(history.utc_s, hover)
    : -1;
  const shown = index >= 0 ? values?.[index] : null;
  const text =
    shown == null ? DASH : (shown * (series.scale ?? 1)).toFixed(series.digits).replace("-", "−");
  const hoverX =
    hover != null && window ? ((hover - window[0]) / (window[1] - window[0])) * plotW : null;
  const axisDigits = paths && paths.range[1] - paths.range[0] < 4 ? 1 : 0;

  return (
    <div className="chart">
      <div className="chart-head">
        <h2>{series.title}</h2>
        <span className={shown == null ? "unknown" : "value accent"}>
          {text}
          {shown != null && ` ${series.unit}`}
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
                onHover(f >= 0 && f <= 1 ? window[0] + f * (window[1] - window[0]) : null);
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
            {dot && paths.last && (
              <>
                <circle className="chart-halo" cx={paths.last.x} cy={paths.last.y} r="6" />
                <circle className="chart-dot" cx={paths.last.x} cy={paths.last.y} r="3.6" />
              </>
            )}
          </svg>
        ) : (
          <span className="empty">{snapshot ? "No Data In This Window" : ""}</span>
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
      <Chart dot {...props} />
    </section>
  );
}
