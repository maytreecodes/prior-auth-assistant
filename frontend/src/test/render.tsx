import { render } from "@testing-library/react";
import { App } from "@/App";
import { mockApi, type Routes } from "./api-mock";
import health from "./fixtures/health.json";
import regimens from "./fixtures/regimens.json";
import scenarios from "./fixtures/scenarios.json";
import users from "./fixtures/users.json";

/** Render the whole app at a hash route, with the reference endpoints mocked by default. */
export function renderApp(hash: string, routes: Routes = {}) {
  window.location.hash = hash;
  const api = mockApi({
    "GET /health": health,
    "GET /users": users,
    "GET /simulation/scenarios": scenarios,
    "GET /simulation/regimens": regimens,
    ...routes,
  });
  const view = render(<App />);
  return { ...view, ...api };
}
