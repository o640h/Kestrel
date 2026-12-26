import { type CSSProperties, useEffect, useState } from "react";
import type { Snapshot } from "../types";
import type { Send } from "../useGround";
import { Segmented } from "./Segmented";

const MODES = ["Live", "Scenario"] as const;
const WARPS = [1, 10, 100, 1000];

interface Props {
  snapshot: Snapshot | null;
  connected: boolean;
  send: Send;
}

/** What the page is showing right now, which opens to switch between live and scenario time. */
export function ModeMenu({ snapshot, connected, send }: Props) {
  const [draft, setDraft] = useState<number | null>(null);
  const status = snapshot?.status;
  const scenario = status?.mode === "scenario";

  let state: "live" | "scenario" | "waiting" | "down" = scenario ? "scenario" : "live";
  let text = scenario ? "Scenario" : "Live";
  if (!connected) {
    state = snapshot ? "down" : "waiting";
    text = snapshot ? "Console Server Offline" : "Connecting";
  } else if (status?.error) {
    state = "down";
    text = "World Stopped";
  } else if (!snapshot?.hk) {
    state = "waiting";
    text = "Waiting For Telemetry";
  }

  // Hold the handle where it was put until the server agrees
  const stop = draft ?? WARPS.indexOf(status?.warp ?? 1);
  useEffect(() => setDraft(null), [status?.warp, status?.mode]);
  const setWarp = (index: number) => {
    setDraft(index);
    send({ type: "ctrl", warp: WARPS[index]! });
  };

  return (
    <>
      <button
        type="button"
        className={`mode ${state}`}
        popoverTarget="mode-menu"
        disabled={!connected}
        title="Change Mode Or Time Warp"
      >
        <i className="mode-dot" />
        <span>{text}</span>
        {state === "scenario" && <span className="note">{status?.warp}×</span>}
        <svg width="8" height="8" viewBox="0 0 8 8" aria-hidden="true">
          <path d="M1.5 3L4 5.5L6.5 3" />
        </svg>
      </button>
      <div className="menu" id="mode-menu" popover="auto">
        <Segmented
          label="Mode"
          className="fill"
          options={MODES}
          value={status && (scenario ? "Scenario" : "Live")}
          onPick={(mode) => send({ type: "ctrl", mode: mode === "Live" ? "live" : "scenario" })}
        />
        <label className={scenario ? "speed" : "speed off"}>
          <span>Speed</span>
          <output>{WARPS[stop]}×</output>
          <input
            type="range"
            min={0}
            max={WARPS.length - 1}
            step={1}
            value={stop}
            disabled={!scenario}
            aria-valuetext={`${WARPS[stop]} times`}
            style={{ "--at": stop / (WARPS.length - 1) } as CSSProperties}
            onChange={(e) => setWarp(Number(e.target.value))}
          />
          <span className="stops" aria-hidden="true">
            {WARPS.map((w) => (
              <span key={w}>{w}</span>
            ))}
          </span>
        </label>
      </div>
    </>
  );
}
