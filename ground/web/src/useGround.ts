import { useCallback, useEffect, useRef, useState } from "react";
import type { ClientMessage, History, Snapshot, SnapshotMessage } from "./types";

const RETRY_MS = 1000;

/** Keeps a WebSocket to ground/server.py open and hands back its latest snapshot. */
export function useGround() {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [connected, setConnected] = useState(false);
  const socket = useRef<WebSocket | null>(null);

  useEffect(() => {
    let retry: number | undefined;
    let closed = false;

    const open = () => {
      const scheme = location.protocol === "https:" ? "wss" : "ws";
      const ws = new WebSocket(`${scheme}://${location.host}/ws`);
      socket.current = ws;
      ws.onopen = () => setConnected(true);
      // A new connection always starts with the full history
      let history: History | null = null;
      ws.onmessage = (e: MessageEvent<string>) => {
        const message = JSON.parse(e.data) as SnapshotMessage;
        history = message.history ?? history;
        if (history) setSnapshot({ ...message, history });
      };
      ws.onclose = () => {
        if (closed) return;
        setConnected(false);
        retry = window.setTimeout(open, RETRY_MS);
      };
    };
    open();
    return () => {
      closed = true;
      window.clearTimeout(retry);
      socket.current?.close();
    };
  }, []);

  /** Returns false when the server is unreachable, so nothing is dropped silently. */
  const send = useCallback((msg: ClientMessage): boolean => {
    const ws = socket.current;
    if (ws?.readyState !== WebSocket.OPEN) return false;
    ws.send(JSON.stringify(msg));
    return true;
  }, []);

  return { snapshot, connected, send };
}

export type Send = ReturnType<typeof useGround>["send"];
