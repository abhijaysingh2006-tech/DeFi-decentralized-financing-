const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

export function getApiKey(): string {
  return localStorage.getItem("defi_risk_api_key") || (import.meta.env.VITE_DEFAULT_API_KEY ?? "dev-admin-key");
}

export function setApiKey(key: string): void {
  localStorage.setItem("defi_risk_api_key", key);
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      "X-API-Key": getApiKey(),
      ...(init?.headers ?? {}),
    },
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API ${res.status}: ${text}`);
  }
  return res.json() as Promise<T>;
}

export function getStreamUrl(): string {
  return `${API_BASE}/v1/stream?api_key=${encodeURIComponent(getApiKey())}`;
}

export function formatUsd(val: number): string {
  if (val >= 1e9) return `$${(val / 1e9).toFixed(2)}B`;
  if (val >= 1e6) return `$${(val / 1e6).toFixed(2)}M`;
  if (val >= 1e3) return `$${(val / 1e3).toFixed(1)}K`;
  return `$${val.toFixed(0)}`;
}
