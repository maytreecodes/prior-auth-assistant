// Three screens need no router library: a hash route is enough and keeps deep links working.
import { useSyncExternalStore } from "react";

export type Route = { page: "queue" } | { page: "case"; caseId: string } | { page: "coverage" };

export function parseRoute(hash: string): Route {
  const path = hash.replace(/^#/, "");
  const match = /^\/cases\/([^/]+)$/.exec(path);
  if (match?.[1]) return { page: "case", caseId: decodeURIComponent(match[1]) };
  if (path === "/coverage") return { page: "coverage" };
  return { page: "queue" };
}

export const href = {
  queue: "#/",
  coverage: "#/coverage",
  case: (caseId: string) => `#/cases/${encodeURIComponent(caseId)}`,
};

function subscribe(onChange: () => void) {
  window.addEventListener("hashchange", onChange);
  return () => window.removeEventListener("hashchange", onChange);
}

export function useRoute(): Route {
  const hash = useSyncExternalStore(subscribe, () => window.location.hash);
  return parseRoute(hash);
}
