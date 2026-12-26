import { useRef } from "react";
import { DASH, num, signed } from "../format";
import type { Snapshot } from "../types";
import { useSize } from "../useLayout";
import { Panel } from "./Panel";

interface Leg {
  label: string;
  text: string;
  /** Power is flowing along this leg. */
  active: boolean;
  /** Flowing away from the bus, as when the battery charges. */
  reversed?: boolean;
}

/** Sources on the left, loads on the right, meeting at the bus. Lit legs carry power. */
export function PowerFlow({
  snapshot,
  height = 130,
}: {
  snapshot: Snapshot | null;
  height?: number;
}) {
  const mid = height / 2;
  const sourceY = [height * 0.27, height * 0.73];
  const loadY = [0, 1, 2, 3, 4].map((i) => 10 + (i * (height - 20)) / 4);
  const box = useRef<HTMLDivElement>(null);
  const { width } = useSize(box);
  const hk = snapshot?.hk;
  const net = snapshot?.power?.net_w;
  const sources: Leg[] = [
    {
      label: "Arrays",
      text: watts(num(hk?.array_power_w, 0)),
      active: (hk?.array_power_w ?? 0) > 0.5,
    },
    {
      label: "Battery",
      text: watts(signed(net, 0)),
      active: Math.abs(net ?? 0) > 0.5,
      reversed: (net ?? 0) > 0,
    },
  ];
  const split = snapshot?.power?.loads;
  const load = (label: string, value: number | null | undefined): Leg => ({
    label,
    text: watts(num(value, 0)),
    active: (value ?? 0) > 0.5,
  });
  const loads = [
    load("Avionics", split?.avionics_w),
    load("Transmitter", split?.transmitter_w),
    load("Battery Heater", split?.battery_heater_w),
    load("Tank Heater", split?.tank_heater_w),
    load("Shunt", hk?.shunted_power_w),
  ];
  // Text columns keep their width; the curves between them take up the rest
  const from = 118;
  const to = width - 178;
  const node = (from + to) / 2;
  const curve = (x0: number, y0: number, x1: number, y1: number) => {
    const bend = (x0 + x1) / 2;
    return `M${x0} ${y0}C${bend} ${y0} ${bend} ${y1} ${x1} ${y1}`;
  };
  const legs = [
    ...sources.map((leg, i) => {
      const y = sourceY[i]!;
      return { ...leg, y, d: curve(from, y, node, mid), labelX: 0, textX: from - 10 };
    }),
    ...loads.map((leg, i) => {
      const y = loadY[i]!;
      return { ...leg, y, d: curve(node, mid, to, y), labelX: to + 10, textX: width };
    }),
  ];
  return (
    <Panel title="Power">
      <div className="flow" ref={box}>
        <svg
          width={width}
          height={height}
          role="img"
          aria-label="Power flow from arrays and battery to loads"
        >
          {[...legs]
            .sort((a, b) => Number(a.active) - Number(b.active))
            .map((leg) => (
              <path key={leg.label} d={leg.d} className={leg.active ? "flow-leg on" : "flow-leg"} />
            ))}
          {/* A glint runs along each lit leg, the way the power is going */}
          {legs
            .filter((leg) => leg.active)
            .map((leg) => (
              <path
                key={leg.label}
                d={leg.d}
                pathLength={1}
                className={leg.reversed ? "flow-pulse reversed" : "flow-pulse"}
              />
            ))}
          <circle cx={node} cy={mid} r="3.5" className={hk ? "flow-node on" : "flow-node"} />
          {legs.map((leg) => (
            <g key={leg.label} className={leg.active ? "flow-text on" : "flow-text"}>
              <text x={leg.labelX} y={leg.y + 4}>
                {leg.label}
              </text>
              <text x={leg.textX} y={leg.y + 4} textAnchor="end" className="flow-value">
                {leg.text}
              </text>
            </g>
          ))}
        </svg>
      </div>
    </Panel>
  );
}

const watts = (text: string) => (text === DASH ? text : `${text} W`);
