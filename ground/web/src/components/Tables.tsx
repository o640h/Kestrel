import { useRef } from "react";
import { clock, duration, num } from "../format";
import type { LimitKey, Snapshot } from "../types";
import { Panel } from "./Panel";
import { ScrollArea } from "./ScrollArea";

type Props = { snapshot: Snapshot | null };

export function Passes({ snapshot, rows }: Props & { rows: number }) {
  const passes = snapshot?.passes.slice(0, rows) ?? [];
  return (
    <Panel title="Passes" className="passes">
      {/* Always the same number of rows, so the table never shifts as passes go by */}
      <div className="pass-table" style={{ gridTemplateRows: `repeat(${rows + 1}, 1fr)` }}>
        <div className="pass-row head">
          <span>Station</span>
          <span>Rise</span>
          <span>Duration</span>
          <span>Peak</span>
        </div>
        {passes.map((p) => (
          <div
            className={p.active ? "pass-row active" : "pass-row"}
            key={`${p.station} ${Math.round(p.los_utc_s / 120)}`}
          >
            <span className="label">{p.station}</span>
            <span className="live">{p.label ?? clock(p.aos_utc_s, false)}</span>
            <span>{duration(p.duration_s)}</span>
            <span>{num(p.max_elevation_deg, 0)}°</span>
          </div>
        ))}
        {snapshot && passes.length === 0 && (
          <span className="empty">
            {snapshot.hk ? "No Pass In 8 Hours" : "Waiting For Telemetry"}
          </span>
        )}
      </div>
    </Panel>
  );
}

export function Events({ snapshot, rows }: Props & { rows: number }) {
  const events = [...(snapshot?.events ?? [])].reverse();
  const view = useRef<HTMLDivElement>(null);
  return (
    <Panel title="Events">
      <div className="event-list" style={{ height: rows * 22 }}>
        <ScrollArea className="event-scroll" view={view}>
          <div>
            {events.map((e) => (
              <div
                className={`event ${e.severity}`}
                key={`${e.tick}-${e.event_id}-${e.limit}-${e.utc_s}`}
              >
                <span className="note">{clock(e.utc_s)}</span>
                <span>{e.message}</span>
              </div>
            ))}
          </div>
        </ScrollArea>
      </div>
    </Panel>
  );
}

const LIMIT_NAMES: Record<LimitKey, [name: string, scale: number]> = {
  battery_soc: ["Charge", 100],
  bus: ["Bus", 1],
  battery: ["Battery", 1],
  panel: ["Panels", 1],
  tank: ["Tank", 1],
};

export function Limits({ snapshot }: Props) {
  const limits = snapshot?.limits ?? [];
  const crossed = limits.filter((l) => l.state !== "ok").length;
  return (
    <Panel title="Limits" note={crossed > 0 && `${crossed} Crossed`}>
      <table className="table limits">
        <thead>
          <tr>
            <th />
            <th>Red</th>
            <th>Yellow</th>
            <th>Value</th>
            <th>Yellow</th>
            <th>Red</th>
          </tr>
        </thead>
        <tbody>
          {limits.map((l) => {
            const [name, scale] = LIMIT_NAMES[l.key];
            return (
              <tr key={l.key}>
                <th scope="row">{name}</th>
                <td>{l.red_low == null ? "" : num(l.red_low, 0, scale)}</td>
                <td>{l.yellow_low == null ? "" : num(l.yellow_low, 0, scale)}</td>
                <td className={l.value == null ? "unknown" : `value ${l.state}`}>
                  {num(l.value, 2, scale)}
                </td>
                <td>{l.yellow_high == null ? "" : num(l.yellow_high, 0, scale)}</td>
                <td>{l.red_high == null ? "" : num(l.red_high, 0, scale)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </Panel>
  );
}
