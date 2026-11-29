export const apiBase = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Repository = { id: string; owner: string; name: string; allowlisted: boolean };
export type Issue = { id: string; number: number; title: string; state: string };
export type Run = {
  id: string;
  status: string;
  base_commit: string;
  head_branch: string;
  error: string | null;
  pull_request: { url: string; number: number | null; head_branch: string; base_branch: string } | null;
};
export type EvalReport = {
  status: string;
  reason?: string;
  split: string;
  baseline: string;
  task_count: number;
  prompt_version: string;
  commit_hash: string;
  model: string | null;
  provider: string | null;
  resolve_rate?: number;
};

export function authHeaders(): HeadersInit {
  const token = typeof window === "undefined" ? "" : window.localStorage.getItem("patchpilot-token") ?? "";
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${apiBase}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...authHeaders(),
      ...(init.headers ?? {}),
    },
  });
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(detail || response.statusText);
  }
  return (await response.json()) as T;
}
