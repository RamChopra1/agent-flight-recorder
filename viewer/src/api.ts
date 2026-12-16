import type { Comparison, RunDetail, RunSummary } from "./types";

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(path);
  if (!response.ok) {
    throw new Error(`${path}: ${response.status} ${await response.text()}`);
  }
  return (await response.json()) as T;
}

export function fetchRuns(agent: string, flaggedOnly: boolean): Promise<RunSummary[]> {
  const params = new URLSearchParams();
  if (agent) params.set("agent", agent);
  if (flaggedOnly) params.set("flagged", "true");
  return getJson(`api/runs?${params.toString()}`);
}

export function fetchRun(id: number): Promise<RunDetail> {
  return getJson(`api/runs/${id}`);
}

export function fetchComparison(a: number, b: number): Promise<Comparison> {
  return getJson(`api/compare?a=${a}&b=${b}`);
}
