import { useRef, useState } from "react";
import { clock, DASH } from "../format";
import type { Snapshot } from "../types";
import type { Send } from "../useGround";
import { useShort, useSize, useTight, useWide } from "../useLayout";
import { Chart, ChartPanel, EmptyChart, nearest, SERIES, type Series } from "./Chart";
import { Command, Console, STATES } from "./Console";
import { GlobeView } from "./GlobeView";
import { Panel } from "./Panel";
import { PowerFlow } from "./PowerFlow";
import { SpacecraftModel, SpacecraftThumbnail } from "./SpacecraftModel";
import { Events, Limits, Passes } from "./Tables";

export interface TabProps {
  snapshot: Snapshot | null;
  connected: boolean;
  send: Send;
}

// -- Orbit ---------------------------------------------------------------------------------------

const ORBIT_CHARTS: Series[] = [
  SERIES.battery,
  SERIES.net,
  SERIES.panel,
  SERIES.bus,
  SERIES.batteryTemp,
  SERIES.tank,
];

export function OrbitTab(props: TabProps) {
  const { snapshot } = props;
  const wide = useWide();
  const short = useShort();
  const tight = useTight();
  if (!wide)
    return (
      <>
        <main className="centre">
          <GlobeView snapshot={snapshot} />
        </main>
        <aside className="rail right">
          <Passes snapshot={snapshot} rows={short ? 4 : 6} />
          <ChartPanel series={SERIES.battery} snapshot={snapshot} />
          <ChartPanel series={SERIES.net} snapshot={snapshot} />
          <Events snapshot={snapshot} rows={tight ? 3 : 5} />
          <Console {...props} />
        </aside>
      </>
    );
  return (
    <>
      <main className="centre with-charts">
        <GlobeView snapshot={snapshot} />
        <div className="rail middle">
          <Passes snapshot={snapshot} rows={8} />
          {ORBIT_CHARTS.map((s) => (
            <ChartPanel key={s.key} series={s} snapshot={snapshot} />
          ))}
        </div>
      </main>
      <aside className="rail right">
        <Panel title="Attitude" className="unmodelled">
          <SpacecraftThumbnail />
          <div className="axes">
            {["Roll", "Pitch", "Yaw"].map((axis) => (
              <span key={axis}>
                {axis}&nbsp; <span className="unknown">{DASH}</span>
              </span>
            ))}
          </div>
        </Panel>
        <PowerFlow snapshot={snapshot} />
        <Events snapshot={snapshot} rows={11} />
        <Console {...props} />
      </aside>
    </>
  );
}

// -- Systems -------------------------------------------------------------------------------------

// Read across, two charts to a row
const SYSTEM_CHARTS: Series[] = [
  SERIES.battery,
  SERIES.panel,
  SERIES.arrays,
  SERIES.bus,
  SERIES.load,
  SERIES.batteryTemp,
  SERIES.net,
  SERIES.tank,
  SERIES.altitude,
  SERIES.recorder,
];

export function SystemsTab(props: TabProps) {
  const { snapshot } = props;
  const short = useShort();
  // Kept as a place on the plot, not a time, so the cursor stays under a still pointer as time runs
  const [across, setAcross] = useState<number | null>(null);
  const times = snapshot?.history.utc_s ?? [];
  const window = snapshot?.window ?? null;
  const hover = across != null && window ? window[0] + across * (window[1] - window[0]) : null;
  const missing = hover != null && nearest(times, hover) < 0;
  return (
    <>
      <main className="centre">
        <section className="panel base systems" aria-label="Telemetry">
          <header>
            <h2>Telemetry</h2>
            <span>
              {missing && <span className="unknown">Not Received&nbsp; </span>}
              {clock(hover ?? times.at(-1))}
            </span>
          </header>
          <div className="chart-grid">
            {SYSTEM_CHARTS.map((s) => (
              <Chart key={s.key} series={s} snapshot={snapshot} hover={hover} onHover={setAcross} />
            ))}
            <HourAxis window={window} />
            <HourAxis window={window} />
          </div>
        </section>
      </main>
      <aside className="rail right">
        <PowerFlow snapshot={snapshot} height={short ? 130 : 170} />
        <Limits snapshot={snapshot} />
        <Console {...props} />
      </aside>
    </>
  );
}

