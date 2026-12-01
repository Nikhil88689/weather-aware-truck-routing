import type { HeatmapResponse, Meta, PlanRequest, PlanResponse, Place, StormScenario } from "./types";

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public details?: Record<string, unknown>,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, { ...init, headers: { "Content-Type": "application/json", ...init?.headers } });
  } catch (err) {
    if ((err as Error).name === "AbortError") throw err;
    throw new ApiError("Cannot reach the server. Check your connection and try again.", 0);
  }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new ApiError(body.error ?? `Request failed (${response.status})`, response.status, body.details);
  }
  return body as T;
}

/** Flatten DRF-style validation details into one readable line. */
export function describeError(err: unknown): string {
  if (!(err instanceof ApiError)) return "Something went wrong. Please try again.";
  if (!err.details) return err.message;
  const messages: string[] = [];
  const walk = (value: unknown, key: string) => {
    if (Array.isArray(value)) value.forEach((v) => walk(v, key));
    else if (value && typeof value === "object") Object.entries(value).forEach(([k, v]) => walk(v, k === "non_field_errors" ? key : k));
    else if (value != null) messages.push(key && key !== "non_field_errors" ? `${humanize(key)}: ${value}` : String(value));
  };
  walk(err.details, "");
  return messages.join(" ") || err.message;
}

const humanize = (key: string) => key.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

export const api = {
  meta: () => request<Meta>("/api/meta"),

  geocode: (q: string, signal?: AbortSignal) =>
    request<{ results: Place[] }>(`/api/geocode?q=${encodeURIComponent(q)}`, { signal }).then((r) => r.results),

  plan: (body: PlanRequest, signal?: AbortSignal) =>
    request<PlanResponse>("/api/trips/plan", { method: "POST", body: JSON.stringify(body), signal }),

  heatmap: (body: { routes: [number, number][][]; departure: string; load_lb: number; scenario: StormScenario | null }, signal?: AbortSignal) =>
    request<HeatmapResponse>("/api/trips/heatmap", { method: "POST", body: JSON.stringify(body), signal }),
};
