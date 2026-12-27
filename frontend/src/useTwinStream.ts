import { useEffect, useRef, useState } from "react";
import type { Alert, Motor, Point } from "./types";

const MAX_POINTS = 300;

export interface TwinStream {
  motors: Record<string, Motor>;
  history: Record<string, Point[]>;
  alerts: Alert[];
  connected: boolean;
}

type Message =
  | { type: "init"; motors: Motor[]; history: Record<string, Point[]>; alerts: Alert[] }
  | { type: "update"; motor: Motor }
  | { type: "alert"; alert: Alert };

/** Live connection to the twin backend. Reconnects automatically. */
export function useTwinStream(): TwinStream {
  const [state, setState] = useState<TwinStream>({ motors: {}, history: {}, alerts: [], connected: false });
  const retry = useRef<number>();

  useEffect(() => {
    let ws: WebSocket;
    let closed = false;

    const connect = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}/ws`);
      ws.onopen = () => setState((s) => ({ ...s, connected: true }));
      ws.onclose = () => {
        setState((s) => ({ ...s, connected: false }));
        if (!closed) retry.current = window.setTimeout(connect, 2000);
      };
      ws.onmessage = (ev) => {
        const msg: Message = JSON.parse(ev.data);
        setState((s) => reduce(s, msg));
      };
    };
    connect();
    return () => {
      closed = true;
      window.clearTimeout(retry.current);
      ws?.close();
    };
  }, []);

  return state;
}

function reduce(s: TwinStream, msg: Message): TwinStream {
  switch (msg.type) {
    case "init":
      return {
        ...s,
        motors: Object.fromEntries(msg.motors.map((m) => [m.motor_id, m])),
        history: msg.history,
        alerts: msg.alerts,
      };
    case "update": {
      const m = msg.motor;
      let prev = s.history[m.motor_id] ?? [];
      // The simulation restarted its clock: drop the previous run.
      if (m.latest && prev.length && m.latest.sim_hour < prev[prev.length - 1].sim_hour) prev = [];
      const next = m.latest ? [...prev, m.latest].slice(-MAX_POINTS) : prev;
      return {
        ...s,
        motors: { ...s.motors, [m.motor_id]: m },
        history: { ...s.history, [m.motor_id]: next },
        // Keep resolved state of existing alerts in sync with the motor's active list.
        alerts: s.alerts.map((a) =>
          a.motor_id === m.motor_id && a.resolved_ts === null && !m.active_alerts.some((x) => x.id === a.id)
            ? { ...a, resolved_ts: m.latest?.ts ?? Date.now() / 1000 }
            : a,
        ),
      };
    }
    case "alert":
      return { ...s, alerts: [msg.alert, ...s.alerts].slice(0, 200) };
  }
}