function HourAxis({ window }: { window: [number, number] | null }) {
  const ticks: number[] = [];
  if (window)
    {
    // An hour right at the left edge is left out, as half its label would hang outside the chart
    const from = window[0] + 0.08 * (window[1] - window[0]);
    for (let t = Math.ceil(from / 3600) * 3600; t < window[1]; t += 3600) ticks.push(t);
  }
  return (
    <div className="hour-axis" aria-hidden="true">
      {window &&
        ticks.map((t) => (
          <span key={t} style={{ left: `${((t - window[0]) / (window[1] - window[0])) * 100}%` }}>
            {clock(t, false)}
          </span>
        ))}
    </div>
  );
}

// -- Attitude ------------------------------------------------------------------------------------

const MODES = [
  ["Nadir", "Imaging"],
  ["Target", "Tracking"],
  ["Sun", "Charging"],
  ["Edge-On", "Low Drag"],
  ["Pitch-Up", "High Drag"],
];

export function AttitudeTab(props: TabProps) {
  const { snapshot } = props;
  const wide = useWide();
  const short = useShort();
  const tight = useTight();
  return (
    <>
      <main className={wide ? "centre with-charts" : "centre"}>
        <section className="panel base model-stage" aria-label="Spacecraft">
          <SpacecraftModel />
        </section>
        {wide && (
          <div className="rail middle">
            {["Pointing Error", "Pitch Rate", "Wheel Momentum"].map((title) => (
              <section className="panel chart-panel" key={title} aria-label={title}>
                <EmptyChart title={title} />
              </section>
            ))}
            <ChartPanel series={SERIES.arrays} snapshot={snapshot} />
            <ChartPanel series={SERIES.battery} snapshot={snapshot} />
          </div>
        )}
      </main>
      <aside className="rail right">
        <Panel title="Pointing Mode" className="unmodelled">
          {MODES.map(([mode, use]) => (
            <div className="mode-row" key={mode}>
              <span className="label">{mode}</span>
              <span className="note">{use}</span>
              <span className="unknown">{DASH}</span>
            </div>
          ))}
        </Panel>
        <AxisTable
          title="Attitude"
          axes={["Roll", "Pitch", "Yaw"]}
          rows={["Error °", "Rate °/s", "Uncertainty °"]}
        />
        <AxisTable
          title="Wheels"
          axes={["X", "Y", "Z"]}
          rows={["Speed rpm", "Momentum %", "Torque µN·m", "Magnetorquer %"]}
        />
        {!tight && (
          <AxisTable
            title="Disturbance"
            axes={["X", "Y", "Z"]}
            rows={["Gravity Gradient", "Magnetic", "Aerodynamic"]}
          />
        )}
        {!wide && !short && (
          <section className="panel chart-panel" aria-label="Pointing Error">
            <EmptyChart title="Pointing Error" />
          </section>
        )}
        <Console {...props} />
      </aside>
    </>
  );
}

function AxisTable({ title, axes, rows }: { title: string; axes: string[]; rows: string[] }) {
  return (
    <Panel title={title} className="unmodelled">
      <div className="axis-row note">
        <span />
        {axes.map((a) => (
          <span key={a}>{a}</span>
        ))}
      </div>
      {rows.map((r) => (
        <div className="axis-row" key={r}>
          <span className="label">{r}</span>
          {axes.map((a) => (
            <span key={a} className="unknown">
              {DASH}
            </span>
          ))}
        </div>
      ))}
    </Panel>
  );
}

// -- Commands ------------------------------------------------------------------------------------

