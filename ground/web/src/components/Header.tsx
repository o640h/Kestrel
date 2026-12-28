import { clock, countdown, met } from "../format";
import type { Snapshot } from "../types";
import type { Send } from "../useGround";
import type { Tab } from "./LeftRail";
import { ModeMenu } from "./ModeMenu";
import { Segmented } from "./Segmented";

const TABS = ["Orbit", "Systems", "Attitude", "Commands"] as const satisfies Tab[];

interface Props {
  tab: Tab;
  setTab: (tab: Tab) => void;
  snapshot: Snapshot | null;
  connected: boolean;
  send: Send;
}

/** What is running on the left, the views in the middle, the station and the time on the right. */
export function Header({ tab, setTab, snapshot, connected, send }: Props) {
  const running = connected && !snapshot?.status.error;
  return (
    <header className="topbar">
      <ModeMenu snapshot={snapshot} connected={connected} send={send} />
      <nav aria-label="Views">
        <Segmented label="Views" className="tabs" options={TABS} value={tab} onPick={setTab} />
      </nav>
      <div className="topbar-right">
        {running && <Station snapshot={snapshot} />}
        <span className={running ? "readout" : "readout stopped"} title="Mission elapsed time">
          <span className="note">MET</span>
          <span>{met(snapshot?.status.met_s)}</span>
        </span>
        <span className={running ? "readout" : "readout stopped"}>
          <span className="note">UTC</span>
          <span>{clock(snapshot?.status.utc_s)}</span>
        </span>
      </div>
    </header>
  );
}

/** The station in contact and time left, or the next one to rise and time to go. */
function Station({ snapshot }: { snapshot: Snapshot | null }) {
  if (!snapshot?.hk || snapshot.status.utc_s == null) return null;
  const { status, passes } = snapshot;
  const now = Math.floor(snapshot.status.utc_s);
  const name = status.contact_station;
  const pass = passes.find((p) => (name ? p.active && p.station === name : !p.active));
  if (!name && !pass) return <span className="note">No Passes</span>;
  // Count in whole seconds of the clock beside it, so both tick together
  const until = pass && Math.round(name ? pass.los_utc_s : pass.aos_utc_s);
  return (
    <span
      className={name ? "readout arrive contact" : "readout arrive"}
      key={`${name ?? pass?.station} ${!!name}`}
      title={name ? "In contact — time to loss of signal" : "Time to next pass"}
    >
      {name && <i className="contact-dot" aria-hidden="true" />}
      <span className="note">{name ?? pass?.station}</span>
      {until != null && <span>{name ? countdown(until - now) : `T−${countdown(until - now)}`}</span>}
    </span>
  );
}
