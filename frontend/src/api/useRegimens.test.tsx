// Task 31 AC4: `useRegimens` reads the custom-order regimens from GET /simulation/regimens.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useRegimens } from "@/api/queries";
import { mockApi, reply } from "@/test/api-mock";
import regimens from "@/test/fixtures/regimens.json";

afterEach(() => {
  vi.unstubAllGlobals();
});

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

describe("useRegimens", () => {
  it("test_ac4_use_regimens_returns_the_served_regimens", async () => {
    const { calls } = mockApi({ "GET /simulation/regimens": regimens });
    const { result } = renderHook(() => useRegimens(), { wrapper });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data).toEqual(regimens);
    expect(calls.map((c) => `${c.method} ${c.path}`)).toEqual(["GET /simulation/regimens"]);
  });

  it("test_ac4_use_regimens_sends_no_acting_user", async () => {
    const { calls } = mockApi({ "GET /simulation/regimens": regimens });
    const { result } = renderHook(() => useRegimens(), { wrapper });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(calls[0]!.headers["x-acting-user"]).toBeUndefined();
  });

  it("test_edge_use_regimens_empty_list_is_success_with_no_regimens", async () => {
    mockApi({ "GET /simulation/regimens": [] });
    const { result } = renderHook(() => useRegimens(), { wrapper });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data).toEqual([]);
  });

  it("test_edge_use_regimens_reports_an_endpoint_error", async () => {
    mockApi({ "GET /simulation/regimens": reply(500, { detail: "regimens down" }) });
    const { result } = renderHook(() => useRegimens(), { wrapper });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(result.current.data).toBeUndefined();
  });
});
