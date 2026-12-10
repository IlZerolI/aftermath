const BASE = "/api";

export class ApiError extends Error {
  status: number;
  code?: string;
  errors?: any[];
  constructor(message: string, status: number, code?: string, errors?: any[]) {
    super(message);
    this.status = status;
    this.code = code;
    this.errors = errors;
  }
}

export async function request<T = any>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  });
  if (!response.ok) {
    let body: any = {};
    try {
      body = await response.json();
    } catch {
      body = {};
    }
    throw new ApiError(
      body?.detail || `Request failed (${response.status})`,
      response.status,
      body?.code,
      body?.errors
    );
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  get: <T = any>(path: string) => request<T>(path),
  post: <T = any>(path: string, body?: unknown) =>
    request<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) }),
  patch: <T = any>(path: string, body?: unknown) =>
    request<T>(path, { method: "PATCH", body: JSON.stringify(body) }),
  delete: <T = any>(path: string) => request<T>(path, { method: "DELETE" }),
};

export function buildQuery(params: Record<string, string | undefined | null>): string {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") search.set(key, value);
  });
  const query = search.toString();
  return query ? `?${query}` : "";
}
