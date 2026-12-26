import { useState } from "react";
import { Header } from "./components/Header";
import { LeftRail, type Tab } from "./components/LeftRail";
import { AttitudeTab, CommandsTab, OrbitTab, SystemsTab } from "./components/Tabs";
import { useGround } from "./useGround";

const VIEWS = {
  Orbit: OrbitTab,
  Systems: SystemsTab,
  Attitude: AttitudeTab,
  Commands: CommandsTab,
};

export function App() {
  const { snapshot, connected, send } = useGround();
  const [tab, setTab] = useState<Tab>("Orbit");
  const [opening, setOpening] = useState(true);
  const View = VIEWS[tab];
  const status = snapshot?.status;
  // Telemetry dims whenever nothing new can be arriving
  const stale = !connected || !status?.contact_station || status.error != null;
  const pick = (next: Tab) => {
    setOpening(false); // later views come in quicker than the first load
    setTab(next);
  };
  return (
    <div className={`app${stale ? " stale" : ""}${opening ? " opening" : ""}`}>
      <Header tab={tab} setTab={pick} snapshot={snapshot} connected={connected} send={send} />
      {status?.error && (
        <p className="banner" role="alert">
          World Process Stopped. Restart With <code>just run</code>
          <span>{status.error}</span>
        </p>
      )}
      <div className="grid">
        <LeftRail tab={tab} snapshot={snapshot} />
        <div className="view" key={tab}>
          <View snapshot={snapshot} connected={connected} send={send} />
        </div>
      </div>
    </div>
  );
}
