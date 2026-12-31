// The JSON that ground/server.py pushes about four times a second.
// `null` always means "not known": a broken sensor reading, or nothing received yet.

type Num = number | null;

export type Mode = "live" | "scenario";

export interface Status {
  mode: Mode;
  warp: number;
  contact_station: string | null;
  stale_s: Num;
  lost_frames: number;
  dumping: boolean;
  mission_name: string;
  /** Estimated spacecraft time now, still running between frames. */
  utc_s: Num;
  /** Mission elapsed time since insertion epoch, ticking alongside utc_s. */
  met_s: Num;
  /** Age of the last frame in spacecraft time, so it scales with warp. */
  hk_age_s: Num;
  error: string | null;
}

export interface Housekeeping {
  tick: number;
  utc_s: Num;
  met_s: Num;
  x_m: Num;
  y_m: Num;
  z_m: Num;
  vx_m_s: Num;
  vy_m_s: Num;
  vz_m_s: Num;
  lat_deg: Num;
  lon_deg: Num;
  alt_m: Num;
  speed_m_s: Num;
  period_s: Num;
  orbit_num: number;
  in_eclipse: number;
  array_power_w: Num;
  battery_soc: Num;
  load_power_w: Num;
  shunted_power_w: Num;
  bus_temp_c: Num;
  battery_temp_c: Num;
  panel_temp_c: Num;
  tank_temp_c: Num;
  battery_heater_on: number;
  tank_heater_on: number;
  battery_heater_mode: number;
  tank_heater_mode: number;
  limit_flags: number;
  event_count: number;
  recorder_frames: number;
  recorder_fill: Num;
}

/** Received during a pass, and predicted by the ground from the last frame between passes. */
export interface Orbit {
  utc_s: number;
  source: "telemetry" | "predicted" | "stale";
  position_m: Vec3;
  velocity_m_s: Vec3;
  sun_eci: Vec3;
  alt_m: number;
  speed_m_s: number;
  lat_deg: number;
  lon_deg: number;
  inclination_deg: number;
  raan_deg: number;
  beta_deg: number;
  in_eclipse: boolean;
}

export interface Power {
  net_w: Num;
  /** The measured load shared between its users. The shares add up to `load_power_w`. */
  loads: {
    avionics_w: Num;
    transmitter_w: Num;
    battery_heater_w: Num;
    tank_heater_w: Num;
  };
}

export type LimitState = "ok" | "yellow" | "red";
export type LimitKey = "battery_soc" | "bus" | "battery" | "panel" | "tank";

export interface Limit {
  key: LimitKey;
  value: Num;
  red_low: Num;
  yellow_low: Num;
  yellow_high: Num;
  red_high: Num;
  state: LimitState;
}

export type SeriesKey =
  | "battery_soc"
  | "array_power_w"
  | "load_power_w"
  | "shunted_power_w"
  | "net_power_w"
  | "bus_temp_c"
  | "battery_temp_c"
  | "panel_temp_c"
  | "tank_temp_c"
  | "alt_m"
  | "recorder_fill";

/** One array per field, all the same length and in time order. */
export type History = Record<SeriesKey, Num[]> & {
  tick: number[];
  utc_s: number[];
  in_eclipse: number[];
};

export interface EventRow {
  /** Onboard count since launch, so two alike events in one second stay apart. */
  num: number;
  tick: number;
  utc_s: Num;
  event_id: number;
  /** Limit the event is about, 0 if none. One second can bring several. */
  limit: number;
  severity: "info" | "yellow" | "red";
  message: string;
}

export interface Pass {
  station: string;
  aos_utc_s: number;
  los_utc_s: number;
  duration_s: number;
  max_elevation_deg: number;
  active: boolean;
  label: string | null;
  /** Seconds to rise, or to set for a pass under way. Unrounded. */
  countdown_s: number;
}

export interface Radio {
  station: string;
  elevation_deg: number;
  azimuth_deg: number;
  range_m: number;
  doppler_hz: number;
  in_x_band: boolean;
}

export interface Station {
  name: string;
  lat_deg: number;
  lon_deg: number;
  in_contact: boolean;
}

export type Vec3 = [number, number, number];

/** Earth-fixed scene in Earth radii. */
export interface GlobeScene {
  /** Server clock when this scene was true. */
  stamp_s: number;
  craft: Vec3;
  trail: Vec3[];
  sun: Vec3;
  /** Direction to look from. It turns steadily, with the craft always in view. */
  view: Vec3;
}

export type ConsoleState = "pending" | "ok" | "rejected" | "no_contact" | "timeout" | "error";

export interface ConsoleRow {
  id: number;
  utc_s: number;
  text: string;
  state: ConsoleState;
  response: string;
}

export interface Snapshot {
  status: Status;
  hk: Housekeeping | null;
  power: Power | null;
  orbit: Orbit | null;
  limits: Limit[];
  history: History;
  window: [number, number] | null;
  events: EventRow[];
  passes: Pass[];
  radio: Radio | null;
  stations: Station[];
  globe: GlobeScene | null;
  console: ConsoleRow[];
}

/** What actually arrives: `history` is null when it has not changed since the last message. */
export type SnapshotMessage = Omit<Snapshot, "history"> & { history: History | null };

export type ClientMessage =
  | { type: "command"; cmd: string; args?: string[]; arg_f64?: number }
  | { type: "ctrl"; mode: Mode }
  | { type: "ctrl"; warp: number };