const STEP_COLUMNS: [name: string, width: number][] = [
  ["Step", 13],
  ["Start", 16],
  ["Duration", 18],
  ["Δv", 11],
  ["Krypton", 12],
  ["Power", 10],
  ["Result", 20],
];
const CHECK_COLUMNS: [name: string, width: number][] = [
  ["Check", 18],
  ["Needs", 31],
  ["Predicted", 30],
  ["Margin", 21],
];
const CHECKS = ["Daylight", "Tide", "Off Nadir", "Cloud", "Battery", "Krypton"];

export function CommandsTab(props: TabProps) {
  const wide = useWide();
  const short = useShort();
  const history = [...(props.snapshot?.console ?? [])].reverse();
  return (
    <>
      <main className="centre">
        <section className="panel plan" aria-label="Plan">
          <header>
            <h2>No Plan</h2>
            <div className="plan-actions">
              {["Rehearse", "Reject", "Approve"].map((label) => (
                <button type="button" className="button" key={label} disabled>
                  {label}
                </button>
              ))}
            </div>
          </header>
          <PlanGrid />
        </section>
        <div className="plan-tables">
          <Panel title="Steps" className="unmodelled">
            <PlanTable columns={STEP_COLUMNS} rows={Array.from({ length: 5 }, () => DASH)} />
          </Panel>
          <Panel title="Constraints" className="unmodelled">
            <PlanTable columns={CHECK_COLUMNS} rows={CHECKS} />
          </Panel>
        </div>
        <Panel title="History" className="base history">
          <div className="history-scroll">
            <table className="table left-aligned">
              <thead>
                <tr>
                  <th style={{ width: wide ? "10%" : "11%" }}>Sent</th>
                  <th style={{ width: wide ? "42%" : "46%" }}>Command</th>
                  <th style={{ width: wide ? "16%" : "13%" }}>State</th>
                  <th style={{ width: wide ? "32%" : "30%" }}>Response</th>
                </tr>
              </thead>
              <tbody>
                {history.map((row) => {
                  const [name, tone] = STATES[row.state];
                  return (
                    <tr key={row.id}>
                      <td className="value">{clock(row.utc_s)}</td>
                      <td>
                        <Command text={row.text} />
                      </td>
                      <td>
                        <span className={tone}>{name}</span>
                      </td>
                      <td>{row.response}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Panel>
      </main>
      <aside className="rail right">
        <Events snapshot={props.snapshot} rows={wide ? 18 : short ? 12 : 10} />
        <Console {...props} />
      </aside>
    </>
  );
}

/** The empty altitude plot: its grid is there, waiting for a plan to draw. */
function PlanGrid() {
  const box = useRef<HTMLDivElement>(null);
  const { width, height } = useSize(box);
  const plot = Math.max(0, width - 64); // leaves room for the altitude labels
  const bottom = height - (height > 400 ? 80 : height > 200 ? 68 : 40);
  const top = height > 200 ? 50 : 24;
  let grid = "";
  for (let i = 0; i < 4; i++) grid += `M0 ${top + ((bottom - top) * i) / 3}H${plot}`;
  for (let i = 1; i < 6; i++) grid += `M${(plot * i) / 6} ${top - 20}V${height - 24}`;
  return (
    <div className="plan-plot" ref={box} aria-hidden="true">
      <svg width={width} height={height}>
        <path d={grid} />
      </svg>
    </div>
  );
}

function PlanTable({ columns, rows }: { columns: [string, number][]; rows: string[] }) {
  return (
    <table className="table left-aligned">
      <thead>
        <tr>
          {columns.map(([name, width]) => (
            <th key={name} style={{ width: `${width}%` }}>
              {name}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((first, i) => (
          <tr key={i}>
            <td className={first === DASH ? "unknown" : "label"}>{first}</td>
            {columns.slice(1).map(([name]) => (
              <td className="unknown" key={name}>
                {DASH}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
