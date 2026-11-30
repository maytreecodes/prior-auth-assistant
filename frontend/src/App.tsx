import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { CasePage } from "@/features/case/CasePage";
import { CoveragePage } from "@/features/coverage/CoveragePage";
import { QueuePage } from "@/features/queue/QueuePage";
import { Shell } from "@/features/shell/Shell";
import { ActingUserProvider } from "@/lib/acting-user";
import { useRoute } from "@/lib/route";

function makeQueryClient() {
  const testing = import.meta.env.MODE === "test";
  return new QueryClient({
    defaultOptions: {
      queries: { retry: testing ? false : 1, refetchOnWindowFocus: !testing, staleTime: 1000 },
      mutations: { retry: false },
    },
  });
}

function Page() {
  const route = useRoute();
  if (route.page === "case") return <CasePage key={route.caseId} caseId={route.caseId} />;
  if (route.page === "coverage") return <CoveragePage />;
  return <QueuePage />;
}

export function App() {
  const [client] = useState(makeQueryClient);
  return (
    <QueryClientProvider client={client}>
      <ActingUserProvider>
        <Shell>
          <Page />
        </Shell>
      </ActingUserProvider>
    </QueryClientProvider>
  );
}
