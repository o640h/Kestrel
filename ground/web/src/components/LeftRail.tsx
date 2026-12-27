import { type CSSProperties, useRef } from "react";
import { countdown, DASH, num, signed } from "../format";
import type { LimitKey, Snapshot } from "../types";
import { useShort, useSize, useTight, useWide } from "../useLayout";
import { Panel, RangeRow, Row } from "./Panel";

export type Tab = "Orbit" | "Systems" | "Attitude" | "Commands";

/** Sections a laptop leaves out of each tab, because the rest of that tab already covers them. */
const LAPTOP_HIDES: Record<Tab, Section[]> = {
  Orbit: ["state", "fsw"],
  Systems: ["orbit"],
  Attitude: ["propulsion", "fsw"],
  Commands: ["state", "fsw"],
};

/** Dropped as well on the shortest screens. */
const TIGHT_HIDES: Record<Tab, Section> = {
  Orbit: "propulsion",
  Systems: "propulsion",
  Attitude: "state",
  Commands: "propulsion",
};

// Rows and sliders in each section
const SECTIONS = {
  orbit: [8, 0],
  state: [3, 0],
  power: [5, 1],
  thermal: [5, 4],
  propulsion: [3, 1],
  radio: [5, 1],
  fsw: [4, 0],
} as const;
type Section = keyof typeof SECTIONS;
const SECTION_GAP = 6; // --gap in styles.css

/** Row height that makes the sections exactly fill the rail, as they do in the design. */
function rowHeight(height: number, sections: Section[], chrome: number, slider: number): number {
  let rows = 0;
  let fixed = -SECTION_GAP;
  for (const id of sections) {
    const [count, sliders] = SECTIONS[id];
    rows += count;
    fixed += chrome + SECTION_GAP + sliders * slider;
  }
  return Math.min(29.5, Math.max(16, (height - fixed) / rows));
}

export function LeftRail({ tab, snapshot }: { tab: Tab; snapshot: Snapshot | null }) {
  const wide = useWide();
  const short = useShort();
  const tight = useTight();
  const rail = useRef<HTMLElement>(null);
  const { height } = useSize(rail);
  const shown = (Object.keys(SECTIONS) as Section[]).filter(
    (id) =>
      (wide || !LAPTOP_HIDES[tab].includes(id)) && !(tight && TIGHT_HIDES[tab] === id),
  );
  const row = rowHeight(height, shown, short ? 39 : 46, short ? 9 : 14);
  const show = (id: Section) => shown.includes(id);
  return (
    <aside className="rail left" ref={rail} style={{ "--row": `${row}px` } as CSSProperties}>
      {show("orbit") && <Orbit s={snapshot} />}
      {show("state") && <StateVector s={snapshot} />}
      <Power s={snapshot} />
      <Thermal s={snapshot} />
      {show("propulsion") && <Propulsion />}
      {show("radio") && <Radio s={snapshot} />}
      {show("fsw") && <FlightSoftware s={snapshot} />}
    </aside>
  );
}

type Props = { s: Snapshot | null };

/** panel_min_k and panel_max_k in missions/spacecraft.toml. Flight software raises no alarm on these. */
const PANEL_DESIGN_C: [number, number] = [-100, 110];

function hemisphere(deg: number | null | undefined, positive: string, negative: string) {
  return deg == null ? "" : `° ${deg < 0 ? negative : positive}`;
}

/** Predicted values are current, so they stay bright while telemetry dims. */
const freshness = (s: Snapshot | null) => (s?.orbit?.source === "predicted" ? "predicted" : "");

function Orbit({ s }: Props) {
  const o = s?.orbit;
  const abs = (v: number | null | undefined) => (v == null ? null : Math.abs(v));
  const light = o && (o.in_eclipse ? "Eclipse" : "Sunlit");
  return (
    <Panel title="Orbit" units={4} className={freshness(s)} note={light}>
      <Row label="Altitude" value={num(o?.alt_m, 2, 1e-3)} unit="km" />
      <Row label="Speed" value={num(o?.speed_m_s, 4, 1e-3)} unit="km/s" />
      <Row
        label="Latitude"
        value={num(abs(o?.lat_deg), 3)}
        unit={hemisphere(o?.lat_deg, "N", "S")}
      />
      <Row
        label="Longitude"
        value={num(abs(o?.lon_deg), 3)}
        unit={hemisphere(o?.lon_deg, "E", "W")}
      />
      <Row
        label="Period"
        value={num(s?.hk?.period_s, 2, 1 / 60)}
        unit="min"
        hint="Time for one orbit"
      />
      <Row
        label="Inclination"
        value={num(o?.inclination_deg, 2)}
        unit="°"
        hint="Tilt from the equator"
      />
      <Row
        label="RAAN"
        value={num(o?.raan_deg, 2)}
        unit="°"
        hint="Direction the orbit faces among the stars"
      />
      <Row
        label="Beta Angle"
        value={num(o?.beta_deg, 2)}
        unit="°"
        hint="Angle between the Sun and the orbit's plane"
      />
    </Panel>
  );
}

function StateVector({ s }: Props) {
  const o = s?.orbit;
  const none = [null, null, null];
  const rows: [string, (number | null)[], number, number][] = [
    ["Position", o?.position_m ?? none, 1, 1e-3],
    ["Velocity", o?.velocity_m_s ?? none, 4, 1e-3],
    ["Sun", o?.sun_eci ?? none, 4, 1],
  ];
  return (
    <Panel title="State Vector" className={freshness(s)} note="ECI, km">
      {rows.map(([label, xyz, digits, scale]) => (
        <div className="row vector" key={label}>
          <span className="label">{label}</span>
          {xyz.map((v, i) => (
            <span className={v == null ? "unknown" : "value"} key={i}>
              {num(v, digits, scale)}
            </span>
          ))}
        </div>
      ))}
    </Panel>
  );
}

