import type { ModelReport, WhatIfResult } from "./types";

// A control key arrives once in the URL (?control=...) and is kept for this browser tab.
const CONTROL_KEY = (() => {
  try {
    const fromUrl = new URLSearchParams(location.search).get("control");
    if (fromUrl) {
      sessionStorage.setItem("control", fromUrl);
      history.replaceState(null, "", location.pathname);
    }
    return fromUrl ?? sessionStorage.getItem("control");
  } catch {
    return null;
  }
})();

export const hasControlKey = CONTROL_KEY !== null;

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (CONTROL_KEY) headers.Authorization = `Bearer ${CONTROL_KEY}`;
  const res = await fetch(path, { ...init, headers });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Request failed (${res.status})`);
  }
  return res.json();
}

export type Action = "bearing_fault" | "cooling_failure" | "overload" | "set_load" | "maintenance";

export const api = {
  command: (motorId: string, action: Action, value?: number) =>
    request(`/api/motors/${motorId}/command`, { method: "POST", body: JSON.stringify({ action, value }) }),
  whatIf: (motorId: string, body: { load: number; ambient: number; hours: number; repair_first: boolean }) =>
    request<WhatIfResult>(`/api/motors/${motorId}/whatif`, { method: "POST", body: JSON.stringify(body) }),
  model: () => request<ModelReport>("/api/model"),
  config: () => request<{ controls_protected: boolean }>("/api/config"),
};
