// A fake backend for component tests: routes "METHOD /path" to a fixture or a handler.
// Unmatched requests fail loudly, so a test never silently talks to nothing.
import { vi } from "vitest";

export type Call = { method: string; path: string; body: unknown; headers: Record<string, string> };
// A handler may return a promise, e.g. one a test resolves later to hold a request in flight.
type Handler = (call: Call) => { status?: number; body: unknown } | unknown | Promise<unknown>;
export type Routes = Record<string, unknown | Handler>;

export const ROUTE_RESPONSE = Symbol("route-response");

/** A response with a status other than 200. */
export function reply(status: number, body: unknown) {
  return { [ROUTE_RESPONSE]: true, status, body };
}

export function mockApi(routes: Routes) {
  const calls: Call[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://ui.test");
    const method = (init?.method ?? "GET").toUpperCase();
    const path = url.pathname.replace(/^\/api/, "");
    const headers = Object.fromEntries(new Headers(init?.headers).entries());
    const call = { method, path: path + url.search, body: init?.body ? JSON.parse(String(init.body)) : null, headers };
    calls.push(call);
    const route = routes[`${method} ${path + url.search}`] ?? routes[`${method} ${path}`];
    if (route === undefined) {
      return new Response(JSON.stringify({ detail: `no mock for ${method} ${path}` }), { status: 599 });
    }
    let result = typeof route === "function" ? await (route as Handler)(call) : route;
    let status = 200;
    if (result && typeof result === "object" && ROUTE_RESPONSE in result) {
      const r = result as unknown as { status: number; body: unknown };
      status = r.status;
      result = r.body;
    }
    return new Response(JSON.stringify(result), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return { calls, fetchMock };
}

/** A deep copy of a fixture, so a test can change it without touching other tests. */
export function copy<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}