const limitOf = (s: Snapshot | null, key: LimitKey) => s?.limits.find((l) => l.key === key);

function Power({ s }: Props) {
  const hk = s?.hk;
  const soc = limitOf(s, "battery_soc");
  return (
    <Panel title="Power" units={1}>
      <RangeRow
        label="Charge"
        value={num(hk?.battery_soc, 2, 100)}
        unit="%"
        tone={soc?.state}
        at={hk?.battery_soc}
        range={[0, 1]}
        normal={[soc?.yellow_low ?? null, null]}
      />
      <Row label="Arrays" value={num(hk?.array_power_w)} unit="W" />
      <Row label="Load" value={num(hk?.load_power_w)} unit="W" />
      <Row label="Net" value={signed(s?.power?.net_w)} unit="W" />
      <Row label="Shunt" value={num(hk?.shunted_power_w)} unit="W" />
    </Panel>
  );
}

/** Lit while heating. The dot turns square while a command, not the thermostat, is in charge. */
function Heater({ name, on, mode }: { name: string; on: number; mode: number }) {
  return (
    <span
      className={`heater${on ? " on" : ""}${mode ? " held" : ""}`}
      title={mode ? "Held by command" : undefined}
    >
      <i />
      {name}
    </span>
  );
}

function Thermal({ s }: Props) {
  const hk = s?.hk;
  const temp = (label: string, key: LimitKey, at: number | null | undefined) => {
    const l = limitOf(s, key);
    const monitored = l?.red_low != null && l.red_high != null;
    return (
      <RangeRow
        label={label}
        value={num(at, 2)}
        unit="°C"
        tone={l?.state}
        at={at}
        range={monitored ? [l.red_low!, l.red_high!] : PANEL_DESIGN_C}
        normal={monitored ? [l.yellow_low, l.yellow_high] : PANEL_DESIGN_C}
        hint={
          monitored
            ? `Normal ${num(l.yellow_low, 0)} to ${num(l.yellow_high, 0)} °C`
            : `Designed for ${num(PANEL_DESIGN_C[0], 0)} to ${num(PANEL_DESIGN_C[1], 0)} °C`
        }
      />
    );
  };
  return (
    <Panel title="Thermal" units={2}>
      {temp("Bus", "bus", hk?.bus_temp_c)}
      {temp("Battery", "battery", hk?.battery_temp_c)}
      {temp("Panels", "panel", hk?.panel_temp_c)}
      {temp("Tank", "tank", hk?.tank_temp_c)}
      <div className="row">
        <span className="label">Heaters</span>
        {hk ? (
          <span className="heaters">
            <Heater name="Battery" on={hk.battery_heater_on} mode={hk.battery_heater_mode} />
            <Heater name="Tank" on={hk.tank_heater_on} mode={hk.tank_heater_mode} />
          </span>
        ) : (
          <span className="unknown">{DASH}</span>
        )}
      </div>
    </Panel>
  );
}

function Propulsion() {
  return (
    <Panel title="Propulsion" className="unmodelled">
      <RangeRow label="Krypton" value={DASH} at={null} range={[0, 1]} />
      <Row label="Δv" value={DASH} />
      <Row label="Thruster" value={DASH} />
    </Panel>
  );
}

function Radio({ s }: Props) {
  const r = s?.radio;
  let note = null;
  if (s?.status.dumping) note = <span className="pulse">Downlink</span>;
  else if (r) note = r.in_x_band ? "S/X-Band" : "S-Band";
  else if (s?.hk && s.status.utc_s != null && !s.status.contact_station)
    note = (
      <span title="Time since loss of signal">
        LOS +{countdown(Math.floor(s.status.utc_s) - Math.floor(s.hk.utc_s ?? s.status.utc_s))}
      </span>
    );
  return (
    <Panel title="Radio" units={3} note={note}>
      <Row label="Elevation" value={num(r?.elevation_deg)} unit="°" />
      <Row label="Azimuth" value={num(r?.azimuth_deg)} unit="°" />
      <Row
        label="Range"
        value={num(r?.range_m, 1, 1e-3)}
        unit="km"
        hint="Distance to the station"
      />
      <Row
        label="Doppler"
        value={signed(r?.doppler_hz, 2, 1e-3)}
        unit="kHz"
        hint="Frequency shift, positive while approaching"
      />
      <RangeRow
        label="Recorder"
        value={num(s?.hk?.recorder_fill, 1, 100)}
        unit="%"
        at={s?.hk?.recorder_fill ?? null}
        range={[0, 1]}
      />
    </Panel>
  );
}

function FlightSoftware({ s }: Props) {
  const hk = s?.hk;
  const flags = hk ? `0x${hk.limit_flags.toString(16).padStart(4, "0")}` : DASH;
  const worst = s?.limits.some((l) => l.state === "red")
    ? "red"
    : s?.limits.some((l) => l.state === "yellow")
      ? "yellow"
      : "ok";
  return (
    <Panel title="Flight Software">
      <Row label="Tick" value={hk ? String(hk.tick) : DASH} />
      <Row label="Limit Flags" value={flags} tone={worst} />
      <Row label="Lost Frames" value={s ? String(s.status.lost_frames) : DASH} />
      <Row label="Resets" value={DASH} />
    </Panel>
  );
}
