// The one place the UI talks to the backend. Paths go through the Vite /api proxy.

export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function detailOf(body: unknown, status: number): string {
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail.map((d) => (d && typeof d === "object" && "msg" in d ? String(d.msg) : String(d))).join("; ");
    }
  }
  return `request failed (HTTP ${status})`;
}

async function request<T>(method: string, path: string, actingUser?: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (actingUser) headers["X-Acting-User"] = actingUser;
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "can't reach the API: is the backend running?");
  }
  const parsed: unknown = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, detailOf(parsed, response.status));
  return parsed as T;
}

export const api = {
  get: <T>(path: string) => request<T>("GET", path),
  /** Every write names who is acting (design D9). */
  post: <T>(path: string, actingUser: string, body: unknown = {}) => request<T>("POST", path, actingUser, body),
};
